#!/usr/bin/env python3
"""
Looki AI News - 静态可视化网页数据构建器（含防凭证泄露自检）
将 daily_report.json (+ 可选 filtered_news.json) 打包为 web/data/daily/YYYY-MM-DD.json
并更新 web/data/manifest.json，可直接本地预览或发布至 GitHub Pages。
"""

import argparse
import json
import os
import re
import sys
from datetime import datetime
from typing import Any, Dict, List


SECRET_PATTERNS = [
    re.compile(r"sk-or-v1-[A-Za-z0-9]{20,}"),
    re.compile(r"sk-[A-Za-z0-9]{24,}"),
    re.compile(r"AIza[0-9A-Za-z_-]{30,}"),
    re.compile(r"ghp_[A-Za-z0-9]{25,}"),
    re.compile(r"cli_[a-z0-9]{14,}"),
    re.compile(r"VOLC_API_KEY\s*=\s*\S+"),
    re.compile(r"FEISHU_APP_SECRET\s*=\s*\S+"),
]


def assert_no_secrets(payload_text: str) -> None:
    for pat in SECRET_PATTERNS:
        if pat.search(payload_text):
            raise RuntimeError(f"检测到疑似敏感凭证命中规则 {pat.pattern}，已阻止写入网页数据！")


def infer_source_counts(report: Dict[str, Any], filtered_items: List[Dict[str, Any]]) -> Dict[str, int]:
    counts: Dict[str, int] = {}
    if filtered_items:
        for item in filtered_items:
            if item.get("tag") == "不相关":
                continue
            src = (item.get("source") or "未知来源").strip()
            counts[src] = counts.get(src, 0) + 1
    else:
        for sec in ("Always-On与AI硬件动态", "个人记忆与AI行业动态", "观点与分析"):
            for item in report.get(sec) or []:
                for src in item.get("来源") or []:
                    if isinstance(src, dict):
                        url = src.get("链接", "")
                        domain = url.split("/")[2] if "://" in url else (src.get("标题", "其他")[:16])
                        counts[domain] = counts.get(domain, 0) + 1
    return dict(sorted(counts.items(), key=lambda kv: -kv[1])[:12])


def build_web_payload(
    report: Dict[str, Any],
    filtered_items: List[Dict[str, Any]],
    date_str: str,
) -> Dict[str, Any]:
    hw = report.get("Always-On与AI硬件动态") or report.get("内容赛道动态") or []
    mem = report.get("个人记忆与AI行业动态") or report.get("AI行业动态") or []
    opinions = report.get("观点与分析") or []
    products = report.get("今天值得关注的产品") or {}
    raw_insights = (
        report.get("对Looki的启发")
        or products.get("对Looki的启发")
        or products.get("对我们的启发")
        or []
    )
    if isinstance(raw_insights, str):
        insights = [raw_insights.strip()] if raw_insights.strip() else []
    elif isinstance(raw_insights, list):
        insights = [str(x).strip() for x in raw_insights if str(x).strip()]
    else:
        insights = []

    tag_counts: Dict[str, int] = {}
    for item in filtered_items:
        t = item.get("tag") or "未分类"
        if t == "不相关":
            continue
        tag_counts[t] = tag_counts.get(t, 0) + 1

    product_total = sum(
        len(products.get(k) or [])
        for k in (
            "Kickstarter众筹产品",
            "Product Hunt上榜产品",
            "GitHub Trending上榜项目",
            "近期融资产品",
            "其他值得关注的新产品",
        )
    )

    return {
        "date": date_str,
        "generatedAt": datetime.now().isoformat(timespec="seconds"),
        "perspective": "Looki · Always-On × Personal Memory × AI Hardware",
        "metrics": {
            "hardwareCount": len(hw),
            "memoryAiCount": len(mem),
            "opinionCount": len(opinions),
            "productCount": product_total,
            "filteredTotal": len(filtered_items),
            "relevantTotal": sum(1 for x in filtered_items if x.get("tag") != "不相关"),
        },
        "sections": {
            "insights": insights,
            "hardware": hw,
            "memoryAi": mem,
            "opinions": opinions,
            "products": products,
        },
        "charts": {
            "sources": infer_source_counts(report, filtered_items),
            "tags": dict(sorted(tag_counts.items(), key=lambda kv: -kv[1])),
        },
    }


def main():
    parser = argparse.ArgumentParser(description="构建 Looki AI News 静态网页数据")
    parser.add_argument("--report", default="daily_report.json", help="日报 JSON 文件")
    parser.add_argument("--filtered", default="filtered_news.json", help="初筛新闻 JSON 文件（可选）")
    parser.add_argument("--web-dir", default="web", help="前端静态目录")
    parser.add_argument("--date", default="", help="日期 YYYY-MM-DD（留空则读取 report.date 或今天）")
    args = parser.parse_args()

    if not os.path.exists(args.report):
        print(f"[FAIL] 找不到日报文件: {args.report}")
        sys.exit(1)

    with open(args.report, "r", encoding="utf-8") as f:
        report = json.load(f)

    filtered_items: List[Dict[str, Any]] = []
    if args.filtered and os.path.exists(args.filtered):
        with open(args.filtered, "r", encoding="utf-8") as f:
            raw = json.load(f)
            if isinstance(raw, list):
                filtered_items = raw

    date_str = args.date or report.get("date") or datetime.now().strftime("%Y-%m-%d")
    payload = build_web_payload(report, filtered_items, date_str)
    serialized = json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
    assert_no_secrets(serialized)

    daily_dir = os.path.join(args.web_dir, "data", "daily")
    os.makedirs(daily_dir, exist_ok=True)
    daily_file = os.path.join(daily_dir, f"{date_str}.json")
    with open(daily_file, "w", encoding="utf-8") as f:
        f.write(serialized)

    # 更新 manifest.json（按日期倒序）
    dates = sorted(
        [fn[:-5] for fn in os.listdir(daily_dir) if fn.endswith(".json")],
        reverse=True,
    )
    manifest = {
        "updatedAt": datetime.now().isoformat(timespec="seconds"),
        "latestDate": dates[0] if dates else date_str,
        "dates": dates,
    }
    manifest_file = os.path.join(args.web_dir, "data", "manifest.json")
    with open(manifest_file, "w", encoding="utf-8") as f:
        json.dump(manifest, f, ensure_ascii=False, indent=2)

    print(f"[OK] 网页数据已更新: {daily_file}（累计 {len(dates)} 天归档）")


if __name__ == "__main__":
    main()
