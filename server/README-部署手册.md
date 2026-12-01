# AI 加油站 · 一期后端部署手册（香港轻量 + 宝塔）

一期后端 = **New API 网关 + 巡检报错 + 情报定时任务**。
会员/收款在白标店直清，不经过本服务器，所以没有支付后端——这是刻意设计。

```
用户 ─→ aijiayouzhan.com      静态站（Nginx，前台 7 页）
      └→ api.aijiayouzhan.com New API（Docker，127.0.0.1:3000 反代）
               └→ 渠道分组：标准组 / 大流量组 → 上家 base_url+key
定时任务：patrol.py 每 5 分钟巡检 · generate_deals.py 每 6 小时更情报
```

## 0. 前置（你给我的 4 样，缺一样补一行配置即可）

| 待提供 | 用在哪 |
|---|---|
| 白标店链接 | 前台 `assets/site.js` 的 `SHOP_URL`（一处改，全站生效） |
| New API 上家 base_url + key | New API 后台「渠道」里配（见第 3 步） |
| 报错推送方式 | `server/patrol/config.yaml`（邮件 / Server酱微信） |
| 域名 | DNS 解析两条 A 记录：`@` 和 `api` 指到香港轻量 IP |

## 1. 前台上传（宝塔）

1. 宝塔 → 网站 → 添加站点 `aijiayouzhan.com`，根目录设 `/www/aijiayouzhan/site`
2. 把前台文件夹里 **除 `server/` 外** 的所有文件传到根目录（index.html、7 个页面、assets/）
3. 参照 `server/nginx/aijiayouzhan.conf` 检查/补充配置；再添加站点 `api.aijiayouzhan.com` 做
   反代 `http://127.0.0.1:3000`（宝塔：网站→设置→反向代理；注意开「SSE 支持」/关闭缓冲）
4. 两个站点分别申请 SSL（Let's Encrypt），勾选强制 HTTPS

## 2. New API 网关

```bash
mkdir -p /www/aijiayouzhan/server && cd /www/aijiayouzhan/server
# 把 docker-compose.yml 传上来，先改 SESSION_SECRET：
#   openssl rand -hex 32
docker compose up -d
curl http://127.0.0.1:3000/api/status   # 返回 success 即正常
```

后台 `https://api.aijiayouzhan.com`：
1. **渠道** → 添加渠道：类型选对应厂商，Base URL 填上家地址，密钥填上家 key，模型列表照抄上家
2. **分组**：建两个分组 —— `default`（标准组）、`vip`（大流量组）；渠道绑定对应分组
3. **倍率**（红线③）：先按上家折扣价折算单 token 成本，再上浮目标毛利（建议 25–40%），
   逐个模型填「模型倍率 / 分组倍率」；填完用「在线测试」跑一条对话验证计费
4. 关闭「允许新用户注册」如不需要自助注册；充值走控制台「在线充值」接易支付或人工
5. 建 1 个令牌给巡检用（额度 1），填入 `patrol/config.yaml` 的 `newapi_key`

## 3. 巡检 + 报错推送

```bash
cd /www/aijiayouzhan/server/patrol
cp config.example.yaml config.yaml && vim config.yaml   # 填推送方式/域名/令牌
python3 patrol.py            # 手动跑一次验证
crontab -e
  */5 * * * * cd /www/aijiayouzhan/server/patrol && python3 patrol.py >> patrol.log 2>&1
  0 9 * * *  cd /www/aijiayouzhan/server/patrol && python3 patrol.py --daily >> patrol.log 2>&1
```
异常（页面 5xx / 缺关键词被篡改 / NewAPI 实测失败）→ 立刻推送微信或邮件；每天 9 点发全绿日报。
仅用 Python 标准库；若装了 PyYAML 可读 config.yaml，没装则用脚本内 DEFAULTS（改脚本内域名即可）。

## 4. 情报定时任务

```bash
cd /www/aijiayouzhan/server/deals
vim generate_deals.py        # 编辑 DEALS_MANUAL 情报清单（一期人工维护）
python3 generate_deals.py    # 生成 ../../deals-data.js
crontab -e
  0 */6 * * * cd /www/aijiayouzhan/server/deals && python3 generate_deals.py >> deals.log 2>&1
```
优惠情报页（deals.html）会优先读 `deals-data.js`（页头「上次更新」自动变），文件不在就用内置兜底数据。

## 5. 一期验收清单

- [ ] 打开 aijiayouzhan.com 七个页面全部正常、HTTPS 绿锁
- [ ] 点「去购买」跳白标店，能下一单真实支付
- [ ] 拿 New API 令牌 curl /v1/models 返回模型列表；跑一条对话，控制台用量/余额变化正确
- [ ] 故意停掉 New API 容器，5 分钟内收到微信/邮件报警
- [ ] 改 deals.yaml 跑任务，优惠情报页「上次更新」变化
- [ ] docker compose restart new-api 后站点不受影响（静态站独立）

## 6. 二期预告（本期不做）

登录/订单/签到积分需要真正后端（Node/Python + MySQL），配合 New API 用户体系做「我的」页；
情报自动抓取（SOURCES 扩展点已在 generate_deals.py 预留）；分享 SEO。
