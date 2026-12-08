package com.cxhelper.multi;

import android.app.Activity;
import android.content.ActivityNotFoundException;
import android.content.Context;
import android.content.Intent;
import android.net.Uri;
import android.util.Log;
import android.widget.Toast;

import java.util.ArrayList;
import java.util.List;

/**
 * v3.6 取件码 / 待取深链启动器。
 *
 * 实现参照 EidenLiu/pickup-code-launcher 的 DeepLinkLauncher + Destination（GitHub 公开仓库）：
 * 1) 逐个尝试该目标的多条 app deep link，并 setPackage 绑定官方包名，避免被别家 App 抢解析；
 * 2) 全部失败时，只有菜鸟允许“直接打开官方 App”，并提示在 App 内查看；
 * 3) 再失败用它自己的 HTTPS 页面交给官方 App 的 H5 容器渲染（同样 setPackage）；
 * 4) 最后才交给外部浏览器；都失败才提示打不开。
 */
public final class PickupLauncher {

    private static final String TAG = "PickupDeepLink";

    public static final class Dest {
        final String title;
        final String pkg;
        final String[] uris;
        final String web;
        final boolean openAppIfNoDeepLink;

        Dest(String title, String pkg, String[] uris, String web, boolean openAppIfNoDeepLink) {
            this.title = title;
            this.pkg = pkg;
            this.uris = uris;
            this.web = web;
            this.openAppIfNoDeepLink = openAppIfNoDeepLink;
        }
    }

    private static final List<String> KEYS = new ArrayList<>();
    private static final List<Dest> LIST = new ArrayList<>();

    private static void add(String key, Dest d) {
        KEYS.add(key);
        LIST.add(d);
    }

    static {
        // ---- 菜鸟：身份码 ----
        add("cainiao", new Dest(
                "菜鸟身份码",
                "com.cainiao.wireless",
                new String[]{"cainiao://desktop/station_code"},
                "https://market.m.taobao.com/app/cn-yz/multi-activity/authCode.html?bizEntry=ALIPAY_GUOGUO",
                true));

        // ---- 淘宝：取件码（H5 直链 + 双 scheme） ----
        add("taobao", new Dest(
                "淘宝取件码",
                "com.taobao.taobao",
                new String[]{
                        "taobao://m.taobao.com/tbopen/index.html?h5Url=https%3A%2F%2Fpages-fast.m.taobao.com%2Fwow%2Fz%2Funiapp%2F1011717%2Flast-mile-fe%2Fend-collect-platform%2Fidentity-code%3Fx-ssr%3Dtrue",
                        "tbopen://m.taobao.com/tbopen/index.html?h5Url=https%3A%2F%2Fpages-fast.m.taobao.com%2Fwow%2Fz%2Funiapp%2F1011717%2Flast-mile-fe%2Fend-collect-platform%2Fidentity-code%3Fx-ssr%3Dtrue"
                },
                "https://pages-fast.m.taobao.com/wow/z/uniapp/1011717/last-mile-fe/end-collect-platform/identity-code?x-ssr=true",
                false));

        // ---- 淘宝：待取列表 ----
        add("taobao-wait", new Dest(
                "淘宝待取快递",
                "com.taobao.taobao",
                new String[]{
                        "taobao://m.taobao.com/tbopen/index.html?h5Url=https%3A%2F%2Fpages-fast.m.taobao.com%2Fwow%2Fz%2Funiapp%2F1100333%2Flast-mile-fe%2Fm-end-school-tab%2Fhome",
                        "tbopen://m.taobao.com/tbopen/index.html?h5Url=https%3A%2F%2Fpages-fast.m.taobao.com%2Fwow%2Fz%2Funiapp%2F1100333%2Flast-mile-fe%2Fm-end-school-tab%2Fhome"
                },
                "https://pages-fast.m.taobao.com/wow/z/uniapp/1100333/last-mile-fe/m-end-school-tab/home",
                false));

        // ---- 拼多多：身份码（3 条，由精确到宽松） ----
        add("pdd", new Dest(
                "拼多多身份码",
                "com.xunmeng.pinduoduo",
                new String[]{
                        "pinduoduo://com.xunmeng.pinduoduo/mdkd/package?tab=ID_CODE&entry_source=11&refer_page_name=login&refer_page_sn=10169",
                        "pinduoduo://com.xunmeng.pinduoduo/mdkd/package?tab=ID_CODE&entry_source=11",
                        "pinduoduo://com.xunmeng.pinduoduo/mdkd/package"
                },
                "https://m.pinduoduo.net/mdkd/package?entry_source=18&extra_params=from_wx_jump%3D1&p_channel=0",
                false));

        // ---- 拼多多：待取列表 ----
        add("pdd-wait", new Dest(
                "拼多多待取快递",
                "com.xunmeng.pinduoduo",
                new String[]{"pinduoduo://com.xunmeng.pinduoduo/mdkd/package"},
                "https://m.pinduoduo.net/mdkd/package?entry_source=18&extra_params=from_wx_jump%3D1&p_channel=0",
                false));

        // ---- 京东：待取（openjd 而不是 openapp.jdmobile） ----
        add("jd-wait", new Dest(
                "京东待取快递",
                "com.jingdong.app.mall",
                new String[]{"openjd://virtual?params=%7B%22category%22%3A%22jump%22%2C%22des%22%3A%22orderlist%22%7D"},
                "https://order.jd.com/center/list.action",
                false));

        // ---- 小红书：待取（原仓库同样支持） ----
        add("xhs-wait", new Dest(
                "小红书待取快递",
                "com.xingin.xhs",
                new String[]{"xhsdiscover://rn/lancer-order/order/list"},
                "https://www.xiaohongshu.com/",
                false));
    }

