# -*- coding: utf-8 -*-
"""PRISM 安装程序（自研，无需外部打包工具）

用法：
    PRISM_Setup_v6.exe                 图形安装向导
    PRISM_Setup_v6.exe /S              静默安装（默认装到 %LOCALAPPDATA%\\Programs\\PRISM）
    PRISM_Setup_v6.exe /S /DIR=D:\\apps\\PRISM
    PRISM_Setup_v6.exe /S /RUN         静默安装后立即启动
    PRISM_Setup_v6.exe /uninstall      卸载（删除程序文件、快捷方式与注册表项，保留用户数据）

安装内容：解压内置 payload.zip 到目标目录、写 uninstall.bat、创建桌面与开始菜单快捷方式、
向 HKCU 卸载表登记（设置 → 应用 里可直接卸载）。
"""
import os
import subprocess
import sys
import winreg
import zipfile

APP_NAME = "PRISM"
APP_DISPLAY = "PRISM 多账号刷课助手"
APP_VER = "6"
DIR_NAME = "PRISM"
PUBLISHER = "PRISM"
UNINST_KEY = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\PRISM"
CREATE_NO_WINDOW = 0x08000000

UNINST_BAT = """@echo off
chcp 936 >nul
cd /d "%TEMP%"
echo 正在卸载 PRISM ...
taskkill /f /im PRISM.exe >nul 2>&1
reg delete "HKCU\\Software\\Microsoft\\Windows\\CurrentVersion\\Uninstall\\PRISM" /f >nul 2>&1
del "%USERPROFILE%\\Desktop\\PRISM.lnk" >nul 2>&1
del "%APPDATA%\\Microsoft\\Windows\\Start Menu\\Programs\\PRISM.lnk" >nul 2>&1
echo 快捷方式与卸载项已移除，正在删除程序文件 ...
start "" cmd /c "timeout /t 2 >nul & rmdir /s /q "{APP_DIR}""
exit /b 0
"""


def res(name):
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base, name)


def default_dir():
    root = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
    return os.path.join(root, "Programs", DIR_NAME)


def desktop_lnk():
    return os.path.join(os.path.expanduser("~"), "Desktop", APP_NAME + ".lnk")


def startmenu_lnk():
    base = os.environ.get("APPDATA") or os.path.expanduser("~")
    return os.path.join(base, "Microsoft", "Windows", "Start Menu", "Programs", APP_NAME + ".lnk")


def parse_args(argv):
    opt = {"silent": False, "dir": default_dir(), "run": False, "uninstall": False}
    for a in argv:
        la = a.lower().strip()
        if la in ("/s", "/silent", "-s", "/verysilent"):
            opt["silent"] = True
        elif la.startswith("/dir="):
            opt["dir"] = a.split("=", 1)[1].strip().strip('"')
        elif la in ("/run", "/launch"):
            opt["run"] = True
        elif la in ("/uninstall", "/u"):
            opt["uninstall"] = True
    return opt


def make_shortcut(lnk, exe):
    ps = (
        '$ws=New-Object -ComObject WScript.Shell;'
        '$s=$ws.CreateShortcut("%s");'
        '$s.TargetPath="%s";$s.WorkingDirectory="%s";$s.IconLocation="%s";'
        '$s.Description="PRISM 多账号刷课助手";$s.Save()'
    ) % (lnk, exe, os.path.dirname(exe), exe)
    subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", ps],
                   capture_output=True, creationflags=CREATE_NO_WINDOW)


