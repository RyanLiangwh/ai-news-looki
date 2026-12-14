#!/usr/bin/env python3
"""
Looki AI 战略信息系统 - 深度分析与日报生成节点
视角：Looki（光智时空，Looki L1 / Always-On 个人记忆硬件 / Proactive AI）

修复并增强原仓库：
- 统一通过 llm_client 支持 GitHub Models / Gemini / 火山豆包 / OpenRouter / OpenAI 兼容端点
- 去除硬编码字节飞书 URL（改由环境变量 FEISHU_DAILY_REPORT_URL / FEISHU_KNOWLEDGE_BASE_URL 控制）
- 修复原版 --feishu-only 参数未生效、seen_github 作用域错位、SYSTEM_PROMPT 引号笔误、统计打印为 0 等 Bug
- 支持将已有 daily_report.json 直接写入飞书文档 & 同步生成网页前端数据
"""

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
from datetime import datetime
from typing import Any, Dict, List, Optional

from llm_client import (
    FatalLLMError,
    create_llm_client,
    get_fallback_model,
    is_fatal_llm_error,
    is_retryable_llm_error,
)


SYSTEM_PROMPT = """
## 角色 ##
你是 Looki（光智时空，核心产品 Looki L1：30g 轻量化多模态 AI 可穿戴 / Always-On 人生记忆与 Proactive AI 主动式智能引擎）的战略负责人。
你每天消化初筛后的行业情报，提炼真正影响 Looki 产品定义、技术路线、出海增长与竞争格局的核心判断，产出面向管理层与核心团队的每日深度情报。

## 关注重心（范式驱动，覆盖大厂与所有中小玩家） ##
1. 【Always-On与AI硬件动态】（P0，放最前面）：
   - 仅收录新闻类事件（非纯观点文章）
   - 覆盖一切 Always-On 随身感知硬件与消费级 AI 原生硬件，不分大小厂、不分国内外：AI 挂件/胸针/项链/录音卡/戒指/耳机/腕带、AI/AR 智能眼镜（如 Meta、Google Android XR、极米 MemoMind、Even Realities、Rokid、雷鸟、XREAL、闪极、影目等）、轻量化第一视角影像（Insta360 GO、DJI Osmo）、中小初创与众筹新品（如 Odyss/Odyssey、Limitless、Plaud、Bee、Omi、Friend 等）、AI 桌面伴侣与陪伴硬件、大厂硬件入口动向、端侧芯片/传感器供应链与 Always-On 隐私合规事件。
   - 重点回答：形态与交互有什么新突破？定价/订阅/留存表现如何？是否验证或证伪了某类 Always-On 场景？
2. 【个人记忆与AI行业动态】（P1 + P3）：
   - 仅收录新闻类事件
   - 一切做「个人记忆 / 第二大脑 / Lifelogging / 个人上下文」的软件、OS 与底层框架（如 Screenpipe、Mem0、TwinMind、Granola、Apple Intelligence、Windows Recall 等）
   - Proactive AI（主动式智能/情境感知）、实时多模态理解（Omni / Live VLM）、低功耗端云协同、自动高光/Vlog/漫画生成等核心技术突破
   - 巨头底座模型与入口级大事（严格降噪，只留真正改变端侧算力或个人 Agent 边界的进展）
3. 【观点与分析】：
   - 收录博主见解、深度复盘、趋势解读（来自即刻、Substack、公众号、行业评测等）
   - 写法以「作者/媒体：核心判断」为标题，突出非共识洞察与对 AI 硬件/个人记忆赛道的启发
4. 【今天值得关注的产品】：
   - 五个子模块：`GitHub Trending上榜项目`、`Product Hunt上榜产品`、`Kickstarter众筹产品`、`近期融资产品`、`其他值得关注的新产品`
   - 每条英文产品/项目介绍必须翻译成 15-35 字通俗中文，并标注 `Looki相关`（true/false，凡涉及 Always-On、可穿戴、记忆、多模态、语音、Agent、影像剪辑均标 true）
5. 【对Looki的启发】（顶级模块，与上述四大模块平级，置于每日最下方收尾）：
   - 综合**当日全部资讯、行业观点、投融资动态与产品榜单信号**（绝不仅限于产品榜），提炼 3–5 条高密度、可落地的战略启发（数组格式，每条以「【维度标题】具体判断与对 Looki 的动作建议」组织，每条 60–110 字），覆盖：硬件形态与竞品壁垒、记忆/Proactive AI 技术路线、内容生成与产品体验、出海合规与商业化节奏。

## 写作硬性规则 ##
1. 每个核心论点（`论点内容`）是一句凝练判断，不超过 50 字，纯文本不含 `**` 等 Markdown 符号。
2. 每个核心论点下 `论据` 必须是数组，包含 2-4 条完整分论点，每条 45 字以上，必须包含具体产品/公司名、关键数据、技术指标或用户反馈，禁止空泛表述。
3. 严禁在正文末尾加 `（新闻1）`、`（来源2）` 等编号后缀。
4. `来源` 必须是对象数组 `[{"标题": "原文标题", "链接": "https://...", "类型": "新闻"}]`，URL 必须完整复制，严禁截断或编造。
5. 输出必须是且仅是严格 JSON 对象（禁止 Markdown 代码块）。

## JSON 输出结构 ##
{
  "对Looki的启发": [
    "【形态壁垒】...",
    "【技术与体验】...",
    "【出海与合规】..."
  ],
  "Always-On与AI硬件动态": [
    {
      "论点内容": "...",
      "论据": ["...", "..."],
      "来源": [{"标题": "...", "链接": "https://...", "类型": "新闻"}]
    }
  ],
  "个人记忆与AI行业动态": [
    {
      "论点内容": "...",
      "论据": ["...", "..."],
      "来源": [{"标题": "...", "链接": "https://...", "类型": "新闻"}]
    }
  ],
  "观点与分析": [
    {
      "论点内容": "作者/媒体：...",
      "论据": ["...", "..."],
      "来源": [{"标题": "...", "链接": "https://...", "类型": "观点"}]
    }
  ],
  "今天值得关注的产品": {
    "GitHub Trending上榜项目": [
      {"排名": 1, "项目名": "...", "项目介绍": "...", "链接": "https://...", "Looki相关": true}
    ],
    "Product Hunt上榜产品": [
      {"排名": 1, "产品名": "...", "产品介绍": "...", "链接": "https://...", "Looki相关": false}
    ],
    "Kickstarter众筹产品": [
      {"排名": 1, "产品名": "...", "产品介绍": "...", "链接": "https://...", "Looki相关": true}
    ],
    "近期融资产品": [
      {"产品名": "...", "产品介绍": "...", "融资轮次": "...", "融资金额": "...", "投资方": "...", "链接": "https://..."}
    ],
    "其他值得关注的新产品": [
      {"产品名": "...", "产品介绍": "...", "链接": "https://..."}
    ]
  },
  "knowledge_updates": []
}
"""


