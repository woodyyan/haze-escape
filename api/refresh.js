// 手动触发一次数据任务（GitHub repository_dispatch），用于不想等定时任务时立即更新。
// 需要环境变量 GH_DISPATCH_TOKEN：GitHub 细粒度 PAT，权限只需 Contents: Read + Actions: Read&Write（或经典 PAT 的 repo 权限）。
// 未配置时返回 501，前端会提示改用 Actions 页面手动运行。
const OWNER = "woodyyan";
const REPO = "haze-escape";

module.exports = async (req, res) => {
  res.setHeader("Content-Type", "application/json; charset=utf-8");
  res.setHeader("Cache-Control", "no-store");
  const token = process.env.GH_DISPATCH_TOKEN;
  if (!token) {
    return res.status(501).end(JSON.stringify({
      ok: false, error: "no_token",
      message: "未配置 GH_DISPATCH_TOKEN，无法从网页触发数据任务；请到 GitHub Actions 页面手动 Run workflow。",
    }));
  }
  try {
    const r = await fetch(`https://api.github.com/repos/${OWNER}/${REPO}/dispatches`, {
      method: "POST",
      headers: {
        Authorization: "Bearer " + token,
        Accept: "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "haze-escape",
        "Content-Type": "application/json",
      },
      body: JSON.stringify({ event_type: "refresh-data" }),
    });
    if (!r.ok) throw new Error("GitHub " + r.status + " " + (await r.text()).slice(0, 200));
    res.status(202).end(JSON.stringify({ ok: true }));
  } catch (e) {
    res.status(502).end(JSON.stringify({ ok: false, error: "dispatch_failed", message: String(e.message || e) }));
  }
};
