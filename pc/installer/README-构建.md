# PRISM v6 源码与构建说明

## 目录
- `app/`：桌面端主程序（Flask + pywebview + `page_multi.html`）
  - `刷课助手.py`：入口；`main.py` 刷课核心；`api/` 学习通接口
  - `page_multi.html`：六页界面（主页/账号/任务/校园/统计/我的）
  - `mapdata.js` / `citypy.json`：中国地图与 4044 城市 + 5923 拼音键
  - `font/`：思源黑体 woff2；`wall/`：壁纸；`avatar.jpg`：头像
  - `PRISM_桌面版.spec`：单文件构建；`PRISM_Setup.spec`：onedir 构建（安装包用）
- `installer/`：安装程序
  - `installer.py`：图形安装向导 + `/S` 静默 + `/DIR=` + `/RUN` + `/uninstall`
  - `installer.spec`：打包 `PRISM_Setup_v6.exe`
  - `test_installer.py`：安装/冒烟/卸载全流程自检

## 构建安装包（Windows）
```bash
# 1) 主程序（onedir）
cd app && python -m PyInstaller --clean --noconfirm PRISM_Setup.spec
# 2) 生成 payload.zip（把 dist/PRISM 整个目录打包，根为 PRISM.exe 与 _internal）
cd ../installer && python -c "import zipfile,os;z=zipfile.ZipFile('payload.zip','w',zipfile.ZIP_DEFLATED,compresslevel=6);[z.write(os.path.join(d,f),os.path.relpath(os.path.join(d,f),'../app/dist/PRISM')) for d,_,fs in os.walk('../app/dist/PRISM') for f in fs];z.close()"
# 3) 打安装包
python -m PyInstaller --clean --noconfirm installer.spec
# 产物：installer/dist/PRISM_Setup_v6.exe
```
单文件版仍可直接构建：`cd app && python -m PyInstaller --clean --noconfirm PRISM_桌面版.spec`

## 安装器行为
- 默认安装到 `%LOCALAPPDATA%\Programs\PRISM`（免管理员），可改路径
- 创建桌面与开始菜单快捷方式；写 HKCU 卸载表（设置 → 应用 可见）
- 卸载：`uninstall.bat` 删除程序文件、快捷方式与注册表项，保留 `%APPDATA%\chaoxing` 用户数据

## v6 修订记录（构建前注意）
- 应用图标：`app/icon.ico` 为安卓女孩 ic_launcher（窗口/任务栏/浏览器标签）；`app/icon_android.ico` 为同源备份
- 界面头像：侧栏品牌、开屏、我的页均用 `app/avatar.jpg`（绵羊图）
- 天气特效：`page_multi.html` 内 `#fx` 多层（sun/cloud/fog/rain/snow/thunder + 风叠加），调试参数 `?fx=`、`?windy=1`、`?noSplash=1`、`?noNotice=1`
- 全局设置：`global.ini` 的 `[ui]` 段由 `/api/ui` 维护；保存参数时不再覆盖该段
