# 🌤️ HazeEscape · 成都雾霾 × 云层实时地图

> 以 **成都地铁 5 号线 · 南湖立交站** 为圆心，实时计算「最近能看到蓝天 / 阳光」的**最短半径**。
> 今天成都大晴天 → 半径 0；雾霾加阴天、要跑到泸州才见太阳 → 半径就是南湖立交站到泸州的距离。

在地图上直观看到：

- **云层**覆盖了哪里：蓝紫色，越深越阴
- **雾霾**覆盖了哪里：按国标 AQI 色阶，轻度橙、中度红、重度深褐红
- **晴空区**在哪里：青色
- 最短「逃离半径」圈，以及更严格的「纯净蓝天」半径圈
- 35 个国控站的实测 PM2.5、多渠道空气质量对比、风云四号 B 卫星云图

---

## 架构

```mermaid
flowchart LR
  subgraph Sources[数据源]
    A[Open-Meteo<br/>云量逐小时场]
    B[CAMS<br/>PM2.5 / AOD 逐小时场]
    C[腾讯天气<br/>35 个国控站实测]
    D[中国天气网 / AQICN]
    E[中央气象台<br/>FY-4B 真彩色云图]
  end
  Sources --> GA[GitHub Actions<br/>每 15 分钟<br/>scripts/live_update.py]
  GA -->|force push 单提交| DB[(data 分支<br/>live_data.json<br/>sat_latest.jpg)]
  DB -->|Vercel rewrite /data/*| V[Vercel 静态站<br/>index.html]
  K[Vercel 环境变量 TMAP_KEY] --> API["/api/config"] --> V
  V --> U[浏览器<br/>每 5 分钟拉取]
```

- **计算全部在后端完成**：页面只负责渲染算好的数据。
- **数据单独放在 `data` 分支**，每次更新都覆盖成一个提交：`main` 的提交历史不会被数据刷屏，Vercel 也不用为数据更新反复部署。
- **Key 不进仓库**：腾讯地图 Key 通过 Vercel 环境变量下发。
- **没有构建步骤**：Vercel 直接托管静态文件，部署不依赖任何构建命令或输出目录。
- **没有 Key 也能用**：不配置 `TMAP_KEY` 时部署照样成功，左侧实时数据照常显示，只有地图区域显示「地图暂不可用」。

## 目录结构

```
.
├── index.html                    # 前端单页（腾讯地图 GL JS）
├── config.local.example.js       # 本地开发 Key 配置示例
├── api/
│   └── config.js                 # Vercel Function：下发 TMAP_KEY
├── scripts/
│   ├── live_update.py            # 数据管线：抓取 + 校准 + 半径计算
│   └── requirements-pipeline.txt   # 管线依赖（故意不叫 requirements.txt，避免 Vercel 识别为 Python 应用）
├── .vercelignore                 # 部署时排除 Python 管线和本地数据
├── .github/workflows/
│   └── update-data.yml           # 每 15 分钟运行数据管线，推送到 data 分支
├── vercel.json                   # 部署配置：无构建步骤、/data/* 反向代理
└── README.md
```

## 部署到 Vercel

### 1. 申请腾讯地图 Key（可选，不配置就没有地图）

