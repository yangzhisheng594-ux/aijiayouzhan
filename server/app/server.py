#!/usr/bin/env python3
"""AI 加油站 · 站点后端：账号 / 金币 / 每日打卡 / 邀请 / 消费回填 / 月度抽签

纯标准库 + SQLite，无需第三方依赖。
  python3 server.py                  # 监听 127.0.0.1:8787，只提供 /api/*（生产用，Nginx 反代）
  python3 server.py --static ../..    # 同时托管静态页面（本地预览：http://127.0.0.1:8787/）
环境变量：DB_PATH（默认 ./app.db）、COOKIE_SECURE（https 下设 1）、LISTEN（默认 127.0.0.1:8787）、
         LOTTERY_END（ISO 时间，默认 2026-12-28T20:00:00+08:00）

金币规则（全部可在 RULES 里调）：
  注册 +1 · 每日打卡 +5 · 被邀请人首次打卡 +20（邀请人 +50）· 被邀请人第 3 个打卡日（邀请人再 +50）
  消费回填：提交订单号，管理员用 admin.py 核实后按实付 1 元 = 1 金币
  月度抽签：每月 1~25 日用金币投入，LOTTERY_END 时间开奖（管理员用 admin.py draw 抽取）
金币不可充值、不可提现、不可兑换现金。
"""
import argparse
import hashlib
import hmac
import json
import os
import re
import secrets
import sqlite3
import threading
import time
from datetime import datetime, timedelta, timezone
from http import cookies
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

BJ = timezone(timedelta(hours=8))
def now(): return datetime.now(BJ)
def today(): return now().strftime("%Y-%m-%d")

RULES = {
    "coins_register": 1, "coins_checkin": 5, "coins_invitee_first": 20,
    "coins_inviter_1": 50, "coins_inviter_2": 50, "invite_month_cap": 20,
    "lottery_end": os.environ.get("LOTTERY_END", "2026-12-28T20:00:00+08:00"),
    "lottery_join_end_day": 25, "lottery_min_coins": 1,
    "backfill_min": 0.5, "backfill_max": 50000,
}
PBKDF_ITER = 120_000
EMAIL_RX = re.compile(r"^[^@\s]{1,64}@[^@\s]{1,189}\.[A-Za-z]{2,}$")
COOKIE = "aiz_session"

SCHEMA = """
CREATE TABLE IF NOT EXISTS users(
  id INTEGER PRIMARY KEY, email TEXT UNIQUE NOT NULL, pass TEXT NOT NULL,
  invite_code TEXT UNIQUE NOT NULL, invited_by INTEGER, created_at TEXT NOT NULL,
  checkin_days INTEGER NOT NULL DEFAULT 0, last_checkin TEXT);
CREATE TABLE IF NOT EXISTS sessions(token TEXT PRIMARY KEY, user_id INTEGER NOT NULL, expires REAL NOT NULL);
CREATE TABLE IF NOT EXISTS ledger(
  id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL, delta INTEGER NOT NULL,
  reason TEXT NOT NULL, ref TEXT, created_at TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS ledger_user ON ledger(user_id, id);
CREATE TABLE IF NOT EXISTS backfills(
  id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL, order_no TEXT UNIQUE NOT NULL,
  amount REAL NOT NULL, note TEXT, status TEXT NOT NULL DEFAULT 'pending',
  created_at TEXT NOT NULL, reviewed_at TEXT);
CREATE TABLE IF NOT EXISTS lottery(
  id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL, coins INTEGER NOT NULL,
  round TEXT NOT NULL, created_at TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS lottery_round ON lottery(round);
"""


# ───────── 数据层 ─────────
class DB:
    def __init__(self, path):
        self.path = path
        os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
        with self.conn() as c:
            c.executescript(SCHEMA)

    def conn(self):
        c = sqlite3.connect(self.path, timeout=10)
        c.row_factory = sqlite3.Row
        c.execute("PRAGMA journal_mode=WAL")
        c.execute("PRAGMA busy_timeout=5000")
        return c


def hash_pw(pw, salt=None):
    salt = salt or secrets.token_hex(16)
    dk = hashlib.pbkdf2_hmac("sha256", pw.encode(), bytes.fromhex(salt), PBKDF_ITER)
    return f"pbkdf2${PBKDF_ITER}${salt}${dk.hex()}"


def verify_pw(pw, stored):
    try:
        _, it, salt, _ = stored.split("$")
        return hmac.compare_digest(hash_pw(pw, salt), stored)
    except Exception:  # noqa: BLE001
        return False


