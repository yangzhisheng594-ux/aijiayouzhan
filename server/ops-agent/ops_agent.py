#!/usr/bin/env python3
"""AI 加油站 · 智能运维 Agent：巡检 → 诊断 → 自愈 → 推送

一句话：每 N 分钟跑一遍 checks；有故障就先按规则（可选再加 LLM）判断根因，
在白名单 + 冷却 + 次数上限的保护下自动执行修复动作，然后把结论推到微信/邮件/webhook。

用法：
  python3 ops_agent.py --once            # 跑一轮（crontab 每 5 分钟调用）
  python3 ops_agent.py --loop            # 常驻，按 interval 循环（systemd 用）
  python3 ops_agent.py --daily           # 发送最近 24 小时事件摘要
  python3 ops_agent.py --once --dry-run  # 只诊断不执行动作（首次上线先这样跑一天）

依赖：仅 Python 标准库；装了 PyYAML 可直接读 config.yaml，否则读 config.json。
LLM 诊断为可选项（llm.enabled），走任意 OpenAI 兼容接口（可以直接用本站 New API）。
"""
import argparse
import glob
import http.client
import json
import os
import re
import smtplib
import socket
import ssl
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from email.header import Header
from email.mime.text import MIMEText

try:
    import yaml
except ImportError:  # 允许不装 PyYAML，退化读 JSON
    yaml = None

HERE = os.path.dirname(os.path.abspath(__file__))
BJ = timedelta(hours=8)


def now():
    return datetime.now(timezone(BJ)).replace(tzinfo=None)


def log(msg):
    print(f"[{now():%m-%d %H:%M:%S}] {msg}", flush=True)


# ----------------------------------------------------------------------------
# 配置
# ----------------------------------------------------------------------------
def load_config(path):
    if not os.path.exists(path):
        sys.exit(f"找不到配置文件 {path}（可复制 config.example.yaml）")
    with open(path, encoding="utf-8") as f:
        text = f.read()
    if path.endswith(".json"):
        return json.loads(text)
    if yaml is None:
        sys.exit("读取 YAML 需要 PyYAML：pip install pyyaml，或改用 config.json")
    return yaml.safe_load(text) or {}


# ----------------------------------------------------------------------------
# 采集器：每种 check 返回 dict(status, value, detail)
#   status: ok / warn / crit / skip
# ----------------------------------------------------------------------------
def check_http(c):
    url, timeout = c["url"], int(c.get("timeout", 10))
    start = time.time()
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "aijyz-ops-agent/1.0"})
        ctx = ssl.create_default_context()
        with urllib.request.urlopen(req, timeout=timeout, context=ctx) as r:
            body = r.read(65536).decode("utf-8", "ignore")
            ms = int((time.time() - start) * 1000)
            problems = []
            if r.status >= 500:
                problems.append(f"HTTP {r.status}")
            elif r.status >= 400:
                problems.append(f"HTTP {r.status}")
            kw = c.get("must_contain") or ""
            if kw and kw not in body:
                problems.append(f"页面缺关键词「{kw}」")
            slow = int(c.get("slow_ms", 0) or 0)
            if slow and ms > slow:
                problems.append(f"慢 {ms}ms>{slow}ms")
            cert_days = cert_days_left(url)
            warn_days = int(c.get("cert_warn_days", 0) or 0)
            if warn_days and cert_days is not None and cert_days < warn_days:
                problems.append(f"证书剩 {cert_days} 天")
            if problems:
                sev = "crit" if any(p.startswith("HTTP 5") or "关键词" in p for p in problems) else "warn"
                return {"status": sev, "value": ms, "detail": "; ".join(problems)}
            return {"status": "ok", "value": ms, "detail": f"{ms}ms" + (f" · 证书 {cert_days} 天" if cert_days is not None else "")}
    except urllib.error.HTTPError as e:
        return {"status": "crit", "value": int((time.time() - start) * 1000), "detail": f"HTTP {e.code}"}
    except Exception as e:  # noqa: BLE001
        return {"status": "crit", "value": int((time.time() - start) * 1000), "detail": f"{type(e).__name__}: {e}"}