1. 登录 [腾讯位置服务控制台](https://lbs.qq.com/dev/console/application/mine)，进入「应用管理 → 我的应用」，创建应用并添加 Key。
2. 启用产品选 **WebServiceAPI**。这个页面要用逆地址解析和行政区划服务。
3. 在 Key 的 **域名白名单** 里填上你的站点域名，例如 `haze-escape.vercel.app`、你的自定义域名，本地调试再加 `localhost`、`127.0.0.1`。

> ⚠️ JS API 的 Key 一定会出现在浏览器里，**不加域名白名单就会被别人盗用**。

### 2. 导入项目

1. 在 [Vercel](https://vercel.com/new) 选择 **Import Git Repository**，然后选中本仓库。
2. 控制台的设置都不用改。`vercel.json` 已经固定为纯静态托管：`framework: null`（即 Other），安装命令、构建命令、输出目录都设为空，会覆盖控制台里自动识别出的设置（包括 Python）。
3. 在 **Environment Variables** 里添加：

   | 名称 | 值 |
   |---|---|
   | `TMAP_KEY` | 第 1 步申请的腾讯地图 Key（可选） |

   不填也能部署成功。之后补填或修改 Key 不用重新部署，最多 5 分钟生效。

4. 点击 Deploy。

### 3. 确认数据任务在运行

- 推送到 `main` 后，**Actions → Update haze data** 会自动跑第一次。之后每小时 :03 / :18 / :33 / :48 定时运行（GitHub 定时任务实测常延迟 5–20 分钟），也可以手动点 *Run workflow* 立即跑一次。
- 第一次运行要抓整张网格，Open-Meteo 有限流，大约需要 10 分钟。之后的运行一般 1 分钟以内。
- 运行成功后，仓库会多出一个 `data` 分支，网站通过 `/data/live_data.json` 读取。

> 如果你 fork 了本仓库，请把 `vercel.json` 里 rewrite 目标中的 `woodyyan/haze-escape` 改成你自己的仓库。

### 中国大陆访问

`*.vercel.app` 在中国大陆经常无法访问。建议在 Vercel 绑定**自定义域名**，并把这个域名加进腾讯地图 Key 的白名单。

## 本地开发

```bash
# 1) 生成一次数据到 ./data/（首次约 10 分钟，之后复用网格缓存）
pip install -r scripts/requirements-pipeline.txt
python3 scripts/live_update.py
#    或常驻运行，每小时 :10 / :40 自动更新（仅本地调试用）
python3 scripts/live_update.py --loop

# 2) 配置本地 Key
cp config.local.example.js config.local.js   # 填入你的 Key（可选）

# 3) 启动静态服务器
python3 -m http.server 8000
# 打开 http://localhost:8000
```

> 也可以用 `vercel dev` 在本地调试：它会读取 `.env` 里的 `TMAP_KEY`，同时运行 `/api/config`。

## 数据源与刷新频率

| 数据源 | 类型 | 原始更新频率 | 用途 |
|---|---|---|---|
| 国控站（中国环境监测总站），经**腾讯天气**转发 | 实测 | 每小时一次，整点后约 30–70 分钟发布 | 35 个站点（成都 20 个区县 + 周边 15 个市州）的 PM2.5，用来校准模型 |
| 中国天气网 | 实测转发 | 每小时一次 | 多渠道对比 |
| AQICN | 实测转发（美标） | 每小时一次，常滞后几个小时 | 多渠道对比 |
| CAMS（哥白尼大气监测） | 数值模型 | 每天起报 2 次，每小时一个预报值 | PM2.5 / AOD 空间分布 |
| Open-Meteo | 数值模型 | 每小时一个预报值 | 云量空间分布 |
| 风云四号 B（中央气象台 / 国家卫星气象中心） | 卫星 | 每 15 分钟 | 真彩色云图 |

雾霾实测最快就是每小时一次，所以数据任务每 15 分钟检查一次：新数据发布后通常 30 分钟内上图。

刷新分三层，互不替代：

| 层 | 频率 | 说明 |
|---|---|---|
| 数据源 | 每小时（国控站整点后 30–70 分钟发布） | 上游发布节奏，改不了 |
| 数据任务（GitHub Actions） | 每 15 分钟检查，有新时次才产出 | 写进 `data` 分支 |
| 页面 | 每 5 分钟拉一次 `/data/live_data.json` | 页面上的「重新拉取」按钮只做这一步 |

「重新拉取」不会触发数据任务，只重新读取线上那份 JSON；数据任务还没跑完时，按钮拉到的还是旧数据，页面底部会提示。

### 网页上「立即更新」（可选）

页面顶部的 **立即更新** 按钮会调用 `/api/refresh`，通过 GitHub `repository_dispatch` 立刻跑一次数据任务，约 1 分钟出结果，完成后页面自动刷新。

要启用它，加一个环境变量：

| 名称 | 值 |
|---|---|
| `GH_DISPATCH_TOKEN` | GitHub 细粒度 PAT，范围选本仓库，权限 `Contents: Read` + `Actions: Read and write` |

不配置也能正常使用，点按钮会提示改到 Actions 页面手动运行。

### 数据为什么偶尔不更新

GitHub 的 `schedule` 定时任务在高峰时段经常延迟十几分钟甚至跳过几次，这是平台行为，不是工作流写错。所以：

- 页面会显示「数据时次 + 生成于多久前」，超过 90 分钟标红；
- 想立刻要最新数据，用 **立即更新** 按钮或 Actions 页面的 *Run workflow*。

## 计算方法

1. **网格**：27–33.5°N、101–108°E，0.25° 网格，共 783 个点，取当前整点的值；显示时插值到 0.125°。
2. **雾霾校准**：CAMS 模型和实测常有 ±50% 的偏差。用每个实测站的「实测值 ÷ 同时次模型值」，按距离远近（取对数后反距离加权）推算每个格子的校准系数，离站点很远的格子取中位数。
3. **晴空判据**：总云量 ≤ 30%，且校准后的 PM2.5 < 75 μg/m³（国标轻度污染的起点）。
4. **半径**：南湖立交站到最近一个满足判据的点的大圆距离。先按 0.02° 粗搜，再按 0.004° 精搜。站点本身就满足时，半径为 0。
5. **严格口径**：在上面的判据之外，再要求气溶胶光学厚度 AOD < 0.6，也就是天空不发白。
6. **夜间**：判据不变，含义变成「无云无霾的晴朗夜空」。
7. **坐标**：数据用 WGS-84，上图前转换成 GCJ-02，和腾讯地图对齐。

## 部署排错

| 报错 | 原因 | 处理 |
|---|---|---|
| **部署成功但访问 404**，项目名形如 `haze-escape-scripts-xxxx` | 导入时 Vercel 把 `scripts/` 识别成了一个 Python 子项目，**Root Directory 被设成了 `scripts`**。网站只发布这个目录，而里面的文件又被 `.vercelignore` 排除了，结果是空站点 | 到 Project Settings → Build & Deployment，把 **Root Directory 清空（即仓库根目录 `./`）**，Framework Preset 选 **Other**，保存后 Redeploy；也可以删掉这个项目重新导入，导入时 Root Directory 选 `./` |
| `PYTHON_ENTRYPOINT_NOT_FOUND` | Vercel 发现仓库里有 `.py` 和 `requirements.txt`，把项目当成了 Python 应用 | 已在 `vercel.json` 里设 `framework: null`，并用 `.vercelignore` 排除 `scripts/`。如果仍然报错，到 Project Settings → Build & Deployment 把 Framework Preset 改成 **Other** 再重新部署 |
| `ENOENT ... public/config.js` / `STATIC_BUILD_NO_OUT_DIR` | 旧版本设了构建命令和 `public` 输出目录，Vercel 平台构建时在工作目录里找不到 `public/` | 已经去掉构建命令和输出目录，页面文件放在仓库根目录，由 Vercel 直接托管 |
| 地图区域显示「地图暂不可用」 | 没设置 `TMAP_KEY`，或 Key 无效、域名不在白名单里 | 设置或修正 Key，最多 5 分钟生效 |
| 页面提示「数据加载失败」 | `data` 分支还没生成 | 到 Actions 页面手动运行 *Update haze data* |

## 局限

- 模型网格约 25 km，晴空边界的不确定度大约 ±15 km。
- 云量来自模型预报，不是卫星反演，个别时次可能和卫星图对不上。
- 第三方数据接口没有官方 SLA。接口改版或限流时，页面会显示数据过期提示。
- GitHub 规定：公开仓库连续 60 天没有活动，定时工作流会被自动停用，到时在 Actions 页面重新启用即可。

## 合规与声明

- 地图服务使用**腾讯位置服务**，符合国内地图合规要求。
- 卫星云图版权归中央气象台 / 国家卫星气象中心；空气质量数据版权归各发布方。本项目仅供个人学习和非商业展示，**结果不能作为出行、健康或气象决策的依据**。
