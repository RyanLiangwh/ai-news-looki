#!/usr/bin/env python3
"""
AI战略信息系统 - 每日数据归档工具
将 filtered_news.json 归档到 daily_filtered/YYYY-MM-DD.json
"""

import os
import json
import shutil
from datetime import datetime


def archive_daily(input_file: str = "filtered_news.json", archive_dir: str = "daily_filtered"):
    """
    将 filtered_news.json 归档到 daily_filtered/YYYY-MM-DD.json

    Args:
        input_file: 输入文件路径
        archive_dir: 归档目录
    """
    print("=" * 60)
    print("AI 战略信息系统 - 每日数据归档工具")
    print("=" * 60)

    # 检查输入文件
    if not os.path.exists(input_file):
        print(f"[FAIL] 输入文件 {input_file} 不存在")
        return False

    # 自动创建归档目录
    os.makedirs(archive_dir, exist_ok=True)

    # 读取并验证 JSON
    try:
        with open(input_file, 'r', encoding='utf-8') as f:
            news_list = json.load(f)
    except json.JSONDecodeError as e:
        print(f"[FAIL] JSON 解析失败: {e}")
        return False

    if not isinstance(news_list, list):
        print(f"[FAIL] 输入文件格式错误，期望 JSON 数组")
        return False

    # 生成归档文件名
    today = datetime.now().strftime("%Y-%m-%d")
    archive_file = os.path.join(archive_dir, f"{today}.json")

    # 当天已有则覆盖
    if os.path.exists(archive_file):
        print(f"[WARN] 今日归档文件已存在，将覆盖: {archive_file}")

    # 写入归档
    with open(archive_file, 'w', encoding='utf-8') as f:
        json.dump(news_list, f, ensure_ascii=False, indent=2)

    # 统计
    total = len(news_list)
    relevant = sum(1 for item in news_list if item.get("tag") != "不相关")
    irrelevant = total - relevant

    # 按标签统计
    tag_counts = {}
    for item in news_list:
        tag = item.get("tag", "未知")
        tag_counts[tag] = tag_counts.get(tag, 0) + 1

    print(f"\n[OK] 归档完成: {archive_file}")
    print(f"  - 总条数: {total}")
    print(f"  - 相关新闻: {relevant}")
    print(f"  - 不相关新闻: {irrelevant}")
    print(f"\n  标签分布:")
    for tag, count in sorted(tag_counts.items(), key=lambda x: -x[1]):
        print(f"    {tag}: {count}")

    # 列出归档目录中的文件数
    existing_files = [f for f in os.listdir(archive_dir) if f.endswith('.json')]
    print(f"\n  归档目录共有 {len(existing_files)} 天数据")

    print("=" * 60)
    return True


def main():
    import argparse

    parser = argparse.ArgumentParser(description="AI战略信息系统 - 每日数据归档工具")
    parser.add_argument("--input", "-i", default="filtered_news.json", help="输入文件路径")
    parser.add_argument("--dir", "-d", default="daily_filtered", help="归档目录")

    args = parser.parse_args()
    archive_daily(input_file=args.input, archive_dir=args.dir)


if __name__ == "__main__":
    main()
