package com.cxhelper.multi;

import android.app.Dialog;
import android.content.Intent;
import android.content.res.ColorStateList;
import android.graphics.Color;
import android.graphics.Outline;
import android.graphics.drawable.ColorDrawable;
import android.graphics.drawable.GradientDrawable;
import android.net.Uri;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.text.Editable;
import android.text.InputType;
import android.text.TextWatcher;
import android.view.Gravity;
import android.view.View;
import android.view.ViewGroup;
import android.view.ViewOutlineProvider;
import android.widget.Button;
import android.widget.CheckBox;
import android.widget.EditText;
import android.widget.FrameLayout;
import android.widget.HorizontalScrollView;
import android.widget.ImageView;
import android.widget.LinearLayout;
import android.widget.ProgressBar;
import android.widget.ScrollView;
import android.widget.Switch;
import android.widget.TextView;
import android.widget.Toast;

import androidx.appcompat.app.AppCompatActivity;

import com.chaquo.python.PyObject;
import com.chaquo.python.Python;
import com.chaquo.python.android.AndroidPlatform;

import org.json.JSONArray;
import org.json.JSONObject;

import java.util.ArrayList;
import java.util.HashMap;
import java.util.Iterator;
import java.util.List;
import java.util.Map;

/** 原生主界面：深色玻璃卡片风，结构对齐桌面版。 */
public class MainActivity extends AppCompatActivity {
    private final Handler ui = new Handler(Looper.getMainLooper());
    private static final String SP_GATE = "cx_gate";
    private static final String KEY_FOLLOWED = "followed";
    private SplashView splashView;
    private long splashStartAt;
    private LinearLayout accountBox;
    private EditText etSpeed, etJobs, etKey, etUser, etPass, etLabel;
    private Switch swQuiz, swCheck;
    private final Map<String, String> pwCache = new HashMap<>();
    private final Map<String, JSONObject> accCache = new HashMap<>();
    private final Map<String, ProgressBar> progBars = new HashMap<>();
    private final Map<String, TextView> progTexts = new HashMap<>();
    private final Map<String, TextView> badges = new HashMap<>();

    public interface Callback { void onResult(String json); }

    @Override protected void onCreate(Bundle b) {
        super.onCreate(b);
        try { KeepAliveService.ensure(this); } catch (Throwable ignored) {}
        applyImmersive();

        // v3.3 加固：官方签名校验（防二次打包分发）+ 调试器探测（仅记录）
        if (!SecurityGuard.signatureOk(this)) {
            showRebuildWarning();
            return;
        }
        try {
            if (SecurityGuard.debuggerAttached()) android.util.Log.w("CX", "debugger detected");
            if (SecurityGuard.emulatorLike()) android.util.Log.w("CX", "emulator-like device");
        } catch (Throwable ignored) {}


        splashView = new SplashView(this);
        splashView.setSystemUiVisibility(View.SYSTEM_UI_FLAG_LAYOUT_STABLE);
        setContentView(splashView);
        // v3.4：启动动画必须显式启动，否则 prog 恒为 0，看起来就是一张不动的图
        splashView.start();

        new Thread(new Runnable() { public void run() {
            try {
                if (!Python.isStarted()) Python.start(new AndroidPlatform(MainActivity.this));
                Python.getInstance().getModule("bridge")
                        .callAttr("init", getFilesDir().getAbsolutePath());
            } catch (Throwable e) {
                final String msg = String.valueOf(e);
                ui.post(new Runnable() { public void run() {
                    TextView err = Theme.text(MainActivity.this, "启动失败：" + msg, 14, Theme.DANGER, false);
                    err.setPadding(40, 240, 40, 0);
                    err.setBackgroundColor(Theme.BG);
                    setContentView(err);
                }});
                return;
            }
            ui.post(new Runnable() { public void run() { buildWebUi(); } });
        }}).start();
    }

    /** 检测到非官方签名时的提示与退出 */
    private void showRebuildWarning() {
        try {
            new android.app.AlertDialog.Builder(this)
                    .setTitle("非官方安装包")
                    .setMessage("检测到本应用被二次打包或修改，为保护作者与用户，已停止运行。\n请卸载后安装作者发布的官方版本。")
                    .setCancelable(false)
                    .setPositiveButton("退出", new android.content.DialogInterface.OnClickListener() {
                        public void onClick(android.content.DialogInterface d, int w) {
                            finish();
                        }
                    })
                    .show();
        } catch (Throwable t) {
            finish();
        }
    }

    /** 主界面就绪后，等启动动画播完（约 2.6s + 260ms 缓冲）再淡出，已在播放则不重复等待 */
    private long splashWait() {
        long el = splashView == null ? 0 : splashView.elapsedMs();
        return Math.max(600L, 2860L - el);
    }

    private PyObject bridge() { return Python.getInstance().getModule("bridge"); }

    private String call(String fn, Object... args) {
        try { return bridge().callAttr(fn, args).toString(); }
        catch (Throwable t) {
            return "{\"ok\":false,\"error\":\"" + String.valueOf(t).replace("\"", "'") + "\"}";
        }
    }

    private void bg(final String fn, final Object[] args, final Callback cb) {
        new Thread(new Runnable() { public void run() {
            final String r = call(fn, args);
            if (!"state".equals(fn)) android.util.Log.e("CX", fn + " -> " + r);
            ui.post(new Runnable() { public void run() { cb.onResult(r); } });
        }}).start();
    }

    private android.webkit.WebView webView;
    private android.webkit.ValueCallback<android.net.Uri[]> fileCallback;
    private static final int REQ_WALL = 0x3301;

    /** v3.0：液态玻璃界面由 assets/ui/index.html 承载，原生侧只负责容器、桥与启动动画。 */
    private void buildWebUi() {
        FrameLayout root = new FrameLayout(this);
        webView = new android.webkit.WebView(this);
        android.webkit.WebSettings st = webView.getSettings();
        st.setJavaScriptEnabled(true);
        st.setDomStorageEnabled(true);
        st.setDatabaseEnabled(true);
        st.setAllowFileAccess(true);
        st.setAllowContentAccess(true);
        st.setMediaPlaybackRequiresUserGesture(false);
        if (android.os.Build.VERSION.SDK_INT >= 21) {
            st.setMixedContentMode(android.webkit.WebSettings.MIXED_CONTENT_ALWAYS_ALLOW);
        }
        webView.setBackgroundColor(Color.parseColor("#F3EEFE"));
        webView.addJavascriptInterface(new WebBridge(this), "CX");
        webView.setWebChromeClient(new android.webkit.WebChromeClient() {
            @Override public boolean onShowFileChooser(android.webkit.WebView v,
                                                       android.webkit.ValueCallback<android.net.Uri[]> cb,
                                                       android.webkit.WebChromeClient.FileChooserParams params) {
                fileCallback = cb;
                try {
                    Intent i = params.createIntent();
                    i.addCategory(Intent.CATEGORY_OPENABLE);
                    i.setType("image/*");
                    startActivityForResult(i, REQ_WALL);
                    return true;
                } catch (Throwable t) {
                    fileCallback = null;
                    return false;
                }
            }
        });
        webView.setWebViewClient(new android.webkit.WebViewClient() {
            @Override public boolean shouldOverrideUrlLoading(android.webkit.WebView v, String url) {
                if (url != null && (url.startsWith("http://") || url.startsWith("https://"))) {
                    return openExternal(url);
                }
                return false;
            }
        });
        root.addView(webView, new FrameLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT));
        setContentView(root);
        // v3.3 加固：界面资源加密存储（assets/ui/index.dat），内存解密后加载
        String uiHtml = AssetsGuard.loadUi(this);
        if (uiHtml != null) {
            webView.loadDataWithBaseURL("file:///android_asset/ui/", uiHtml, "text/html", "utf-8", null);
        } else if (AssetsGuard.hasPlainUi(this)) {
            webView.loadUrl("file:///android_asset/ui/index.html");
        } else {
            webView.loadDataWithBaseURL(null,
                    "<html><body style=\"font-family:sans-serif;padding:40px;line-height:1.9;color:#4c1d95\">"
                            + "界面资源解密失败，请安装作者发布的官方安装包。<br>若持续出现，请把机型与版本号反馈给作者。</body></html>",
                    "text/html", "utf-8", null);
        }
        KeepAliveService.ensure(this);
        if (!isIgnoringBattery()) {
            webView.postDelayed(new Runnable() { public void run() { requestIgnoreBattery(); } }, 1500);
        }

