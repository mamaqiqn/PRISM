# PRISM

**学习通课程自动化管理工具 · Windows 桌面端安装程序 + Android 端源码**

PRISM 是一个本地运行的学习通（超星）课程任务管理工具：多账号并存、课程任务队列、断点续跑、学习统计与校园小工具，界面采用液态玻璃（Liquid Glass）风格，内置全国城市天气与动态中国地图。全部数据保存在本机，不上传任何第三方服务器。

> 本项目仅用于**个人学习辅助与技术研究**，请遵守所在学校规定与平台用户协议。详见文末免责声明。

---

## 界面预览

| 主页 | 我的 |
| --- | --- |
| ![](docs/screenshots/01-home.jpg) | ![](docs/screenshots/02-mine.jpg) |

| 天气特效 | 天气地图 | 使用公告 |
| --- | --- | --- |
| ![](docs/screenshots/03-weather-fx.jpg) | ![](docs/screenshots/04-weather-map.jpg) | ![](docs/screenshots/05-notice.jpg) |

---

## 功能

### Windows 桌面端（可安装程序）

- **多账号管理**：独立 Cookie 与任务状态，账号切换不影响在跑任务
- **课程任务自动化**：章节视频 / 文档 / 测验按课程排队执行，支持进度记录与**断点续跑**（`resume.json`），长时间任务不会被硬性超时中断
- **任务队列与定时排队**：可指定执行时间段，避免与上课、考试冲突
- **学习统计**：课程进度、任务完成量、活跃时长汇总
- **校园工具**：绩点计算、番茄钟、记账、文献引用生成、期末速成、题库合并重扫
- **天气**：全国 4044 个城市与区县（支持全称 / 简称 / 拼音 / 英文），IP 自动定位，7 类 Canvas 粒子特效（晴 / 阴 / 雾 / 雨 / 雪 / 雷 / 风），动态中国地图光点飞行
- **界面**：液态玻璃质感、紫色液体流动导航、开屏动画、浅色 / 深色主题、模糊与透明度可调
- **使用公告**：首次启动自动弹出，含速查、教程、合规说明与参考地址
- **自检与运维**：一键环境自检、程序内卸载（保留个人数据）
- **不含取件功能**

### Android 端（本仓库提供源码）

- 六个页面：主页 / 账号 / 任务 / 校园 / 统计 / 我的
- 与桌面端同源的功能接口：天气、缓存、作业中心、自检、统计、课表、门禁关注、支持二维码
- 导入课表、期末速成、题库合并重扫、定时排队、天气特效
- 绩点 / 番茄钟 / 记账 / 文献引用、成就系统、木鱼、今日一句、公告与教程

---

## 下载

到 [Releases](../../releases) 获取：

| 文件 | 大小 | 说明 |
| --- | --- | --- |
| `PRISM_Setup_v6.exe` | 71.5 MB | Windows 安装程序（免管理员，装到 `%LOCALAPPDATA%\Programs\PRISM`） |
| `PRISM_pc_source.zip` | 29.2 MB | Windows 端完整源码（含字体、背景图、资源） |
| `PRISM_android_source.zip` | 3.6 MB | Android 端完整 Gradle 工程 |

> Android 端仓库内为源码，需自行用 Android Studio 构建（见下文）。

---

## 快速开始

### Windows 安装

1. 下载 `PRISM_Setup_v6.exe`，双击运行
2. 默认安装路径 `%LOCALAPPDATA%\Programs\PRISM`，可改目录
3. 安装完成自动创建桌面与开始菜单快捷方式，首次启动弹出使用公告
4. 静默安装：`PRISM_Setup_v6.exe /S /DIR="D:\PRISM" /RUN`
5. 卸载：程序内「我的 → 卸载此程序」，或使用安装目录下 `uninstall.bat`（会保留 `%APPDATA%\chaoxing` 下的个人数据）

### 从源码运行（Windows 端）

```bash
python -m pip install -r pc/app/requirements.txt   # 若无 requirements.txt，按下方依赖手装
python pc/app/main.py
```

依赖：`pywebview`、`requests`、`beautifulsoup4`、`lxml`、`pycryptodome`、`pyinstaller`（打包用）

打包为安装程序：

```bash
cd pc/app && python -m PyInstaller --clean --noconfirm PRISM_Setup.spec
cd ../installer && python -m PyInstaller --clean --noconfirm installer.spec
```

### 从源码构建 Android 端

```bash
cd android
./gradlew assembleRelease     # 需本地安装 Android SDK 与 JDK 17
```

---

## 自动构建

仓库内置 `.github/workflows/build-release.yml`，推送或手动触发即会在 `windows-latest` 上完成：