def register_uninstall(target):
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, UNINST_KEY) as k:
        winreg.SetValueEx(k, "DisplayName", 0, winreg.REG_SZ, APP_DISPLAY)
        winreg.SetValueEx(k, "DisplayVersion", 0, winreg.REG_SZ, APP_VER)
        winreg.SetValueEx(k, "Publisher", 0, winreg.REG_SZ, PUBLISHER)
        winreg.SetValueEx(k, "DisplayIcon", 0, winreg.REG_SZ, os.path.join(target, "PRISM.exe"))
        winreg.SetValueEx(k, "InstallLocation", 0, winreg.REG_SZ, target)
        winreg.SetValueEx(k, "UninstallString", 0, winreg.REG_SZ, '"%s"' % os.path.join(target, "uninstall.bat"))
        winreg.SetValueEx(k, "QuietUninstallString", 0, winreg.REG_SZ, '"%s"' % os.path.join(target, "uninstall.bat"))
        winreg.SetValueEx(k, "NoModify", 0, winreg.REG_DWORD, 1)
        winreg.SetValueEx(k, "NoRepair", 0, winreg.REG_DWORD, 1)


def install(target, on_progress=None, on_status=None):
    """解压内置 payload 到 target；返回 (exe 路径, 文件数)"""
    os.makedirs(target, exist_ok=True)
    with zipfile.ZipFile(res("payload.zip")) as z:
        items = z.infolist()
        total = len(items) or 1
        for i, info in enumerate(items, 1):
            z.extract(info, target)
            if on_status and i % 20 == 0:
                on_status("正在写入 %s" % os.path.basename(info.filename))
            if on_progress and i % 20 == 0:
                on_progress(i / total)
    exe = os.path.join(target, "PRISM.exe")
    bat = os.path.join(target, "uninstall.bat")
    with open(bat, "w", encoding="gbk", errors="ignore") as f:
        f.write(UNINST_BAT.replace("{APP_DIR}", target))
    make_shortcut(desktop_lnk(), exe)
    make_shortcut(startmenu_lnk(), exe)
    register_uninstall(target)
    if on_progress:
        on_progress(1.0)
    return exe, len(items)


def uninstall(quiet=True):
    """删除快捷方式、卸载注册表项并移除程序目录（用户数据保留）"""
    target = default_dir()
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, UNINST_KEY) as k:
            target = winreg.QueryValueEx(k, "InstallLocation")[0] or target
    except OSError:
        pass
    try:
        winreg.DeleteKey(winreg.HKEY_CURRENT_USER, UNINST_KEY)
    except OSError:
        pass
    for lnk in (desktop_lnk(), startmenu_lnk()):
        try:
            os.remove(lnk)
        except OSError:
            pass
    bat = os.path.join(target, "uninstall.bat")
    if os.path.isfile(bat):
        subprocess.Popen(["cmd", "/c", bat], creationflags=CREATE_NO_WINDOW)
    else:
        subprocess.Popen(["cmd", "/c", 'timeout /t 2 >nul & rmdir /s /q "%s"' % target],
                         creationflags=CREATE_NO_WINDOW)
    return target


