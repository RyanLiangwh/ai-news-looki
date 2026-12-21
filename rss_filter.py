#!/usr/bin/env python3
"""
Looki AI 战略信息系统 - 信息源抓取与初筛节点
视角：Always-On × Personal Memory × 泛 AI 原生硬件（不分大小厂、不分国内外）

支持两种运行模式：
1. --fetch-only : 零外部模型 API 调用，并发抓取全部信源并导出 raw_news.json（供 Antigravity 等直接分析）
2. 默认模式      : 并发抓源 + 调用统一 LLM 接口（GitHub Models / Gemini / 火山豆包 / OpenRouter）批量初筛
"""

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

import argparse
import email.utils
import json
import os
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta, timezone
from html.parser import HTMLParser
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import parse_qs, urlencode, urlparse, urlunparse

import feedparser
import requests

from llm_client import (
    FatalLLMError,
    create_llm_client,
    is_fatal_llm_error,
    is_retryable_llm_error,
)


# ============================================================
# Looki 专属初筛 System Prompt（范式与品类驱动，非大厂白名单）
# ============================================================
SYSTEM_PROMPT = """
## 角色 ##
你是 Looki（光智时空，核心产品 Looki L1：轻量化多模态个人 AI 可穿戴/Always-On 记忆硬件 & Proactive AI 主动式智能引擎）的资深战略研究员。
你擅长站在 Looki 的视角，从全网科技媒体、公众号、Substack、即刻与硬件社区中筛选高价值信号，整理成结构化表格供进一步深度分析与日报输出。

## 核心筛选哲学（极其重要） ##
【范式驱动，绝不限于大厂白名单】
AI 硬件与 Always-On 个人记忆赛道每天都在涌现中小创业公司、众筹团队和跨界硬件玩家（例如极米推出 MemoMind AI 眼镜、Odyss/Odyssey 垂直穿戴与世界模型、Limitless、Plaud、Bee、Omi、Friend、Even Realities、闪极、影目、Rokid、雷鸟、XREAL、Screenpipe、Mem0、TwinMind、Granola 等）。
只要命中以下任意品类或技术范式，无论厂商大小、无论国内外，一律保留！

## 关注维度与标签体系（从以下 5 个标签中严格选 1 个） ##

1. `Always-On与AI硬件`（P0 最高优，宁多勿漏）：
   - 所有 Always-On / 随身常伴感知硬件：AI 挂件、胸针、项链、录音卡片、戒指、耳机、手环/手表、拇指相机、随身伴侣等一切持续采集或交互的穿戴硬件
   - 所有 AI / AR 智能眼镜与空间计算终端（Meta、Google Android XR、Snap、极米 MemoMind、Rokid、雷鸟、XREAL、Even Realities、闪极、影目、魅族等及任何初创/众筹新品）
   - 轻量化第一视角影像硬件的 AI 化（如 Insta360 GO/X 系列、DJI Osmo Pocket/Action、GoPro）
   - 泛消费级 AI 原生硬件：AI 桌面伴侣、AI 玩具/陪伴机器人、便携 AI 硬件新形态、传统硬件厂商跨界做 AI 硬件
   - 大厂硬件入口战略（OpenAI × Jony Ive 硬件、Apple/Google/Meta/字节/小米/华为终端硬件动向）

2. `个人记忆与Proactive AI`（P1 高优，软硬件与评测全收）：
   - 一切做「个人记忆 / 第二大脑 / Lifelogging / 个人上下文」的产品与技术（无论硬件还是软件/OS）：全天候录屏录音记忆（Screenpipe、Rewind/Limitless、TwinMind、Granola、Pocket 等）、个人长期记忆引擎（Mem0、Zep、GraphRAG 个人记忆）、OS 级记忆（Apple Intelligence、Windows Recall、Android 端侧记忆）
   - Proactive AI（主动式智能）：情境感知、无感触发、主动提醒/建议、全天候个人 Agent
   - **Personal Agent 与泛 AI 评测动态（重点必收，绝不当作普通论文过滤）**：
     - 重点抓取 Personal Agent / 个人记忆 / Proactive AI / 第一视角（Egocentric & Lifelogging）的最新评测集、基准与评测方法（如 PSIVal、PAEval、Memora/FAMA、LongMemEval、LoCoMo、AgentPersonaBench、APeB、PersonalHomeBench、ProAgentBench、PARE-Bench、LifeMemBench、EgoMonth 等）
     - 泛 AI / Agent 评测方法论与重磅榜单更新：轨迹/Trace 评测、用户模拟器（User Simulator）、在线流式评测、LLM-as-a-Judge 校准、pass^k 稳定性评估、防 Reward Hacking、以及 SWE-bench / Terminal-Bench / OSWorld / AndroidWorld / BFCL / GAIA / METR 等重要评测动态
   - 支撑 Always-On 闭环的多模态与内容生成技术：实时音视频理解（Omni / Live VLM）、低功耗端侧小模型（SLM / 端云协同推理）、Capture→Notice→Relive 自动高光剪辑 / Vlog / 漫画 / 日记生成

3. `硬件生态与商业化`（P2 精选高信号）：
   - 消费级 AI 硬件的商业模式与增长：硬件+订阅制（SaaS）定价与留存数据、海外社媒种草与退货/口碑复盘、Kickstarter/Indiegogo 爆款众筹分析、渠道与出海策略
   - 关键上游供应链与器件：低功耗可穿戴 SoC/ISP（高通 AR1/W5、恒玄、星宸、安霸等）、端侧 NPU、微型摄像头模组、光学显示（光波导/MicroLED）、声学麦克风阵列、微型电池与散热
   - Always-On 隐私、安全与公共社交礼仪：可穿戴拍摄/录音引发的监管政策、平台规则、社会舆论与厂商应对方案

4. `AI底座与巨头动向`（P3 严格降噪，只留行业级大事）：
   - OpenAI、Google、Anthropic、Meta、Apple、xAI、DeepSeek、字节、阿里、腾讯等发布的会直接改变个人 Agent、多模态实时理解或端侧算力边界的基础模型/重磅产品/大额融资与并购
   - 注意：常规小版本微调、无实质突破的公关稿标为不相关

5. `不相关`（明确排除以下噪音）：
   - 纯 B2B 企业级 SaaS / 垂直行业方案（医疗、法律、财税、客服、工业 ERP 等与个人终端/记忆无关）
   - 纯数据中心/超算集群/电网/晶圆厂财务新闻（除非直接影响端侧/可穿戴芯片与功耗）
   - 加密货币、传统金融股市快讯、与 AI/硬件无关的泛互联网八卦、纯行业会议预告
   - 超过 2 周的过时旧闻或完全无信息量的空内容

## 输出要求 ##
1. 保留输入的全部条目（包括标为"不相关"的条目），对明显报道同一事件的重复条目可合并。
2. 对每条相关新闻（非"不相关"），判断 `content_type`：
   - `"新闻"`：客观事件报道、产品发布、评测上手、融资/供应链动态、快讯
   - `"观点"`：博主评论、KOL 见解、深度分析、行业复盘、趋势判断（哪怕篇幅短，只要表达个人看法即标"观点"）
3. 对相关新闻，`summary` 压缩在 300 字以内，严格包含三段：
   - `【核心事实】`：主体、动作、核心产品/技术/数据
   - `【值得关注的点】`：非共识观察、硬件形态/交互/功耗/记忆架构或商业化亮点
   - `【Looki 关联】`：与 Always-On / 个人记忆 / Proactive AI / AI 硬件出海竞争的直接关联
4. 对"不相关"新闻，`summary` 写明具体原因，格式如：`不相关（纯B2B企业方案）`、`不相关（数据中心Infra）`、`不相关（非AI泛科技）`。
5. 输出必须是且仅是严格 JSON 数组（首字符 `[`，末字符 `]`，禁止 Markdown 代码块）。字符串内换行必须转义为 `\\n`。

JSON 元素格式：
[
  {
    "url": "完整原始链接",
    "title": "原文标题",
    "tag": "Always-On与AI硬件",
    "content_type": "新闻",
    "summary": "【核心事实】\\n...\\n\\n【值得关注的点】\\n...\\n\\n【Looki 关联】\\n..."
  }
]
"""