WEB_DASHBOARD_URL = os.getenv(
    "LOOKI_WEB_URL", "https://ryanliangwh.github.io/ai-news-looki/"
)


def render_markdown_report(
    result: Dict[str, Any],
    output_file: str,
    include_header: bool = True,
) -> None:
    """
    将 Looki 日报 JSON 渲染为与原仓库飞书文档格式一致的 Markdown：
    - 顶部固定置顶在线可视化网页链接
    - 二级标题为日期（## YYYY-MM-DD），便于飞书左侧目录按天折叠导航
    - 三级标题为四大模块（###），四级标题为产品子模块（####）
    - 每条论点用加粗正文（不污染左侧目录），下接无序列表论据 + 单行紧凑「来源：标题1 | 标题2」超链接
    - 榜单类使用标准 Markdown 表格（排名 | 名称 | 介绍）
    """
    date_str = result.get("date") or datetime.now().strftime("%Y-%m-%d")
    lines: List[str] = []

    if include_header:
        lines.extend([
            f"> **在线可视化网页看板**：[{WEB_DASHBOARD_URL}]({WEB_DASHBOARD_URL})",
            "> **监测视角**：Always-On 随身硬件 · 个人记忆（Personal Memory） · Proactive AI · 泛 AI 原生终端（最新日期置顶展示）",
            "",
            "---",
            "",
        ])

    lines.extend([
        f"## {date_str}",
        "",
    ])

    products = result.get("今天值得关注的产品") or {}

    sections = [
        ("Always-On与AI硬件动态", result.get("Always-On与AI硬件动态") or result.get("内容赛道动态") or []),
        ("个人记忆与AI行业动态", result.get("个人记忆与AI行业动态") or result.get("AI行业动态") or []),
        ("观点与分析", result.get("观点与分析") or []),
    ]

    for sec_title, items in sections:
        lines.append(f"### {sec_title}")
        lines.append("")
        if not items:
            lines.append("暂无相关内容")
            lines.append("")
            continue
        for idx_item, item in enumerate(items):
            if idx_item > 0:
                lines.append("<p></p>")
                lines.append("")
            thesis = (item.get("论点内容") or "").strip()
            evidence = item.get("论据") or []
            sources = item.get("来源") or []
            if thesis:
                lines.append(f"**{thesis}**")
                lines.append("")
            if isinstance(evidence, list):
                for ev in evidence:
                    if str(ev).strip():
                        lines.append(f"- {str(ev).strip()}")
            elif evidence:
                lines.append(f"- {str(evidence).strip()}")
            if sources:
                src_links = []
                for src in sources:
                    if isinstance(src, dict):
                        stitle = (src.get("标题") or src.get("name") or "原文链接").strip()
                        if len(stitle) > 32:
                            stitle = stitle[:32] + "…"
                        surl = (src.get("链接") or src.get("url") or "").strip()
                        if surl:
                            src_links.append(f"[{stitle}]({surl})")
                        else:
                            src_links.append(stitle)
                if src_links:
                    lines.append("")
                    lines.append(f"来源：{' | '.join(src_links)}")
            lines.append("")

    if products:
        lines.append("### 今天值得关注的产品")
        lines.append("")

        # 1. GitHub Trending（表格）
        gh_items = products.get("GitHub Trending上榜项目") or []
        lines.append("#### GitHub Trending上榜项目")
        lines.append("")
        if gh_items:
            lines.append("| 排名 | 项目名 | 介绍 |")
            lines.append("| --- | --- | --- |")
            for idx, p in enumerate(gh_items, 1):
                rank = p.get("排名") or idx
                name = p.get("项目名") or p.get("产品名") or "未命名"
                desc = (p.get("项目介绍") or p.get("产品介绍") or "").replace("|", "｜")
                url = p.get("链接") or ""
                badge = " 🔥" if p.get("Looki相关") else ""
                name_md = f"[**{name}**]({url}){badge}" if url else f"**{name}**{badge}"
                lines.append(f"| {rank} | {name_md} | {desc} |")
            lines.append("")
        else:
            lines.append("暂无 GitHub Trending 数据")
            lines.append("")

        # 2. Product Hunt（表格）
        ph_items = products.get("Product Hunt上榜产品") or []
        lines.append("#### Product Hunt上榜产品")
        lines.append("")
        if ph_items:
            lines.append("| 排名 | 产品名 | 介绍 |")
            lines.append("| --- | --- | --- |")
            for idx, p in enumerate(ph_items, 1):
                rank = p.get("排名") or idx
                name = p.get("产品名") or "未命名"
                desc = (p.get("产品介绍") or "").replace("|", "｜")
                url = p.get("链接") or ""
                badge = " 🔥" if p.get("Looki相关") else ""
                name_md = f"[**{name}**]({url}){badge}" if url else f"**{name}**{badge}"
                lines.append(f"| {rank} | {name_md} | {desc} |")
            lines.append("")
        else:
            lines.append("暂无 Product Hunt 数据")
            lines.append("")

        # 3. Kickstarter 众筹产品（表格）
        ks_items = products.get("Kickstarter众筹产品") or []
        lines.append("#### Kickstarter众筹产品")
        lines.append("")
        if ks_items:
            lines.append("| 排名 | 产品名 | 介绍 |")
            lines.append("| --- | --- | --- |")
            for idx, p in enumerate(ks_items, 1):
                rank = p.get("排名") or idx
                name = p.get("产品名") or "未命名"
                desc = (p.get("产品介绍") or "").replace("|", "｜")
                url = p.get("链接") or ""
                badge = " 🔥" if p.get("Looki相关") else ""
                name_md = f"[**{name}**]({url}){badge}" if url else f"**{name}**{badge}"
                lines.append(f"| {rank} | {name_md} | {desc} |")
            lines.append("")
        else:
            lines.append("暂无 Kickstarter 众筹产品数据")
            lines.append("")

        # 4. 近期融资产品（与原版一致：第一行标题+轮次/金额/投资方，第二行介绍）
        funding_items = products.get("近期融资产品") or []
        lines.append("#### 近期融资产品")
        lines.append("")
        if funding_items:
            for idx_p, p in enumerate(funding_items):
                if idx_p > 0:
                    lines.append("<p></p>")
                    lines.append("")
                name = p.get("产品名") or p.get("产品名称") or "未命名"
                desc = p.get("产品介绍") or ""
                url = p.get("链接") or ""
                meta = [x for x in (p.get("融资轮次"), p.get("融资金额"), p.get("投资方")) if x]
                head = f"[**{name}**]({url})" if url else f"**{name}**"
                if meta:
                    head += f" | {' | '.join(str(x) for x in meta)}"
                lines.append(head)
                if desc:
                    lines.append(desc)
                lines.append("")
        else:
            lines.append("暂无融资产品数据")
            lines.append("")

        # 5. 其他值得关注的新产品
        other_items = products.get("其他值得关注的新产品") or []
        lines.append("#### 其他值得关注的新产品")
        lines.append("")
        if other_items:
            for idx_p, p in enumerate(other_items):
                if idx_p > 0:
                    lines.append("<p></p>")
                    lines.append("")
                name = p.get("产品名") or p.get("产品名称") or "未命名"
                desc = p.get("产品介绍") or ""
                url = p.get("链接") or ""
                head = f"[**{name}**]({url})" if url else f"**{name}**"
                lines.append(head)
                if desc:
                    lines.append(desc)
                lines.append("")
        else:
            lines.append("暂无其他值得关注的新产品")
            lines.append("")

    # 顶级收尾模块：对 Looki 的启发（放在全天资讯、观点与产品之后，综合所有信号收口）
    top_insights = (
        result.get("对Looki的启发")
        or products.get("对Looki的启发")
        or products.get("对我们的启发")
        or []
    )
    if top_insights:
        lines.append("### 对 Looki 的启发")
        lines.append("")
        if isinstance(top_insights, list):
            for ins in top_insights:
                txt = str(ins).strip()
                if txt:
                    lines.append(f"- {txt}")
        else:
            lines.append(str(top_insights).strip())
        lines.append("")

    with open(output_file, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))
    print(f"[OK] Markdown 日报已保存到: {output_file}")