    private PickupLauncher() {
    }

    public static Dest find(String key) {
        if (key == null) return null;
        int idx = KEYS.indexOf(key);
        return idx >= 0 ? LIST.get(idx) : null;
    }

    /** 返回 true 表示已成功打开（App 深链 / App / 网页任一路径） */
    public static boolean open(Context ctx, String key) {
        Dest d = find(key);
        if (d == null) return false;

        for (String uri : d.uris) {
            if (tryOpen(ctx, uri, d.pkg)) return true;
        }

        if (d.openAppIfNoDeepLink && tryOpenInstalledApp(ctx, d.pkg)) {
            toast(ctx, d.title + " 没有公开直达链接，已打开官方 App，请在 App 内查看取件码");
            return true;
        }

        // 让官方 App 自己的 H5 容器渲染该页面
        if (tryOpen(ctx, d.web, d.pkg)) return true;

        // 最后交给外部浏览器
        if (tryOpen(ctx, d.web, null)) return true;

        toast(ctx, "暂时无法打开" + d.title);
        return false;
    }

    private static boolean tryOpenInstalledApp(Context ctx, String pkg) {
        try {
            Intent i = ctx.getPackageManager().getLaunchIntentForPackage(pkg);
            if (i == null) {
                Log.i(TAG, "no launch activity for " + pkg);
                return false;
            }
            i.addFlags(Intent.FLAG_ACTIVITY_CLEAR_TOP | Intent.FLAG_ACTIVITY_SINGLE_TOP);
            if (!(ctx instanceof Activity)) i.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
            ctx.startActivity(i);
            return true;
        } catch (ActivityNotFoundException | SecurityException | IllegalArgumentException e) {
            Log.w(TAG, "launch app failed " + pkg, e);
            return false;
        }
    }

    private static boolean tryOpen(Context ctx, String uri, String pkg) {
        if (uri == null || uri.isEmpty()) return false;
        try {
            Intent i = new Intent(Intent.ACTION_VIEW, Uri.parse(uri));
            if (pkg != null) i.setPackage(pkg);
            i.addFlags(Intent.FLAG_ACTIVITY_CLEAR_TOP | Intent.FLAG_ACTIVITY_SINGLE_TOP);
            if (!(ctx instanceof Activity)) i.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
            if (i.resolveActivity(ctx.getPackageManager()) == null) {
                Log.i(TAG, "unresolved " + uri + " pkg=" + pkg);
                return false;
            }
            ctx.startActivity(i);
            Log.i(TAG, "opened " + uri + " pkg=" + pkg);
            return true;
        } catch (ActivityNotFoundException | SecurityException | IllegalArgumentException e) {
            Log.w(TAG, "open failed " + uri + " pkg=" + pkg, e);
            return false;
        }
    }

    private static void toast(Context ctx, final String msg) {
        try {
            Toast.makeText(ctx, msg, Toast.LENGTH_LONG).show();
        } catch (Throwable ignore) {
        }
    }
}