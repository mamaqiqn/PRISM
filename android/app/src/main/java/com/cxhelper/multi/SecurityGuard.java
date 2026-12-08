package com.cxhelper.multi;

import android.content.Context;
import android.content.pm.PackageInfo;
import android.content.pm.PackageManager;
import android.content.pm.Signature;
import android.content.pm.SigningInfo;
import android.os.Build;
import android.os.Debug;

import java.security.MessageDigest;

/**
 * v3.3 加固：签名校验（防二次打包分发）、反调试与运行环境识别。
 * 只使用系统公开 API，不涉及 root / 提权。
 */
public final class SecurityGuard {

    /** 官方签名证书 SHA-256（apksigner verify --print-certs 输出） */
    private static final String EXPECT = "fd736499a5cf1dbd972511359c7c0ef26b2f96a2ce6d83840db8c245d8903c48";

    /** 允许自签调试包（作者本地调试时置 true 可绕过签名校验） */
    public static final boolean ALLOW_REBUILD = false;

    private SecurityGuard() {
    }

    /** 当前安装包的签名是否与官方证书一致 */
    public static boolean signatureOk(Context ctx) {
        if (ALLOW_REBUILD) return true;
        try {
            PackageManager pm = ctx.getPackageManager();
            byte[] cert;
            if (Build.VERSION.SDK_INT >= 28) {
                PackageInfo pi = pm.getPackageInfo(ctx.getPackageName(),
                        PackageManager.GET_SIGNING_CERTIFICATES);
                SigningInfo si = pi.signingInfo;
                if (si == null) return true;
                Signature[] arr = si.hasMultipleSigners()
                        ? si.getApkContentsSigners() : si.getSigningCertificateHistory();
                if (arr == null || arr.length == 0) return true;
                cert = arr[0].toByteArray();
            } else {
                PackageInfo pi = pm.getPackageInfo(ctx.getPackageName(),
                        PackageManager.GET_SIGNATURES);
                if (pi.signatures == null || pi.signatures.length == 0) return true;
                cert = pi.signatures[0].toByteArray();
            }
            MessageDigest md = MessageDigest.getInstance("SHA-256");
            byte[] h = md.digest(cert);
            StringBuilder sb = new StringBuilder(h.length * 2);
            for (byte b : h) {
                String s = Integer.toHexString(b & 0xff);
                if (s.length() == 1) sb.append('0');
                sb.append(s);
            }
            return EXPECT.equalsIgnoreCase(sb.toString());
        } catch (Throwable t) {
            // 取不到签名时不阻断，避免误伤正常用户
            return true;
        }
    }

    /** 是否有调试器attach */
    public static boolean debuggerAttached() {
        try {
            if (Debug.isDebuggerConnected() || Debug.waitingForDebugger()) return true;
        } catch (Throwable ignore) {
        }
        try {
            java.io.BufferedReader r = new java.io.BufferedReader(
                    new java.io.FileReader("/proc/self/status"));
            String line;
            while ((line = r.readLine()) != null) {
                if (line.startsWith("TracerPid:")) {
                    String v = line.substring(10).trim();
                    r.close();
                    return !"0".equals(v);
                }
            }
            r.close();
        } catch (Throwable ignore) {
        }
        return false;
    }

    /** 是否疑似模拟器（仅记录，不阻断） */
    public static boolean emulatorLike() {
        String fp = Build.FINGERPRINT == null ? "" : Build.FINGERPRINT.toLowerCase();
        String model = Build.MODEL == null ? "" : Build.MODEL.toLowerCase();
        String hw = Build.HARDWARE == null ? "" : Build.HARDWARE.toLowerCase();
        return fp.contains("generic") || fp.contains("emulator") || fp.contains("vbox")
                || model.contains("sdk") || hw.contains("goldfish") || hw.contains("ranchu");
    }
}