def token_hash(t):
    return hashlib.sha256(t.encode()).hexdigest()


def coins_of(c, uid):
    r = c.execute("SELECT COALESCE(SUM(delta),0) s FROM ledger WHERE user_id=?", (uid,)).fetchone()
    return int(r["s"])


def credit(c, uid, delta, reason, ref=None):
    c.execute("INSERT INTO ledger(user_id, delta, reason, ref, created_at) VALUES(?,?,?,?,?)",
              (uid, delta, reason, ref, now().isoformat(timespec="seconds")))


def new_code(c):
    while True:
        code = secrets.token_urlsafe(6).replace("-", "a").replace("_", "b")[:8]
        if not c.execute("SELECT 1 FROM users WHERE invite_code=?", (code,)).fetchone():
            return code


def mask(email):
    name, _, dom = email.partition("@")
    return (name[:2] + "***@" + dom) if len(name) > 2 else (name[:1] + "***@" + dom)


class ApiError(Exception):
    def __init__(self, status, msg):
        super().__init__(msg)
        self.status, self.msg = status, msg


# ───────── 业务逻辑 ─────────
class App:
    def __init__(self, db_path, static_dir=None):
        self.db = DB(db_path)
        self.static = static_dir
        self.fail = {}  # ip -> (登录失败次数, 首次时间)
        self.post = {}  # ip -> (POST 次数, 首次时间)

    # ---- 会话 ----
    def user_from_cookie(self, header):
        try:
            tok = cookies.SimpleCookie(header or "")[COOKIE].value
        except Exception:  # noqa: BLE001
            return None, None
        with self.db.conn() as c:
            r = c.execute("SELECT user_id FROM sessions WHERE token=? AND expires>?", (token_hash(tok), time.time())).fetchone()
            return (r["user_id"], tok) if r else (None, tok)

    def start_session(self, c, uid):
        tok = secrets.token_urlsafe(32)
        c.execute("INSERT INTO sessions(token,user_id,expires) VALUES(?,?,?)",
                  (token_hash(tok), uid, time.time() + 30 * 86400))
        c.execute("DELETE FROM sessions WHERE expires<?", (time.time(),))
        return tok

    def me(self, uid):
        with self.db.conn() as c:
            u = c.execute("SELECT * FROM users WHERE id=?", (uid,)).fetchone()
            inv = c.execute("SELECT invite_code FROM users WHERE id=?", (u["invited_by"],)).fetchone() if u["invited_by"] else None
            led = c.execute("SELECT delta, reason, ref, created_at FROM ledger WHERE user_id=? ORDER BY id DESC LIMIT 30", (uid,)).fetchall()
            bf = c.execute("SELECT id, order_no, amount, status, created_at FROM backfills WHERE user_id=? ORDER BY id DESC LIMIT 10", (uid,)).fetchall()
            return {
                "email": u["email"], "coins": coins_of(c, uid), "invite_code": u["invite_code"],
                "invited_by": inv["invite_code"] if inv else None,
                "today_checked": u["last_checkin"] == today(), "checkin_days": u["checkin_days"],
                "ledger": [dict(r) for r in led], "backfills": [dict(r) for r in bf],
            }

    def register(self, email, pw, ref):
        email = (email or "").strip().lower()
        if not EMAIL_RX.match(email):
            raise ApiError(400, "邮箱格式不对")
        if len(pw or "") < 8 or len(pw) > 128:
            raise ApiError(400, "密码需要 8 位以上")
        ref = (ref or "").strip() or None
        with self.db.conn() as c:
            inviter = c.execute("SELECT id FROM users WHERE invite_code=?", (ref,)).fetchone() if ref else None
            if c.execute("SELECT 1 FROM users WHERE email=?", (email,)).fetchone():
                raise ApiError(409, "这个邮箱已经注册过，直接登录就行")
            code = new_code(c)
            r = c.execute("INSERT INTO users(email,pass,invite_code,invited_by,created_at) VALUES(?,?,?,?,?)",
                          (email, hash_pw(pw), code, inviter["id"] if inviter else None, now().isoformat(timespec="seconds")))
            uid = int(r.lastrowid)
            credit(c, uid, RULES["coins_register"], "register")
            tok = self.start_session(c, uid)
            return uid, tok, bool(inviter)

    def login(self, email, pw):
        email = (email or "").strip().lower()
        with self.db.conn() as c:
            u = c.execute("SELECT * FROM users WHERE email=?", (email,)).fetchone()
            if not u or not verify_pw(pw or "", u["pass"]):
                raise ApiError(401, "邮箱或密码不对")
            return u["id"], self.start_session(c, u["id"])

    def checkin(self, uid):
        notes = []
        with self.db.conn() as c:
            u = c.execute("SELECT * FROM users WHERE id=?", (uid,)).fetchone()
            if u["last_checkin"] == today():
                raise ApiError(409, "今天已经打过卡了，明天再来")
            first, third = u["checkin_days"] == 0, u["checkin_days"] == 2
            c.execute("UPDATE users SET checkin_days=checkin_days+1, last_checkin=? WHERE id=?", (today(), uid))
            credit(c, uid, RULES["coins_checkin"], "checkin", today())
            if first and u["invited_by"]:
                credit(c, uid, RULES["coins_invitee_first"], "invitee_bonus")
                notes.append(f"被邀请新人打卡奖励 +{RULES['coins_invitee_first']}")
                if self._grant_invite(c, u["invited_by"], uid, 1):
                    notes.append("好友邀请奖励 +50 已发给邀请人")
            if third and u["invited_by"] and self._grant_invite(c, u["invited_by"], uid, 2):
                notes.append("邀请人再获 +50")
            return coins_of(c, uid), notes

    def _grant_invite(self, c, inviter_id, invitee_id, stage):
        """stage 1：被邀请人首次打卡；stage 2：第 3 个打卡日。受每月上限约束。"""
        if stage == 2:
            got = c.execute("SELECT 1 FROM ledger WHERE user_id=? AND reason='invite_1' AND ref=?", (inviter_id, str(invitee_id))).fetchone()
            if not got:
                return False
        month = now().strftime("%Y-%m")
        used = c.execute("SELECT COUNT(DISTINCT ref) n FROM ledger WHERE user_id=? AND reason='invite_1' AND substr(created_at,1,7)=?",
                         (inviter_id, month)).fetchone()["n"]
        if used >= RULES["invite_month_cap"]:
            return False
        credit(c, inviter_id, RULES["coins_inviter_1"] if stage == 1 else RULES["coins_inviter_2"],
               "invite_1" if stage == 1 else "invite_2", str(invitee_id))
        return True

    def backfill(self, uid, order_no, amount, note):
        order_no = re.sub(r"\s+", "", order_no or "")
        if not (4 <= len(order_no) <= 64):
            raise ApiError(400, "订单号填 4 到 64 位")
        try:
            amount = float(amount)
        except (TypeError, ValueError):
            raise ApiError(400, "实付金额填数字")
        if not (RULES["backfill_min"] <= amount <= RULES["backfill_max"]):
            raise ApiError(400, f"实付金额需在 {RULES['backfill_min']} 到 {RULES['backfill_max']} 元之间")
        with self.db.conn() as c:
            if c.execute("SELECT 1 FROM backfills WHERE order_no=?", (order_no,)).fetchone():
                raise ApiError(409, "这个订单号已经提交过了")
            r = c.execute("INSERT INTO backfills(user_id,order_no,amount,note,created_at) VALUES(?,?,?,?,?)",
                          (uid, order_no, amount, (note or "")[:200], now().isoformat(timespec="seconds")))
            return int(r.lastrowid)

    def _lottery_info(self, c, uid):
        end = datetime.fromisoformat(RULES["lottery_end"])
        rd = end.strftime("%Y-%m")
        agg = c.execute("SELECT COALESCE(SUM(coins),0) s, COUNT(*) n, COUNT(DISTINCT user_id) u FROM lottery WHERE round=?", (rd,)).fetchone()
        mine_c, mine_n = 0, 0
        if uid:
            m = c.execute("SELECT COALESCE(SUM(coins),0) s, COUNT(*) n FROM lottery WHERE round=? AND user_id=?", (rd, uid)).fetchone()
            mine_c, mine_n = int(m["s"]), int(m["n"])
        open_ = end > now() and now().day <= RULES["lottery_join_end_day"]
        return {"end": RULES["lottery_end"], "round": rd, "open": open_,
                "join_end_day": RULES["lottery_join_end_day"], "min": RULES["lottery_min_coins"],
                "pool_coins": int(agg["s"]), "pool_entries": int(agg["n"]), "pool_users": int(agg["u"]),
                "mine_coins": mine_c, "mine_entries": mine_n}

    def lottery_info(self, uid=None):
        with self.db.conn() as c:
            return self._lottery_info(c, uid)

    def lottery_join(self, uid, coins):
        try:
            coins = int(coins)
        except (TypeError, ValueError):
            raise ApiError(400, "金币数填整数")
        if coins < RULES["lottery_min_coins"]:
            raise ApiError(400, f"每次至少投入 {RULES['lottery_min_coins']} 枚")
        with self.db.conn() as c:
            info = self._lottery_info(c, uid)
            if not info["open"]:
                raise ApiError(400, "本期投币已截止，等开奖吧")
            if coins_of(c, uid) < coins:
                raise ApiError(400, "金币不够，先去做任务")
            credit(c, uid, -coins, "lottery_join", info["round"])
            c.execute("INSERT INTO lottery(user_id,coins,round,created_at) VALUES(?,?,?,?)",
                      (uid, coins, info["round"], now().isoformat(timespec="seconds")))
        return self.lottery_info(uid)  # 提交后再读，保证返回的是最新奖池

    def leaderboard(self):
        with self.db.conn() as c:
            rows = c.execute("SELECT u.email, COALESCE(SUM(l.delta),0) s FROM users u LEFT JOIN ledger l ON l.user_id=u.id "
                             "GROUP BY u.id ORDER BY s DESC LIMIT 10").fetchall()
        return [{"rank": i + 1, "name": mask(r["email"]), "coins": int(r["s"])} for i, r in enumerate(rows)]

    def invite_info(self, code):
        with self.db.conn() as c:
            u = c.execute("SELECT email FROM users WHERE invite_code=?", (code,)).fetchone()
        return {"name": mask(u["email"])} if u else None


