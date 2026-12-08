package com.cxhelper.multi;

import android.content.Context;

import java.io.ByteArrayInputStream;
import java.io.ByteArrayOutputStream;
import java.io.InputStream;
import java.util.zip.GZIPInputStream;

/**
 * v3.3 加固：界面资源加密加载。
 * assets 里不再放明文 index.html，改为 gzip + XOR 的 index.dat；
 * 运行时在内存中解密后交给 WebView.loadDataWithBaseURL，解压 APK 直接看 assets 只能得到乱码。
 */
public final class AssetsGuard {

    private static final String UI_ASSET = "ui/index.dat";
    private static final String UI_PLAIN = "ui/index.html";

    /** 异或密钥（分片拼接，避免被一条 grep 直接命中） */
    private static byte[] key() {
        String a = "LUMEN-3.3";
        String b = "-glass-ui-";
        String c = "guard-2026";
        return (a + b + c).getBytes();
    }

    private AssetsGuard() {
    }

    /** 读取并解密界面。失败返回 null，由调用方回退到明文资源。 */
    public static String loadUi(Context ctx) {
        InputStream is = null;
        ByteArrayOutputStream raw = new ByteArrayOutputStream();
        try {
            is = ctx.getAssets().open(UI_ASSET);
            byte[] buf = new byte[1 << 15];
            int n;
            while ((n = is.read(buf)) > 0) raw.write(buf, 0, n);
            byte[] data = raw.toByteArray();
            byte[] k = key();
            for (int i = 0; i < data.length; i++) {
                data[i] ^= k[i % k.length];
            }
            GZIPInputStream gz = new GZIPInputStream(new ByteArrayInputStream(data));
            ByteArrayOutputStream out = new ByteArrayOutputStream(data.length * 2);
            while ((n = gz.read(buf)) > 0) out.write(buf, 0, n);
            gz.close();
            return new String(out.toByteArray(), "UTF-8");
        } catch (Throwable t) {
            return null;
        } finally {
            try {
                if (is != null) is.close();
            } catch (Throwable ignore) {
            }
        }
    }

    /** 明文回退路径（仅调试用；正式包内不存在该文件） */
    public static boolean hasPlainUi(Context ctx) {
        try {
            ctx.getAssets().open(UI_PLAIN).close();
            return true;
        } catch (Throwable t) {
            return false;
        }
    }
}