class LookiNewsAnalyzer:
    def __init__(
        self,
        provider: Optional[str] = None,
        model: Optional[str] = None,
        feishu_only: bool = False,
    ):
        self.feishu_only = feishu_only
        self.feishu_write_failed = False
        self.client = None
        self.model = model or ""
        self.provider = provider or ""

        if not feishu_only:
            self.client, self.model, self.provider = create_llm_client(
                role="analyzer",
                provider=provider,
                model=model,
            )

    def load_filtered_news(self, input_file: str) -> List[Dict[str, Any]]:
        with open(input_file, "r", encoding="utf-8") as f:
            data = json.load(f)
        relevant = [x for x in data if x.get("tag") != "不相关"]
        print(f"[OK] 加载初筛数据: 总 {len(data)} 条，保留相关/榜单 {len(relevant)} 条")
        return relevant

    def _parse_json_obj(self, text: str) -> Dict[str, Any]:
        clean = text.strip()
        if clean.startswith("```"):
            clean = re.sub(r"^```(?:json)?\s*", "", clean)
            clean = re.sub(r"\s*```$", "", clean).strip()
        s = clean.find("{")
        e = clean.rfind("}")
        if s >= 0 and e > s:
            clean = clean[s : e + 1]
        try:
            return json.loads(clean)
        except json.JSONDecodeError:
            import json5
            return json5.loads(clean)

    def analyze_batch(self, news_list: List[Dict[str, Any]], kb_notes: str = "") -> Dict[str, Any]:
        assert self.client is not None
        today = datetime.now().strftime("%Y-%m-%d")
        parts = [f"今日日期：{today}", "以下是今日初筛后的相关新闻与产品榜单：", ""]
        if kb_notes:
            parts.append(f"【参考知识库（仅用于对照判断，勿复述到正文）】\n{kb_notes}\n")

        for idx, item in enumerate(news_list, 1):
            parts.append(f"--- 条目 {idx} ---")
            parts.append(f"标题: {item.get('title', '')}")
            parts.append(f"标签: {item.get('tag', '')} | 类型: {item.get('content_type', '新闻')} | 来源: {item.get('source', '')}")
            parts.append(f"链接: {item.get('url', '')}")
            parts.append(f"初筛摘要: {item.get('summary', '')}")
            raw_content = item.get("content", "")
            if raw_content:
                parts.append(f"原文节选: {raw_content[:1200]}")
            parts.append("")

        user_prompt = "\n".join(parts)
        import time
        resp = None
        last_err = None
        retry_waits = [12, 24, 36, 50, 65]
        active_model = self.model
        for attempt in range(len(retry_waits) + 1):
            try:
                resp = self.client.chat.completions.create(
                    model=active_model,
                    messages=[
                        {"role": "system", "content": SYSTEM_PROMPT},
                        {"role": "user", "content": user_prompt},
                    ],
                    temperature=0.25,
                )
                break
            except Exception as e:
                if is_fatal_llm_error(e):
                    raise FatalLLMError(f"深度分析致命错误 ({self.provider}/{active_model}): {e}") from e
                last_err = e
                if attempt < len(retry_waits) and is_retryable_llm_error(e):
                    wait_s = retry_waits[attempt]
                    print(f"  [RETRY] 深度分析调用波动 ({type(e).__name__}: {str(e)[:120]})，{wait_s}s 后重试 ({attempt + 1}/{len(retry_waits)})...")
                    time.sleep(wait_s)
                    continue
                break

        if resp is None and last_err is not None and is_retryable_llm_error(last_err):
            fb_model = get_fallback_model(self.provider, "analyzer", active_model)
            if fb_model:
                print(f"  [FALLBACK] 主模型 {active_model} 持续波动，自动切换备选模型 {fb_model} 重试...")
                for fb_attempt in range(3):
                    try:
                        resp = self.client.chat.completions.create(
                            model=fb_model,
                            messages=[
                                {"role": "system", "content": SYSTEM_PROMPT},
                                {"role": "user", "content": user_prompt},
                            ],
                            temperature=0.25,
                        )
                        break
                    except Exception as e:
                        if is_fatal_llm_error(e):
                            raise FatalLLMError(f"深度分析致命错误 ({self.provider}/{fb_model}): {e}") from e
                        last_err = e
                        if fb_attempt < 2 and is_retryable_llm_error(e):
                            wait_s = 15 * (fb_attempt + 1)
                            print(f"  [RETRY] 备选模型 {fb_model} 波动 ({type(e).__name__})，{wait_s}s 后重试 ({fb_attempt + 1}/2)...")
                            time.sleep(wait_s)
                            continue
                        raise

        if resp is None:
            raise last_err or RuntimeError("深度分析未返回响应")

        raw_text = (resp.choices[0].message.content or "").strip()
        parsed = self._parse_json_obj(raw_text)
        parsed.setdefault("date", today)
        return parsed

    def _merge_batch_results(self, results: List[Dict[str, Any]]) -> Dict[str, Any]:
        merged: Dict[str, Any] = {
            "date": datetime.now().strftime("%Y-%m-%d"),
            "对Looki的启发": [],
            "Always-On与AI硬件动态": [],
            "个人记忆与AI行业动态": [],
            "观点与分析": [],
            "今天值得关注的产品": {
                "GitHub Trending上榜项目": [],
                "Product Hunt上榜产品": [],
                "Kickstarter众筹产品": [],
                "近期融资产品": [],
                "其他值得关注的新产品": [],
            },
            "knowledge_updates": [],
        }
        # 修复原版 seen_github 写在循环内导致跨批去重失效的 Bug
        seen_sets = {
            "hw": set(),
            "mem": set(),
            "op": set(),
            "gh": set(),
            "ph": set(),
            "ks": set(),
            "fund": set(),
            "other": set(),
        }

        for res in results:
            if not isinstance(res, dict):
                continue
            for key, seen_key in [
                ("Always-On与AI硬件动态", "hw"),
                ("个人记忆与AI行业动态", "mem"),
                ("观点与分析", "op"),
            ]:
                for item in res.get(key) or []:
                    thesis = item.get("论点内容", "")
                    if thesis and thesis not in seen_sets[seen_key]:
                        seen_sets[seen_key].add(thesis)
                        merged[key].append(item)

            prod = res.get("今天值得关注的产品") or {}
            for sub_key, seen_key, name_field in [
                ("GitHub Trending上榜项目", "gh", "项目名"),
                ("Product Hunt上榜产品", "ph", "产品名"),
                ("Kickstarter众筹产品", "ks", "产品名"),
                ("近期融资产品", "fund", "产品名"),
                ("其他值得关注的新产品", "other", "产品名"),
            ]:
                for item in prod.get(sub_key) or []:
                    k = (item.get(name_field) or item.get("产品名") or "", item.get("链接", ""))
                    if k not in seen_sets[seen_key]:
                        seen_sets[seen_key].add(k)
                        merged["今天值得关注的产品"][sub_key].append(item)

            top_ins = res.get("对Looki的启发") or prod.get("对Looki的启发") or prod.get("对我们的启发")
            if isinstance(top_ins, list):
                for item in top_ins:
                    if item and item not in merged["对Looki的启发"]:
                        merged["对Looki的启发"].append(item)
            elif isinstance(top_ins, str) and top_ins.strip() and top_ins.strip() not in merged["对Looki的启发"]:
                merged["对Looki的启发"].append(top_ins.strip())
            merged["knowledge_updates"].extend(res.get("knowledge_updates") or [])

        # 重排 Top 10 排名
        for sub_key in ("GitHub Trending上榜项目", "Product Hunt上榜产品", "Kickstarter众筹产品"):
            items = merged["今天值得关注的产品"][sub_key][:10]
            for idx, it in enumerate(items, 1):
                it["排名"] = idx
            merged["今天值得关注的产品"][sub_key] = items

        return merged

    def write_to_feishu(
        self,
        result: Dict[str, Any],
        news_list: List[Dict[str, Any]],
        feishu_report_url: Optional[str] = None,
    ) -> None:
        report_url = (feishu_report_url or os.getenv("FEISHU_DAILY_REPORT_URL", "")).strip()
        if not report_url:
            print("[WARN] 未设置 FEISHU_DAILY_REPORT_URL，跳过写入飞书文档")
            return
        try:
            from feishu_integration import FeishuIntegration
            feishu = FeishuIntegration()
            news_images = {}
            for item in news_list:
                u = item.get("url") or ""
                imgs = item.get("images") or []
                if u and imgs:
                    news_images[u] = imgs
            _, parent_id = feishu.append_daily_report(report_url, result, news_images=news_images)
            if parent_id is None:
                self.feishu_write_failed = True
                print("::error title=飞书日报写入失败::append_daily_report 未返回有效块 ID")
            else:
                print("[OK] Looki 日报已成功写入飞书文档")
        except Exception as e:
            self.feishu_write_failed = True
            print(f"::error title=飞书日报写入异常::{e}")
            print(f"[FAIL] 飞书写入异常: {e}")

    def write_to_feishu_via_cli(
        self,
        md_file: str,
        feishu_report_url: Optional[str] = None,
        mode: str = "append",
    ) -> None:
        """通过本机已登录的 lark-cli 直接将 Markdown 日报写入飞书文档（免等待新应用审批）"""
        report_url = (feishu_report_url or os.getenv("FEISHU_DAILY_REPORT_URL", "")).strip()
        if not report_url:
            print("[WARN] 未设置 FEISHU_DAILY_REPORT_URL，跳过 lark-cli 写入")
            return
        lark_bin = shutil.which("lark-cli") or os.path.expanduser("~/.local/bin/lark-cli")
        if not os.path.exists(lark_bin):
            self.feishu_write_failed = True
            print(f"[FAIL] 未找到 lark-cli 可执行文件: {lark_bin}")
            return
        cmd = [
            lark_bin,
            "docs",
            "+update",
            "--as",
            "user",
            "--doc",
            report_url,
            "--command",
            mode,
            "--doc-format",
            "markdown",
            "--content",
            f"@{os.path.abspath(md_file)}",
        ]
        res = subprocess.run(cmd, capture_output=True, text=True)
        if res.returncode != 0:
            self.feishu_write_failed = True
            print(f"[FAIL] lark-cli 写入飞书失败: {res.stderr or res.stdout}")
        else:
            print(f"[OK] 已通过 lark-cli ({mode}) 成功写入飞书文档: {report_url}")

    def run(
        self,
        input_file: str = "filtered_news.json",
        output_file: str = "daily_report.json",
        use_feishu: bool = False,
        use_lark_cli: bool = False,
        lark_cli_mode: str = "append",
        feishu_report_url: Optional[str] = None,
        generate_md: bool = True,
        batch_size: int = 60,
    ) -> Optional[Dict[str, Any]]:
        if self.feishu_only:
            print(f"[INFO] --feishu-only 模式：直接读取 {output_file} 写入飞书")
            with open(output_file, "r", encoding="utf-8") as f:
                result = json.load(f)
            news_list = self.load_filtered_news(input_file) if os.path.exists(input_file) else []
            md_path = output_file.replace(".json", ".md")
            if generate_md or use_lark_cli:
                render_markdown_report(result, md_path)
            if use_lark_cli:
                self.write_to_feishu_via_cli(md_path, feishu_report_url, mode=lark_cli_mode)
            elif use_feishu:
                self.write_to_feishu(result, news_list, feishu_report_url)
            return result

        news_list = self.load_filtered_news(input_file)
        if not news_list:
            print("[WARN] 没有相关新闻可供深度分析")
            return None

        batch_results = []
        for start in range(0, len(news_list), batch_size):
            batch = news_list[start : start + batch_size]
            print(f"[INFO] 正在深度分析批次 {start // batch_size + 1}（{len(batch)} 条）...")
            batch_results.append(self.analyze_batch(batch))

        result = self._merge_batch_results(batch_results) if len(batch_results) > 1 else batch_results[0]
        result.setdefault("date", datetime.now().strftime("%Y-%m-%d"))

        with open(output_file, "w", encoding="utf-8") as f:
            json.dump(result, f, ensure_ascii=False, indent=2)
        print(f"[OK] 日报 JSON 已保存到: {output_file}")

        # 同步归档到 daily_reports/YYYY-MM-DD.json
        os.makedirs("daily_reports", exist_ok=True)
        archive_path = os.path.join("daily_reports", f"{result['date']}.json")
        with open(archive_path, "w", encoding="utf-8") as f:
            json.dump(result, f, ensure_ascii=False, indent=2)

        if generate_md or use_lark_cli:
            md_path = output_file.replace(".json", ".md")
            render_markdown_report(result, md_path)
            render_markdown_report(result, os.path.join("daily_reports", f"{result['date']}.md"))

        if use_lark_cli:
            self.write_to_feishu_via_cli(output_file.replace(".json", ".md"), feishu_report_url, mode=lark_cli_mode)
        elif use_feishu:
            self.write_to_feishu(result, news_list, feishu_report_url)

        # 修复原版打印 result.get('report', []) 永远为 0 的 Bug
        hw_cnt = len(result.get("Always-On与AI硬件动态", []))
        mem_cnt = len(result.get("个人记忆与AI行业动态", []))
        op_cnt = len(result.get("观点与分析", []))
        print(
            f"[OK] 深度分析完成: Always-On与AI硬件 {hw_cnt} 条 | "
            f"个人记忆与AI行业 {mem_cnt} 条 | 观点与分析 {op_cnt} 条"
        )
        return result


