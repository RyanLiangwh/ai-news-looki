const TAB_META = {
  hardware: {
    heading: "Always-On & AI 硬件动态",
    subtitle: "P0 核心雷达 · 随身穿戴、AI 眼镜、轻量化影像、中小初创与硬件供应链",
  },
  memoryAi: {
    heading: "个人记忆 & AI 行业动态",
    subtitle: "P1 + P3 · Personal Memory 软硬件、Proactive AI、端云多模态与巨头入口战",
  },
  opinions: {
    heading: "观点与非共识分析",
    subtitle: "来自 Substack、即刻 KOL、行业媒体与深度复盘的关键判断",
  },
  products: {
    heading: "今日值得关注的产品",
    subtitle: "Kickstarter 众筹 · Product Hunt · GitHub Trending · 早期融资与新秀",
  },
};

const state = {
  manifest: null,
  selectedDate: "",
  payload: null,
  activeTab: "hardware",
  query: "",
  lookiOnly: false,
};

const els = {
  dataStatus: document.getElementById("dataStatus"),
  dateSelect: document.getElementById("dateSelect"),
  prevDate: document.getElementById("prevDate"),
  nextDate: document.getElementById("nextDate"),
  searchInput: document.getElementById("searchInput"),
  kpiCards: [...document.querySelectorAll(".kpi-card")],
  metricHardware: document.getElementById("metricHardware"),
  metricMemoryAi: document.getElementById("metricMemoryAi"),
  metricOpinions: document.getElementById("metricOpinions"),
  metricProducts: document.getElementById("metricProducts"),
  sectionHeading: document.getElementById("sectionHeading"),
  sectionMeta: document.getElementById("sectionMeta"),
  lookiOnlyWrap: document.getElementById("lookiOnlyWrap"),
  lookiOnlyToggle: document.getElementById("lookiOnlyToggle"),
  feedContainer: document.getElementById("feedContainer"),
  inspirationText: document.getElementById("inspirationText"),
  statFiltered: document.getElementById("statFiltered"),
  statRelevant: document.getElementById("statRelevant"),
  tagChart: document.getElementById("tagChart"),
  sourceChart: document.getElementById("sourceChart"),
};

