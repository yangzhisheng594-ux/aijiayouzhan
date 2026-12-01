#!/usr/bin/env python3
"""AI 加油站 · 优惠情报定时任务（一期版）
输入：deals.yaml（你维护的情报源清单，或脚本内 SOURCES 的抓取函数）
输出：../../deals-data.js  ← deals.html 前端读取渲染

crontab 示例（每 6 小时跑一次）：
  0 */6 * * * cd /www/aijiayouzhan/server/deals && python3 generate_deals.py >> deals.log 2>&1

一期先用人工/半自动 yaml；二期把 SOURCES 里接上各平台公告页解析，即可全自动。
仅标准库。
"""
import os, json, glob
from datetime import datetime

OUT = os.path.join(os.path.dirname(__file__), "..", "..", "deals-data.js")

# 手工维护的情报清单（编辑这个，跑脚本即可上线）
# cat: 免费 / 羊毛 / 降价
DEALS_MANUAL = [
    {"cat": "免费", "title": "超算互联网新客礼包", "desc": "CPU 2000 核时 + GPU 500 卡时，注册即领", "src": "超算互联网官网", "time": "今日"},
    {"cat": "免费", "title": "阿里云百炼 Token 礼包", "desc": "新客约 ¥450 额度，通义/DeepSeek/GLM 可用", "src": "阿里云", "time": "今日"},
    {"cat": "免费", "title": "DeepSeek 官方体验赠金", "desc": "¥6 赠金，调用 R1 / V3", "src": "DeepSeek 开放平台", "time": "1 天前"},
    {"cat": "羊毛", "title": "Cloudflare Workers AI", "desc": "每日免费推理额度自动刷新", "src": "Cloudflare", "time": "1 天前"},
    {"cat": "羊毛", "title": "AMD AI 开发者平台", "desc": "多款开源模型每日免费用，无需绑卡", "src": "AMD", "time": "2 天前"},
    {"cat": "降价", "title": "DeepSeek V3 输入价下调", "desc": "API 价格表已更新，标准组同步", "src": "本站 API", "time": "3 天前"},
]

def fetch_auto():
    """二期扩展点：在这里加各平台公告页抓取/解析，返回同样结构列表。
    一期返回空，脚本以 DEALS_MANUAL 为准。"""
    return []

def main():
    deals = DEALS_MANUAL + fetch_auto()
    # 人工排序：免费 > 羊毛 > 降价
    order = {"免费": 0, "羊毛": 1, "降价": 2}
    deals.sort(key=lambda d: order.get(d.get("cat", ""), 9))
    now = datetime.now()
    js = (
        f"// 自动生成于 {now:%Y-%m-%d %H:%M} · 由 server/deals/generate_deals.py 定时任务维护\n"
        f"window.DEALS_DATA = {json.dumps(deals, ensure_ascii=False, indent=2)};\n"
        f"window.DEALS_UPDATED = \"{now:%Y-%m-%d %H:%M}\";\n"
    )
    with open(OUT, "w", encoding="utf-8") as f:
        f.write(js)
    print(f"OK · 写出 {len(deals)} 条 → {os.path.normpath(OUT)}")

if __name__ == "__main__":
    main()