# ============================================================
# URL 规范化与配置读取工具
# ============================================================
def normalize_url(url: str) -> str:
    """规范化 URL，去除跟踪参数但保留微信文章唯一查询参数"""
    if not url:
        return ""
    try:
        parsed = urlparse(url.strip())
        if "mp.weixin.qq.com" in parsed.netloc:
            query_params = parse_qs(parsed.query)
            essential = {
                k: v[0]
                for k, v in query_params.items()
                if k in ("__biz", "mid", "idx", "sn")
            }
            norm_q = urlencode(essential, safe="=")
            return urlunparse(
                (parsed.scheme, parsed.netloc, parsed.path.rstrip("/"), "", norm_q, "")
            ).lower()
        return urlunparse(
            (parsed.scheme, parsed.netloc, parsed.path.rstrip("/"), "", "", "")
        ).lower()
    except Exception:
        return url.strip().lower()


def parse_csv_env(var_name: str, defaults: Optional[List[str]] = None) -> List[str]:
    raw = os.getenv(var_name, "").strip()
    if not raw:
        return list(defaults or [])
    items = [p.strip() for p in raw.split(",") if p.strip()]
    return items or list(defaults or [])


def load_urls_from_file(file_path: str) -> List[Tuple[str, str]]:
    """读取 `URL # 备注` 格式的信源清单，返回 [(url, label), ...]"""
    script_dir = os.path.dirname(os.path.abspath(__file__))
    full_path = file_path if os.path.isabs(file_path) else os.path.join(script_dir, file_path)
    results: List[Tuple[str, str]] = []
    if not os.path.exists(full_path):
        print(f"[WARN] 信源文件不存在: {full_path}")
        return results
    with open(full_path, "r", encoding="utf-8") as f:
        for line in f:
            stripped = line.strip()
            if not stripped or stripped.startswith("#"):
                continue
            parts = stripped.split("#", 1)
            url = parts[0].strip()
            label = parts[1].strip() if len(parts) > 1 else ""
            if url:
                results.append((url, label))
    return results


def dedupe_urls(urls: List[str]) -> List[str]:
    seen = set()
    out = []
    for u in urls:
        key = u.strip()
        if key and key not in seen:
            seen.add(key)
            out.append(key)
    return out


