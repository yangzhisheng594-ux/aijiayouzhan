# AI 加油站 · 部署手册（香港轻量 + 宝塔）

```
用户 ─→ aijiayouzhan.com/        静态页面（Nginx）
      └→ aijiayouzhan.com/api/   站点后端 site-api（Docker，127.0.0.1:8787）
                                   账号 / 金币 / 打卡 / 邀请 / 消费回填 / 月度抽签
      └→ api.aijiayouzhan.com    New API 网关（可选，上 API 业务时再启用）
定时任务：ops-agent 每 5 分钟巡检 + 每天 9 点日报 · generate_deals.py 每 6 小时更新优惠情报
成交与收款：在白标代理店完成，不经过本服务器
```

## 0. 上线前准备

| 事项 | 说明 |
|---|---|
| 域名 | DNS 解析 `aijiayouzhan.com` 和 `www` 到服务器 IP；上 API 时再加 `api` 子域 |
| 店铺链接 | 改 `assets/site.js` 里的 `SITE.SHOP_URL` |
| 开奖时间 | `assets/site.js` 的 `SITE.LOTTERY_END` 与 `server/docker-compose.yml` 的 `LOTTERY_END` 保持一致 |
| 报警推送 | `server/ops-agent/config.yaml`（微信 Server酱 / 邮件 / webhook，至少填一个） |

## 1. 拉代码、起后端

```bash
git clone https://github.com/yangzhisheng594-ux/aijiayouzhan /www/aijiayouzhan
cd /www/aijiayouzhan/server
bash install.sh
```

`install.sh` 会：装 Docker（缺则装）→ 复制运维配置 → 启动 `site-api` 容器 → 写入三条 crontab。
验证：`curl http://127.0.0.1:8787/api/health` 返回 `{"ok": true, ...}`。

数据库在 `server/data/app.db`（SQLite，已挂载到宿主机，备份这个文件即可）。

## 2. 宝塔建站（主站）

1. 网站 → 添加站点：域名 `aijiayouzhan.com`，纯静态，根目录 `/www/aijiayouzhan/site`。
2. 把仓库根目录除 `server/` 外的全部文件（`*.html`、`assets/`、`deals-data.js`、`robots.txt`、`sitemap.xml`）放进根目录。
3. 配置文件里加上 `server/nginx/aijiayouzhan.conf` 中主站 `server` 块的 `location /api/` 反代段（宝塔也可在「反向代理」里建：目标 `http://127.0.0.1:8787`，发送域名 `$host`）。
4. SSL → Let's Encrypt 申请，开启强制 HTTPS。
5. 访问 `https://aijiayouzhan.com/`，点「登录 / 注册」走一遍注册与打卡，能进金币中心即通。

## 3. 日常管理

```bash
docker compose ps                       # 看容器
docker compose logs -f site-api         # 看后端日志
docker compose exec site-api python3 admin.py pending      # 待核实的消费回填
docker compose exec site-api python3 admin.py approve 1    # 核实通过，按实付金额入账
docker compose exec site-api python3 admin.py stats        # 用户 / 金币 / 奖池
docker compose exec site-api python3 admin.py draw --n 2   # 开奖：按投币加权抽 2 人
```

回填核实步骤：用户在店铺付款 → 在金币中心提交订单号 → `admin.py pending` 列出 → 到店铺后台核对订单存在且未退款 → `approve <id>`。驳回用 `reject <id> --reason "..."`。

## 4. 每月要做的事

1. 25 日投币截止后、开奖前：`admin.py draw` 抽出中奖名单，人工发奖。
2. 开奖后：把脱敏后的中奖名单写进 `about.html` 的「开奖公示」。
3. 更新下一期时间：`assets/site.js` 的 `SITE.LOTTERY_END`、`server/docker-compose.yml` 的 `LOTTERY_END`，然后 `docker compose up -d site-api` 重建容器。
4. 按需调整首页奖品文案（`index.html` 的 `.prizes` 区域）。

## 5. 运维 Agent

```bash
cd /www/aijiayouzhan/server/ops-agent
cp config.example.yaml config.yaml    # install.sh 已复制，改推送渠道即可
python3 ops_agent.py --once --dry-run  # 先观察一轮，确认检查项都正常再去掉 --dry-run
```

crontab 已由 `install.sh` 写入（每 5 分钟巡检、每天 9 点日报）。检查项与自愈动作在 `config.yaml` 的 `checks` / `actions` / `rules` 里，默认包含：主站页面、`/api/health`、`site-api` 容器、磁盘、负载。自愈动作受白名单、30 分钟冷却、每日次数上限和熔断保护。

## 6. 排错

| 现象 | 处理 |
|---|---|
| 页面能开，登录转圈后报错 | 看浏览器控制台 `/api/*` 是否 502：`docker compose ps`、`docker compose logs site-api` |
| 登录成功但刷新就掉线 | 没走 https，或反代没传 `Host`；检查 SSL 和 `proxy_set_header Host $host` |
| 打卡提示「请求来源异常」 | 浏览器访问的域名和反代传给后端的 Host 不一致，检查宝塔反向代理的「发送域名」 |
| 情报页不更新 | `server/deals/generate_deals.py` 的输出路径要指向站点根目录的 `deals-data.js`，看 `deals.log` |
| 收不到报警 | 先跑 `python3 ops_agent.py --once --daily` 看推送返回；Server酱需已关注微信号 |

## 7. 安全说明

- 密码用 PBKDF2（SHA-256，12 万次迭代 + 随机盐）存储，登录会话是随机令牌（数据库只存哈希），Cookie 为 HttpOnly + SameSite=Lax + Secure。
- 写接口校验请求来源（Origin / Referer 必须与站点一致），按 IP 限流（每 10 分钟 60 次写操作、10 次登录尝试）。
- 管理操作只走服务器命令行 `admin.py`，没有对外的管理接口，请勿把它映射成 HTTP。
- 本服务不处理付款；订单与售后以店铺为准。