def cert_days_left(url):
    try:
        p = urllib.parse.urlsplit(url)
        if p.scheme != "https":
            return None
        ctx = ssl.create_default_context()
        with socket.create_connection((p.hostname, 443), timeout=5) as sock:
            with ctx.wrap_socket(sock, server_hostname=p.hostname) as ss:
                cert = ss.getpeercert()
        exp = ssl.cert_time_to_seconds(cert["notAfter"])
        return int((exp - time.time()) / 86400)
    except Exception:  # noqa: BLE001
        return None


def check_tcp(c):
    host, port, timeout = c.get("host", "127.0.0.1"), int(c["port"]), int(c.get("timeout", 5))
    start = time.time()
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return {"status": "ok", "value": int((time.time() - start) * 1000), "detail": "端口可连"}
    except Exception as e:  # noqa: BLE001
        return {"status": "crit", "value": None, "detail": f"连不上 {host}:{port} ({type(e).__name__})"}


def check_docker(c):
    name = c["container"]
    if not hasattr(c, "_"):
        pass
    try:
        out = subprocess.run(["docker", "inspect", "-f", "{{.State.Status}}|{{.State.Health.Status}}|{{.RestartCount}}", name],
                             capture_output=True, text=True, timeout=10)
        if out.returncode != 0:
            return {"status": "crit", "value": None, "detail": f"容器不存在/不可读: {out.stderr.strip()[:120]}"}
        status, health, restarts = (out.stdout.strip().split("|") + ["", ""])[:3]
        if status != "running":
            return {"status": "crit", "value": status, "detail": f"状态 {status}"}
        if health and health not in ("", "<nil>") and health != "healthy":
            return {"status": "crit", "value": health, "detail": f"健康检查 {health}"}
        if int(restarts or 0) >= int(c.get("max_restarts", 5)):
            return {"status": "warn", "value": restarts, "detail": f"重启 {restarts} 次（疑似崩溃循环）"}
        return {"status": "ok", "value": restarts, "detail": f"running · 重启 {restarts} 次"}
    except FileNotFoundError:
        return {"status": "skip", "value": None, "detail": "本机无 docker，跳过"}
    except Exception as e:  # noqa: BLE001
        return {"status": "crit", "value": None, "detail": f"{type(e).__name__}: {e}"}


def check_disk(c):
    path = c.get("path", "/")
    warn, crit = float(c.get("warn", 80)), float(c.get("crit", 90))
    try:
        if hasattr(os, "statvfs"):
            st = os.statvfs(path)
            total, free = st.f_blocks * st.f_frsize, st.f_bavail * st.f_frsize
        else:
            return {"status": "skip", "value": None, "detail": "平台不支持 statvfs"}
        used_pct = (1 - free / total) * 100 if total else 0
        if used_pct >= crit:
            return {"status": "crit", "value": round(used_pct, 1), "detail": f"已用 {used_pct:.1f}% ≥ {crit}%"}
        if used_pct >= warn:
            return {"status": "warn", "value": round(used_pct, 1), "detail": f"已用 {used_pct:.1f}% ≥ {warn}%"}
        return {"status": "ok", "value": round(used_pct, 1), "detail": f"已用 {used_pct:.1f}% · 剩 {free // 2**30}G"}
    except Exception as e:  # noqa: BLE001
        return {"status": "crit", "value": None, "detail": f"{type(e).__name__}: {e}"}


def check_load(c):
    try:
        with open("/proc/loadavg") as f:
            load1 = float(f.read().split()[0])
        cores = os.cpu_count() or 1
        per_core = load1 / cores
        warn = float(c.get("warn_per_core", 2.0))
        if per_core >= warn * 1.5:
            return {"status": "crit", "value": round(per_core, 2), "detail": f"负载 {load1:.2f} / {cores} 核"}
        if per_core >= warn:
            return {"status": "warn", "value": round(per_core, 2), "detail": f"负载 {load1:.2f} / {cores} 核"}
        mem = {}
        try:
            with open("/proc/meminfo") as f:
                for line in f:
                    k, v = line.split(":", 1)
                    mem[k] = int(v.split()[0])
            mem_pct = (1 - mem.get("MemAvailable", 0) / mem.get("MemTotal", 1)) * 100
        except Exception:  # noqa: BLE001
            mem_pct = None
        detail = f"负载 {per_core:.2f}/核" + (f" · 内存 {mem_pct:.0f}%" if mem_pct is not None else "")
        mem_warn = float(c.get("mem_warn", 92))
        if mem_pct is not None and mem_pct >= mem_warn:
            return {"status": "warn", "value": round(mem_pct, 1), "detail": detail}
        return {"status": "ok", "value": round(per_core, 2), "detail": detail}
    except FileNotFoundError:
        return {"status": "skip", "value": None, "detail": "非 Linux，跳过"}
    except Exception as e:  # noqa: BLE001
        return {"status": "crit", "value": None, "detail": f"{type(e).__name__}: {e}"}


