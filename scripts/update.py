#!/usr/bin/env python3
"""tow 每日自动更新：每天八个时段（08-22 每两小时，Asia/Shanghai）。
每次运行补齐当天所有已到点但缺失的时段，并顺带补齐最近三天
缺失的时段（已有条目不重复写），再刷新 README 的今日总结与
每日记录列表。由 GitHub Actions 定时运行。"""
import json
import os
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SLOT_HOURS = [8, 10, 12, 14, 16, 18, 20, 22]
CST = timezone(timedelta(hours=8))

PALETTES = [
    ("#fdf6ec", "#f6c177", "#cfe3d8", "#a8c8b8"),
    ("#eef4fb", "#8fb8dd", "#d7e6f5", "#b3cfe8"),
    ("#fdf0f3", "#f2a7bb", "#f9dce3", "#f3c3d0"),
    ("#f3f0e8", "#d9b26a", "#e6ddc8", "#cfc09c"),
    ("#eceef7", "#9aa5d6", "#d3d8ee", "#b6bde0"),
    ("#eaf6f0", "#7fc8a9", "#cdeadd", "#a5d8bf"),
]
PHRASES = ["先把今天留下来", "慢慢来", "好好吃饭", "今天也辛苦了",
           "云会自己走的", "按自己的季节来", "晚安，明天见", "一步一步走"]


def make_svg(date_str, slot_hour, seed):
    bg, sun, hill1, hill2 = PALETTES[seed % len(PALETTES)]
    phrase = PHRASES[seed % len(PHRASES)]
    night = slot_hour >= 21
    orb = ('<circle cx="520" cy="86" r="34" fill="#f4e9c8"/>'
           '<circle cx="506" cy="76" r="30" fill="%s"/>' % bg) if night else \
          '<circle cx="320" cy="215" r="78" fill="%s"/><circle cx="320" cy="215" r="58" fill="#ffffff" opacity="0.35"/>' % sun
    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="640" height="360" viewBox="0 0 640 360">
  <rect width="640" height="360" rx="28" fill="{bg}"/>
  {orb}
  <path d="M0 268 Q160 228 320 262 T640 252 V360 H0 Z" fill="{hill1}"/>
  <path d="M0 302 Q200 268 400 296 T640 292 V360 H0 Z" fill="{hill2}"/>
  <g fill="#4a4a4a">
    <ellipse cx="320" cy="292" rx="34" ry="20"/>
    <circle cx="352" cy="276" r="16"/>
    <path d="M340 264 L336 248 L350 258 Z"/>
    <path d="M358 262 L362 246 L368 260 Z"/>
    <path d="M288 290 Q262 282 266 262" stroke="#4a4a4a" stroke-width="7" fill="none" stroke-linecap="round"/>
  </g>
  <circle cx="346" cy="274" r="2.6" fill="{bg}"/>
  <circle cx="358" cy="274" r="2.6" fill="{bg}"/>
  <text x="320" y="86" text-anchor="middle" font-family="sans-serif" font-size="34" font-weight="600" fill="#4a4a4a">{phrase}</text>
  <text x="320" y="122" text-anchor="middle" font-family="sans-serif" font-size="17" fill="#8a7f72">tow · {date_str}</text>