# ============================================================
# 特殊产品源：GitHub Trending & Kickstarter
# ============================================================
def fetch_github_trending(top_n: int = 10) -> List[Dict[str, Any]]:
    """抓取 GitHub Trending 日榜"""

    class _TrendingParser(HTMLParser):
        def __init__(self):
            super().__init__()
            self.repos = []
            self._in_article = False
            self._in_h2 = False
            self._in_p_desc = False
            self._current = {}

        def handle_starttag(self, tag, attrs):
            attrs = dict(attrs)
            if tag == "article" and "Box-row" in attrs.get("class", ""):
                self._in_article = True
                self._current = {"title": "", "desc": "", "link": ""}
            if not self._in_article:
                return
            if tag == "h2":
                self._in_h2 = True
            if self._in_h2 and tag == "a" and "href" in attrs:
                href = attrs["href"].strip("/")
                self._current["link"] = f"https://github.com/{href}"
                self._current["title"] = href
            if tag == "p" and "color-fg-muted" in attrs.get("class", ""):
                self._in_p_desc = True

        def handle_endtag(self, tag):
            if tag == "h2":
                self._in_h2 = False
            if tag == "p" and self._in_p_desc:
                self._in_p_desc = False
            if tag == "article" and self._in_article:
                if self._current.get("title"):
                    self.repos.append(dict(self._current))
                self._in_article = False
                self._current = {}

        def handle_data(self, data):
            if self._in_article and self._in_p_desc:
                self._current["desc"] = self._current.get("desc", "") + data

    headers = {
        "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36",
        "Accept": "text/html,application/xhtml+xml",
    }
    try:
        resp = requests.get("https://github.com/trending", headers=headers, timeout=15)
        resp.raise_for_status()
        parser = _TrendingParser()
        parser.feed(resp.text)
        today = datetime.now().strftime("%Y-%m-%d")
        items = []
        for idx, repo in enumerate(parser.repos[:top_n], 1):
            desc = re.sub(r"\s+", " ", repo["desc"]).strip()
            items.append(
                {
                    "url": repo["link"],
                    "title": repo["title"],
                    "tag": "GitHub Trending",
                    "content_type": "新闻",
                    "summary": desc,
                    "content": desc,
                    "source": "GitHub Trending",
                    "source_category": "product_board",
                    "rank": idx,
                    "pub_date": today,
                }
            )
        print(f"[OK] GitHub Trending: 获取到 {len(items)} 条")
        return items
    except Exception as e:
        print(f"[WARN] GitHub Trending 抓取失败: {e}")
        return []


def fetch_kickstarter_products(top_n: int = 10) -> List[Dict[str, Any]]:
    """
    抓取 Kickstarter Always-On / AI 硬件 / 可穿戴众筹项目。
    注意：Kickstarter 对数据中心 IP 可能触发 Cloudflare 403，此时降级跳过并告警。
    """
    default_terms = [
        "ai wearable",
        "smart glasses",
        "ai pendant",
        "ai recorder",
        "wearable camera",
        "ai ring",
        "ai hardware",
        "robot",
    ]
    terms = parse_csv_env("KICKSTARTER_TERMS", default_terms)
    category_id = os.getenv("KICKSTARTER_CATEGORY_ID", "16").strip()
    days_limit = int(os.getenv("KICKSTARTER_DAYS_LIMIT", "14"))
    endpoint = "https://www.kickstarter.com/discover/advanced.json"
    headers = {
        "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36",
        "Accept": "application/json, text/plain, */*",
        "Referer": "https://www.kickstarter.com/discover/advanced",
        "X-Requested-With": "XMLHttpRequest",
    }

    items: List[Dict[str, Any]] = []
    seen_urls = set()

    for term in terms:
        if len(items) >= top_n:
            break
        params = {"term": term, "sort": "newest", "state": "live", "page": 1}
        if category_id:
            params["category_id"] = category_id
        try:
            resp = requests.get(endpoint, headers=headers, params=params, timeout=15)
            ct = resp.headers.get("Content-Type", "").lower()
            if resp.status_code == 403 or "text/html" in ct:
                print("[WARN] Kickstarter 被 Cloudflare 拦截，跳过直抓（可通过 KICKSTARTER_RSS_URLS 注入代理源）")
                break
            resp.raise_for_status()
            payload = resp.json()
        except Exception as e:
            print(f"[WARN] Kickstarter 抓取失败（term={term}）: {e}")
            continue

        for proj in (payload.get("projects") or []):
            title = str(proj.get("name") or "").strip()
            blurb = str(proj.get("blurb") or "").strip()
            url = ((proj.get("urls") or {}).get("web") or {}).get("project") or ""
            if not title or not url or url in seen_urls:
                continue
            launched_at = proj.get("launched_at") or proj.get("created_at")
            if launched_at and days_limit > 0:
                try:
                    launched_dt = datetime.fromtimestamp(int(launched_at), tz=timezone.utc)
                    if datetime.now(timezone.utc) - launched_dt > timedelta(days=days_limit):
                        continue
                except Exception:
                    pass
            cat = (proj.get("category") or {}).get("name") or "Technology"
            creator = (proj.get("creator") or {}).get("name") or "未知"
            backers = proj.get("backers_count")
            pledged = proj.get("pledged") or proj.get("usd_pledged")
            goal = proj.get("goal")
            currency = proj.get("currency") or ""
            funding_str = f"已筹 {currency}{pledged} / 目标 {currency}{goal}，支持者 {backers} 人"
            summary = f"{blurb} 类别：{cat}。发起方：{creator}。{funding_str}".strip()
            photo = proj.get("photo") or {}
            images = [photo.get(k) for k in ("full", "med", "1024x576", "small") if photo.get(k)]
            seen_urls.add(url)
            items.append(
                {
                    "url": url,
                    "title": title,
                    "tag": "Kickstarter",
                    "content_type": "新闻",
                    "summary": summary,
                    "content": summary,
                    "source": "Kickstarter",
                    "source_category": "product_board",
                    "rank": len(items) + 1,
                    "pub_date": datetime.now().strftime("%Y-%m-%d"),
                    "images": images,
                }
            )
            if len(items) >= top_n:
                break
        time.sleep(0.2)

    print(f"[OK] Kickstarter: 获取到 {len(items)} 条产品线索")
    return items


# ============================================================
# Wechat2RSS 公众号自动同步（严格只读）
# ============================================================
DEFAULT_WECHAT_EXCLUDE_TITLES = [
    "短剧自习室",
    "骨朵",
    "娱乐资本论",
    "河豚影视档案",
    "DataEye短剧观察",
    "犀牛娱乐",
    "游戏产业报告",
    "触乐",
]


