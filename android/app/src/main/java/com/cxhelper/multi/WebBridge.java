package com.cxhelper.multi;

import android.os.Build;
import android.os.Vibrator;
import android.webkit.JavascriptInterface;
import android.widget.Toast;

import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.FileInputStream;
import java.io.FileOutputStream;
import java.nio.charset.StandardCharsets;

/**
 * v3.0：WebView 界面与 Python 后端之间的桥。
 * 页面通过 CX.call(id, fn, argsJson) 发起调用，结果经 window.__cxResult(id, json) 回传。
 */
public class WebBridge {
    private static final String WALL_FILE = "cx_wallpaper.dat";
    private final MainActivity act;

    WebBridge(MainActivity a) { this.act = a; }

    @JavascriptInterface
    public void call(String id, String fn, String argsJson) {
        act.runBridge(id, fn, argsJson);
    }

    @JavascriptInterface
    public void toast(final String msg) {
        act.runOnUiThread(new Runnable() { public void run() {
            Toast.makeText(act, msg == null ? "" : msg, Toast.LENGTH_SHORT).show();
        }});
    }

    @JavascriptInterface
    public void vibrate(int ms) {
        try {
            Vibrator v = (Vibrator) act.getSystemService(android.content.Context.VIBRATOR_SERVICE);
            if (v != null && v.hasVibrator()) v.vibrate(Math.max(1, Math.min(80, ms)));
        } catch (Throwable ignore) {
        }
    }

    /** 读取用户自定义壁纸，返回 {"data":"data:image/jpeg;base64,..."} 或 {} */
    @JavascriptInterface
    public String getWallpaper() {
        try {
            File f = new File(act.getFilesDir(), WALL_FILE);
            if (!f.exists()) return "{}";
            FileInputStream in = new FileInputStream(f);
            ByteArrayOutputStream bos = new ByteArrayOutputStream();
            byte[] buf = new byte[8192];
            int n;
            while ((n = in.read(buf)) > 0) bos.write(buf, 0, n);
            in.close();
            String b64 = android.util.Base64.encodeToString(bos.toByteArray(), android.util.Base64.NO_WRAP);
            return "{\"data\":\"data:image/jpeg;base64," + b64 + "\"}";
        } catch (Throwable t) {
            return "{}";
        }
    }

    /** 保存用户自定义壁纸（dataURL base64） */
    @JavascriptInterface
    public void saveWallpaper(String dataUrl) {
        try {
            if (dataUrl == null || dataUrl.isEmpty()) return;
            int comma = dataUrl.indexOf(',');
            String b64 = comma >= 0 ? dataUrl.substring(comma + 1) : dataUrl;
            byte[] raw = android.util.Base64.decode(b64, android.util.Base64.DEFAULT);
            FileOutputStream out = new FileOutputStream(new File(act.getFilesDir(), WALL_FILE));
            out.write(raw);
            out.close();
        } catch (Throwable ignore) {
        }
    }

    /** v3.6：按目标 key 打开取件码/待取（深链多级回退，移植自 pickup-code-launcher） */
    @JavascriptInterface
    public boolean openPickup(String key) {
        try {
            return PickupLauncher.open(act, key);
        } catch (Throwable t) {
            return false;
        }
    }

    /** v3.5：打开第三方 App（取件码/待取入口），失败回落网页 */
    @JavascriptInterface
    public boolean openApp(String pkg, String scheme, String web) {
        try {
            return act.openApp(pkg, scheme, web);
        } catch (Throwable t) {
            return false;
        }
    }

    @JavascriptInterface
    public String info() {
        return "{\"version\":\"3.0\",\"sdk\":" + Build.VERSION.SDK_INT
                + ",\"model\":\"" + (Build.MODEL == null ? "" : Build.MODEL.replace("\"", "")) + "\"}";
    }

    @JavascriptInterface
    public void openUrl(String url) {
        act.openExternal(url);
    }

    /** 电池白名单 / 前台服务状态 */
    @JavascriptInterface
    public String batteryStatus() {
        return "{\"ignoring\":" + act.isIgnoringBattery()
                + ",\"service\":" + KeepAliveService.running
                + ",\"sdk\":" + Build.VERSION.SDK_INT + "}";
    }

    @JavascriptInterface
    public void requestIgnoreBattery() {
        act.runOnUiThread(new Runnable() { public void run() { act.requestIgnoreBattery(); } });
    }

    @JavascriptInterface
    public void openBatterySettings() {
        act.runOnUiThread(new Runnable() { public void run() { act.openBatterySettings(); } });
    }

    @JavascriptInterface
    public void startKeepAlive() {
        KeepAliveService.ensure(act);
    }

    @JavascriptInterface
    public void openSearch(String app, String keyword) {
        act.runOnUiThread(new Runnable() { public void run() { act.startSearch(app, keyword); } });
    }

    @JavascriptInterface
    public String autoSearchStatus() {
        return act.autoSearchStatusJson();
    }

    @JavascriptInterface
    public void openAutoSearchSettings() {
        act.runOnUiThread(new Runnable() { public void run() { act.openAccessibilitySettings(); } });
    }

    @JavascriptInterface
    public void copyText(String text) {
        try {
            android.content.ClipboardManager cm = (android.content.ClipboardManager)
                    act.getSystemService(android.content.Context.CLIPBOARD_SERVICE);
            if (cm != null) cm.setPrimaryClip(android.content.ClipData.newPlainText("cx", text == null ? "" : text));
        } catch (Throwable ignore) {
        }
    }
}