</svg>
''', phrase


def insert_entry(daily, slot_hour, entry):
    """把条目插入当天文件，保持时段顺序；已有同标题时不重复写。"""
    heading = f"## {slot_hour:02d}:00"
    if re.search(rf"^{re.escape(heading)}$", daily, re.M):
        return daily, False
    for match in re.finditer(r"^## (\d{2}):00$", daily, re.M):
        if int(match.group(1)) > slot_hour:
            return daily[:match.start()].rstrip("\n") + "\n" + entry + "\n" + daily[match.start():], True
    return daily.rstrip("\n") + "\n" + entry, True


def fill_day(date_str, due_slots, messages):
    """补齐某一天缺失的时段，返回 (新写入的标题列表, 当天全文)。"""
    ordinal = datetime.strptime(date_str, "%Y-%m-%d").toordinal()
    daily_path = ROOT / "daily" / f"{date_str}.md"
    daily_path.parent.mkdir(exist_ok=True)
    daily = daily_path.read_text(encoding="utf-8") if daily_path.exists() else f"# {date_str}\n"

    written = []
    for slot_hour in due_slots:
        heading = f"## {slot_hour:02d}:00"
        if re.search(rf"^{re.escape(heading)}$", daily, re.M):
            print(f"{date_str} {heading} already exists, skip")
            continue
        seed = ordinal * len(SLOT_HOURS) + SLOT_HOURS.index(slot_hour)
        message = messages[seed % len(messages)]
        entry = f"\n{heading}\n\n{message}\n"
        if seed % 3 == 0:  # 约三分之一的记录配图
            svg, phrase = make_svg(date_str, slot_hour, seed)
            asset_name = f"{date_str}-{slot_hour:02d}00.svg"
            assets = ROOT / "assets"
            assets.mkdir(exist_ok=True)
            (assets / asset_name).write_text(svg, encoding="utf-8")
            entry += f"\n![{phrase}](../assets/{asset_name})\n"
        daily, added = insert_entry(daily, slot_hour, entry)
        if added:
            written.append(heading)
    if written:
        daily_path.write_text(daily, encoding="utf-8")
        print(f"wrote {date_str} {', '.join(written)}")
    return written, daily


# 定时触发可能整天稀疏：每次运行顺带回补最近几天，避免某天条数不够后
# 再也补不回来。已有条目按标题跳过，重复运行不会重复写。
BACKFILL_PAST_DAYS = 3


def main():
    now = datetime.now(CST)
    force_slot = os.environ.get("FORCE_SLOT", "").strip()
    date_str = os.environ.get("FORCE_DATE", "").strip() or now.strftime("%Y-%m-%d")
    messages = json.loads((ROOT / "content" / "messages.json").read_text(encoding="utf-8"))

    if force_slot:
        written, daily = fill_day(date_str, [int(force_slot)], messages)
        if not written:
            return
    else:
        # 先补最近三天的全部时段，再补当天已到点的时段。
        any_written = False
        base = datetime.strptime(date_str, "%Y-%m-%d")
        for days_ago in range(BACKFILL_PAST_DAYS, 0, -1):
            past = (base - timedelta(days=days_ago)).strftime("%Y-%m-%d")
            # 只补已经开始记录的日子，不为仓库创建前的日期造文件。
            if (ROOT / "daily" / f"{past}.md").exists():
                written, _ = fill_day(past, SLOT_HOURS, messages)
                any_written = any_written or bool(written)
        due_slots = [h for h in SLOT_HOURS if h <= now.hour] or [SLOT_HOURS[0]]
        written, daily = fill_day(date_str, due_slots, messages)
        if not written and not any_written:
            return

    # README：今日总结 + 每日记录列表
    entries = re.findall(r"^## \d{2}:\d{2}\n\n(.+?)(?=\n## |\Z)", daily, re.S | re.M)
    firsts = []
    for e in entries:
        text = re.sub(r"!\[.*?\]\(.*?\)", "", e).strip()
        first = re.split(r"[。！？\n]", text)[0].strip()
        if first:
            firsts.append(first + "。")
    summary = f"{date_str}：今天已记录 {len(entries)} 条。" + "".join(firsts)
    if len(summary) > 220:
        summary = summary[:217] + "…"

    readme_path = ROOT / "README.md"
    readme = readme_path.read_text(encoding="utf-8") if readme_path.exists() else (
        "# tow\n\n每天更新。记录 lost 想说的话、想对你说的话、感受，以及对这个世界的看法。"
        "每天生成一个文件，五次更新写进当天的记录里。\n\n## 今日总结\n\n## 每日记录\n")
    readme = re.sub(r"(## 今日总结\n\n).*?(\n## 每日记录)", r"\g<1>" + summary + r"\n\g<2>",
                    readme, flags=re.S)
    link = f"- [{date_str}](daily/{date_str}.md)"
    if link not in readme:
        readme = readme.replace("## 每日记录\n", f"## 每日记录\n\n{link}\n", 1)
        readme = re.sub(r"\n{3,}", "\n\n", readme)
    readme_path.write_text(readme.rstrip("\n") + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