def check_log(c):
    pattern, window = c["pattern"], int(c.get("window_minutes", 10))
    paths = []
    for p in c["path"].split(";"):
        paths.extend(glob.glob(p.strip()))
    if not paths:
        return {"status": "warn", "value": 0, "detail": f"没找到日志文件 {c['path']}"}
    rx = re.compile(pattern)
    cutoff = time.time() - window * 60
    hits, sample = 0, ""
    for p in paths:
        try:
            if os.path.getmtime(p) < cutoff:
                continue
            with open(p, encoding="utf-8", errors="ignore") as f:
                tail = f.readlines()[-3000:]
            for line in tail:
                if rx.search(line):
                    hits += 1
                    sample = sample or line.strip()[:160]
        except Exception:  # noqa: BLE001
            continue
    max_hits = int(c.get("max_hits", 5))
    if hits > max_hits * 3:
        return {"status": "crit", "value": hits, "detail": f"{hits} 条异常，如：{sample}"}
    if hits > max_hits:
        return {"status": "warn", "value": hits, "detail": f"{hits} 条异常，如：{sample}"}
    return {"status": "ok", "value": hits, "detail": f"{hits} 条（阈值 {max_hits}）"}


def check_command(c):
    cmd = c["command"]
    if isinstance(cmd, str):
        cmd = ["bash", "-c", cmd]
    try:
        out = subprocess.run(cmd, capture_output=True, text=True, timeout=int(c.get("timeout", 30)))
        if out.returncode == 0:
            return {"status": "ok", "value": 0, "detail": (out.stdout or out.stderr).strip()[:160] or "exit 0"}
        return {"status": "crit", "value": out.returncode,
                "detail": f"exit {out.returncode}: {(out.stderr or out.stdout).strip()[:160]}"}
    except Exception as e:  # noqa: BLE001
        return {"status": "crit", "value": None, "detail": f"{type(e).__name__}: {e}"}


COLLECTORS = {"http": check_http, "tcp": check_tcp, "docker": check_docker,
              "disk": check_disk, "load": check_load, "log": check_log, "command": check_command}


def run_checks(checks):
    results = []
    for c in checks:
        fn = COLLECTORS.get(c.get("type"))
        if not fn:
            results.append({"name": c.get("name", "?"), "status": "skip", "value": None, "detail": f"未知类型 {c.get('type')}"})
            continue
        res = fn(c)
        res["name"] = c.get("name", c.get("type"))
        res["type"] = c.get("type")
        results.append(res)
    return results


# ----------------------------------------------------------------------------
# 诊断：规则引擎 + 可选 LLM
# ----------------------------------------------------------------------------
def rule_candidates(rules, results):
    by_name = {r["name"]: r for r in results}
    failed = {r["name"] for r in results if r["status"] == "crit"}
    actions = []
    for rule in rules or []:
        all_of = rule.get("all_failed", [])
        any_of = rule.get("any_failed", [])
        if all(n in failed for n in all_of) and (not any_of or any(n in failed for n in any_of)):
            if rule.get("action") and rule["action"] not in actions:
                actions.append(rule["action"])
    return actions, by_name