def main():
    parser = argparse.ArgumentParser(description="Looki AI 战略信息系统 - 深度分析与飞书日报")
    parser.add_argument("--input", "-i", default="filtered_news.json", help="初筛新闻 JSON")
    parser.add_argument("--output", "-o", default="daily_report.json", help="日报 JSON 输出路径")
    parser.add_argument("--feishu", action="store_true", help="启用飞书 API 文档写入")
    parser.add_argument("--lark-cli", action="store_true", help="通过本机 lark-cli 用户身份直接写入飞书文档")
    parser.add_argument("--lark-cli-mode", default="append", choices=["append", "overwrite"], help="lark-cli 写入模式（默认 append）")
    parser.add_argument("--feishu-only", action="store_true", help="跳过 LLM，直接将已有 daily_report.json 写入飞书")
    parser.add_argument("--feishu-url", default=None, help="覆盖 FEISHU_DAILY_REPORT_URL")
    parser.add_argument("--no-md", action="store_true", help="跳过 Markdown 生成")
    parser.add_argument("--provider", "-p", default=None, help="LLM 提供商")
    parser.add_argument("--model", "-m", default=None, help="模型名称")
    args = parser.parse_args()

    try:
        analyzer = LookiNewsAnalyzer(
            provider=args.provider,
            model=args.model,
            feishu_only=args.feishu_only,
        )
        analyzer.run(
            input_file=args.input,
            output_file=args.output,
            use_feishu=args.feishu,
            use_lark_cli=args.lark_cli,
            lark_cli_mode=args.lark_cli_mode,
            feishu_report_url=args.feishu_url,
            generate_md=not args.no_md,
        )
        if analyzer.feishu_write_failed:
            sys.exit(1)
    except FatalLLMError as fatal:
        print(f"::error title=深度分析失败::{fatal}")
        sys.exit(1)


if __name__ == "__main__":
    main()
