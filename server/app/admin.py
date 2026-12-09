#!/usr/bin/env python3
"""AI 加油站 · 管理命令行（在服务器上直接跑，不开放 HTTP 管理口）

  python3 admin.py pending                      # 待核实的消费回填
  python3 admin.py approve <id> [--amount 128]  # 核实通过：按实付 1 元 = 1 金币入账（可改金额）
  python3 admin.py reject <id> --reason "订单不存在"
  python3 admin.py stats                        # 用户 / 金币 / 抽签池 概况
  python3 admin.py user <邮箱>                   # 看某个用户的金币与明细
  python3 admin.py award <邮箱> <金币数> "原因"   # 手动发金币（活动补偿等）
  python3 admin.py draw [--n 2]                 # 本期抽签：按投入金币加权随机抽 n 人（结果仅打印，需人工发奖）

数据库路径：环境变量 DB_PATH 或 --db，默认与 server.py 同目录的 app.db。
"""
import argparse
import os
import random
import sqlite3
import sys
from datetime import datetime, timedelta, timezone

BJ = timezone(timedelta(hours=8))
DEFAULT_DB = os.environ.get("DB_PATH", os.path.join(os.path.dirname(os.path.abspath(__file__)), "app.db"))
LOTTERY_END = os.environ.get("LOTTERY_END", "2026-12-28T20:00:00+08:00")


def conn(path):
    c = sqlite3.connect(path, timeout=10)
    c.row_factory = sqlite3.Row
    return c


def coins(c, uid):
    return int(c.execute("SELECT COALESCE(SUM(delta),0) s FROM ledger WHERE user_id=?", (uid,)).fetchone()["s"])


def credit(c, uid, delta, reason, ref=None):
    c.execute("INSERT INTO ledger(user_id,delta,reason,ref,created_at) VALUES(?,?,?,?,?)",
              (uid, delta, reason, ref, datetime.now(BJ).isoformat(timespec="seconds")))