def llm_diagnose(cfg, results, candidate_actions, history):
    """把现场交给 LLM 做根因判断；LLM 只能从已配置动作里选，返回 (root_cause, actions, confidence)"""
    lc = cfg.get("llm") or {}
    if not lc.get("enabled") or not lc.get("api_key"):
        return None
    failed = [r for r in results if r["status"] in ("crit", "warn")]
    allowed = [a["name"] for a in cfg.get("actions", [])]
    prompt = (
        "你是网站运维专家。以下是巡检结果和可执行的修复动作，请判断根因并给出建议。\n"
        "只允许从 allowed_actions 里选动作；不确定就不要选。用 JSON 回答：\n"
        '{"root_cause": "...", "confidence": 0-1, "actions": ["..."], "summary": "一句话中文结论"}\n\n'
        f"巡检结果: {json.dumps(failed, ensure_ascii=False)}\n"
        f"规则引擎候选: {candidate_actions}\n"
        f"allowed_actions: {allowed}\n"
        f"最近事件: {json.dumps(history[-5:], ensure_ascii=False)}"
    )
    body = json.dumps({
        "model": lc.get("model", "deepseek-v3"),
        "messages": [{"role": "user", "content": prompt}],
        "temperature": 0.1,
    }).encode()
    req = urllib.request.Request(lc["base_url"].rstrip("/") + "/chat/completions", data=body,
                                 headers={"Content-Type": "application/json",
                                          "Authorization": f"Bearer {lc['api_key']}"})
    try:
        with urllib.request.urlopen(req, timeout=int(lc.get("timeout", 30))) as r:
            data = json.loads(r.read().decode())
        text = data["choices"][0]["message"]["content"]
        m = re.search(r"\{.*\}", text, re.S)
        parsed = json.loads(m.group(0) if m else text)
        acts = [a for a in parsed.get("actions", []) if a in allowed]
        conf = float(parsed.get("confidence", 0) or 0)
        if conf < float(lc.get("min_confidence", 0.6)):
            acts = []
        return {"root_cause": parsed.get("root_cause", ""), "actions": acts, "confidence": conf,
                "summary": parsed.get("summary", "")}
    except Exception as e:  # noqa: BLE001
        log(f"LLM 诊断失败，退回规则引擎: {type(e).__name__}: {e}")
        return None


# ----------------------------------------------------------------------------
# 动作执行（白名单 + 冷却 + 日上限 + 熔断）
# ----------------------------------------------------------------------------
def load_state(path):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except Exception:  # noqa: BLE001
        return {"cooldowns": {}, "daily": {}, "incidents": {}}


def save_state(path, state):
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(state, f, ensure_ascii=False, indent=1)
    os.replace(tmp, path)


def decide_action(state, limits, action_name, fingerprint, dry_run):
    """返回 (allow: bool, reason: str)"""
    cd_min = int(limits.get("action_cooldown_minutes", 30))
    key = action_name
    last = state["cooldowns"].get(key, 0)
    if time.time() - last < cd_min * 60:
        return False, f"冷却中（{cd_min} 分钟内已执行过）"
    today = now().strftime("%Y-%m-%d")
    day = state["daily"].setdefault(today, {})
    cap = int(limits.get("max_actions_per_action_per_day", 5))
    if day.get(action_name, 0) >= cap:
        return False, f"今日已达上限 {cap} 次"
    inc = state["incidents"].get(fingerprint, {})
    if inc.get("count", 0) >= int(limits.get("escalate_after_repeats", 3)) and inc.get("count", 0) > 0:
        if inc.get("auto_fix_count", 0) >= int(limits.get("escalate_after_repeats", 3)):
            return False, "同一故障反复出现，已熔断，转人工"
    return True, ""


def run_action(action, dry_run):
    cmd = action["command"]
    if isinstance(cmd, str):
        cmd = ["bash", "-c", cmd]
    if dry_run:
        return True, f"[dry-run] 将执行: {' '.join(cmd)}"
    try:
        out = subprocess.run(cmd, capture_output=True, text=True, timeout=int(action.get("timeout", 120)))
        ok = out.returncode == 0
        return ok, ((out.stdout or out.stderr).strip()[:300] or f"exit {out.returncode}")
    except Exception as e:  # noqa: BLE001
        return False, f"{type(e).__name__}: {e}"


