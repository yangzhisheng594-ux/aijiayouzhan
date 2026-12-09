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


def now():
    return datetime.now(BJ).isoformat(timespec="seconds")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default=DEFAULT_DB)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("pending")
    sub.add_parser("stats")
    p = sub.add_parser("approve"); p.add_argument("id", type=int); p.add_argument("--amount", type=float)
    p = sub.add_parser("reject"); p.add_argument("id", type=int); p.add_argument("--reason", default="")
    p = sub.add_parser("user"); p.add_argument("email")
    p = sub.add_parser("award"); p.add_argument("email"); p.add_argument("coins", type=int); p.add_argument("reason", nargs="?", default="活动发放")
    p = sub.add_parser("draw"); p.add_argument("--n", type=int, default=1)
    a = ap.parse_args()

    c = conn(a.db)
    if a.cmd == "pending":
        rows = c.execute("SELECT b.id, u.email, b.order_no, b.amount, b.note, b.created_at FROM backfills b "
                         "JOIN users u ON u.id=b.user_id WHERE b.status='pending' ORDER BY b.id").fetchall()
        if not rows:
            print("没有待核实的回填")
        for r in rows:
            print(f"#{r['id']}  {r['email']}  订单 {r['order_no']}  实付 {r['amount']:.2f}  备注：{r['note'] or '-'}  {r['created_at']}")
        print("\n到店铺后台核对订单号存在且未退款后：approve <id>")
        return
    if a.cmd == "approve":
        r = c.execute("SELECT b.*, u.email FROM backfills b JOIN users u ON u.id=b.user_id WHERE b.id=? AND b.status='pending'", (a.id,)).fetchone()
        if not r:
            sys.exit("找不到这条待核实记录")
        amt = a.amount if a.amount is not None else r["amount"]
        with c:
            c.execute("UPDATE backfills SET status='approved', reviewed_at=? WHERE id=?", (now(), a.id))
            c.execute("INSERT INTO ledger(user_id, delta, reason, ref, created_at) VALUES(?,?,?,?,?)",
                      (r["user_id"], int(round(amt)), "backfill", r["order_no"], now()))
        print(f"已入账：{r['email']} +{int(round(amt))} 金币（订单 {r['order_no']}）")
        return
    if a.cmd == "reject":
        r = c.execute("SELECT b.*, u.email FROM backfills b JOIN users u ON u.id=b.user_id WHERE b.id=? AND b.status='pending'", (a.id,)).fetchone()
        if not r:
            sys.exit("找不到这条待核实记录")
        with c:
            c.execute("UPDATE backfills SET status='rejected', reviewed_at=?, note=? WHERE id=?", (now(), (r["note"] or "") + f" | 驳回：{a.reason}" if a.reason else r["note"], a.id))
        print(f"已驳回：{r['email']} 订单 {r['order_no']}")
        return
    if a.cmd == "stats":
        u = c.execute("SELECT COUNT(*) n FROM users").fetchone()["n"]
        ck = c.execute("SELECT COUNT(*) n FROM users WHERE last_checkin=?", (datetime.now(BJ).strftime("%Y-%m-%d"),)).fetchone()["n"]
        co = c.execute("SELECT COALESCE(SUM(delta),0) s FROM ledger").fetchone()["s"]
        bf = c.execute("SELECT COUNT(*) n FROM backfills WHERE status='pending'").fetchone()["n"]
        rd = datetime.fromisoformat(LOTTERY_END).strftime("%Y-%m")
        pool = c.execute("SELECT COALESCE(SUM(coins),0) s FROM lottery WHERE round=?", (rd,)).fetchone()["s"]
        print(f"用户 {u} · 今日打卡 {ck} · 发出金币 {co} · 待核实回填 {bf} · 本期奖池 {pool} 枚")
        return
    if a.cmd == "user":
        r = c.execute("SELECT * FROM users WHERE email=?", (a.email,)).fetchone()
        if not r:
            sys.exit("没有这个用户")
        bal = c.execute("SELECT COALESCE(SUM(delta),0) s FROM ledger WHERE user_id=?", (r["id"],)).fetchone()["s"]
        print(f"{r['email']}  金币 {bal}  邀请码 {r['invite_code']}  打卡 {r['checkin_days']} 天  注册 {r['created_at']}")
        for l in c.execute("SELECT delta, reason, ref, created_at FROM ledger WHERE user_id=? ORDER BY id DESC LIMIT 20", (r["id"],)):
            print(f"  {l['created_at']}  {l['delta']:+d}  {l['reason']}  {l['ref'] or ''}")
        return
    if a.cmd == "award":
        r = c.execute("SELECT id FROM users WHERE email=?", (a.email,)).fetchone()
        if not r:
            sys.exit("没有这个用户")
        with c:
            c.execute("INSERT INTO ledger(user_id, delta, reason, ref, created_at) VALUES(?,?,?,?,?)",
                      (r["id"], a.coins, "admin_award", a.reason, now()))
        print(f"已发放：{a.email} {a.coins:+d} 金币（{a.reason}）")
        return
    if a.cmd == "draw":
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
