#!/usr/bin/env python3
"""AI 加油站 · 站点巡检 + 报错推送
一期要求：巡检前台页面/白标店/New API，报错推送到邮箱或微信(Server酱)。

用法:
  python3 patrol.py              # 巡检，异常时推送
  python3 patrol.py --daily      # 巡检并附每日摘要(定时任务每天发一次)
crontab 示例（每 5 分钟一次，每天 9 点发日报）:
  */5 * * * * cd /www/aijiayouzhan/server/patrol && python3 patrol.py >> patrol.log 2>&1
  0 9 * * *   cd /www/aijiayouzhan/server/patrol && python3 patrol.py --daily >> patrol.log 2>&1
配置：复制 config.example.yaml 为 config.yaml 并填写。仅用标准库，无需 pip。
"""
import smtplib, ssl, urllib.request, urllib.error, json, sys, argparse, time
from email.mime.text import MIMEText
from email.header import Header
from datetime import datetime

try:
    import yaml
except ImportError:
    yaml = None  # 允许无 yaml 库：退化用内置默认(需改脚本内 DEFAULTS)

DEFAULTS = {
    "targets": [
        {"name": "首页", "url": "https://aijiayouzhan.com/index.html", "must_contain": "AI 加油站"},
        {"name": "会员页", "url": "https://aijiayouzhan.com/member.html", "must_contain": "会员代充"},
        {"name": "API 页", "url": "https://aijiayouzhan.com/api.html", "must_contain": "算力 API"},
        {"name": "白标店", "url": "https://YOUR-WHITELABEL-SHOP.example", "must_contain": ""},
        {"name": "NewAPI 状态", "url": "https://api.aijiayouzhan.com/api/status", "must_contain": "success"},
    ],
    "newapi_key": "",                 # 控制台令牌，用于 /v1/models 实测
    "smtp": {"host": "", "port": 465, "user": "", "password": "",
             "from": "", "to": "", "ssl": True},
    "serverchan_sendkey": "",         # 微信推送：https://sct.ftqq.com 的 SendKey
    "timeout": 10,
}

def load_config(path):
    cfg = DEFAULTS
    if yaml is not None:
        try:
            with open(path, encoding="utf-8") as f:
                cfg = {**DEFAULTS, **(yaml.safe_load(f) or {})}
        except FileNotFoundError:
            pass
    return cfg

def check_target(t, timeout):
    start = time.time()
    try:
        req = urllib.request.Request(t["url"], headers={"User-Agent": "aibotone-patrol/1.0"})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            body = r.read(65536).decode("utf-8", "ignore")
            ms = int((time.time() - start) * 1000)
            if r.status != 200:
                return False, f"HTTP {r.status}", ms
            kw = t.get("must_contain", "")
            if kw and kw not in body:
                return False, f"200 但页面缺关键词「{kw}」（可能被篡改/挂了）", ms
            return True, "OK", ms
    except urllib.error.HTTPError as e:
        return False, f"HTTP {e.code}", int((time.time()-start)*1000)
    except Exception as e:
        return False, f"{type(e).__name__}: {e}", int((time.time()-start)*1000)

def check_newapi(key, base, timeout):
    """用令牌实测 /v1/models，验证网关真实可用（不只是页面活着）"""
    if not key:
        return None
    start = time.time()
    try:
        req = urllib.request.Request(
            f"{base}/v1/models", headers={"Authorization": f"Bearer {key}"})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            data = json.loads(r.read().decode())
            return True, f"OK，{len(data.get('data', []))} 个模型", int((time.time()-start)*1000)
    except Exception as e:
        return False, f"{type(e).__name__}: {e}", int((time.time()-start)*1000)

def push(cfg, subject, text):
    sent = []
    sc = (cfg.get("serverchan_sendkey") or "").strip()
    if sc:
        try:
            data = urllib.parse.urlencode({"title": subject, "desp": text}).encode()
            urllib.request.urlopen(
                f"https://sctapi.ftqq.com/{sc}.send", data=data, timeout=10)
            sent.append("微信(Server酱)")
        except Exception as e:
            sent.append(f"微信推送失败:{e}")
    s = cfg.get("smtp") or {}
    if s.get("host") and s.get("to"):
        try:
            msg = MIMEText(text, "plain", "utf-8")
            msg["Subject"] = Header(subject, "utf-8")
            msg["From"] = s["from"]; msg["To"] = s["to"]
            port = int(s.get("port", 465))
            if s.get("ssl", True):
                srv = smtplib.SMTP_SSL(s["host"], port, context=ssl.create_default_context())
            else:
                srv = smtplib.SMTP(s["host"], port); srv.starttls()
            srv.login(s["user"], s["password"])
            srv.sendmail(s["from"], [s["to"]], msg.as_string()); srv.quit()
            sent.append("邮件")
        except Exception as e:
            sent.append(f"邮件推送失败:{e}")
    return sent

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--daily", action="store_true")
    args = ap.parse_args()
    cfg = load_config("config.yaml")
    timeout = int(cfg.get("timeout", 10))

    results = []
    for t in cfg["targets"]:
        ok, msg, ms = check_target(t, timeout)
        results.append((t["name"], ok, msg, ms))

    api_base = next((t["url"].rsplit("/api/status",1)[0] for t in cfg["targets"]
                     if "api/status" in t["url"]), None)
    api = check_newapi(cfg.get("newapi_key",""), api_base or "https://api.aijiayouzhan.com", timeout)
    if api: results.append(("NewAPI 实测", api[0], api[1], api[2]))

    now = datetime.now().strftime("%m-%d %H:%M")
    fails = [r for r in results if not r[1]]
    lines = [f"{'❌' if not ok else '✅'} {name} · {msg} · {ms}ms" for name, ok, msg, ms in results]

    if fails:
        subject = f"🚨 AI 加油站巡检异常 {len(fails)} 项 · {now}"
        push(cfg, subject, subject + "\n" + "\n".join(lines))
        print(subject); print("\n".join(lines)); sys.exit(1)

    if args.daily:
        subject = f"✅ AI 加油站日报 · {now} 全部正常"
        push(cfg, subject, subject + "\n" + "\n".join(lines))
        print(subject)
    print("\n".join(lines))

if __name__ == "__main__":
    main()
