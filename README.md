# Looki AI 战略情报系统

面向 **Looki（光智时空，Looki L1 多模态 AI 可穿戴 & Proactive AI）** 的全自动 AI 资讯追踪、深度分析与可视化雷达系统。
继承并升级自原 `AI_News_ByteDance` + `ai-news-radar` 架构，合并为单仓库部署。

## 核心能力与升级点

1. **Looki「Always-On × Personal Memory × 泛 AI 硬件」视角（范式驱动，非大厂白名单）**
   - **P0｜Always-On 与 AI 硬件**：挂件、胸针、项链、录音卡、戒指、耳机、AI/AR 智能眼镜（Meta、Android XR、极米 MemoMind、Even Realities、Rokid、雷鸟、XREAL、闪极、影目等）、轻量化第一视角影像（Insta360 GO、DJI Osmo）及所有中小初创/众筹新品。
   - **P1｜个人记忆与 Proactive AI**：一切做个人记忆/第二大脑/Lifelogging 的软硬件产品与技术（Screenpipe、Limitless、Plaud、Bee、Omi、Friend、Odyss/Odyssey、Mem0、TwinMind、Granola、Apple Intelligence、Windows Recall 等）+ 端云多模态与主动式智能。
   - **P2｜硬件生态与商业化**：硬件+订阅制留存、出海增长与众筹、端侧芯片/光学/声学供应链、Always-On 隐私合规。
   - **P3｜AI 底座与巨头动向**：严格降噪，仅保留改变端侧与个人 Agent 边界的行业大事。
2. **双运行模式**
   - **零外部 API 模式**：`python rss_filter.py --fetch-only` 并发抓取全网信源输出 `raw_news.json`，由 Antigravity 本地直接分析并生成日报与网页。
   - **全自动云端模式（GitHub Actions，电脑关机无忧）**：支持 **GitHub Models 免费层**（内置 `GITHUB_TOKEN`，0 账单）、**Gemini API**、**火山方舟豆包**、**OpenRouter** 及任意 OpenAI 兼容接口。
3. **修复原仓库 5 类关键问题**
   - 增加**致命错误检测 + 批处理失败率熔断**（`MAX_BATCH_FAILURE_RATE`），杜绝原版欠费 4 个月却静默显示绿勾的事故；
   - 彻底清除历史明文凭证与硬编码字节飞书 URL；
   - 修复并发抓取（12 线程，提速 10 倍+）、`rsshub_fallback_instances` 重复项、`--feishu-only` 未生效、`seen_github` 跨批去重作用域 Bug；
   - 将可视化网页收口至单仓库 `web/` 目录，通过 GitHub Pages 直接发布，不再需要跨仓库 `DEPLOY_KEY`。

## 目录结构

```
ai-news-looki/
├── rss_filter.py              # 并发抓源 + Looki 视角初筛（支持 --fetch-only）
├── news_analyzer.py           # Looki 深度分析 + Markdown/JSON 生成 + 飞书文档写入
├── llm_client.py              # 统一多模型 OpenAI 兼容客户端（带致命错误识别）
├── build_web_data.py          # 网页数据构建器（含防凭证泄露自检）
├── archive_daily.py           # 每日初筛快照归档
├── feishu_integration.py      # 飞书文档（支持 Looki 四大板块）与知识库集成
├── feishu_bitable.py          # 飞书多维表格集成
├── sources_looki.txt          # Looki 专属 AI 硬件 / 可穿戴 / XR / 影像 RSS 清单
├── substack_feeds.txt         # 57 个 AI / 科技 / 硬件 Substack 清单
├── wechat_accounts.txt        # 公众号备用清单（优先从 Wechat2RSS OPML 自动同步）
├── web/                       # 单仓库静态可视化网页（GitHub Pages 直接托管）
└── .github/workflows/daily_news.yml
```

## 本地快速运行

```bash
python3 -m venv venv && source venv/bin/activate
pip install -r requirements.txt
cp .env.example .env

# 1）零外部 API 模式：仅并发抓取近 24h 全网源
python rss_filter.py --fetch-only

# 2）完整 API 模式（配置 .env 后）
python rss_filter.py
python news_analyzer.py            # 写入飞书时加 --feishu
python build_web_data.py

# 3）本地预览可视化网页
python3 -m http.server 4173 --directory web
# 打开 http://localhost:4173
```

## 部署到 GitHub Actions（电脑关机自动跑 + 自动更新网页）

1. 将本目录推送到你的新 GitHub 仓库（如 `RyanLiangwh/ai-news-looki`）。
2. 在仓库 **Settings → Pages** 将 Source 设为 **GitHub Actions**。
3. 在 **Settings → Secrets and variables → Actions** 配置：
   - **零成本方案**：无需配置任何模型 Key！工作流默认使用内置 `GITHUB_TOKEN` 调用 **GitHub Models** 免费层（或配置 `GEMINI_API_KEY` + 仓库变量 `LLM_PROVIDER=gemini` 享更大上下文）。
   - **微信源（可选）**：Secret `WECHAT_RSS_TOKEN`。
   - **飞书文档（可选）**：Secrets `FEISHU_APP_ID`、`FEISHU_APP_SECRET`、`FEISHU_DAILY_REPORT_URL`。
4. 在 Actions 页面手动点击 **Run workflow** 验证一次即可每天北京时间 09:30 自动运行。