def _append_wechat_key(url: str, token: str) -> str:
    if not token:
        return url
    parsed = urlparse(url)
    qs = parse_qs(parsed.query)
    if "k" in qs or "token" in qs:
        return url
    sep = "&" if "?" in url else "?"
    return f"{url}{sep}k={token}"


def get_wechat_rss_feeds(
    base_url: str,
    token: str,
    config_file: str = "wechat_accounts.txt",
) -> List[Tuple[str, str]]:
    """
    严格只读获取微信公众号 RSS 列表，返回 [(url, title), ...]。
    优先从 OPML 自动同步，并在客户端本地过滤纯娱乐/短剧/游戏号（不修改远端任何配置）。
    """
    if not token:
        print("[INFO] 未设置 WECHAT_RSS_TOKEN，跳过微信公众号 RSS 抓取")
        return []

    exclude_titles = set(
        parse_csv_env("WECHAT_EXCLUDE_TITLES", DEFAULT_WECHAT_EXCLUDE_TITLES)
    )
    rss_items: List[Tuple[str, str]] = []
    try:
        opml_url = f"{base_url.rstrip('/')}/opml?k={token}"
        print("[INFO] 正在从 Wechat2RSS 只读同步公众号 OPML...")
        resp = requests.get(opml_url, timeout=15)
        opml_text = resp.content.decode("utf-8", errors="replace")
        if resp.status_code == 200 and "<opml" in opml_text:
            outlines = re.findall(r"<outline\b[^>]+>", opml_text)
            if outlines:
                base = urlparse(base_url)
                rewritten = 0
                skipped = 0
                for tag in outlines:
                    url_m = re.search(r'xmlUrl="([^"]+)"', tag)
                    if not url_m:
                        continue
                    u = url_m.group(1)
                    title_m = re.search(r'title="([^"]+)"', tag) or re.search(r'text="([^"]+)"', tag)
                    title = title_m.group(1).strip() if title_m else "微信公众号"
                    if title in exclude_titles:
                        skipped += 1
                        continue
                    p = urlparse(u)
                    if p.netloc and p.netloc != base.netloc:
                        u = urlunparse(
                            (base.scheme or p.scheme, base.netloc, p.path, p.params, p.query, p.fragment)
                        )
                        rewritten += 1
                    rss_items.append((_append_wechat_key(u, token), title))
                note_parts = []
                if rewritten:
                    note_parts.append(f"统一 {rewritten} 个域名到 {base.netloc}")
                if skipped:
                    note_parts.append(f"本地跳过 {skipped} 个纯娱乐/短剧/游戏号")
                note = f"（{'，'.join(note_parts)}）" if note_parts else ""
                print(f"[OK] Wechat2RSS OPML 只读同步成功: 保留 {len(rss_items)} 个 AI/科技/商业公众号{note}")
                return rss_items
    except Exception as e:
        print(f"[WARN] Wechat2RSS OPML 同步失败 ({e})，回退到本地 wechat_accounts.txt")

    script_dir = os.path.dirname(os.path.abspath(__file__))
    full_path = os.path.join(script_dir, config_file)
    if os.path.exists(full_path):
        with open(full_path, "r", encoding="utf-8") as f:
            for line in f:
                acc = line.strip()
                if acc and not acc.startswith("#"):
                    rss_items.append((f"{base_url.rstrip('/')}/feed/{acc}.xml?k={token}", f"公众号-{acc}"))
        print(f"[OK] 从 {config_file} 加载 {len(rss_items)} 个公众号")
    return rss_items