# ----------------------------------------------------------------------------
# 推送：Server酱 / webhook / SMTP，带去重
# ----------------------------------------------------------------------------
def push(cfg, subject, text):
    sent = []
    nc = cfg.get("notify") or {}
    key = (nc.get("serverchan_sendkey") or "").strip()
    if key:
        try:
            data = urllib.parse.urlencode({"title": subject, "desp": text}).encode()
            urllib.request.urlopen(f"https://sctapi.ftqq.com/{key}.send", data=data, timeout=10)
            sent.append("微信")
        except Exception as e:  # noqa: BLE001
            sent.append(f"微信失败:{e}")
    hook = (nc.get("webhook_url") or "").strip()
    if hook:
        try:
            req = urllib.request.Request(hook, data=json.dumps({"text": subject + "\n" + text}, ensure_ascii=False).encode(),
                                         headers={"Content-Type": "application/json"})
            urllib.request.urlopen(req, timeout=10)
            sent.append("webhook")
        except Exception as e:  # noqa: BLE001
            sent.append(f"webhook失败:{e}")
    s = nc.get("smtp") or {}
    if s.get("host") and s.get("to"):
        try:
            msg = MIMEText(text, "plain", "utf-8")
            msg["Subject"], msg["From"], msg["To"] = Header(subject, "utf-8"), s["from"], s["to"]
            port = int(s.get("port", 465))
            if s.get("ssl", True):
                srv = smtplib.SMTP_SSL(s["host"], port, context=ssl.create_default_context())
            else:
                srv = smtplib.SMTP(s["host"], port)
                srv.starttls()
            srv.login(s["user"], s["password"])
            srv.sendmail(s["from"], [s["to"]], msg.as_string())
            srv.quit()
            sent.append("邮件")
        except Exception as e:  # noqa: BLE001
            sent.append(f"邮件失败:{e}")
    return sent or ["未配置推送渠道（仅本地日志）"]


# ----------------------------------------------------------------------------
# 主流程
# ----------------------------------------------------------------------------
def append_incident(path, record):
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "a", encoding="utf-8") as f:
        f.write(json.dumps(record, ensure_ascii=False) + "\n")


def run_once(cfg, dry_run, state_path, incident_path):
    results = run_checks(cfg.get("checks", []))
    for r in results:
        icon = {"ok": "✅", "warn": "⚠️", "crit": "❌", "skip": "⏭️"}[r["status"]]
        log(f"{icon} {r['name']} · {r['detail']}")

    crit = [r for r in results if r["status"] == "crit"]
    warn = [r for r in results if r["status"] == "warn"]
    fingerprint = "|".join(sorted(r["name"] for r in crit)) or "all-ok"
    state = load_state(state_path)
    limits = cfg.get("limits", {})
    inc = state["incidents"]

    if not crit:
        prev = inc.get(fingerprint)  # all-ok 不会进来，这里处理恢复
        for fp, rec in list(inc.items()):
            if rec.get("open"):
                rec["open"] = False
                rec["recovered_at"] = now().isoformat()
                subject = f"✅ 恢复：{fp} · {now():%m-%d %H:%M}"
                log(subject)
                if not dry_run:
                    log("推送: " + ", ".join(push(cfg, subject, "以下检查已恢复正常：\n" + fp.replace("|", "\n"))))
        save_state(state_path, state)
        if warn and cfg.get("notify_on_warn"):
            subject = f"⚠️ 巡检告警 {len(warn)} 项 · {now():%m-%d %H:%M}"
            log("推送: " + ", ".join(push(cfg, subject, "\n".join(f"⚠️ {r['name']} · {r['detail']}" for r in warn))))
        return 0

    # ---- 有故障：诊断 ----
    rec = inc.setdefault(fingerprint, {"count": 0, "auto_fix_count": 0, "open": True, "first_seen": now().isoformat()})
    rec["count"] += 1
    rec["open"] = True
    rec["last_seen"] = now().isoformat()

    candidates, _ = rule_candidates(cfg.get("rules"), results)
    diagnosis = llm_diagnose(cfg, results, candidates, [{"fp": k, "count": v["count"]} for k, v in inc.items()])
    if diagnosis:
        plan = diagnosis["actions"] or candidates
        root = f"{diagnosis['summary'] or diagnosis['root_cause']}（置信度 {diagnosis['confidence']:.0%}）"
    else:
        plan = candidates
        root = "规则引擎：" + ("→ " + ", ".join(plan) if plan else "无可自动修复动作，需人工处理")

    lines = [f"❌ {r['name']} · {r['detail']}" for r in crit]
    log(f"根因判断：{root}")

    # ---- 执行动作 ----
    actions_by_name = {a["name"]: a for a in cfg.get("actions", [])}
    executed = []
    for name in plan:
        action = actions_by_name.get(name)
        if not action:
            lines.append(f"· 动作 {name} 未在 actions 中定义，跳过")
            continue
        allow, reason = decide_action(state, limits, name, fingerprint, dry_run)
        if not allow:
            lines.append(f"· {name} 未执行：{reason}")
            log(f"⏸ {name} 未执行：{reason}")
            continue
        ok, out = run_action(action, dry_run)
        executed.append(f"{'✔' if ok else '✘'} {name}: {out}")
        log(f"{'🔧' if ok else '💥'} {name}: {out}")
        if not dry_run:
            state["cooldowns"][name] = time.time()
            today = now().strftime("%Y-%m-%d")
            state["daily"].setdefault(today, {})[name] = state["daily"].setdefault(today, {}).get(name, 0) + 1
            if ok:
                rec["auto_fix_count"] = rec.get("auto_fix_count", 0) + 1
        lines.append(executed[-1])
    save_state(state_path, state)

    # ---- 推送（同一故障 2 小时内不重复打扰，除非熔断升级）----
    repeat_min = int((cfg.get("notify") or {}).get("repeat_minutes", 120))
    escalated = rec["count"] >= int(limits.get("escalate_after_repeats", 3))
    recent_notice = (time.time() - inc[fingerprint].get("noticed_at", 0)) < repeat_min * 60
    subject = f"🚨 {'已熔断转人工' if escalated else '故障'}：{fingerprint.replace('|', ' + ')} · 第 {rec['count']} 次 · {now():%m-%d %H:%M}"
    text = subject + f"\n根因判断：{root}\n" + "\n".join(lines)
    append_incident(incident_path, {"time": now().isoformat(), "fingerprint": fingerprint,
                                    "count": rec["count"], "root": root, "crit": [r["name"] for r in crit],
                                    "actions": executed, "dry_run": dry_run})
    if not dry_run and (escalated or not recent_notice):
        inc[fingerprint]["noticed_at"] = time.time()
        save_state(state_path, state)
        log("推送: " + ", ".join(push(cfg, subject, text)))
    else:
        log("（已静默：同一故障近期已通知）" if not dry_run else "（dry-run 不推送）")
    return 1


