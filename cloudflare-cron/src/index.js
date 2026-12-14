/**
 * Looki Daily AI News - Cloudflare Workers Exact-Time Cron Trigger
 *
 * 每天 UTC 01:47:00（北京时间 09:47:00）精确触发 GitHub Actions daily_news.yml，
 * 绕过 GitHub Actions 免费队列 schedule 延迟，并带上 skip_if_exists=true 防止当日重复写入飞书。
 *
 * 所需 Encrypted Secret：
 *   - GITHUB_PAT : GitHub Fine-Grained PAT（仅需 RyanLiangwh/ai-news-looki 仓库的 Actions: Read and write 权限）
 */

async function triggerGitHubWorkflow(env, reason) {
  const owner = env.GITHUB_OWNER || "RyanLiangwh";
  const repo = env.GITHUB_REPO || "ai-news-looki";
  const workflow = env.WORKFLOW_FILE || "daily_news.yml";
  const ref = env.GITHUB_REF || "main";

  if (!env.GITHUB_PAT) {
    throw new Error("Missing required Worker secret: GITHUB_PAT");
  }

  const url = `https://api.github.com/repos/${owner}/${repo}/actions/workflows/${workflow}/dispatches`;
  const payload = {
    ref,
    inputs: {
      disable_feishu: "false",
      skip_if_exists: "true",
    },
  };

  let lastStatus = 0;
  let lastBody = "";
  const retryDelaysMs = [3000, 8000];

  for (let attempt = 0; attempt <= retryDelaysMs.length; attempt++) {
    const resp = await fetch(url, {
      method: "POST",
      headers: {
        Authorization: `Bearer ${env.GITHUB_PAT}`,
        Accept: "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "looki-daily-news-cron/1.0",
        "Content-Type": "application/json",
      },
      body: JSON.stringify(payload),
    });

    lastStatus = resp.status;
    if (resp.status === 204 || resp.ok) {
      console.log(`[OK] Dispatched ${owner}/${repo}/${workflow} (${reason}) -> HTTP ${resp.status}`);
      return { ok: true, status: resp.status, reason };
    }

    lastBody = await resp.text();
    console.error(`[WARN] Attempt ${attempt + 1} failed: HTTP ${resp.status} ${lastBody}`);

    if (resp.status >= 500 && attempt < retryDelaysMs.length) {
      await new Promise((r) => setTimeout(r, retryDelaysMs[attempt]));
      continue;
    }
    break;
  }

  throw new Error(`GitHub dispatch failed: HTTP ${lastStatus} ${lastBody}`);
}

export default {
  async scheduled(controller, env, ctx) {
    const scheduledIso = new Date(controller.scheduledTime).toISOString();
    ctx.waitUntil(
      triggerGitHubWorkflow(env, `cron:${controller.cron}@${scheduledIso}`)
    );
  },

  async fetch(request, env) {
    const url = new URL(request.url);
    if (url.pathname === "/trigger" && request.method === "POST") {
      if (!env.TRIGGER_SECRET) {
        return Response.json({ ok: false, error: "Manual HTTP trigger disabled" }, { status: 403 });
      }
      const auth = request.headers.get("Authorization") || "";
      if (auth !== `Bearer ${env.TRIGGER_SECRET}`) {
        return Response.json({ ok: false, error: "Unauthorized" }, { status: 401 });
      }
      const result = await triggerGitHubWorkflow(env, "manual-http");
      return Response.json(result, { status: 200 });
    }

    return Response.json({
      ok: true,
      worker: "looki-daily-news-cron",
      cron_utc: "47 1 * * *",
      cron_cst: "09:47:00 Asia/Shanghai",
      target: `${env.GITHUB_OWNER || "RyanLiangwh"}/${env.GITHUB_REPO || "ai-news-looki"}/${env.WORKFLOW_FILE || "daily_news.yml"}`,
    });
  },
};
