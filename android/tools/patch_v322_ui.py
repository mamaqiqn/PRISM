# -*- coding: utf-8 -*-
"""v3.22 前端：每账号只刷一门，多账号可同时刷。"""
import io, sys

UI = "C:/Users/Administrator/.qianfan/workspace/sessions/ef668dc233594b8280a691ca21637b4d/2026-12-03/new-chat-1/work/tools/ui_source.html"
src = io.open(UI, encoding="utf-8").read()
if "startAllOneCourseEach" in src:
    print("ALREADY")
    sys.exit(0)

# 1) 替换 startFirstCourse → startAllOneCourseEach（每个账号各起一门）
start = src.index("  /* 全局单课程：只启动第一门可刷课程 */")
end = src.index("  /* 点击开始后先本地置为运行中", start)
new_fn = '''  /* v3.22：每个账号各刷一门，多账号可同时刷 */
  function startAllOneCourseEach() {
    var todo = [];
    S.accounts.forEach(function (a) {
      if (a.running) return;
      var cs = a.courses || [];
      if (!cs.length) return;
      var sel = a.selected || [];
      var cid = sel.length ? sel[0] : cs[0].id;
      var title = ((cs.filter(function (c) { return String(c.id) === String(cid); })[0]) || {}).title || "";
      todo.push({ a: a, uid: a.uid, cid: cid, title: title });
    });
    if (!todo.length) {
      var anyRun = S.accounts.some(function (a) { return a.running; });
      toast(anyRun ? '所有账号都在刷，先「停止」再开始' : '先到账号页点「加载课程」');
      return;
    }
    if (!GATE) { gateSheet(); return; }
    haptic(16);
    todo.forEach(function (t) { optimisticStart(t.uid); });
    toast('正在开始 ' + todo.length + ' 个账号（每号一门）');
    var okN = 0, failN = 0, lastErr = '';
    var jobs = todo.map(function (t) {
      return call('start', [t.uid, '', [t.cid], null]).then(function (r) {
        if (r && r.ok) { okN++; }
        else { failN++; rollbackStart(t.uid); lastErr = (r && r.error) || '启动失败'; }
      });
    });
    Promise.all(jobs).then(function () {
      toast(okN ? ('已启动 ' + okN + ' 个账号' + (failN ? ' · ' + failN + ' 个失败' + (lastErr ? '：' + lastErr : '') : '')) : (lastErr || '启动失败'));
      if (okN) { unlock('start1'); bumpStart(); }
      refresh();
    });
  }

'''
src = src[:start] + new_fn + src[end:]

# 2) 课程「开始」守卫：只拦同一账号，不再全局拦
old = '''        var ra0 = S.accounts.filter(function (x) { return x.running; })[0];
        if (ra0) { toast('一次只能刷一门，先停止当前课程'); return; }
'''
assert src.count(old) == 1, "guard"
src = src.replace(old, '''        if (acc.running) { toast('这个账号正在刷课，先停止再换课'); return; }
''', 1)

# 3) 顶部入口文案：按运行账号数显示
old = '''    var ra = S.accounts.filter(function (x) { return x.running; })[0];
    var rb = document.getElementById('runAllBtn');
    if (rb) {
      if (ra) {
        var rpk = Object.keys(ra.progress || {})[0];
        var rt = rpk ? (((ra.progress || {})[rpk] || {}).title || '') : '';
        rb.textContent = '运行中' + (rt ? '：' + rt : '');
      } else {
        rb.textContent = '开始选中课程';
      }
    }'''
assert src.count(old) == 1, "runall text"
src = src.replace(old, '''    var runAccs = S.accounts.filter(function (x) { return x.running; });
    var rb = document.getElementById('runAllBtn');
    if (rb) {
      if (!runAccs.length) {
        rb.textContent = '全部开始';
      } else if (runAccs.length === 1) {
        var rpk = Object.keys(runAccs[0].progress || {})[0];
        var rt = rpk ? (((runAccs[0].progress || {})[rpk] || {}).title || '') : '';
        rb.textContent = '运行中' + (rt ? '：' + rt : '');
      } else {
        rb.textContent = '运行中 ' + runAccs.length + ' 个账号';
      }
    }''', 1)

# 4) 调用点改名
assert src.count("startFirstCourse()") == 2
src = src.replace("startFirstCourse()", "startAllOneCourseEach()")

# 5) HTML 文案
old = '<span class="more" id="runAllBtn">开始选中课程</span>'
if src.count(old) == 1:
    src = src.replace(old, '<span class="more" id="runAllBtn">全部开始</span>', 1)

# 6) 版本号
src = src.replace("<title>PRISM · 3.21</title>", "<title>PRISM · 3.22</title>", 1)
src = src.replace('<span class="nt-badge">v3.21</span>', '<span class="nt-badge">v3.22</span>', 1)
src = src.replace('class="ver" style="margin-left:4px">3.21<', 'class="ver" style="margin-left:4px">3.22<')
src = src.replace('class="ver" style="margin-left:3px">3.21<', 'class="ver" style="margin-left:3px">3.22<')

io.open(UI, "w", encoding="utf-8", newline="\n").write(src)

chk = io.open(UI, encoding="utf-8").read()
assert chk.count("startAllOneCourseEach") >= 3
assert "startFirstCourse" not in chk
assert "var ra0" not in chk
assert "PRISM · 3.22" in chk
print("UI v3.22 OK", len(chk.encode("utf-8")))