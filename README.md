# AI 加油站（aijiayouzhan.com）

AI 新手一站式基地：免费领算力、低价买会员与接码服务、做任务攒金币抽 AI 会员。

## 页面

| 文件 | 内容 |
|---|---|
| `index.html` | 首页：月度福利（接真实奖池）、方案机、六大入口、新手三步走 |
| `deals.html` | 白嫖算力：免费额度情报，读 `deals-data.js`（定时任务生成） |
| `member.html` | 算力特惠：店铺商品与价格，跳转白标代理店购买 |
| `coins.html` | 金币中心：注册登录、每日打卡、邀请、消费回填、月度抽签、排行榜 |
| `tutorial.html` | 上手教程：怎么买、怎么开通、怎么回填订单 |
| `env-check.html` | 环境检测：浏览器风控风险自测（本机计算，不上传） |
| `about.html` | 关于 / FAQ / 售后 / 隐私 / 开奖公示 |
| `api.html` | 算力 API（筹备中） |
| `assets/` | `style.css` 全站样式；`site.js` 站点配置与头尾；`coins.js` 账号与金币组件 |

## 上线前必改

| 位置 | 改什么 |
|---|---|
| `assets/site.js` → `SITE.SHOP_URL` | 白标代理店链接（现为 `https://shop-lb8mqe.dogdogai.online/`） |
| `assets/site.js` → `SITE.LOTTERY_END` 与后端 `LOTTERY_END` | 本期开奖时间（两处保持一致，每月更新） |
| `member.html` | 商品与价格（与店铺实付页核对） |
| `about.html` | 客服邮箱、主体信息 |

## 本地预览

```bash
python3 server/app/server.py --static .          # 打开 http://127.0.0.1:8787/
```

## 部署

见 [server/README-部署手册.md](server/README-部署手册.md)。最短路径：

```bash
git clone https://github.com/yangzhisheng594-ux/aijiayouzhan /www/aijiayouzhan
cd /www/aijiayouzhan/server && bash install.sh      # 起站点后端 + 定时任务
# 把仓库根目录（除 server/ 外）的文件放到宝塔站点根目录，按 nginx/aijiayouzhan.conf 配好 /api/ 反代与 SSL
```

## 规则说明

- 金币只靠做任务获得，不可充值、不可提现、不可兑换现金。
- 消费回填：用户在店铺付款后提交订单号，管理员在店铺后台核实，按实付 1 元 = 1 金币入账。
- 邀请：被邀请人首次打卡，邀请人 +50；被邀请人累计第 3 个打卡日，邀请人再 +50；邀请人每月最多奖励 20 位好友；被邀请人首次打卡 +20。
- 月度抽签：每月 1 到 25 日投币，开奖时间由 `LOTTERY_END` 指定；管理员用 `admin.py draw` 按投币加权抽取，结果人工发奖并在「关于」页公示。

## License

代码可自用与修改；站点品牌与文案版权归 AI 加油站所有。
