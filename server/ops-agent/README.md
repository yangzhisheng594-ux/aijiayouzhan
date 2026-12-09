# 智能运维 Agent（ops-agent）

替代原来的 `patrol.py`：不只是"发现挂了发报警"，而是 **巡检 → 判断根因 → 在安全闸门内自动修复 → 推送结论 → 每天 9 点日报**。

```
checks(11 项) ─→ 规则引擎 ──┐
      │                      ├─→ 动作白名单 ─→ 冷却/日上限/熔断 ─→ 执行 ─→ 推送(微信/邮件/webhook)
      └────→ LLM 诊断(可选) ─┘        （dry-run 可先观察不执行）
```

## 三道安全闸门（不会把服务器修坏）

| 闸门 | 默认 | 作用 |
|---|---|---|
| 动作白名单 | 只能执行 `actions:` 里定义的命令 | LLM/规则不能凭空造命令 |
| 冷却 + 日上限 | 同一动作 30 分钟 1 次、每天最多 5 次 | 防止反复重启把服务打死 |
| 熔断转人工 | 同一故障出现 3 次且已自愈 3 次 → 不再动手，只报警 | 治不了的问题别瞎治 |

## 部署（香港轻量服务器）

```bash
cd /www/aijiayouzhan/server/ops-agent
pip3 install pyyaml            # 或改用 config.json 免依赖
cp config.example.yaml config.yaml
vim config.yaml                # 改域名/推送渠道/（可选）LLM key

# 第 1 天：只看不动
python3 ops_agent.py --once --dry-run
# 第 2 天起：正式启用，crontab 每 5 分钟一轮 + 每天 9 点日报
crontab -e
  */5 * * * * cd /www/aijiayouzhan/server/ops-agent && python3 ops_agent.py --once >> ops.log 2>&1
  0 9 * * *   cd /www/aijiayouzhan/server/ops-agent && python3 ops_agent.py --daily >> ops.log 2>&1
```

或 systemd 常驻：`python3 ops_agent.py --loop`（按 `interval` 休眠）。

## 内置巡检项

`http`（状态码/关键词/耗时/证书到期）、`tcp`、`docker`（容器状态/健康/重启次数）、`disk`、`load`（负载/内存）、`log`（正则匹配最近日志）、`command`（任意命令退出码）。

## 开启 LLM 诊断（可选）

```yaml
llm:
  enabled: true
  base_url: https://api.aijiayouzhan.com/v1   # 直接用本站 New API
  api_key: sk-...
  model: deepseek-v3
  min_confidence: 0.6
```
LLM 拿到的是"巡检结果 + 规则候选 + 最近事件"，只能从白名单选动作，置信度低于阈值就只给结论不动手。LLM 挂了自动退回规则引擎。

## 推送渠道

Server酱（微信）/ 企业微信·钉钉·飞书 webhook / SMTP 邮件，填几个用几个。同一故障 120 分钟内不重复轰炸；恢复时单独发"✅ 恢复"。

## 自测

```bash
bash scripts/test_ops_agent.sh
```
覆盖：正常 → 宕机 dry-run → 自愈执行 → 冷却拦截 → 恢复通知 → LLM 诊断（mock）→ 日报。已全部通过。

## 文件

- `ops_agent.py` —— 单文件，纯标准库（PyYAML 可选）
- `config.example.yaml` —— 配置模板
- `state.json` / `incidents.jsonl` —— 运行后自动生成（已加入 .gitignore 建议）