# ───────── HTTP ─────────
TYPES = {".html": "text/html; charset=utf-8", ".css": "text/css; charset=utf-8", ".js": "application/javascript; charset=utf-8",
         ".json": "application/json", ".svg": "image/svg+xml", ".png": "image/png", ".jpg": "image/jpeg", ".ico": "image/x-icon",
         ".txt": "text/plain; charset=utf-8", ".xml": "application/xml", ".webp": "image/webp", ".woff2": "font/woff2"}


class Handler(BaseHTTPRequestHandler):
    server_version = "aijyz/1.0"

    def log_message(self, fmt, *a):
        print(f'{now():%m-%d %H:%M:%S} {self.command} {self.path} {fmt % a}', flush=True)

    @property
    def app(self): return self.server.app

    def send_json(self, status, obj, extra=None):
        body = json.dumps(obj, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def read_json(self):
        n = int(self.headers.get("Content-Length") or 0)
        if n <= 0 or n > 8192:
            raise ApiError(400, "请求体为空或过大")
        try:
            data = json.loads(self.rfile.read(n).decode("utf-8"))
        except Exception:  # noqa: BLE001
            raise ApiError(400, "请求格式不对")
        if not isinstance(data, dict):
            raise ApiError(400, "请求格式不对")
        return data

    def same_origin(self):
        origin = self.headers.get("Origin")
        host = self.headers.get("Host")
        if origin and origin not in (f"http://{host}", f"https://{host}"):
            raise ApiError(403, "跨站请求被拒绝")

    def cookie_header(self, tok=None, clear=False):
        secure = "; Secure" if os.environ.get("COOKIE_SECURE") == "1" else ""
        if clear:
            return f"{COOKIE}=; Path=/; Max-Age=0; HttpOnly; SameSite=Lax{secure}"
        return f"{COOKIE}={tok}; Path=/; Max-Age={30*86400}; HttpOnly; SameSite=Lax{secure}"

    def hit(self, bucket, limit, window=600):
        """按 IP 在指定桶里计数；返回 True 表示未超限。"""
        ip = self.client_address[0]
        cnt, first = bucket.get(ip, (0, time.time()))
        if time.time() - first > window:
            cnt, first = 0, time.time()
        bucket[ip] = (cnt + 1, first)
        return cnt < limit

    def do_GET(self):
        try:
            if self.path.startswith("/api/"):
                return self.api_get()
            return self.static_get()
        except ApiError as e:
            self.send_json(e.status, {"error": e.msg})
        except Exception as e:  # noqa: BLE001
            print("ERR", repr(e), flush=True)
            self.send_json(500, {"error": "服务器开了会儿小差，稍后再试"})

    def do_POST(self):
        try:
            if not self.path.startswith("/api/"):
                raise ApiError(404, "接口不存在")
            self.same_origin()
            if not self.hit(self.app.post, 60):
                raise ApiError(429, "操作太频繁，歇一会儿再试")
            return self.api_post()
        except ApiError as e:
            self.send_json(e.status, {"error": e.msg})
        except Exception as e:  # noqa: BLE001
            print("ERR", repr(e), flush=True)
            self.send_json(500, {"error": "服务器开了会儿小差，稍后再试"})

    def api_get(self):
        app, path = self.app, self.path.split("?")[0]
        uid, _ = app.user_from_cookie(self.headers.get("Cookie"))
        if path == "/api/health":
            return self.send_json(200, {"ok": True, "time": now().isoformat(timespec="seconds"), "lottery": app.lottery_info()})
        if path == "/api/me":
            if not uid:
                raise ApiError(401, "请先登录")
            return self.send_json(200, app.me(uid))
        if path == "/api/lottery":
            return self.send_json(200, app.lottery_info(uid))
        if path == "/api/leaderboard":
            return self.send_json(200, app.leaderboard())
        if path == "/api/invite-info":
            code = (re.search(r"[?&]code=([^&]+)", self.path) or [None, ""])[1]
            info = app.invite_info(code)
            if not info:
                raise ApiError(404, "邀请码不存在")
            return self.send_json(200, info)
        raise ApiError(404, "接口不存在")

    def api_post(self):
        app, path = self.app, self.path.split("?")[0]
        uid, tok = app.user_from_cookie(self.headers.get("Cookie"))
        if path == "/api/register":
            d = self.read_json()
            uid, tok, invited = app.register(d.get("email"), d.get("password"), d.get("ref"))
            return self.send_json(201, dict(app.me(uid), invited=invited), {"Set-Cookie": self.cookie_header(tok)})
        if path == "/api/login":
            d = self.read_json()
            if not self.hit(self.app.fail, 10):
                raise ApiError(429, "尝试次数太多，10 分钟后再试")
            uid, tok = app.login(d.get("email"), d.get("password"))
            app.fail.pop(self.client_address[0], None)  # 登录成功即清零
            return self.send_json(200, app.me(uid), {"Set-Cookie": self.cookie_header(tok)})
        if path == "/api/logout":
            with app.db.conn() as c:
                c.execute("DELETE FROM sessions WHERE token=?", (token_hash(tok or ""),))
            return self.send_json(200, {"ok": True}, {"Set-Cookie": self.cookie_header(clear=True)})
        if not uid:
            raise ApiError(401, "请先登录")
        if path == "/api/checkin":
            coins, notes = app.checkin(uid)
            return self.send_json(200, {"ok": True, "coins": coins, "notes": notes, "me": app.me(uid)})
        if path == "/api/backfill":
            d = self.read_json()
            bid = app.backfill(uid, d.get("order_no"), d.get("amount"), d.get("note"))
            return self.send_json(201, {"ok": True, "id": bid, "status": "pending"})
        if path == "/api/lottery/join":
            d = self.read_json()
            return self.send_json(200, {"ok": True, "lottery": app.lottery_join(uid, d.get("coins")), "me": app.me(uid)})
        raise ApiError(404, "接口不存在")

    def static_get(self):
        root = self.app.static
        if not root:
            raise ApiError(404, "静态文件由 Nginx 托管")
        rel = self.path.split("?")[0].lstrip("/")
        if rel.startswith("api/"):
            raise ApiError(404, "接口不存在")
        if rel in ("", "/"):
            rel = "index.html"
        full = os.path.normpath(os.path.abspath(os.path.join(root, rel)))
        if not full.startswith(os.path.abspath(root) + os.sep) or not os.path.isfile(full):
            self.send_error(404, "Not Found")
            return
        with open(full, "rb") as f:
            body = f.read()
        self.send_response(200)
        self.send_header("Content-Type", TYPES.get(os.path.splitext(full)[1].lower(), "application/octet-stream"))
        self.send_header("Content-Length", str(len(body)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(body)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--listen", default=os.environ.get("LISTEN", "127.0.0.1:8787"))
    ap.add_argument("--db", default=os.environ.get("DB_PATH", os.path.join(os.path.dirname(os.path.abspath(__file__)), "app.db")))
    ap.add_argument("--static", default=None, help="静态站点目录（本地预览）")
    a = ap.parse_args()
    host, port = a.listen.rsplit(":", 1)
    srv = ThreadingHTTPServer((host, int(port)), Handler)
    srv.app = App(a.db, a.static)
    srv.daemon_threads = True
    print(f"AI 加油站 API 监听 http://{a.listen}  db={a.db}  static={a.static or '(nginx)'}", flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