def daily_digest(cfg, incident_path):
    if not os.path.exists(incident_path):
        text = "最近 24 小时无故障记录 ✅"
    else:
        cutoff = now() - timedelta(hours=24)
        rows = []
        with open(incident_path, encoding="utf-8") as f:
            for line in f:
                try:
                    r = json.loads(line)
                    if datetime.fromisoformat(r["time"]) >= cutoff:
                        rows.append(r)
                except Exception:  # noqa: BLE001
                    continue
        if not rows:
            text = "最近 24 小时无故障记录 ✅"
        else:
            by_fp = {}
            for r in rows:
                by_fp.setdefault(r["fingerprint"], []).append(r)
            text = f"最近 24 小时 {len(rows)} 次故障，{len(by_fp)} 类：\n"
            for fp, rs in by_fp.items():
                text += f"\n● {fp.replace('|', ' + ')} · {len(rs)} 次 · 最近 {rs[-1]['time'][5:16].replace('T', ' ')}\n  根因：{rs[-1]['root']}\n  动作：{'; '.join(rs[-1]['actions']) or '无'}\n"
    subject = f"📋 AI 加油站运维日报 · {now():%m-%d}"
    log(subject + "\n" + text)
    log("推送: " + ", ".join(push(cfg, subject, text)))


def main():
    ap = argparse.ArgumentParser(description="AI 加油站 智能运维 Agent")
    ap.add_argument("--config", default=os.path.join(HERE, "config.yaml"))
    ap.add_argument("--once", action="store_true", help="只跑一轮")
    ap.add_argument("--loop", action="store_true", help="常驻循环")
    ap.add_argument("--daily", action="store_true", help="发送 24 小时摘要")
    ap.add_argument("--dry-run", action="store_true", help="只诊断不执行动作")
    args = ap.parse_args()

    cfg = load_config(args.config)
    dry_run = args.dry_run or bool(cfg.get("dry_run"))
    base = os.path.dirname(os.path.abspath(args.config))  # 相对路径按配置文件所在目录解析
    state_path = os.path.join(base, cfg.get("state_file", "state.json"))
    incident_path = os.path.join(base, cfg.get("incident_log", "incidents.jsonl"))

    if args.daily:
        daily_digest(cfg, incident_path)
        return
    if args.loop:
        interval = int(cfg.get("interval", 300))
        while True:
            try:
                run_once(cfg, dry_run, state_path, incident_path)
            except Exception as e:  # noqa: BLE001
                log(f"本轮异常: {type(e).__name__}: {e}")
            time.sleep(interval)
    else:
        sys.exit(run_once(cfg, dry_run, state_path, incident_path))


if __name__ == "__main__":
    main()
