#!/usr/bin/env bash
# AI 加油站 · 一键安装（在香港轻量服务器上执行，root 或 sudo）
# 用法: bash install.sh
#   1) 装 Docker(缺则装)  2) 起站点后端(账号/金币/抽签 API)  3) 装运维 Agent 与情报定时任务
set -euo pipefail

BASE_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$BASE_DIR"

echo "==> [1/4] Docker 检查"
if ! command -v docker >/dev/null 2>&1; then
  curl -fsSL https://get.docker.com | sh
  systemctl enable --now docker
fi
docker compose version >/dev/null 2>&1 || { echo "需要 Docker Compose v2"; exit 1; }

echo "==> [2/4] 初始化配置"
[ -f ops-agent/config.yaml ] || cp ops-agent/config.example.yaml ops-agent/config.yaml
mkdir -p data

echo "==> [3/4] 启动站点后端"
docker compose up -d site-api
sleep 2
curl -fsS http://127.0.0.1:8787/api/health >/dev/null && echo "   站点 API 正常: http://127.0.0.1:8787 (Nginx 反代 /api/)" \
  || echo "   站点 API 还没就绪，稍后用 docker compose logs site-api 查看"

echo "==> [4/4] 注册定时任务"
CRON_OPS="*/5 * * * * cd $BASE_DIR/ops-agent && python3 ops_agent.py --once >> ops.log 2>&1"
CRON_OPS_DAILY="0 9 * * * cd $BASE_DIR/ops-agent && python3 ops_agent.py --daily >> ops.log 2>&1"
CRON_DEALS="0 */6 * * * cd $BASE_DIR/deals && python3 generate_deals.py >> deals.log 2>&1"
( crontab -l 2>/dev/null | grep -v "aijiayouzhan/server" ; \
  echo "$CRON_OPS"; echo "$CRON_OPS_DAILY"; echo "$CRON_DEALS" ) | crontab -
echo "   运维 Agent: 每5分钟巡检 + 每天9点日报 · 情报: 每6小时"

echo
echo "✅ 完成。接下来:"
echo "   1. 按 nginx/aijiayouzhan.conf 建主站(静态 + /api/ 反代)并申请 SSL"
echo "   2. 前台文件部署到 /www/aijiayouzhan/site（仓库根目录除 server/ 外的全部文件）"
echo "   3. 改前台 assets/site.js 的 SHOP_URL（店铺链接）与开奖时间"
echo "   4. 填 ops-agent/config.yaml 的推送渠道；回填订单核实用: docker compose exec site-api python3 admin.py pending"
