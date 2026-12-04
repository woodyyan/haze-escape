// 按需读取最新数据：服务端直连 data 分支，带随机参数绕过所有中间缓存。
// 为什么需要它：/data/* 是 Vercel rewrite 到 raw.githubusercontent.com，
// 那一层会被 GitHub CDN / 浏览器缓存，导致「重新拉取」拿到旧副本。
// 这里由函数在服务端取数，并且每次都带唯一参数，浏览器与 CDN 都无法命中缓存。
const SRC =
  "https://raw.githubusercontent.com/woodyyan/haze-escape/data/live_data.json";

module.exports = async (req, res) => {
  res.setHeader("Content-Type", "application/json; charset=utf-8");
  res.setHeader("Cache-Control", "no-store, no-cache, must-revalidate, max-age=0");
  res.setHeader("CDN-Cache-Control", "no-store");
  res.setHeader("Vercel-CDN-Cache-Control", "no-store");
  try {
    const r = await fetch(SRC + "?t=" + Date.now() + "-" + Math.random(), {
      cache: "no-store",
      headers: { "Cache-Control": "no-cache", Pragma: "no-cache", "User-Agent": "haze-escape" },
    });
    if (!r.ok) throw new Error("upstream HTTP " + r.status);
    const body = await r.text();
    JSON.parse(body); // 校验是合法 JSON，避免把错误页返回给前端
    res.status(200).end(body);
  } catch (e) {
    res.status(503).end(JSON.stringify({ error: "fetch_failed", message: String(e.message || e) }));
  }
};