def find_user(c, key):
    r = c.execute("SELECT * FROM users WHERE email=? OR invite_code=?", (key.lower(), key)).fetchone()
    if not r:
        sys.exit(f"找不到用户：{key}")
    return r


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default=DEFAULT_DB)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("pending")
    sub.add_parser("stats")
    p = sub.add_parser("approve"); p.add_argument("id", type=int); p.add_argument("--amount", type=float)
    p = sub.add_parser("reject"); p.add_argument("id", type=int); p.add_argument("--reason", default="订单核实未通过")
    p = sub.add_parser("user"); p.add_argument("key")
    p = sub.add_parser("award"); p.add_argument("key"); p.add_argument("coins", type=int); p.add_argument("reason")
    p = sub.add_parser("draw"); p.add_argument("--n", type=int, default=2)
    a = ap.parse_args()
    c = conn(a.db)

    if a.cmd == "pending":
        rows = c.execute("SELECT b.*, u.email FROM backfills b JOIN users u ON u.id=b.user_id WHERE b.status='pending' ORDER BY b.id").fetchall()
        if not rows:
            print("没有待核实的回填。")
        for r in rows:
            print(f"#{r['id']}  {r['email']}  订单 {r['order_no']}  实付 {r['amount']:.2f}  备注：{r['note'] or '-'}  {r['created_at']}")
        print("\n到店铺后台核对订单号存在且未退款后：approve <id>")
    elif a.cmd == "approve":
        r = c.execute("SELECT b.*, u.email FROM backfills b JOIN users u ON u.id=b.user_id WHERE b.id=?", (a.id,)).fetchone()
        if not r:
            sys.exit("没有这条记录")
        if r["status"] != "pending":
            sys.exit(f"该记录已处理（{r['status']}）")
        amount = a.amount if a.amount is not None else r["amount"]
        n = int(round(amount))
        with c:
            credit(c, r["user_id"], n, "backfill", r["order_no"])
            c.execute("UPDATE backfills SET status='approved', reviewed_at=? WHERE id=?",
                      (datetime.now(BJ).isoformat(timespec="seconds"), a.id))
        print(f"已入账：{r['email']} +{n} 金币（订单 {r['order_no']}）")
    elif a.cmd == "reject":
        with c:
            c.execute("UPDATE backfills SET status='rejected', reviewed_at=? WHERE id=? AND status='pending'",
                      (datetime.now(BJ).isoformat(timespec="seconds"), a.id))
        print(f"#{a.id} 已驳回：{a.reason}（原因请在店铺客服里告知用户）")
    elif a.cmd == "stats":
        users = c.execute("SELECT COUNT(*) n FROM users").fetchone()["n"]
        checked = c.execute("SELECT COUNT(*) n FROM users WHERE last_checkin=?", (datetime.now(BJ).strftime("%Y-%m-%d"),)).fetchone()["n"]
        total = c.execute("SELECT COALESCE(SUM(delta),0) s FROM ledger").fetchone()["s"]
        pending = c.execute("SELECT COUNT(*) n FROM backfills WHERE status='pending'").fetchone()["n"]
        rd = datetime.fromisoformat(LOTTERY_END).strftime("%Y-%m")
        pool = c.execute("SELECT COALESCE(SUM(coins),0) s, COUNT(DISTINCT user_id) n FROM lottery WHERE round=?", (rd,)).fetchone()
        print(f"用户 {users} · 今日打卡 {checked} · 发出金币 {total} · 待核实回填 {pending}")
        print(f"本期抽签（{rd}）：{pool['n']} 人投入共 {pool['s']} 金币")
        for r in c.execute("SELECT reason, COUNT(*) n, SUM(delta) s FROM ledger GROUP BY reason ORDER BY s DESC"):
            print(f"  {r['reason']:<14} {r['n']:>5} 笔  {r['s']:>+6}")
    elif a.cmd == "user":
        u = find_user(c, a.key)
        print(f"{u['email']}  邀请码 {u['invite_code']}  金币 {coins(c, u['id'])}  打卡 {u['checkin_days']} 天  注册 {u['created_at'][:10]}")
        for r in c.execute("SELECT created_at, delta, reason, ref FROM ledger WHERE user_id=? ORDER BY id DESC LIMIT 30", (u["id"],)):
            print(f"  {r['created_at'][:16]}  {r['delta']:>+5}  {r['reason']}  {r['ref'] or ''}")
    elif a.cmd == "award":
        u = find_user(c, a.key)
        with c:
            credit(c, u["id"], a.coins, "admin_award", a.reason)
        print(f"已发放：{u['email']} {a.coins:+d} 金币（{a.reason}）")
    elif a.cmd == "draw":
        rd = datetime.fromisoformat(LOTTERY_END).strftime("%Y-%m")
        rows = c.execute("SELECT l.user_id, u.email, SUM(l.coins) w FROM lottery l JOIN users u ON u.id=l.user_id "
                         "WHERE l.round=? GROUP BY l.user_id", (rd,)).fetchall()
        if not rows:
            sys.exit("本期还没有人投币")
        pool = [(r["email"], r["w"]) for r in rows]
        winners, seen = [], set()
        rng = random.SystemRandom()
        while len(winners) < min(a.n, len(pool)):
            total = sum(w for e, w in pool if e not in seen) or 1
            x = rng.uniform(0, total)
            for e, w in pool:
                if e in seen:
                    continue
                x -= w
                if x <= 0:
                    winners.append(e); seen.add(e)
                    break
        print(f"本期（{rd}）投币 {sum(w for _, w in pool)} 枚 / {len(pool)} 人，抽 {len(winners)} 名：")
        for w in winners:
            print("  🎉", w)
        print("（结果仅在此打印，请人工发奖并在页面公示）")


if __name__ == "__main__":
    main()