function escapeHtml(text) {
  return String(text || "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

async function fetchJson(url) {
  const resp = await fetch(url, { cache: "no-store" });
  if (!resp.ok) throw new Error(`HTTP ${resp.status} for ${url}`);
  return resp.json();
}

function bindEvents() {
  els.dateSelect.addEventListener("change", (e) => loadDate(e.target.value));
  els.prevDate.addEventListener("click", () => moveDate(1));
  els.nextDate.addEventListener("click", () => moveDate(-1));
  els.searchInput.addEventListener("input", (e) => {
    state.query = e.target.value.trim().toLowerCase();
    render();
  });
  els.lookiOnlyToggle.addEventListener("change", (e) => {
    state.lookiOnly = e.target.checked;
    render();
  });
  for (const card of els.kpiCards) {
    card.addEventListener("click", () => {
      state.activeTab = card.dataset.tab;
      for (const c of els.kpiCards) {
        const active = c.dataset.tab === state.activeTab;
        c.classList.toggle("active", active);
        c.setAttribute("aria-selected", String(active));
      }
      render();
    });
  }
}

async function moveDate(delta) {
  if (!state.manifest) return;
  const dates = state.manifest.dates || [];
  const idx = dates.indexOf(state.selectedDate);
  const next = dates[idx + delta];
  if (next) await loadDate(next);
}

async function loadDate(date) {
  state.selectedDate = date;
  els.dataStatus.textContent = `加载 ${date}…`;
  state.payload = await fetchJson(`./data/daily/${date}.json`);
  els.dateSelect.value = date;
  els.dataStatus.textContent = `已加载 ${date} · Looki 视角`;
  render();
}

function matchesQuery(obj) {
  if (!state.query) return true;
  return JSON.stringify(obj).toLowerCase().includes(state.query);
}

function renderBars(container, mapObj) {
  const entries = Object.entries(mapObj || {});
  if (!entries.length) {
    container.innerHTML = `<div class="product-meta">暂无统计</div>`;
    return;
  }
  const maxVal = Math.max(...entries.map(([, v]) => v), 1);
  container.innerHTML = entries
    .map(
      ([label, count]) => `
      <div class="bar-item">
        <div class="bar-label">
          <span>${escapeHtml(label)}</span>
          <strong>${count}</strong>
        </div>
        <div class="bar-track">
          <div class="bar-fill" style="width: ${Math.max(8, Math.round((count / maxVal) * 100))}%"></div>
        </div>
      </div>`
    )
    .join("");
}

function renderIntelList(items) {
  const filtered = (items || []).filter(matchesQuery);
  if (!filtered.length) {
    els.feedContainer.innerHTML = `<div class="empty-state">当前条件下暂无情报条目。</div>`;
    return 0;
  }
  els.feedContainer.innerHTML = filtered
    .map((item) => {
      const thesis = escapeHtml(item["论点内容"] || "");
      const bullets = (item["论据"] || [])
        .map((b) => `<li>${escapeHtml(b)}</li>`)
        .join("");
      const sources = (item["来源"] || [])
        .filter((s) => s && (s["链接"] || s.url))
        .map((s) => {
          const title = escapeHtml(s["标题"] || s.name || "原文链接");
          const url = escapeHtml(s["链接"] || s.url);
          return `<a class="source-chip" href="${url}" target="_blank" rel="noopener noreferrer">↗ ${title}</a>`;
        })
        .join("");
      return `
        <article class="intel-card">
          <h3 class="intel-thesis">${thesis}</h3>
          <ul class="intel-bullets">${bullets}</ul>
          ${sources ? `<div class="source-row">${sources}</div>` : ""}
        </article>`;
    })
    .join("");
  return filtered.length;
}

function renderProducts(productsObj) {
  const groups = [
    ["Kickstarter众筹产品", "Kickstarter 硬件/穿戴众筹", "产品名"],
    ["Product Hunt上榜产品", "Product Hunt 今日榜单", "产品名"],
    ["GitHub Trending上榜项目", "GitHub Trending 开源项目", "项目名"],
    ["近期融资产品", "近期融资新秀", "产品名"],
    ["其他值得关注的新产品", "其他值得关注的新产品", "产品名"],
  ];

  let totalShown = 0;
  const htmlParts = [];

  for (const [key, label, nameField] of groups) {
    let list = (productsObj && productsObj[key]) || [];
    list = list.filter(matchesQuery);
    if (state.lookiOnly) {
      list = list.filter((p) => Boolean(p["Looki相关"]));
    }
    if (!list.length) continue;
    totalShown += list.length;

    const cards = list
      .map((p) => {
        const name = escapeHtml(p[nameField] || p["产品名"] || p["项目名"] || "未命名");
        const desc = escapeHtml(p["产品介绍"] || p["项目介绍"] || "");
        const url = escapeHtml(p["链接"] || "#");
        const isLooki = Boolean(p["Looki相关"]);
        const metaParts = [p["融资轮次"], p["融资金额"], p["投资方"]].filter(Boolean);
        const rankPrefix = p["排名"] ? `#${p["排名"]} ` : "";
        return `
          <div class="product-card ${isLooki ? "is-looki" : ""}">
            <div class="product-head">
              <a class="product-name" href="${url}" target="_blank" rel="noopener noreferrer">${rankPrefix}${name} ↗</a>
              ${isLooki ? `<span class="looki-badge">Looki 相关</span>` : ""}
            </div>
            <p class="product-desc">${desc}</p>
            ${metaParts.length ? `<div class="product-meta">${escapeHtml(metaParts.join(" · "))}</div>` : ""}
          </div>`;
      })
      .join("");

    htmlParts.push(`
      <section class="product-group">
        <h3>${escapeHtml(label)} <span class="meta-line">(${list.length})</span></h3>
        <div class="product-grid">${cards}</div>
      </section>`);
  }

  els.feedContainer.innerHTML = htmlParts.length
    ? htmlParts.join("")
    : `<div class="empty-state">当前筛选条件下暂无产品条目。</div>`;
  return totalShown;
}

function render() {
  if (!state.payload) return;
  const { metrics, sections, charts } = state.payload;

  els.metricHardware.textContent = metrics.hardwareCount ?? 0;
  els.metricMemoryAi.textContent = metrics.memoryAiCount ?? 0;
  els.metricOpinions.textContent = metrics.opinionCount ?? 0;
  els.metricProducts.textContent = metrics.productCount ?? 0;

  els.statFiltered.textContent = `${metrics.filteredTotal ?? 0} 条`;
  els.statRelevant.textContent = `${metrics.relevantTotal ?? 0} 条`;

  const insightsList =
    (Array.isArray(sections.insights) && sections.insights.length
      ? sections.insights
      : sections.products && (sections.products["对Looki的启发"] || sections.products["对我们的启发"])
        ? [sections.products["对Looki的启发"] || sections.products["对我们的启发"]]
        : []);
  if (insightsList.length) {
    els.inspirationText.innerHTML = `<ul class="insight-list">${insightsList
      .map((line) => `<li>${escapeHtml(line)}</li>`)
      .join("")}</ul>`;
  } else {
    els.inspirationText.textContent = "暂无启发总结。";
  }

  renderBars(els.tagChart, charts.tags);
  renderBars(els.sourceChart, charts.sources);

  const meta = TAB_META[state.activeTab] || TAB_META.hardware;
  els.sectionHeading.textContent = meta.heading;
  els.lookiOnlyWrap.classList.toggle("hidden", state.activeTab !== "products");

  let shown = 0;
  if (state.activeTab === "products") {
    shown = renderProducts(sections.products);
  } else {
    shown = renderIntelList(sections[state.activeTab]);
  }
  els.sectionMeta.textContent = `${state.selectedDate} · 当前展示 ${shown} 条 · ${meta.subtitle}`;
}

async function init() {
  bindEvents();
  try {
    state.manifest = await fetchJson("./data/manifest.json");
    const dates = state.manifest.dates || [];
    els.dateSelect.innerHTML = dates.map((d) => `<option value="${d}">${d}</option>`).join("");
    if (dates.length) {
      await loadDate(state.manifest.latestDate || dates[0]);
    } else {
      els.dataStatus.textContent = "暂无归档数据";
      els.feedContainer.innerHTML = `<div class="empty-state">请先运行流水线生成首期 Looki 日报。</div>`;
    }
  } catch (err) {
    console.error(err);
    els.dataStatus.textContent = "数据加载失败";
    els.feedContainer.innerHTML = `<div class="empty-state">无法加载 ./data/manifest.json，请确认通过 HTTP 服务预览（如 python3 -m http.server --directory web）。</div>`;
  }
}

init();
