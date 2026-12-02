// Vercel Serverless Function：向前端下发腾讯地图 JS API Key（来自环境变量 TMAP_KEY）。
// 注意：JS API Key 终将出现在浏览器中，务必在腾讯位置服务控制台为该 Key 配置域名白名单。
module.exports = (req, res) => {
  res.setHeader('Content-Type', 'application/json; charset=utf-8');
  res.setHeader('Cache-Control', 'public, max-age=0, s-maxage=3600');
  res.end(JSON.stringify({ tmapKey: process.env.TMAP_KEY || '' }));
};
