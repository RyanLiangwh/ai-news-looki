#!/usr/bin/env python3
"""
Looki AI News - 飞书汇总文档生成器（按日期倒序，最新日期永远置顶）
读取 daily_reports/YYYY-MM-DD.json（最近 N 天，默认 14 天），渲染为一份完整的飞书 Markdown 文档：
- 最顶部固定置顶在线可视化网页看板链接
- 按日期倒序拼接每日报告（最新日期在最上面，重复运行同一天完全幂等不重复）
- 可配合 `lark-cli docs +update --as user --command overwrite --doc-format markdown --content @feishu_combined.md` 一步同步
"""

import argparse
import glob
import json
import os
import tempfile
from news_analyzer import WEB_DASHBOARD_URL, render_markdown_report


def build_combined_markdown(
    reports_dir: str = "daily_reports",
    output_file: str = "feishu_combined.md",
    max_days: int = 14,
) -> int:
    json_files = sorted(glob.glob(os.path.join(reports_dir, "????-??-??.json")), reverse=True)[:max_days]
    if not json_files:
        raise FileNotFoundError(f"在 {reports_dir} 下未找到任何 YYYY-MM-DD.json 日报文件")

    header_lines = [
        f"> **在线可视化网页看板**：[{WEB_DASHBOARD_URL}]({WEB_DASHBOARD_URL})",
        "> **监测视角**：Always-On 随身硬件 · 个人记忆（Personal Memory） · Proactive AI · 泛 AI 原生终端（每日 10:00 更新，最新日期置顶）",
        "",
        "---",
        "",
    ]
    chunks = ["\n".join(header_lines)]

    for idx, jf in enumerate(json_files):
        with open(jf, "r", encoding="utf-8") as f:
            report = json.load(f)
        with tempfile.NamedTemporaryFile("r+", suffix=".md", delete=False, encoding="utf-8") as tmp:
            tmp_path = tmp.name
        try:
            render_markdown_report(report, tmp_path, include_header=False)
            with open(tmp_path, "r", encoding="utf-8") as tf:
                body = tf.read().strip()
        finally:
            if os.path.exists(tmp_path):
                os.remove(tmp_path)
        if idx > 0:
            chunks.append("\n---\n")
        chunks.append(body + "\n")

    with open(output_file, "w", encoding="utf-8") as f:
        f.write("\n".join(chunks))

    print(f"[OK] 已生成飞书倒序汇总文档: {output_file}（包含最新 {len(json_files)} 天）")
    return len(json_files)


def main():
    parser = argparse.ArgumentParser(description="生成按日期倒序的飞书汇总 Markdown 文档")
    parser.add_argument("--reports-dir", default="daily_reports", help="日报 JSON 归档目录")
    parser.add_argument("--output", "-o", default="feishu_combined.md", help="输出文件路径")
    parser.add_argument("--max-days", type=int, default=14, help="最多保留最近几天在文档顶部")
    args = parser.parse_args()
    build_combined_markdown(args.reports_dir, args.output, args.max_days)


if __name__ == "__main__":
    main()
