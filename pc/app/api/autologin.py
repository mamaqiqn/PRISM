# -*- coding: utf-8 -*-
"""学习通网页版自动登录窗口。

独立子进程运行（pywebview 必须占用主线程），打开超星学习通网页版登录页，
用程序里填写的账号密码自动填表并提交；遇到验证码时保留窗口让用户手动完成。

调用方式：
    刷课助手.exe --autologin <账号> <密码> [目标网址]
"""
import json
import os
import sys
import threading
import time

LOGIN_URL = ("https://passport2.chaoxing.com/login?fid=&newlanguage=chinese"
             "&newversion=true&refer=https%3A%2F%2Fi.chaoxing.com")
HOME_URL = "https://i.chaoxing.com"

_FILL_JS = r"""
(function(){
  function q(list){
    for (var i=0;i<list.length;i++){ var el=document.querySelector(list[i]); if (el) return el; }
    return null;
  }
  var u = q(['#phone','input[name="uname"]','#uname','input[name="phone"]',
             'input[placeholder*="手机"]','input[placeholder*="账号"]','input[placeholder*="学号"]']);
  var p = q(['#pwd','input[name="password"]','input[type="password"]']);
  if(!u || !p) return 'noform';
  function setv(el, v){
    el.focus();
    el.value = v;
    el.dispatchEvent(new Event('input', {bubbles:true}));
    el.dispatchEvent(new Event('change', {bubbles:true}));
    el.dispatchEvent(new Event('blur', {bubbles:true}));
  }
  setv(u, USER); setv(p, PASS);
  // 只要出现"可见的验证码输入框"才需要人工介入, 否则直接登录（避免隐藏图片误判）
  function visible(el){
    if(!el) return false;
    if(el.offsetParent === null && getComputedStyle(el).position !== 'fixed') return false;
    var r = el.getBoundingClientRect();
    return r.width > 8 && r.height > 8;
  }
  var cap = null;
  var capList = document.querySelectorAll('input[id*="aptcha"],input[name*="aptcha"],input[id*="numVerCode"],input[name*="numVerCode"]');
  for (var i=0;i<capList.length;i++){ if (visible(capList[i])) { cap = capList[i]; break; } }
  if (cap) return 'captcha';
  var btn = q(['#loginBtn','.btn-big','a#loginBtn','button[type="submit"]','.login-btn']);
  if(!btn){
    var all=document.querySelectorAll('a,button,div');
    for (var i=0;i<all.length;i++){ if ((all[i].textContent||'').trim()==='登录'){ btn=all[i]; break; } }
  }
  if (btn) { btn.click(); return 'submitted'; }
  if (p.form) { p.form.submit(); return 'formsubmit'; }
  return 'nobutton';
})()
"""

_STATE_JS = r"""
(function(){
  var href = location.href || '';
  var logged = /i\.chaoxing\.com|mooc|mycourse|space/i.test(href) && !/passport2/i.test(href);
  return JSON.stringify({href: href, logged: logged});
})()
"""


def _log_line(msg):
    try:
        base = os.environ.get("CHAOXING_DATA_DIR") or os.path.join(os.path.expanduser("~"), ".chaoxing")
        os.makedirs(base, exist_ok=True)
        with open(os.path.join(base, "autologin.log"), "a", encoding="utf-8") as f:
            f.write("%s %s\n" % (time.strftime("%Y-%m-%d %H:%M:%S"), msg))
    except BaseException:
        pass


def run(username, password, url=None):
    import webview  # 延迟导入: 未安装时给主程序返回可读错误

    target = (url or LOGIN_URL).strip()
    state = {"done": False, "result": ""}

    win = webview.create_window("学习通网页版 · 自动登录", target,
                                width=1180, height=860, text_select=True)

    def fill():
        try:
            js = "var USER=%s; var PASS=%s;\n%s" % (
                json.dumps(username or ""), json.dumps(password or ""), _FILL_JS)
            r = win.evaluate_js(js)
            state["result"] = str(r)
            _log_line("填表结果: %s" % r)
            if r == "captcha":
                _log_line("检测到验证码, 请在窗口内手动完成验证码后提交")
                try:
                    win.evaluate_js(
                        "(function(){var d=document.createElement('div');"
                        "d.style.cssText='position:fixed;left:0;right:0;bottom:0;z-index:99999;"
                        "background:#1f6feb;color:#fff;font:14px/1.6 sans-serif;padding:10px 16px;'"
                        "d.textContent='账号密码已自动填好，请手动输入验证码后点击登录';"
                        "document.body.appendChild(d);})()")
                except BaseException:
                    pass
            elif r in ("submitted", "formsubmit"):
                poll_login(win, state)
                return
            poll_login(win, state)
        except BaseException as exc:
            _log_line("自动填表失败: %r" % (exc,))

    def poll_login(w, st):
        for _ in range(40):
            time.sleep(1.5)
            try:
                raw = w.evaluate_js(_STATE_JS)
                info = json.loads(raw) if raw else {}
            except BaseException:
                return
            if info.get("logged"):
                st["done"] = True
                _log_line("已登录: %s" % info.get("href"))
                try:
                    w.load_url(HOME_URL if "i.chaoxing" not in info.get("href", "") else info["href"])
                except BaseException:
                    pass
                return

    def loaded():
        # 登录页每次跳转都尝试填表, 但只在仍是登录页时执行
        try:
            href = win.get_current_url() or ""
        except BaseException:
            href = ""
        if "passport2" in href or "login" in href:
            fill()

    win.events.loaded += loaded
    try:
        webview.start(debug=False)
    except BaseException as exc:
        _log_line("窗口启动失败: %r" % (exc,))
        raise


def main(argv):
    args = [a for a in (argv or []) if a != "--autologin"]
    if len(args) < 2:
        print("用法: --autologin <账号> <密码> [网址]")
        return 2
    username, password = args[0], args[1]
    url = args[2] if len(args) > 2 else None
    run(username, password, url)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))