def run_gui(opt):
    import tkinter as tk
    from tkinter import filedialog, messagebox, ttk

    PURPLE = "#7c3aed"
    BG = "#f7f4ff"
    INK = "#2a1b4d"

    win = tk.Tk()
    win.title("PRISM 安装程序")
    win.configure(bg=BG)
    win.geometry("560x400")
    win.resizable(False, False)
    try:
        win.iconbitmap(res("icon.ico"))
    except Exception:
        pass

    head = tk.Canvas(win, width=560, height=96, bg=PURPLE, highlightthickness=0)
    head.pack(fill="x")
    head.create_text(24, 34, anchor="w", text="PRISM", fill="#ffffff", font=("Microsoft YaHei UI", 22, "bold"))
    head.create_text(24, 66, anchor="w", text="多账号托管 · 液态玻璃 · 版本 6",
                     fill="#e9e0ff", font=("Microsoft YaHei UI", 10))

    body = tk.Frame(win, bg=BG)
    body.pack(fill="both", expand=True, padx=24, pady=16)

    tk.Label(body, text="安装位置", bg=BG, fg=INK, font=("Microsoft YaHei UI", 10, "bold")).pack(anchor="w")
    row = tk.Frame(body, bg=BG)
    row.pack(fill="x", pady=6)
    path_var = tk.StringVar(value=opt["dir"])
    entry = tk.Entry(row, textvariable=path_var, font=("Microsoft YaHei UI", 9),
                     bg="#ffffff", fg=INK, relief="solid", bd=1)
    entry.pack(side="left", fill="x", expand=True, ipady=4)

    def browse():
        d = filedialog.askdirectory(initialdir=os.path.dirname(path_var.get()) or os.path.expanduser("~"))
        if d:
            path_var.set(os.path.join(d, DIR_NAME))

    tk.Button(row, text="浏览…", command=browse, font=("Microsoft YaHei UI", 9),
              bg="#ffffff", fg=INK, relief="solid", bd=1, padx=10).pack(side="left", padx=(8, 0))

    tk.Label(body, text="安装内容：PRISM 主程序、界面资源、字体与壁纸；同时创建桌面与开始菜单快捷方式，"
                        "并在「设置 → 应用」登记卸载项。",
             bg=BG, fg="#6b6285", font=("Microsoft YaHei UI", 9), wraplength=500, justify="left").pack(
        anchor="w", pady=(4, 10))

    bar = ttk.Progressbar(body, length=500, mode="determinate")
    bar.pack(fill="x", pady=(4, 6))
    status_var = tk.StringVar(value="准备就绪")
    tk.Label(body, textvariable=status_var, bg=BG, fg="#8e87a6", font=("Microsoft YaHei UI", 8)).pack(anchor="w")

    run_var = tk.BooleanVar(value=True)
    tk.Checkbutton(body, text="安装完成后立即启动 PRISM", variable=run_var, bg=BG, fg=INK,
                   activebackground=BG, font=("Microsoft YaHei UI", 9), selectcolor="#ffffff").pack(
        anchor="w", pady=(10, 0))

    foot = tk.Frame(win, bg=BG)
    foot.pack(fill="x", padx=24, pady=(0, 16))

    def do_install():
        target = path_var.get().strip().strip('"') or default_dir()
        if not target:
            messagebox.showwarning("PRISM", "请选择安装位置")
            return
        btn.config(state="disabled")
        status_var.set("开始安装…")

        def prog(v):
            bar["value"] = int(v * 100)
            win.update_idletasks()

        def stat(t):
            status_var.set(t)
            win.update_idletasks()

        try:
            exe, n = install(target, prog, stat)
        except Exception as e:
            messagebox.showerror("PRISM", "安装失败：%s" % e)
            btn.config(state="normal")
            return
        status_var.set("安装完成，共 %d 个文件" % n)
        if run_var.get():
            try:
                subprocess.Popen([exe], cwd=target)
            except Exception:
                pass
        messagebox.showinfo("PRISM", "PRISM 已安装到：\n%s\n\n桌面与开始菜单已创建快捷方式。" % target)
        win.destroy()

    btn = tk.Button(foot, text="开始安装", command=do_install, font=("Microsoft YaHei UI", 10, "bold"),
                    bg=PURPLE, fg="#ffffff", activebackground="#6d28d9", activeforeground="#ffffff",
                    relief="flat", padx=26, pady=8, cursor="hand2")
    btn.pack(side="right")

    def do_uninstall():
        if messagebox.askyesno("PRISM", "确定要卸载 PRISM 吗？\n（账号与题库等用户数据会保留）"):
            t = uninstall()
            messagebox.showinfo("PRISM", "已开始卸载，程序文件将被删除。\n用户数据保留在 %%APPDATA%%\\chaoxing\n（%s）" % t)
            win.destroy()

    tk.Button(foot, text="卸载", command=do_uninstall, font=("Microsoft YaHei UI", 9),
              bg="#ffffff", fg=INK, relief="solid", bd=1, padx=14, pady=6).pack(side="left")

    win.mainloop()


def main():
    opt = parse_args(sys.argv[1:])
    if opt["uninstall"]:
        uninstall()
        return 0
    if opt["silent"]:
        exe, n = install(opt["dir"])
        if opt["run"]:
            subprocess.Popen([exe], cwd=opt["dir"])
        return 0
    run_gui(opt)
    return 0


if __name__ == "__main__":
    sys.exit(main())