        if (splashView != null && splashView.getParent() == null) {
            root.addView(splashView, new FrameLayout.LayoutParams(
                    ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT));
            splashView.postDelayed(new Runnable() { public void run() {
                splashView.animate().alpha(0f).scaleX(1.04f).scaleY(1.04f)
                        .setDuration(520)
                        .withEndAction(new Runnable() { public void run() {
                            if (splashView.getParent() != null) {
                                ((ViewGroup) splashView.getParent()).removeView(splashView);
                            }
                        }}).start();
            }}, 2600);
        }
    }

    @Override protected void onActivityResult(int req, int res, Intent data) {
        if (req == REQ_WALL) {
            if (fileCallback != null) {
                fileCallback.onReceiveValue(
                        android.webkit.WebChromeClient.FileChooserParams.parseResult(res, data));
                fileCallback = null;
            }
            return;
        }
        super.onActivityResult(req, res, data);
    }

    /** 由 WebBridge 调用：后台线程执行 Python，完成后把 JSON 回传页面 */
    /** 是否已加入电池优化白名单 */
    boolean isIgnoringBattery() {
        try {
            android.os.PowerManager pm = (android.os.PowerManager) getSystemService(POWER_SERVICE);
            return pm != null && pm.isIgnoringBatteryOptimizations(getPackageName());
        } catch (Throwable t) {
            return false;
        }
    }

    /** 强制申请忽略电池优化：系统会直接弹授权框 */
    void requestIgnoreBattery() {
        try {
            Intent i = new Intent(android.provider.Settings.ACTION_REQUEST_IGNORE_BATTERY_OPTIMIZATIONS);
            i.setData(Uri.parse("package:" + getPackageName()));
            startActivity(i);
        } catch (Throwable t) {
            openBatterySettings();
        }
    }

    /** 打开电池优化管理页 */
    void openBatterySettings() {
        try {
            startActivity(new Intent(android.provider.Settings.ACTION_IGNORE_BATTERY_OPTIMIZATION_SETTINGS));
        } catch (Throwable t) {
            try {
                startActivity(new Intent(android.provider.Settings.ACTION_SETTINGS));
            } catch (Throwable ignore) {
            }
        }
    }

    void runBridge(final String id, final String fn, final String argsJson) {
        new Thread(new Runnable() { public void run() {
            String out;
            try {
                JSONArray arr = new JSONArray(argsJson == null || argsJson.isEmpty() ? "[]" : argsJson);
                Object[] args = new Object[arr.length()];
                for (int i = 0; i < arr.length(); i++) {
                    Object v = arr.opt(i);
                    args[i] = (v == null || v == JSONObject.NULL) ? "" : String.valueOf(v);
                }
                out = call(fn, args);
            } catch (Throwable t) {
                out = "{\"ok\":false,\"error\":\"" + String.valueOf(t).replace("\"", "'") + "\"}";
            }
            final String res = out;
            ui.post(new Runnable() { public void run() {
                if (webView != null) {
                    webView.evaluateJavascript(
                            "window.__cxResult(" + JSONObject.quote(id) + "," + JSONObject.quote(res) + ")",
                            null);
                }
            }});
        }}).start();
    }

    /**
     * v3.5：优先用 App 打开（自定义 scheme → 包名启动），都不可用时回落网页。
     * 返回 true 表示已打开 App / 网页，false 表示彻底失败。
     */
    boolean openApp(String pkg, String scheme, String web) {
        android.content.pm.PackageManager pm = getPackageManager();
        if (scheme != null && !scheme.isEmpty()) {
            try {
                Intent i = new Intent(Intent.ACTION_VIEW, Uri.parse(scheme));
                i.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
                if (i.resolveActivity(pm) != null) {
                    startActivity(i);
                    return true;
                }
            } catch (Throwable ignore) {
            }
        }
        if (pkg != null && !pkg.isEmpty()) {
            try {
                Intent i = pm.getLaunchIntentForPackage(pkg);
                if (i != null) {
                    i.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
                    startActivity(i);
                    return true;
                }
            } catch (Throwable ignore) {
            }
        }
        if (web != null && !web.isEmpty()) {
            try {
                return openExternal(web);
            } catch (Throwable ignore) {
            }
        }
        return false;
    }

    boolean openExternal(String url) {
        try {
            Intent i = new Intent(Intent.ACTION_VIEW, Uri.parse(url));
            i.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
            startActivity(i);
            return true;
        } catch (Throwable t) {
            return false;
        }
    }

    private void buildUi() {
        FrameLayout root = new FrameLayout(this);
        ImageView bgImg = new ImageView(this);
        bgImg.setImageResource(R.drawable.bg);
        bgImg.setScaleType(ImageView.ScaleType.CENTER_CROP);
        root.addView(bgImg, new FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT));
        View veil = new View(this);
        GradientDrawable scrim = new GradientDrawable(GradientDrawable.Orientation.TOP_BOTTOM,
                new int[]{Color.parseColor("#CC070B14"), Color.parseColor("#40070B14"), Color.parseColor("#D9070B14")});
        veil.setBackground(scrim);
        root.addView(veil, new FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT));

        ScrollView sv = new ScrollView(this);
        LinearLayout col = Theme.column(this);
        col.setPadding(Theme.dp(this, 18), Theme.dp(this, 16), Theme.dp(this, 18), Theme.dp(this, 32));
        sv.addView(col, new ViewGroup.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT));
        root.addView(sv, new FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT));
        setContentView(root);

        // 主界面就绪后，启动动画淡出退场（轻微放大 + 透明度归零），避免突兀切换
        if (splashView != null && splashView.getParent() == null) {
            root.addView(splashView, new FrameLayout.LayoutParams(
                    ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT));
            splashView.postDelayed(() -> splashView.animate()
                    .alpha(0f)
                    .scaleX(1.06f)
                    .scaleY(1.06f)
                    .setDuration(380)
                    .withEndAction(() -> {
                        try {
                            root.removeView(splashView);
                        } catch (Throwable ignore) {
                        }
                        splashView = null;
                    })
                    .start(), splashWait());
        }

        // 顶栏：品牌信息 + 全局操作
        LinearLayout head = Theme.column(this);
        head.setBackground(Theme.hero(this));
        head.setPadding(Theme.dp(this, 18), Theme.dp(this, 16), Theme.dp(this, 18), Theme.dp(this, 14));
        LinearLayout top = Theme.row(this);
        FrameLayout avatarBox = new FrameLayout(this);
        avatarBox.setBackground(Theme.pill(this, Theme.ACC1, 80));
        avatarBox.setPadding(Theme.dp(this, 3), Theme.dp(this, 3), Theme.dp(this, 3), Theme.dp(this, 3));
        ImageView avatar = new ImageView(this);
        avatar.setImageResource(R.drawable.avatar);
        avatar.setScaleType(ImageView.ScaleType.CENTER_CROP);
        avatar.setClipToOutline(true);
        avatar.setOutlineProvider(new ViewOutlineProvider() {
            @Override public void getOutline(View v, Outline o) { o.setOval(0, 0, v.getWidth(), v.getHeight()); }
        });
        avatarBox.addView(avatar, new FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT));
        top.addView(avatarBox, new LinearLayout.LayoutParams(Theme.dp(this, 56), Theme.dp(this, 56)));
        LinearLayout titleBox = Theme.column(this);
        titleBox.setPadding(Theme.dp(this, 14), 0, 0, 0);
        titleBox.addView(Theme.text(this, "超星刷课助手", 21, Theme.TEXT, true));
        titleBox.addView(Theme.text(this, "多账号 · 独立进度 · 本机运行", 11, Theme.SUB, false));
        top.addView(titleBox, new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f));
        TextView ver = Theme.text(this, "v2.0", 10, Theme.MUTED, false);
        ver.setPadding(Theme.dp(this, 8), Theme.dp(this, 3), Theme.dp(this, 8), Theme.dp(this, 3));
        ver.setBackground(Theme.pill(this, Color.WHITE, 18));
        top.addView(ver);
        head.addView(top);

        LinearLayout actRow = Theme.row(this);
        Button allStart = Theme.button(this, "全部开始", true, 13);
        Button allStop = Theme.button(this, "全部停止", false, 13);
        allStart.setOnClickListener(v -> requireFollow(
                () -> bg("start_all", new Object[0], this::onSimpleAndRefresh)));
        allStop.setOnClickListener(v -> bg("stop_all", new Object[0], this::onSimpleAndRefresh));
        LinearLayout.LayoutParams ap1 = new LinearLayout.LayoutParams(0, Theme.dp(this, 40), 1f);
        ap1.rightMargin = Theme.dp(this, 6);
        LinearLayout.LayoutParams ap2 = new LinearLayout.LayoutParams(0, Theme.dp(this, 40), 1f);
        ap2.leftMargin = Theme.dp(this, 6);
        actRow.addView(allStart, ap1);
        actRow.addView(allStop, ap2);
        head.addView(actRow, marginTop(14));
        addBlock(col, head);

        // 全局设置
        LinearLayout g = Theme.column(this);
        g.setBackground(Theme.card(this));
        g.setPadding(Theme.dp(this, 16), Theme.dp(this, 15), Theme.dp(this, 16), Theme.dp(this, 15));
        g.addView(Theme.section(this, "全局设置", "留空使用默认"));
        LinearLayout r1 = Theme.row(this);
        LinearLayout c1 = Theme.column(this);
        c1.addView(Theme.label(this, "播放倍速 1–4"));
        etSpeed = Theme.edit(this, "2");
        c1.addView(etSpeed);
        LinearLayout c2 = Theme.column(this);
        c2.addView(Theme.label(this, "并发线程 1–4"));
        etJobs = Theme.edit(this, "3");
        c2.addView(etJobs);
        LinearLayout.LayoutParams cw1 = new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f);
        cw1.rightMargin = Theme.dp(this, 6);
        LinearLayout.LayoutParams cw2 = new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f);
        cw2.leftMargin = Theme.dp(this, 6);
        r1.addView(c1, cw1);
        r1.addView(c2, cw2);
        g.addView(r1, marginTop(12));
        g.addView(Theme.label(this, "DeepSeek API Key（可选，留空不修改）"), marginTop(12));
        etKey = Theme.edit(this, "sk-...");
        g.addView(etKey);

        LinearLayout sw = Theme.row(this);
        sw.setBackground(Theme.inputBg(this));
        sw.setPadding(Theme.dp(this, 12), Theme.dp(this, 6), Theme.dp(this, 12), Theme.dp(this, 6));
        swQuiz = new Switch(this); swQuiz.setText("只刷测验"); swQuiz.setTextColor(Theme.TEXT); swQuiz.setTextSize(13);
        swCheck = new Switch(this); swCheck.setText("自动核查"); swCheck.setTextColor(Theme.TEXT); swCheck.setTextSize(13);
        swQuiz.setButtonTintList(ColorStateList.valueOf(Theme.ACC2));
        swCheck.setButtonTintList(ColorStateList.valueOf(Theme.ACC2));
        sw.addView(swQuiz);
        sw.addView(Theme.spacer(this, 1), new LinearLayout.LayoutParams(0, 1, 1f));
        sw.addView(swCheck);
        g.addView(sw, marginTop(12));

        Button saveG = Theme.button(this, "保存全局设置", true, 13);
        saveG.setOnClickListener(v -> saveGlobal());
        LinearLayout saveRow = Theme.row(this);
        saveRow.setGravity(Gravity.END);
        saveRow.addView(saveG);
        g.addView(saveRow, marginTop(14));
        addBlock(col, g);

        // 添加账号
        LinearLayout a = Theme.column(this);
        a.setBackground(Theme.card(this));
        a.setPadding(Theme.dp(this, 16), Theme.dp(this, 15), Theme.dp(this, 16), Theme.dp(this, 16));
        a.addView(Theme.section(this, "添加账号", "仅保存在本机"));
        LinearLayout ar = Theme.row(this);
        LinearLayout u1 = Theme.column(this);
        u1.addView(Theme.label(this, "学习通账号"));
        etUser = Theme.edit(this, "手机号");
        u1.addView(etUser);
        LinearLayout u2 = Theme.column(this);
        u2.addView(Theme.label(this, "密码"));
        etPass = Theme.edit(this, "登录密码");
        etPass.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_PASSWORD);
        u2.addView(etPass);
        LinearLayout.LayoutParams uw1 = new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f);
        uw1.rightMargin = Theme.dp(this, 6);
        LinearLayout.LayoutParams uw2 = new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f);
        uw2.leftMargin = Theme.dp(this, 6);
        ar.addView(u1, uw1);
        ar.addView(u2, uw2);
        a.addView(ar, marginTop(12));
        a.addView(Theme.label(this, "备注（可选）"), marginTop(12));
        etLabel = Theme.edit(this, "例如：主账号");
        a.addView(etLabel);
        Button add = Theme.button(this, "添加账号", true, 14);
        add.setOnClickListener(v -> doAdd());
        LinearLayout.LayoutParams addLp = new LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, Theme.dp(this, 42));
        addLp.topMargin = Theme.dp(this, 14);
        a.addView(add, addLp);
        addBlock(col, a);

        col.addView(Theme.section(this, "账号列表", "独立进度"), marginTop(20));
        accountBox = Theme.column(this);
        col.addView(accountBox, new ViewGroup.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT));

        loadGlobal();
        refreshAccounts();
        startPolling();
        ui.postDelayed(this::showNotice, 500);
    }

    /** 启动公告：使用教程 / 更新渠道 / 二改作者 */
    private void showNotice() {
        if (isFinishing()) return;
        final Dialog d = new Dialog(this);
        d.requestWindowFeature(android.view.Window.FEATURE_NO_TITLE);
        FrameLayout wrap = new FrameLayout(this);
        wrap.setPadding(Theme.dp(this, 16), Theme.dp(this, 18), Theme.dp(this, 16), Theme.dp(this, 18));
        LinearLayout card = Theme.column(this);
        card.setBackground(Theme.dialogCard(this));
        card.setPadding(Theme.dp(this, 20), Theme.dp(this, 18), Theme.dp(this, 20), Theme.dp(this, 16));
        wrap.addView(card, new FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT));
        d.setContentView(wrap);

        LinearLayout tagRow = Theme.row(this);
        TextView tag = Theme.text(this, "使用公告", 11, Theme.ACC2, true);
        tag.setPadding(Theme.dp(this, 10), Theme.dp(this, 3), Theme.dp(this, 10), Theme.dp(this, 3));
        tag.setBackground(Theme.pill(this, Theme.ACC2, 40));
        tagRow.addView(tag);
        card.addView(tagRow);
        card.addView(Theme.text(this, "超星刷课助手", 22, Theme.TEXT, true), marginTop(10));
        card.addView(Theme.text(this, "先看教程，再开始刷课", 12, Theme.SUB, false), marginTop(4));

        Button qrBtn = Theme.button(this, "赞赏码", false, 12);
        LinearLayout.LayoutParams qb = new LinearLayout.LayoutParams(Theme.dp(this, 88), Theme.dp(this, 34));
        qb.topMargin = Theme.dp(this, 10);
        card.addView(qrBtn, qb);
        qrBtn.setOnClickListener(v -> showSupportQr());

        ScrollView sc = new ScrollView(this);
        LinearLayout body = Theme.column(this);
        body.addView(Theme.section(this, "使用教程", null), marginTop(12));
        String[] steps = {
                "1. 填写学习通账号和密码，点「添加账号」。",
                "2. 点「读取课程」拉取课表，勾选要刷的课程；可点「选章」限定章节。",
                "3. 点「开始」会先自动关注作者再刷课；「停止」可随时中止。",
                "4. 课程作业点「作业」，可单独刷新、勾选、开始。",
                "5. 倍速、并发、自动核查在「全局设置」；AI 答题需填 DeepSeek API Key。"
        };
        for (String s : steps) {
            TextView t = Theme.text(this, s, 13, Theme.TEXT, false);
            t.setLineSpacing(Theme.dp(this, 2), 1f);
            body.addView(t, marginTop(7));
        }
        body.addView(Theme.section(this, "赞赏支持", null), marginTop(14));
        ImageView qr = new ImageView(this);
        qr.setImageResource(R.drawable.support_qr);
        qr.setScaleType(ImageView.ScaleType.FIT_CENTER);
        qr.setAdjustViewBounds(true);
        qr.setOnClickListener(v -> showSupportQr());
        LinearLayout.LayoutParams qp = new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, Theme.dp(this, 190));
        qp.topMargin = Theme.dp(this, 8);
        body.addView(qr, qp);
        body.addView(Theme.text(this, "感谢您对开发的支持 · 点击放大扫码", 11, Theme.SUB, false), marginTop(6));

        body.addView(Theme.section(this, "更新渠道", null), marginTop(16));
        LinearLayout up = Theme.column(this);
        up.setBackground(Theme.inputBg(this));
        up.setPadding(Theme.dp(this, 14), Theme.dp(this, 10), Theme.dp(this, 14), Theme.dp(this, 10));
        up.addView(Theme.text(this, "迅雷搜索「老羊的任意门」", 15, Theme.ACC2, true));
        up.addView(Theme.text(this, "获取最新版本与更新说明", 11, Theme.SUB, false), marginTop(3));
        up.addView(Theme.text(this, "点击直达迅雷 ›", 11, Theme.ACC2, true), marginTop(6));
        up.setOnClickListener(v -> openXunleiSearch());
        body.addView(up, marginTop(8));
        body.addView(Theme.section(this, "二改作者", null), marginTop(16));
        LinearLayout author = Theme.column(this);
        author.setBackground(Theme.inputBg(this));
        author.setPadding(Theme.dp(this, 14), Theme.dp(this, 10), Theme.dp(this, 14), Theme.dp(this, 10));
        author.addView(Theme.text(this, "抖音 zygisk", 14, Theme.TEXT, true));
        author.addView(Theme.text(this, "抖音号 98069989122", 11, Theme.SUB, false), marginTop(3));
        author.addView(Theme.text(this, "点击直达抖音主页 ›", 11, Theme.ACC2, true), marginTop(6));
        author.setOnClickListener(v -> openDouyinAuthor());
        body.addView(author, marginTop(8));

        sc.addView(body);

        LinearLayout.LayoutParams scLp = new LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, 0, 1f);
        scLp.topMargin = Theme.dp(this, 8);
        card.addView(sc, scLp);

        Button ok = Theme.button(this, "我知道了，开始使用", true, 14);
        ok.setOnClickListener(v -> d.dismiss());
        LinearLayout.LayoutParams okLp = new LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, Theme.dp(this, 44));
        okLp.topMargin = Theme.dp(this, 12);
        card.addView(ok, okLp);

        d.show();
        android.view.Window w = d.getWindow();
        if (w != null) {
            w.setBackgroundDrawable(new ColorDrawable(Color.TRANSPARENT));
            w.setDimAmount(0.85f);
            w.setLayout(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT);
        }
    }



    /** 抖音系包名：正式版 + 极速版 + 火山版 + 常见渠道包 + 国际版，按优先级排列 */
    private static final String[] DOUYIN_PACKAGES = {
            "com.ss.android.ugc.aweme",         // 抖音（国内正式版）
            "com.ss.android.ugc.aweme.lite",    // 抖音极速版
            "com.ss.android.ugc.live",          // 抖音火山版
            "com.ss.android.ugc.aweme.mobile",  // 部分厂商渠道包
            "com.ss.android.ugc.trill",         // TikTok 国际版
            "com.zhiliaoapp.musically"          // TikTok 旧包名
    };

    /** 点名判断某个包是否已安装：比遍历列表更可靠，配合 QUERY_ALL_PACKAGES / queries 生效 */
    private boolean isPackageInstalled(String pkg) {
        try {
            android.content.pm.PackageManager pm = getPackageManager();
            if (android.os.Build.VERSION.SDK_INT >= 33) {
                pm.getPackageInfo(pkg, android.content.pm.PackageManager.PackageInfoFlags.of(0L));
            } else {
                pm.getPackageInfo(pkg, 0);
            }
            return true;
        } catch (Throwable e) {
            return false;
        }
    }

    /** 检测抖音：点名查询 → 全量遍历 → 启动意图兜底，三级都不过才算没装 */
    private String findDouyin() {
        // 1) 点名查询：设备装了抖音时最准，不受包可见性列表顺序影响
        for (String pkg : DOUYIN_PACKAGES) {
            if (isPackageInstalled(pkg)) return pkg;
        }
        // 2) 全量遍历：依赖 QUERY_ALL_PACKAGES，能覆盖渠道包和分身包
        String hit = findPackage("aweme", "douyin", "ugc.live", "musically", "trill");
        if (hit != null) return hit;
        // 3) 启动意图兜底：能拿到启动 Intent 就说明该应用对系统可见且可用
        for (String pkg : DOUYIN_PACKAGES) {
            try {
                if (getPackageManager().getLaunchIntentForPackage(pkg) != null) return pkg;
            } catch (Throwable ignore) {
            }
        }
        return null;
    }

    /** 应用列表是否被系统限制：读到的包数过少，说明包可见性受限（常见于没拿到 QUERY_ALL_PACKAGES） */
    private boolean appListRestricted() {
        try {
            return getPackageManager().getInstalledPackages(0).size() < 10;
        } catch (Throwable e) {
            return true;
        }
    }

    /** 一键迅雷：识别已装迅雷 → 直达搜索；开了自动搜索则自动填搜索框 */
    private void openXunleiSearch() {
        startSearch("xunlei", "老羊的任意门");
    }

    /** 抖音：识别已装抖音 → 直达搜索；开了自动搜索则自动填搜索框 */
    private void openDouyinAuthor() {
        startSearch("douyin", "98069989122");
    }

    /** 抖音/迅雷：深链直达搜索（优先）→ 打开应用 + 自动搜索 / 复制关键词 → 网页兜底 */
    public void startSearch(String app, String keyword) {
        if (keyword == null || keyword.trim().length() == 0) return;
        final String kw = keyword.trim();
        copyText(kw);
        final boolean douyin = "douyin".equalsIgnoreCase(app);
        String pkg;
        if (douyin) {
            pkg = findDouyin();
        } else {
            pkg = firstInstalled("com.xunlei.downloadprovider", "com.xunlei.thunder",
                    "com.xunlei.downloadprovider.lite");
            if (pkg == null) pkg = findPackage("xunlei", "thunder");
        }
        final boolean auto = autoSearchEnabled();

        String[] urls = douyin
                ? new String[]{
                    "snssdk1128://search?keyword=" + Uri.encode(kw) + "&from=webview&refer=web",
                    "snssdk1128://search/keyword?keyword=" + Uri.encode(kw),
                    "snssdk1128://search?keyword=" + Uri.encode(kw)}
                : new String[]{
                    "xunlei://search?keyword=" + Uri.encode(kw),
                    "xunlei://com.xunlei.downloadprovider/search?keyword=" + Uri.encode(kw),
                    "xunlei://search/" + Uri.encode(kw)};
        for (String u : urls) {
            if (openTargeted(pkg, u)) {
                if (auto && pkg != null) AutoSearchService.arm(pkg, kw);
                toast(douyin ? "已直达抖音搜索「" + kw + "」" : "已打开迅雷搜索「" + kw + "」");
                return;
            }
        }

        if (pkg != null) {
            try {
                Intent i = getPackageManager().getLaunchIntentForPackage(pkg);
                if (i != null) {
                    i.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
                    if (auto) AutoSearchService.arm(pkg, kw);
                    startActivity(i);
                    toast(auto
                            ? (douyin ? "已打开抖音，正在自动搜索…" : "已打开迅雷，正在自动搜索…")
                            : (douyin ? "已打开抖音，关键词已复制；开启「自动搜索」可全自动"
                                      : "已打开迅雷，关键词已复制；开启「自动搜索」可全自动"));
                    return;
                }
            } catch (Throwable ignore) {
            }
        }

        if (douyin) {
            if (openUrl("https://www.douyin.com/search/" + Uri.encode(kw) + "?type=user")) {
                toast("已用浏览器打开抖音搜索；抖音号已复制");
                return;
            }
            toast("抖音号 " + kw + " 已复制，安装抖音后可直接搜索");
        } else {
            if (openUrl("https://www.xunlei.com")) {
                toast("已打开迅雷官网，关键词「" + kw + "」已复制");
                return;
            }
            toast("已复制「" + kw + "」，打开迅雷搜索粘贴即可");
        }
    }

    /** 限定目标应用的深链打开：应用能接住才返回 true */
    private boolean openTargeted(String pkg, String url) {
        try {
            Intent i = new Intent(Intent.ACTION_VIEW, Uri.parse(url));
            i.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
            if (pkg != null) i.setPackage(pkg);
            startActivity(i);
            return true;
        } catch (Throwable e) {
            return false;
        }
    }

    private String firstInstalled(String... pkgs) {
        for (String p : pkgs) {
            if (isPackageInstalled(p)) return p;
        }
        return null;
    }

    /** 自动搜索（无障碍）是否已开启 */
    public boolean autoSearchEnabled() {
        try {
            String s = android.provider.Settings.Secure.getString(getContentResolver(),
                    android.provider.Settings.Secure.ENABLED_ACCESSIBILITY_SERVICES);
            if (s == null) return false;
            String me = getPackageName().toLowerCase();
            for (String part : s.split(":")) {
                if (part != null && part.toLowerCase().startsWith(me)) return true;
            }
        } catch (Throwable ignore) {
        }
        return false;
    }

    public String autoSearchStatusJson() {
        return "{\"on\":" + autoSearchEnabled() + "}";
    }

    public void openAccessibilitySettings() {
        try {
            Intent i = new Intent(android.provider.Settings.ACTION_ACCESSIBILITY_SETTINGS);
            i.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
            startActivity(i);
            toast("在列表里找到「PRISM 自动搜索」并开启");
        } catch (Throwable e) {
            toast("请到 系统设置 → 无障碍 手动开启「PRISM 自动搜索」");
        }
    }

    /** 在已安装应用里按关键词找包名（Android 11+ 需 manifest 声明 queries） */
    private String findPackage(String... keywords) {
        try {
            java.util.List<android.content.pm.PackageInfo> list =
                    getPackageManager().getInstalledPackages(0);
            for (android.content.pm.PackageInfo pi : list) {
                String name = pi.packageName == null ? "" : pi.packageName.toLowerCase();
                for (String k : keywords) {
                    if (name.contains(k.toLowerCase())) return pi.packageName;
                }
            }
        } catch (Throwable ignore) {
        }
        return null;
    }

    private boolean openUrl(String url) {
        try {
            Intent i = new Intent(Intent.ACTION_VIEW, Uri.parse(url));
            i.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
            startActivity(i);
            return true;
        } catch (Exception e) {
            return false;
        }
    }

    private void copyText(String text) {
        try {
            android.content.ClipboardManager cm =
                    (android.content.ClipboardManager) getSystemService(CLIPBOARD_SERVICE);
            if (cm != null) cm.setPrimaryClip(android.content.ClipData.newPlainText("cxhelper", text));
        } catch (Exception ignore) {
        }
    }

    /** 进入应用即隐藏系统状态栏（全屏沉浸）；从顶部下拉可临时唤出，松手自动收起 */
    private void applyImmersive() {
        try {
            if (android.os.Build.VERSION.SDK_INT >= 30) {
                android.view.WindowInsetsController c = getWindow().getInsetsController();
                if (c != null) {
                    c.hide(android.view.WindowInsets.Type.statusBars());
                    c.setSystemBarsBehavior(
                            android.view.WindowInsetsController.BEHAVIOR_SHOW_TRANSIENT_BARS_BY_SWIPE);
                }
            } else {
                getWindow().getDecorView().setSystemUiVisibility(
                        View.SYSTEM_UI_FLAG_LAYOUT_STABLE
                                | View.SYSTEM_UI_FLAG_LAYOUT_FULLSCREEN
                                | View.SYSTEM_UI_FLAG_FULLSCREEN);
            }
        } catch (Throwable ignore) {
        }
    }

    @Override
    public void onWindowFocusChanged(boolean hasFocus) {
        super.onWindowFocusChanged(hasFocus);
        if (hasFocus) applyImmersive();
    }

    private LinearLayout.LayoutParams marginTop(int dp) {
        LinearLayout.LayoutParams p = new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT);
        p.topMargin = Theme.dp(this, dp);
        return p;
    }

    private LinearLayout.LayoutParams weight(float w) {
        LinearLayout.LayoutParams p = new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, w);
        p.rightMargin = Theme.dp(this, 8);
        return p;
    }

    private void addBlock(LinearLayout col, View v) {
        LinearLayout.LayoutParams p = new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT);
        p.topMargin = Theme.dp(this, 12);
        col.addView(v, p);
    }

    private void onSimple(String json) {
        try {
            JSONObject o = new JSONObject(json);
            if (!o.optBoolean("ok", true)) toast(o.optString("error", "操作失败"));
        } catch (Exception ignored) {}
    }

    private void onSimpleAndRefresh(String json) { onSimple(json); refreshAccounts(); }

    private void toast(String s) { Toast.makeText(this, s, Toast.LENGTH_SHORT).show(); }

    private void doAdd() {
        String u = etUser.getText().toString().trim();
        String p = etPass.getText().toString().trim();
        String l = etLabel.getText().toString().trim();
        if (u.isEmpty() || p.isEmpty()) { toast("请填写账号和密码"); return; }
        toast("正在添加…");
        bg("add_account", new Object[]{u, p, l}, json -> {
            try {
                JSONObject o = new JSONObject(json);
                if (o.optBoolean("ok", false)) {
                    etUser.setText(""); etPass.setText(""); etLabel.setText("");
                    toast("账号已添加");
                } else {
                    toast(o.optString("error", "添加失败"));
                }
            } catch (Exception e) { toast("添加失败"); }
            refreshAccounts();
        });
    }

    private void loadGlobal() {
        bg("global_get", new Object[0], new Callback() { public void onResult(String json) {
            try {
                JSONObject g = new JSONObject(json);
                etSpeed.setText(String.valueOf((int) g.optDouble("speed", 2)));
                etJobs.setText(String.valueOf(g.optInt("jobs", 3)));
                swQuiz.setChecked(g.optBoolean("quiz_only"));
                swCheck.setChecked(g.optBoolean("auto_check", true));
            } catch (Exception ignored) {}
        }});
    }

    private void saveGlobal() {
        try {
            JSONObject p = new JSONObject();
            p.put("speed", parseDouble(etSpeed, 2));
            p.put("jobs", (int) parseDouble(etJobs, 3));
            p.put("quiz_only", swQuiz.isChecked());
            p.put("auto_check", swCheck.isChecked());
            String key = etKey.getText().toString().trim();
            if (!key.isEmpty()) p.put("api_key", key);
            bg("global_save", new Object[]{p.toString()}, j -> { onSimple(j); toast("全局设置已保存"); });
        } catch (Exception e) { toast("保存失败"); }
    }

    private double parseDouble(EditText e, double d) {
        try { return Double.parseDouble(e.getText().toString().trim()); } catch (Exception ex) { return d; }
    }

    private void refreshAccounts() { bg("state", new Object[0], this::renderAccounts); }

    private void renderAccounts(String json) {
        if (accountBox == null) return;
        accountBox.removeAllViews();
        accCache.clear(); progBars.clear(); progTexts.clear(); badges.clear();
        try {
            JSONArray arr = new JSONObject(json).optJSONArray("accounts");
            if (arr == null || arr.length() == 0) {
                LinearLayout empty = Theme.column(this);
                empty.setBackground(Theme.card(this));
                empty.setGravity(Gravity.CENTER);
                empty.setPadding(Theme.dp(this, 20), Theme.dp(this, 26), Theme.dp(this, 20), Theme.dp(this, 26));
                TextView t = Theme.text(this, "还没有账号", 15, Theme.TEXT, true);
                t.setGravity(Gravity.CENTER);
                empty.addView(t);
                TextView s = Theme.text(this, "在上方填写学习通账号和密码即可添加", 12, Theme.SUB, false);
                s.setGravity(Gravity.CENTER);
                empty.addView(s, marginTop(6));
                accountBox.addView(empty, marginTop(12));
                return;
            }
            for (int i = 0; i < arr.length(); i++) accountBox.addView(accountCard(arr.getJSONObject(i)), marginTop(12));
        } catch (Exception ignored) {}
    }

    private View accountCard(final JSONObject a) {
        final String uid = a.optString("uid");
        accCache.put(uid, a);
        LinearLayout card = Theme.column(this);
        card.setBackground(Theme.card(this));
        card.setPadding(Theme.dp(this, 16), Theme.dp(this, 15), Theme.dp(this, 16), Theme.dp(this, 15));

        boolean running = a.optBoolean("running");
        String err = a.optString("last_error");
        boolean hasErr = err != null && !err.isEmpty();

        LinearLayout head = Theme.row(this);
        head.addView(Theme.text(this, mask(a.optString("username")), 18, Theme.TEXT, true));
        TextView badge = Theme.text(this, running ? "运行中" : (hasErr ? "异常" : "空闲"), 11,
                running ? Theme.OK : (hasErr ? Theme.DANGER : Theme.SUB), false);
        badge.setPadding(Theme.dp(this, 9), Theme.dp(this, 3), Theme.dp(this, 9), Theme.dp(this, 3));
        badge.setBackground(Theme.pill(this, running ? Theme.OK : (hasErr ? Theme.DANGER : Theme.SUB), 44));
        badges.put(uid, badge);
        LinearLayout.LayoutParams bp = new LinearLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT);
        bp.leftMargin = Theme.dp(this, 10);
        head.addView(badge, bp);
        head.addView(Theme.spacer(this, 1), new LinearLayout.LayoutParams(0, 1, 1f));
        JSONArray sel0 = a.optJSONArray("selected");
        if (sel0 != null && sel0.length() > 0) {
            head.addView(Theme.text(this, "已选 " + sel0.length() + " 门", 11, Theme.MUTED, false));
        }
        card.addView(head);
        if (hasErr) {
            TextView e = Theme.text(this, err, 11, Theme.DANGER, false);
            e.setMaxLines(2);
            e.setEllipsize(android.text.TextUtils.TruncateAt.END);
            card.addView(e, marginTop(6));
        }

        HorizontalScrollView hs = new HorizontalScrollView(this);
        hs.setHorizontalScrollBarEnabled(false);
        LinearLayout acts = Theme.row(this);
        hs.addView(acts);
        Button start = Theme.button(this, "开始", true, 13);
        Button stop = Theme.chip(this, "停止", 12);
        Button load = Theme.chip(this, "读取课程", 12);
        Button hw = Theme.chip(this, "作业", 12);
        Button del = Theme.quiet(this, "删除", Theme.DANGER, 12);
        hw.setOnClickListener(v -> HomeworkDialog.open(this, uid, nz(pwCache.get(uid)), this::refreshAccounts));
        load.setOnClickListener(v -> doLoad(uid));
        start.setOnClickListener(v -> doStart(uid));
        stop.setOnClickListener(v -> bg("stop", new Object[]{uid}, j -> { onSimple(j); refreshAccounts(); }));
        del.setOnClickListener(v -> confirmDelete(uid));
        addAct(acts, start, Theme.dp(this, 40));
        addAct(acts, stop, Theme.dp(this, 34));
        addAct(acts, load, Theme.dp(this, 34));
        addAct(acts, hw, Theme.dp(this, 34));
        LinearLayout.LayoutParams dlp = new LinearLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT, Theme.dp(this, 34));
        dlp.leftMargin = Theme.dp(this, 10);
        acts.addView(del, dlp);
        card.addView(hs, marginTop(12));

        card.addView(Theme.label(this, "账号密码（已保存可留空）"), marginTop(12));
        EditText pw = Theme.edit(this, "重启或读取课程时使用");
        pw.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_PASSWORD);
        if (pwCache.get(uid) != null) pw.setText(pwCache.get(uid));
        pw.addTextChangedListener(new TextWatcher() {
            public void beforeTextChanged(CharSequence s, int st, int c, int a2) {}
            public void onTextChanged(CharSequence s, int st, int b, int c) { pwCache.put(uid, s.toString()); }
            public void afterTextChanged(Editable s) {}
        });
        card.addView(pw);

        LinearLayout courses = Theme.column(this);
        courses.setBackground(Theme.inputBg(this));
        courses.setPadding(Theme.dp(this, 10), Theme.dp(this, 6), Theme.dp(this, 10), Theme.dp(this, 6));
        JSONArray cs = a.optJSONArray("courses");
        JSONArray sel = a.optJSONArray("selected");
        if (cs == null || cs.length() == 0) {
            TextView empty = Theme.text(this, "尚未读取课程，点「读取课程」拉取课表", 12, Theme.SUB, false);
            empty.setPadding(Theme.dp(this, 4), Theme.dp(this, 8), Theme.dp(this, 4), Theme.dp(this, 8));
            courses.addView(empty);
        } else {
            for (int i = 0; i < cs.length(); i++) {
                JSONObject c = cs.optJSONObject(i);
                final String cid = c.optString("id");
                LinearLayout row = Theme.row(this);
                row.setPadding(Theme.dp(this, 2), Theme.dp(this, 4), 0, Theme.dp(this, 4));
                CheckBox cb = new CheckBox(this);
                cb.setText(c.optString("title", cid));
                cb.setTextColor(Theme.TEXT);
                cb.setTextSize(13);
                cb.setButtonTintList(ColorStateList.valueOf(Theme.ACC2));
                cb.setChecked(inArray(sel, cid));
                cb.setOnCheckedChangeListener((b2, on) -> toggleCourse(uid, cid, on));
                row.addView(cb, weight(1));
                Button pick = Theme.chip(this, "选章", 11);
                pick.setOnClickListener(v -> ChaptersDialog.open(this, uid, a, cid, nz(pwCache.get(uid)), this::refreshAccounts));
                row.addView(pick);
                courses.addView(row);
                if (i < cs.length() - 1) {
                    LinearLayout.LayoutParams dv = new LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, Theme.dp(this, 1));
                    dv.leftMargin = Theme.dp(this, 4);
                    dv.topMargin = Theme.dp(this, 2);
                    courses.addView(Theme.divider(this), dv);
                }
            }
        }
        card.addView(courses, marginTop(12));

        TextView prog = Theme.text(this, "等待开始", 11, Theme.SUB, false);
        ProgressBar pb = new ProgressBar(this, null, android.R.attr.progressBarStyleHorizontal);
        pb.setMax(100);
        pb.setProgressDrawable(Theme.progress(this, Theme.ACC2));
        pb.setIndeterminateTintList(ColorStateList.valueOf(Theme.ACC2));
        pb.setMinimumHeight(Theme.dp(this, 6));
        progTexts.put(uid, prog);
        progBars.put(uid, pb);
        card.addView(prog, marginTop(12));
        LinearLayout.LayoutParams plp = new LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, Theme.dp(this, 6));
        plp.topMargin = Theme.dp(this, 6);
        card.addView(pb, plp);

        final TextView fold = Theme.text(this, "▸ 账号独立设置", 12, Theme.MUTED, false);
        LinearLayout foldBox = Theme.column(this);
        foldBox.setVisibility(View.GONE);
        LinearLayout fc = Theme.row(this);
        LinearLayout fc1 = Theme.column(this);
        fc1.addView(Theme.label(this, "独立倍速"));
        fc1.addView(Theme.edit(this, "留空用全局"));
        LinearLayout fc2 = Theme.column(this);
        fc2.addView(Theme.label(this, "独立并发"));
        fc2.addView(Theme.edit(this, "留空用全局"));
        LinearLayout.LayoutParams fw1 = new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f);
        fw1.rightMargin = Theme.dp(this, 6);
        LinearLayout.LayoutParams fw2 = new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f);
        fw2.leftMargin = Theme.dp(this, 6);
        fc.addView(fc1, fw1);
        fc.addView(fc2, fw2);
        foldBox.addView(fc, marginTop(10));
        fold.setOnClickListener(v -> {
            boolean show = foldBox.getVisibility() == View.GONE;
            foldBox.setVisibility(show ? View.VISIBLE : View.GONE);
            fold.setText(show ? "▾ 账号独立设置" : "▸ 账号独立设置");
        });
        card.addView(fold, marginTop(12));
        card.addView(foldBox);

        updateProgress(uid, a);
        return card;
    }

    private void addAct(LinearLayout acts, View v, int height) {
        LinearLayout.LayoutParams p = new LinearLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT, height);
        p.leftMargin = Theme.dp(this, 6);
        acts.addView(v, p);
    }

    private boolean inArray(JSONArray a, String v) {
        if (a == null) return false;
        for (int i = 0; i < a.length(); i++) if (v.equals(a.optString(i))) return true;
        return false;
    }

    private String mask(String u) {
        if (u == null || u.length() < 7) return u == null ? "" : u;
        return u.substring(0, 3) + "****" + u.substring(u.length() - 4);
    }

    private void toggleCourse(String uid, String cid, boolean on) {
        JSONObject a = accCache.get(uid);
        if (a == null) return;
        try {
            JSONArray sel = a.optJSONArray("selected");
            List<String> list = new ArrayList<>();
            if (sel != null) for (int i = 0; i < sel.length(); i++) list.add(sel.optString(i));
            if (on) { if (!list.contains(cid)) list.add(cid); } else list.remove(cid);
            a.put("selected", new JSONArray(list));
        } catch (Exception ignored) {}
    }

    private JSONArray selectedOf(String uid) {
        JSONObject a = accCache.get(uid);
        return a == null ? new JSONArray() : a.optJSONArray("selected");
    }

    private void doLoad(String uid) {
        toast("正在读取课程…");
        bg("load_courses", new Object[]{uid, nz(pwCache.get(uid))}, j -> { onSimple(j); refreshAccounts(); });
    }

    private void doStart(String uid) {
        JSONArray sel = selectedOf(uid);
        if (sel == null || sel.length() == 0) { toast("请先勾选课程（或用「读取课程」拉取）"); return; }
        requireFollow(() -> bg("start", new Object[]{uid, nz(pwCache.get(uid)), sel.toString(), "null"},
                j -> { onSimple(j); refreshAccounts(); }));
    }

    /** 关注检测：通过一次后免检，否则手动确认 */
    private void requireFollow(Runnable onOk) {
        if (gatePassed()) {
            onOk.run();
            return;
        }
        showManualGate(onOk);
    }

    private boolean gatePassed() {
        return getSharedPreferences(SP_GATE, MODE_PRIVATE).getBoolean(KEY_FOLLOWED, false);
    }

    private void setGate(boolean v) {
        getSharedPreferences(SP_GATE, MODE_PRIVATE).edit().putBoolean(KEY_FOLLOWED, v).apply();
    }

    /** 手动确认关注（一次通过后免检） */
    private void showManualGate(Runnable onOk) {
        if (isFinishing()) return;
        final Dialog d = new Dialog(this);
        d.requestWindowFeature(android.view.Window.FEATURE_NO_TITLE);
        FrameLayout wrap = new FrameLayout(this);
        wrap.setPadding(Theme.dp(this, 16), Theme.dp(this, 18), Theme.dp(this, 16), Theme.dp(this, 18));
        LinearLayout card = Theme.column(this);
        card.setBackground(Theme.dialogCard(this));
        card.setPadding(Theme.dp(this, 20), Theme.dp(this, 18), Theme.dp(this, 20), Theme.dp(this, 16));
        wrap.addView(card, new FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT,
                ViewGroup.LayoutParams.WRAP_CONTENT));
        d.setContentView(wrap);

        LinearLayout tagRow = Theme.row(this);
        TextView tag = Theme.text(this, "关注检测", 11, Theme.ACC2, true);
        tag.setPadding(Theme.dp(this, 10), Theme.dp(this, 3), Theme.dp(this, 10), Theme.dp(this, 3));
        tag.setBackground(Theme.pill(this, Theme.ACC2, 40));
        tagRow.addView(tag);
        card.addView(tagRow);

        TextView title = Theme.text(this, "每次开始刷课前都要关注检测", 18, Theme.TEXT, true);
        title.setPadding(0, Theme.dp(this, 10), 0, 0);
        card.addView(title);

        TextView body = Theme.text(this,
                "请先关注作者抖音：Zygisk（主页教程） · 抖音号 98069989122\n"
                        + "1. 点「打开抖音去关注」，会自动进入抖音搜索该抖音号\n"
                        + "2. 关注后回到本页，点「完成检测」继续",
                12.5f, Theme.SUB, false);
        body.setLineSpacing(Theme.dp(this, 4), 1f);
        body.setPadding(0, Theme.dp(this, 10), 0, 0);
        card.addView(body);

        final boolean[] openedThisTime = {false};

        Button go = Theme.button(this, "打开抖音去关注", true, 14);
        LinearLayout.LayoutParams gp = new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, Theme.dp(this, 46));
        gp.topMargin = Theme.dp(this, 14);
        card.addView(go, gp);

        Button done = Theme.button(this, "完成检测", false, 14);
        LinearLayout.LayoutParams dp2 = new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, Theme.dp(this, 42));
        dp2.topMargin = Theme.dp(this, 10);
        card.addView(done, dp2);
        done.setAlpha(0.45f);

        go.setOnClickListener(v -> {
            openedThisTime[0] = true;
            openDouyinAuthor();
            done.setAlpha(1f);
        });

        done.setOnClickListener(v -> {
            if (!openedThisTime[0]) {
                toast("先点「打开抖音去关注」，回来再完成检测");
                return;
            }
            if (findDouyin() == null) {
                // 区分“系统不给看应用列表”和“确实没装抖音”，避免误导用户
                toast(appListRestricted()
                        ? "读不到应用列表：请在系统设置中开启本应用的「应用列表」权限后重试"
                        : "未检测到抖音，请安装抖音并关注后再使用");
                return;
            }
            d.dismiss();
            setGate(true);
            if (onOk != null) onOk.run();
        });

        TextView note = Theme.text(this,
                "说明：抖音未开放「是否已关注」的查询接口，检测依据是本次是否已打开抖音并完成确认；"
                        + "每次开始刷课都会重新检测，不会固化。", 10.3f, Theme.MUTED, false);
        note.setLineSpacing(Theme.dp(this, 3), 1f);
        note.setPadding(0, Theme.dp(this, 10), 0, 0);
        card.addView(note);

        d.setCanceledOnTouchOutside(false);
        d.show();
    }

    /** 赞赏码放大展示，方便扫码 */
    private void showSupportQr() {
        if (isFinishing()) return;
        Dialog d = new Dialog(this);
        d.requestWindowFeature(android.view.Window.FEATURE_NO_TITLE);
        FrameLayout wrap = new FrameLayout(this);
        wrap.setPadding(Theme.dp(this, 12), Theme.dp(this, 20), Theme.dp(this, 12), Theme.dp(this, 20));
        LinearLayout card = Theme.column(this);
        card.setBackground(Theme.dialogCard(this));
        card.setPadding(Theme.dp(this, 14), Theme.dp(this, 14), Theme.dp(this, 14), Theme.dp(this, 12));
        wrap.addView(card, new FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT,
                ViewGroup.LayoutParams.WRAP_CONTENT));
        d.setContentView(wrap);

        ImageView img = new ImageView(this);
        img.setImageResource(R.drawable.support_qr);
        img.setScaleType(ImageView.ScaleType.FIT_CENTER);
        img.setAdjustViewBounds(true);
        int w = getResources().getDisplayMetrics().widthPixels - Theme.dp(this, 56);
        card.addView(img, new LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, w));

        Button close = Theme.button(this, "关闭", false, 13);
        LinearLayout.LayoutParams cp = new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, Theme.dp(this, 40));
        cp.topMargin = Theme.dp(this, 12);
        card.addView(close, cp);
        close.setOnClickListener(v -> d.dismiss());
        d.show();
    }

    private void confirmDelete(final String uid) {
        new android.app.AlertDialog.Builder(this)
                .setTitle("删除账号").setMessage("确定删除这个账号？")
                .setPositiveButton("删除", (d, w) -> bg("delete_account", new Object[]{uid}, j -> { onSimple(j); refreshAccounts(); }))
                .setNegativeButton("取消", null).show();
    }

    private String nz(String s) { return s == null ? "" : s; }

    private void updateProgress(String uid, JSONObject a) {
        TextView t = progTexts.get(uid);
        ProgressBar p = progBars.get(uid);
        if (t == null || p == null) return;
        boolean running = a.optBoolean("running");
        int elapsed = a.optInt("elapsed");
        String stage = a.optString("stage");
        JSONObject prog = a.optJSONObject("progress");
        t.setMaxLines(3);
        t.setEllipsize(android.text.TextUtils.TruncateAt.END);
        if (prog == null || prog.length() == 0) {
            if (running) {
                String s = stage.isEmpty() ? "正在启动刷课…" : stage;
                t.setText(s + (elapsed > 0 ? "  ·  已运行 " + elapsed + "s" : ""));
                p.setIndeterminate(true);
            } else {
                t.setText("等待开始");
                p.setIndeterminate(false);
                p.setProgress(0);
            }
            return;
        }
        int total = 0, done = 0;
        String firstTitle = "";
        String firstChapter = "";
        StringBuilder sb = new StringBuilder();
        Iterator<String> it = prog.keys();
        while (it.hasNext()) {
            JSONObject cp = prog.optJSONObject(it.next());
            if (cp == null) continue;
            total += cp.optInt("total");
            done += cp.optInt("done");
            if (firstTitle.isEmpty()) {
                firstTitle = cp.optString("title");
                firstChapter = cp.optString("chapter");
            }
            if (sb.length() > 0) sb.append(" · ");
            sb.append(cp.optString("title")).append(" ").append(cp.optInt("done")).append("/").append(cp.optInt("total"));
        }
        int pct = total > 0 ? (int) (done * 100L / total) : 0;
        if (running && total == 0) {
            String s = firstChapter.isEmpty() ? (stage.isEmpty() ? "正在读取章节…" : stage) : firstChapter;
            t.setText(firstTitle + "  ·  " + s + (elapsed > 0 ? "  ·  " + elapsed + "s" : ""));
            p.setIndeterminate(true);
            return;
        }
        if (running && done == 0) {
            String s = firstChapter.isEmpty() ? (stage.isEmpty() ? "正在启动…" : stage) : firstChapter;
            t.setText(firstTitle + "  ·  " + s + (elapsed > 0 ? "  ·  " + elapsed + "s" : ""));
            p.setIndeterminate(false);
            p.setProgress(0);
            return;
        }
        t.setText(sb.toString() + "  ·  " + pct + "%" + (running && elapsed > 0 ? "  ·  " + elapsed + "s" : ""));
        p.setIndeterminate(false);
        p.setProgress(pct);
    }

    private void startPolling() {
        final Runnable[] poll = new Runnable[1];
        poll[0] = new Runnable() { public void run() {
            bg("state", new Object[0], new Callback() { public void onResult(String json) {
                try {
                    JSONArray arr = new JSONObject(json).optJSONArray("accounts");
                    if (arr != null) for (int i = 0; i < arr.length(); i++) {
                        JSONObject a = arr.getJSONObject(i);
                        String uid = a.optString("uid");
                        TextView b = badges.get(uid);
                        if (b != null) {
                            boolean run = a.optBoolean("running");
                            boolean err = !a.optString("last_error").isEmpty();
                            b.setText(run ? "运行中" : (err ? "异常" : "空闲"));
                            b.setTextColor(run ? Theme.OK : (err ? Theme.DANGER : Theme.SUB));
                            b.setBackground(Theme.pill(MainActivity.this, run ? Theme.OK : (err ? Theme.DANGER : Theme.SUB), 44));
                        }
                        updateProgress(uid, a);
                    }
                } catch (Exception ignored) {}
            }});
            ui.postDelayed(poll[0], 2500);
        }};
        ui.postDelayed(poll[0], 2500);
    }
}