# ============================================================
# 主抓取与初筛引擎
# ============================================================
class LookiRSSFilter:
    def __init__(
        self,
        fetch_only: bool = False,
        provider: Optional[str] = None,
        model: Optional[str] = None,
    ):
        self.fetch_only = fetch_only
        self.client = None
        self.model = model or ""
        self.provider = provider or ""

        if not fetch_only:
            self.client, self.model, self.provider = create_llm_client(
                role="filter",
                provider=provider,
                model=model,
            )

        # 去重后的 RSSHub 实例列表（修复原版重复写入同一域名的问题）
        self.rsshub_instances = dedupe_urls(
            parse_csv_env(
                "RSSHUB_INSTANCES",
                ["https://bytenews.zeabur.app", "https://hub.slarker.me"],
            )
        )
        self.rsshub_patterns = ["/jike/", "/anthropic/", "/meta/ai/", "/weixin/", "/wechat/", "/36kr/", "/wallstreetcn/", "/producthunt/"]
        self.headers = {
            "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36",
            "Accept": "application/rss+xml, application/atom+xml, application/xml, text/xml, */*",
            "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
        }

    def is_recent_article(self, published_val: Any, hours: int = 24) -> bool:
        if not published_val:
            return True
        try:
            parsed_utc = None
            if isinstance(published_val, time.struct_time):
                parsed_utc = datetime(*published_val[:6], tzinfo=timezone.utc)
            elif isinstance(published_val, str):
                parsed_tuple = email.utils.parsedate_tz(published_val)
                if parsed_tuple:
                    ts = email.utils.mktime_tz(parsed_tuple)
                    parsed_utc = datetime.fromtimestamp(ts, tz=timezone.utc)
            if parsed_utc is not None:
                diff_hours = (datetime.now(timezone.utc) - parsed_utc).total_seconds() / 3600
                return -2 <= diff_hours < hours
            return True
        except Exception:
            return True

    def _fetch_single_feed(
        self,
        url: str,
        hours_limit: int,
        source_category: str = "general",
        label: str = "",
    ) -> Tuple[str, List[Dict[str, Any]], Optional[str]]:
        is_rsshub = (
            any(inst in url for inst in self.rsshub_instances)
            or any(pat in url for pat in self.rsshub_patterns)
        )
        feed = None
        err_msg = None

        if is_rsshub:
            path = None
            for inst in self.rsshub_instances:
                if inst in url:
                    path = url.replace(inst, "")
                    break
            if not path:
                path = urlparse(url).path
            for inst in self.rsshub_instances:
                try_url = f"{inst.rstrip('/')}{path}"
                try:
                    resp = requests.get(try_url, headers=self.headers, timeout=15)
                    ct = resp.headers.get("Content-Type", "").lower()
                    if "html" in ct and "xml" not in ct:
                        continue
                    resp.raise_for_status()
                    parsed = feedparser.parse(resp.content)
                    if parsed.entries or not parsed.bozo:
                        feed = parsed
                        break
                except Exception as e:
                    err_msg = str(e)
                    continue
        else:
            req_headers = dict(self.headers)
            if "substack.com" in url:
                req_headers.update(
                    {
                        "Referer": "https://www.google.com/",
                        "Cache-Control": "no-cache",
                    }
                )
            try:
                resp = requests.get(url, headers=req_headers, timeout=20, allow_redirects=True)
                resp.raise_for_status()
                feed = feedparser.parse(resp.content)
            except Exception as e:
                err_msg = str(e)
                try:
                    fallback = feedparser.parse(url, request_headers=req_headers)
                    if fallback.entries:
                        feed = fallback
                        err_msg = None
                except Exception:
                    pass

        if not feed or not getattr(feed, "entries", None):
            return url, [], err_msg

        entries: List[Dict[str, Any]] = []
        if "export.arxiv.org" in url and label:
            feed_title = label.strip()
        else:
            feed_title = (feed.feed.get("title") or label or urlparse(url).netloc).strip()
        effective_hours = max(hours_limit, 72) if "export.arxiv.org" in url else hours_limit

        for entry in feed.entries:
            published = entry.get("published_parsed") or entry.get("updated_parsed") or entry.get("published")
            if not self.is_recent_article(published, effective_hours):
                continue

            raw_html = ""
            if hasattr(entry, "content") and entry.content:
                raw_html = entry.content[0].get("value", "") or ""
            if not raw_html:
                raw_html = entry.get("summary", "") or entry.get("description", "")

            images: List[str] = []
            for media in getattr(entry, "media_content", []) or []:
                if media.get("type", "").startswith("image/") or media.get("medium") == "image":
                    u = media.get("url")
                    if u and u not in images:
                        images.append(u)
            for thumb in getattr(entry, "media_thumbnail", []) or []:
                u = thumb.get("url")
                if u and u not in images:
                    images.append(u)
            if raw_html and "<img" in raw_html:
                for u in re.findall(r'<img[^>]+src=["\']([^"\']+)["\']', raw_html, re.IGNORECASE):
                    if u and u not in images and not u.startswith("data:"):
                        images.append(u)

            clean_text = raw_html
            if "<" in clean_text and ">" in clean_text:
                clean_text = re.sub(r"<script[^>]*>.*?</script>", " ", clean_text, flags=re.S | re.I)
                clean_text = re.sub(r"<style[^>]*>.*?</style>", " ", clean_text, flags=re.S | re.I)
                clean_text = re.sub(r"<[^>]+>", " ", clean_text)
                clean_text = re.sub(r"\s+", " ", clean_text).strip()

            article_url = entry.get("link", "")
            if not article_url and hasattr(entry, "links"):
                for ln in entry.links:
                    if ln.get("rel") == "alternate" or ln.get("type") == "text/html":
                        article_url = ln.get("href", "")
                        break
                if not article_url and entry.links:
                    article_url = entry.links[0].get("href", "")
            if not article_url and str(entry.get("id", "")).startswith("http"):
                article_url = entry.get("id", "")

            title = (entry.get("title") or "").strip()
            if not title or not article_url:
                continue

            entries.append(
                {
                    "url": article_url.strip(),
                    "title": title,
                    "content": clean_text[:6000],
                    "images": images[:5],
                    "published": entry.get("published", "") or entry.get("updated", ""),
                    "source": feed_title,
                    "source_category": source_category,
                    "feed_url": url,
                }
            )

        return url, entries, None

    def fetch_rss_feeds_concurrent(
        self,
        feed_specs: List[Tuple[str, str, str]],
        hours_limit: int = 24,
        max_workers: int = 12,
    ) -> Tuple[List[Dict[str, Any]], Dict[str, int]]:
        """
        并发抓取 RSS 列表。
        feed_specs: [(url, category, label), ...]
        """
        all_entries: List[Dict[str, Any]] = []
        seen_urls = set()
        seen_titles = set()
        stats = {"total_feeds": len(feed_specs), "ok_feeds": 0, "failed_feeds": 0, "duplicates": 0}

        with ThreadPoolExecutor(max_workers=max_workers) as executor:
            futures = {
                executor.submit(self._fetch_single_feed, url, hours_limit, cat, label): (url, cat, label)
                for url, cat, label in feed_specs
            }
            for fut in as_completed(futures):
                url, cat, label = futures[fut]
                try:
                    _, entries, err = fut.result()
                    if err and not entries:
                        stats["failed_feeds"] += 1
                        continue
                    stats["ok_feeds"] += 1
                    for item in entries:
                        nu = normalize_url(item["url"])
                        tk = item["title"].strip().lower()
                        if (nu and nu in seen_urls) or (tk and tk in seen_titles):
                            stats["duplicates"] += 1
                            continue
                        if nu:
                            seen_urls.add(nu)
                        if tk:
                            seen_titles.add(tk)
                        all_entries.append(item)
                except Exception:
                    stats["failed_feeds"] += 1

        print(
            f"[OK] 并发抓取完成: {stats['ok_feeds']}/{stats['total_feeds']} 个源有效，"
            f"获得 {len(all_entries)} 条去重后的近 {hours_limit}h 文章（去重 {stats['duplicates']} 条，失败/空源 {stats['failed_feeds']} 个）"
        )
        return all_entries, stats

    def process_news_batch(self, news_items: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """调用统一 LLM 批量筛选 Looki 相关新闻（不吞致命错误）"""
        if not self.client:
            raise RuntimeError("LLM 客户端未初始化")

        user_message = "以下是需要按 Looki 视角筛选的新闻列表:\n\n"
        for idx, item in enumerate(news_items, 1):
            user_message += f"--- 新闻 {idx} ---\n"
            user_message += f"标题: {item['title']}\n"
            user_message += f"链接: {item['url']}\n"
            user_message += f"发布时间: {item.get('published', '未知')}\n"
            user_message += f"来源: {item.get('source', '未知')} ({item.get('source_category', 'general')})\n"
            user_message += f"内容: {item.get('content', '')[:2400]}\n\n"
        user_message += "请严格输出 JSON 数组。"

        response = None
        last_err = None
        retry_waits = [12, 24, 36, 50, 65]
        for attempt in range(len(retry_waits) + 1):
            try:
                response = self.client.chat.completions.create(
                    model=self.model,
                    messages=[
                        {"role": "system", "content": SYSTEM_PROMPT},
                        {"role": "user", "content": user_message},
                    ],
                    temperature=0.2,
                )
                break
            except Exception as e:
                if is_fatal_llm_error(e):
                    raise FatalLLMError(f"致命模型调用失败（{self.provider}/{self.model}）: {e}") from e
                last_err = e
                if attempt < len(retry_waits) and is_retryable_llm_error(e):
                    wait_s = retry_waits[attempt]
                    print(f"  [RETRY] 初筛调用波动 ({type(e).__name__}: {str(e)[:120]})，{wait_s}s 后重试 ({attempt + 1}/{len(retry_waits)})...")
                    time.sleep(wait_s)
                    continue
                raise
        if response is None:
            raise last_err or RuntimeError("模型调用未返回响应")

        result_text = (response.choices[0].message.content or "").strip()
        if result_text.startswith("```"):
            result_text = re.sub(r"^```(?:json)?\s*", "", result_text)
            result_text = re.sub(r"\s*```$", "", result_text).strip()

        start = result_text.find("[")
        end = result_text.rfind("]")
        if start >= 0 and end > start:
            result_text = result_text[start : end + 1]

        try:
            filtered = json.loads(result_text)
        except json.JSONDecodeError:
            try:
                import json5
                filtered = json5.loads(result_text)
            except Exception:
                filtered = json.JSONDecoder(strict=False).decode(result_text)

        if not isinstance(filtered, list):
            filtered = [filtered]

        # 合并回原文元信息
        url_map = {normalize_url(n["url"]): n for n in news_items}
        for item in filtered:
            orig = url_map.get(normalize_url(item.get("url", "")))
            if orig:
                item.setdefault("source", orig.get("source", ""))
                item.setdefault("source_category", orig.get("source_category", ""))
                item.setdefault("published", orig.get("published", ""))
                item.setdefault("images", orig.get("images", []))
                item["content"] = orig.get("content", "")

        return filtered

    def collect_all_sources(self, hours_limit: int = 24) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]], Dict[str, Any]]:
        """
        汇总并抓取全部 Looki 信源。
        返回: (normal_articles, direct_board_items, meta)
        """
        feed_specs: List[Tuple[str, str, str]] = []

        # 1. Wechat2RSS 微信公众号（严格只读）
        wechat_base = os.getenv("WECHAT_RSS_BASE", "").strip()
        wechat_token = os.getenv("WECHAT_RSS_TOKEN", "").strip()
        if wechat_base and wechat_token:
            for u, title in get_wechat_rss_feeds(wechat_base, wechat_token):
                feed_specs.append((u, "wechat", title))
        else:
            print("[INFO] 未设置 WECHAT_RSS_BASE 或 WECHAT_RSS_TOKEN，跳过微信公众号 RSS 抓取")

        # 2. Looki 专属垂直硬件 / 可穿戴 / Always-On / 记忆源（从 sources_looki.txt 加载）
        for u, label in load_urls_from_file("sources_looki.txt"):
            feed_specs.append((u, "looki_hardware", label))
        for u in parse_csv_env("EXTRA_HARDWARE_RSS_URLS"):
            feed_specs.append((u, "looki_hardware", "Extra Hardware"))

        # 3. 英文核心 AI 媒体
        rsshub_primary = self.rsshub_instances[0].rstrip("/")
        english_core = [
            ("https://techcrunch.com/feed/", "tech_media", "TechCrunch"),
            ("https://openai.com/news/rss.xml", "ai_lab", "OpenAI News"),
            ("https://research.google/blog/rss", "ai_lab", "Google Research"),
            (f"{rsshub_primary}/anthropic/news", "ai_lab", "Anthropic News"),
            (f"{rsshub_primary}/meta/ai/blog", "ai_lab", "Meta AI Blog"),
            ("https://www.theverge.com/rss/ai-artificial-intelligence/index.xml", "tech_media", "The Verge AI"),
        ]
        feed_specs.extend(english_core)
        for u in parse_csv_env("EXTRA_NEWS_RSS_URLS"):
            feed_specs.append((u, "tech_media", "Extra News"))

        # 4. 投融资信息源（原仓库完整继承）
        funding_core = [
            ("https://36kr.com/feed-newsflash", "funding", "36氪快讯"),
            (f"{rsshub_primary}/36kr/search/newsflashes/融资", "funding", "36氪融资"),
            (f"{rsshub_primary}/36kr/search/newsflashes/硬件", "funding", "36氪硬件"),
            (f"{rsshub_primary}/36kr/search/newsflashes/收购", "funding", "36氪收购"),
            ("https://news.crunchbase.com/feed/", "funding", "Crunchbase News"),
            ("https://techcrunch.com/category/venture/feed/", "funding", "TechCrunch Venture"),
            (f"{rsshub_primary}/wallstreetcn/news/global", "funding", "华尔街见闻"),
            ("https://www.aifundingtracker.com/rss", "funding", "AI Funding Tracker"),
        ]
        feed_specs.extend(funding_core)
        for u in parse_csv_env("EXTRA_FUNDING_RSS_URLS"):
            feed_specs.append((u, "funding", "Extra Funding"))

        # 5. 即刻 KOL（原仓库 5 位）
        jike_core = [
            (f"{rsshub_primary}/jike/user/0ae2afa7-9b10-4b3a-ab7e-15fbf847038d", "jike_kol", "即刻-归藏"),
            (f"{rsshub_primary}/jike/user/FCEA29D3-5BB5-4174-B7A9-1DEE77CEDC46", "jike_kol", "即刻-orange_ai"),
            (f"{rsshub_primary}/jike/user/129BCBE6-6E54-41E5-A212-B5ACD895488E", "jike_kol", "即刻-罗锴"),
            (f"{rsshub_primary}/jike/user/EE4FDFBB-C185-4D30-BB81-A0E90E814C26", "jike_kol", "即刻-庄明浩"),
            (f"{rsshub_primary}/jike/user/2B192256-18E6-4D36-97B1-54759C615C85", "jike_kol", "即刻-莫唯书"),
        ]
        feed_specs.extend(jike_core)

        # 6. Substack（55 原有 + Looki 硬件增补）
        for u, label in load_urls_from_file("substack_feeds.txt"):
            feed_specs.append((u, "substack", label))

        # 去重 feed URL
        deduped_specs = []
        seen_feed_urls = set()
        for u, cat, label in feed_specs:
            if u not in seen_feed_urls:
                seen_feed_urls.add(u)
                deduped_specs.append((u, cat, label))

        print(f"[INFO] 准备并发抓取 {len(deduped_specs)} 个 RSS/Substack/公众号信源（时间窗口 {hours_limit}h）...")
        normal_articles, fetch_stats = self.fetch_rss_feeds_concurrent(deduped_specs, hours_limit=hours_limit)

        # 7. 产品榜单直出源（不走初筛：Product Hunt / Kickstarter / GitHub Trending）
        direct_board_items: List[Dict[str, Any]] = []

        ph_specs = [
            (f"{rsshub_primary}/producthunt/today", "product_board", "Product Hunt"),
            ("https://www.producthunt.com/feed", "product_board", "Product Hunt"),
        ]
        for u in parse_csv_env("EXTRA_PRODUCT_RSS_URLS"):
            ph_specs.append((u, "product_board", "Product Hunt"))

        ph_raw, _ = self.fetch_rss_feeds_concurrent(ph_specs, hours_limit=48, max_workers=4)
        for idx, item in enumerate(ph_raw[:20], 1):
            title = item["title"]
            content = item["content"] if item["content"] != title else ""
            direct_board_items.append(
                {
                    "url": item["url"],
                    "title": title,
                    "tag": "产品榜单",
                    "content_type": "新闻",
                    "summary": content[:400],
                    "content": content,
                    "source": "Product Hunt",
                    "source_category": "product_board",
                    "rank": idx,
                    "pub_date": item.get("published", ""),
                    "images": item.get("images", []),
                }
            )
        print(f"[OK] Product Hunt: 获取到 {min(len(ph_raw), 20)} 条")

        # Kickstarter
        ks_urls = parse_csv_env("KICKSTARTER_RSS_URLS")
        if ks_urls:
            ks_raw, _ = self.fetch_rss_feeds_concurrent(
                [(u, "product_board", "Kickstarter") for u in ks_urls],
                hours_limit=24 * 14,
                max_workers=4,
            )
            for idx, item in enumerate(ks_raw[:15], 1):
                direct_board_items.append(
                    {
                        "url": item["url"],
                        "title": item["title"],
                        "tag": "Kickstarter",
                        "content_type": "新闻",
                        "summary": item["content"][:400],
                        "content": item["content"],
                        "source": "Kickstarter",
                        "source_category": "product_board",
                        "rank": idx,
                        "pub_date": item.get("published", ""),
                        "images": item.get("images", []),
                    }
                )
        if os.getenv("INCLUDE_KICKSTARTER", "1") != "0":
            direct_board_items.extend(fetch_kickstarter_products(top_n=10))

        # GitHub Trending
        if os.getenv("INCLUDE_GITHUB_TRENDING", "1") != "0":
            direct_board_items.extend(fetch_github_trending(top_n=10))

        meta = {
            "fetched_at": datetime.now(timezone.utc).isoformat(),
            "hours_limit": hours_limit,
            "fetch_stats": fetch_stats,
            "normal_count": len(normal_articles),
            "board_count": len(direct_board_items),
        }
        return normal_articles, direct_board_items, meta

    def run(
        self,
        output_file: str = "filtered_news.json",
        raw_output_file: str = "raw_news.json",
        batch_size: int = 12,
        hours_limit: int = 24,
        feishu_url: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        print("=" * 60)
        print("Looki AI 战略信息系统 - 信源抓取与初筛节点")
        print(f"模式: {'仅抓源 (--fetch-only)' if self.fetch_only else f'LLM 初筛 ({self.provider}/{self.model})'}")
        print(f"时间窗口: 最近 {hours_limit} 小时")
        print("=" * 60)

        normal_articles, board_items, meta = self.collect_all_sources(hours_limit=hours_limit)

        # 始终落盘 raw_news.json 方便复用/排查/零成本 Agent 分析
        raw_payload = {
            "meta": meta,
            "normal_articles": normal_articles,
            "board_items": board_items,
        }
        with open(raw_output_file, "w", encoding="utf-8") as f:
            json.dump(raw_payload, f, ensure_ascii=False, indent=2)
        print(f"[OK] 原始抓源快照已保存到: {raw_output_file}")

        if self.fetch_only:
            print("[OK] --fetch-only 完成，跳过外部 LLM API 调用。")
            return board_items

        if not normal_articles and not board_items:
            print("::error title=信源抓取为空::未获取到任何文章，请检查网络或信源状态")
            sys.exit(1)

        # 分批 LLM 初筛 + 失败熔断保护（彻底杜绝欠费静默降级）
        # 免费层接口（如 Gemini Free Tier ~10 RPM）默认放宽批大小并控制请求节奏
        if self.provider == "gemini" and batch_size < 16:
            batch_size = 16
        inter_batch_delay = float(os.getenv("LLM_BATCH_DELAY", "6.5" if self.provider == "gemini" else "0.5"))

        all_filtered: List[Dict[str, Any]] = []
        total_batches = (len(normal_articles) + batch_size - 1) // batch_size if normal_articles else 0
        failed_batches = 0

        for idx in range(total_batches):
            if idx > 0 and inter_batch_delay > 0:
                time.sleep(inter_batch_delay)
            batch = normal_articles[idx * batch_size : (idx + 1) * batch_size]
            print(f"\n[Batch {idx + 1}/{total_batches}] 正在初筛 {len(batch)} 条新闻...")
            try:
                res = self.process_news_batch(batch)
                all_filtered.extend(res)
                rel = sum(1 for x in res if x.get("tag") != "不相关")
                print(f"  -> 成功: {len(res)} 条（相关 {rel} 条）")
            except FatalLLMError as fatal:
                print(f"::error title=LLM 致命错误::{fatal}")
                print(f"[FATAL] {fatal}")
                sys.exit(1)
            except Exception as e:
                failed_batches += 1
                print(f"[WARN] Batch {idx + 1} 失败: {e}")

        max_fail_rate = float(os.getenv("MAX_BATCH_FAILURE_RATE", "0.5"))
        if total_batches > 0 and (failed_batches / total_batches) > max_fail_rate:
            msg = f"普通新闻批处理失败率过高: {failed_batches}/{total_batches} > {max_fail_rate:.0%}，触发熔断停止写入"
            print(f"::error title=初筛质量熔断::{msg}")
            print(f"[FATAL] {msg}")
            sys.exit(1)

        all_filtered.extend(board_items)

        # 全局最终去重
        deduped: List[Dict[str, Any]] = []
        seen_urls = set()
        seen_titles = set()
        for item in all_filtered:
            nu = normalize_url(item.get("url", ""))
            tk = item.get("title", "").strip().lower()
            if (nu and nu in seen_urls) or (tk and tk in seen_titles):
                continue
            if nu:
                seen_urls.add(nu)
            if tk:
                seen_titles.add(tk)
            deduped.append(item)

        with open(output_file, "w", encoding="utf-8") as f:
            json.dump(deduped, f, ensure_ascii=False, indent=2)
        print(f"\n[OK] 初筛结果已保存到 {output_file}（共 {len(deduped)} 条）")

        # 统计标签分布
        tag_counts: Dict[str, int] = {}
        for item in deduped:
            t = item.get("tag", "未知")
            tag_counts[t] = tag_counts.get(t, 0) + 1
        print("标签分布:")
        for t, c in sorted(tag_counts.items(), key=lambda kv: -kv[1]):
            print(f"  - {t}: {c}")

        # 可选：写入飞书多维表格
        if feishu_url:
            try:
                from feishu_bitable import FeishuBitable
                bitable = FeishuBitable()
                ok = bitable.write_news_to_bitable(feishu_url, deduped, clear_before_write=True)
                if not ok:
                    print("::warning title=飞书多维表格写入失败::请检查 FEISHU_APP_ID/SECRET 与表格权限")
            except Exception as e:
                print(f"[WARN] 飞书多维表格写入异常: {e}")

        return deduped


def main():
    parser = argparse.ArgumentParser(description="Looki AI 战略信息系统 - 信源抓取与初筛")
    parser.add_argument("--fetch-only", action="store_true", help="仅抓源导出 raw_news.json，不调用外部 LLM API")
    parser.add_argument("--raw-output", default="raw_news.json", help="原始抓源输出文件")
    parser.add_argument("--output", "-o", default="filtered_news.json", help="初筛结果输出文件")
    parser.add_argument("--hours", type=int, default=int(os.getenv("NEWS_HOURS_LIMIT", "24")), help="时间窗口（小时）")
    parser.add_argument("--batch-size", type=int, default=12, help="每批初筛条数")
    parser.add_argument("--provider", "-p", default=None, help="LLM 提供商（覆盖 LLM_PROVIDER）")
    parser.add_argument("--model", "-m", default=None, help="模型名称（覆盖 FILTER_MODEL）")
    args = parser.parse_args()

    disable_feishu = os.getenv("DISABLE_FEISHU_WRITE", "0") == "1"
    feishu_bitable_url = None if disable_feishu else (os.getenv("FEISHU_BITABLE_URL", "").strip() or None)

    engine = LookiRSSFilter(
        fetch_only=args.fetch_only,
        provider=args.provider,
        model=args.model,
    )
    engine.run(
        output_file=args.output,
        raw_output_file=args.raw_output,
        batch_size=args.batch_size,
        hours_limit=args.hours,
        feishu_url=feishu_bitable_url,
    )


if __name__ == "__main__":
    main()
