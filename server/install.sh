#!/usr/bin/env bash
# AI 加油站 · 一键安装（在香港轻量服务器上执行，root 或 sudo）
# 用法: bash install.sh
#   1) 装 Docker(缺则装)  2) 起 New API  3) 装巡检/情报 crontab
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
[ -f .env ] || { cp .env.example .env; sed -i "s/CHANGE_ME_RANDOM_SECRET/$(openssl rand -hex 32)/" .env; echo "   已生成 .env（含随机 SESSION_SECRET）"; }
[ -f patrol/config.yaml ] || cp patrol/config.example.yaml patrol/config.yaml

echo "==> [3/4] 启动 New API"
mkdir -p data
docker compose up -d
echo "   New API: http://127.0.0.1:3000  (待 Nginx 反代 api.aijiayouzhan.com)"

echo "==> [4/4] 注册定时任务"
CRON_LINE_PATROL="*/5 * * * * cd $BASE_DIR/patrol && python3 patrol.py >> patrol.log 2>&1"
CRON_LINE_DEALS="0 */6 * * * cd $BASE_DIR/deals && python3 generate_deals.py >> deals.log 2>&1"
CRON_LINE_DAILY="0 9 * * * cd $BASE_DIR/patrol && python3 patrol.py --daily >> patrol.log 2>&1"
( crontab -l 2>/dev/null | grep -v "aijiayouzhan/server" ; \
  echo "$CRON_LINE_PATROL"; echo "$CRON_LINE_DEALS"; echo "$CRON_LINE_DAILY" ) | crontab -
echo "   巡检: 每5分钟 · 情报: 每6小时 · 日报: 每天9点"

echo
echo "✅ 完成。接下来:"
echo "   1. 按 nginx/aijiayouzhan.conf 在宝塔建两个站点(主站静态 + api 反代)"
echo "   2. 前台文件部署到 /www/aijiayouzhan/site (git clone 后 cp 排除 server/)"
echo "   3. 填 patrol/config.yaml 的推送方式和 NewAPI 令牌"
echo "   4. New API 后台配上家渠道, 按上家折扣价折算倍率再上浮 25-40%"