1. 安装依赖（`pywebview` / `flask` / `pyinstaller` 等）
2. 从 [adobe-fonts/source-han-sans](https://github.com/adobe-fonts/source-han-sans) 官方 release 包取出原版思源黑体 OTF，用 fontTools 转 woff2
3. PyInstaller onedir 构建 → 打 `payload.zip` → 构建安装程序 → 打包两个源码 zip
4. **冒烟测试**：在 runner 上真实启动程序，轮询 `127.0.0.1:8899` 首页返回 200 才允许发布
5. 通过后才挂到 Release `v6.0.0`（构建失败不会覆盖已发布资产）

本地构建等价命令（在仓库根目录）：

```bash
python scripts/prepare_assets.py
cd pc/app && python -m PyInstaller --clean --noconfirm PRISM_Setup.spec && cd ../..
python scripts/report_dist.py
python scripts/pack_payload.py
cd pc/installer && python -m PyInstaller --clean --noconfirm installer.spec && cd ../..
python scripts/pack_sources.py
```

---

## 项目结构

```
PRISM/
├─ pc/
│  ├─ app/                    # Windows 端：Python 后端 + WebView 前端
│  │  ├─ main.py              # 入口、内嵌 HTTP 服务（默认 8899）、各 API
│  │  ├─ fx_engine.js         # Canvas 天气粒子引擎
│  │  ├─ citypy.json          # 城市中英映射
│  │  ├─ PRISM_Setup.spec     # 打包配置（onedir）
│  │  └─ ...
│  └─ installer/              # 安装程序（tkinter 向导 + uninstall.bat）
├─ android/                   # Android 端完整源码（Gradle 工程）
│  ├─ app/src/main/           # Activity / 页面 / 资源
│  ├─ build.gradle
│  └─ ...
├─ docs/screenshots/          # 截图
├─ LICENSE                    # GPL-3.0
└─ README.md
```

---

## 技术栈

- **桌面端**：Python 3.13 + pywebview（WebView2）+ 内嵌 HTTP 服务，前端为原生 HTML/CSS/JS，无框架；Canvas 绘制天气粒子，SVG + CSS 变量实现液态玻璃与地图
- **Android 端**：Java/Kotlin + Gradle，原生页面与 WebView 混合
- **数据**：本地 `%APPDATA%\chaoxing`（`global.ini`、`resume.json`、`stats.json`、`shared_cache.json`），不联网上传

---

## 参考与致谢

本项目在实现过程中参考了以下开源项目与公开数据服务，在此致谢：

| 项目 / 服务 | 用途 | 许可证 / 说明 |
| --- | --- | --- |
| [Samueli924/chaoxing](https://github.com/Samueli924/chaoxing) | 课程任务处理逻辑参考 | GPL-3.0 |
| [WHU-GPA-helperX/bettercanvas](https://github.com/WHU-GPA-helperX/bettercanvas) | 绩点计算思路参考 | 见原仓库 |
| [pomotroid](https://github.com/Splode/pomotroid) | 番茄钟交互参考 | MIT |
| [marinara](https://github.com/royscheur/marinara) | 番茄钟交互参考 | MIT |
| [ExpenseOwl](https://github.com/tanujnotes/ExpenseOwl) | 记账界面参考 | MIT |
| [MyExpenses](https://github.com/mt buzzing/MyExpenses) | 记账数据结构参考 | GPL-3.0 |
| [Citation-Generator](https://github.com/Manan-Soni/Citation-Generator) | 文献引用格式参考 | MIT |
| [bibify](https://github.com/bibify/bibify) | 文献引用格式参考 | MIT |
| [wttr.in](https://wttr.in) | 天气实况与预报 | 公共 HTTP 服务 |
| [Open-Meteo](https://open-meteo.com) | 天气备选数据源 | CC BY 4.0 |
| [myip.ipip.net](https://myip.ipip.net) / [ip-api.com](http://ip-api.com) | IP 定位 | 公共 HTTP 服务 |
| [DataV.GeoAtlas](https://datav.aliyun.com/portal/school/atlas/area_selector) | 中国地图轮廓 GeoJSON | 阿里云公开数据集 |
| 城市坐标数据集 | 全国 4044 城市 / 区县坐标 | 由公开行政区划数据整理 |
| [思源黑体 Source Han Sans](https://github.com/adobe-fonts/source-han-sans) | 界面字体 | SIL OFL 1.1 |

界面与产品形态为本项目自行设计实现。

---

## 免责声明

1. 本项目为**技术学习与个人效率工具**，不提供任何学习通账号，不代刷、不售卖、不承诺成绩。
2. 使用者应遵守所在学校的教学管理规定与平台用户协议；因使用本项目产生的任何后果由使用者自行承担。
3. 本项目不绕过任何付费内容与平台鉴权，仅对使用者本人已选课程做本地进度记录与任务调度。
4. 作者不对第三方平台的接口变更、账号风控负责；如平台条款不允许自动化操作，请停止使用。

---

## 许可证

本项目基于 **GNU General Public License v3.0** 发布，全文见 [LICENSE](LICENSE)。

因参考了同样以 GPL-3.0 发布的 [Samueli924/chaoxing](https://github.com/Samueli924/chaoxing)，依据 GPL 的传染性要求，本项目同样以 GPL-3.0 开源；二次分发请保留同样的许可证与出处说明。

---

## 联系

- 抖音：`zygisk`
- 迅雷：`老羊的任意门`