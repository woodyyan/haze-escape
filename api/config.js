// Vercel Function：向前端下发腾讯地图 JS API Key（来自环境变量 TMAP_KEY）。
// 不依赖构建步骤：修改环境变量后无需重新构建即可生效（缓存最长 5 分钟）。
// 注意：JS API Key 终将出现在浏览器中，务必在腾讯位置服务控制台为该 Key 配置域名白名单。
module.exports = (req, res) => {
  res.setHeader('Content-Type', 'application/json; charset=utf-8');
  res.setHeader('Cache-Control', 'public, max-age=0, s-maxage=300');
  res.end(JSON.stringify({ tmapKey: process.env.TMAP_KEY || '' }));
};
