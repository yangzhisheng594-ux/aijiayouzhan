# AI 加油站（aijiayouzhan.com）

AI 新手一站式基地：免费领算力、便宜买会员/API、攒积分。骨架参考 aibotone，皮肤与文案原创。

```
├─ index.html            首页（复刻基线 V2：月度福利/方案机/入口卡/三步走/金币彩蛋）
├─ member.html           会员代充（Plus/Go/5X/20X/50X、Claude Pro、Grok、Gemini、电话卡）
├─ api.html              算力 API（New API 注册、价格表、两分组）
├─ deals.html            优惠情报（优先读 deals-data.js，缺省走内置兜底）
├─ tutorial.html         上手教程（怎么买 / 接 API / 测网络）
├─ account.html          我的（二期占位）
├─ about.html            关于 / FAQ / 售后
├─ assets/               style.css + site.js（SHOP_URL / NEWAPI_URL 全站跳转在此两行）
├─ deals-data.js         定时任务自动生成，勿手改
└─ server/               一期后端
   ├─ install.sh         一键安装（Docker + New API + 3 条 crontab）
   ├─ docker-compose.yml New API 网关（127.0.0.1:3000，反代到 api 子域）
   ├─ .env.example       会话密钥等（真实值不提交）
   ├─ nginx/             主站静态 + api 反代配置（SSE 已关缓冲）
   ├─ patrol/            每 5 分钟巡检 + NewAPI 实测，异常推微信/邮件，每天 9 点日报
   └─ deals/             每 6 小时生成优惠情报数据（预留自动抓取扩展点）
```

## 快速开始

**前台本地预览**：双击 `index.html` 即可（纯静态，无构建）。

**服务器部署（香港轻量 + 宝塔）**：
```bash
git clone 本仓库 /www/aijiayouzhan/server && cd /www/aijiayouzhan/server
bash install.sh
# 前台：仓库根目录(除 server/)的文件传到宝塔站点根目录 /www/aijiayouzhan/site
```
详细步骤与验收清单见 [server/README-部署手册.md](server/README-部署手册.md)。

## 上线前必改清单

| 位置 | 改什么 |
|---|---|
| `assets/site.js` | `SHOP_URL`（白标店）、`NEWAPI_URL`（New API 域名） |
| `server/.env` | `SESSION_SECRET`（install.sh 自动生成） |
| `server/patrol/config.yaml` | 推送方式（微信 Server酱 / 邮箱）、NewAPI 巡检令牌 |
| `server/deals/generate_deals.py` | `DEALS_MANUAL` 情报清单 |
| New API 后台 | 上家渠道 base_url+key；**倍率按上家折扣价折算后再上浮 25–40%** |

## 路线图

- **一期（当前）**：前台 7 页 + 白标店跳转 + New API 两分组 + 巡检报错 → 能收第一单
- **二期**：登录、订单、签到积分、情报全自动抓取、分享 SEO
- **三期**：自建 Key 池、成本看板、迁国内

## 合规红线

- 只做**标品代充**：直充到客户自己的账号，不经手密码、不留存 2FA
- 免费额度信息均来自各平台官方活动，以平台页面为准
- 价格与库存以白标店实付页为准

## License

代码可自用与修改；站点品牌素材版权归 AI 加油站所有。
