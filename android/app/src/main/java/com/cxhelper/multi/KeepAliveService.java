package com.cxhelper.multi;

import android.app.AlarmManager;
import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.app.Service;
import android.content.Context;
import android.content.Intent;
import android.os.Build;
import android.os.IBinder;
import android.os.PowerManager;
import android.os.SystemClock;

/**
 * 3.0 强保活前台服务：
 * - 常驻通知 + foregroundServiceType=dataSync|specialUse（绕开 dataSync 的 6 小时时限）
 * - 持有 PARTIAL_WAKE_LOCK（每次启动续 1 小时），息屏后 CPU 仍可继续跑
 * - 被从最近任务划掉后 1 秒用 AlarmManager 自动拉起
 * - 开机 / 应用更新后由 BootReceiver 再次拉起
 */
public class KeepAliveService extends Service {
    private static final String CH = "cxhelper_keepalive";
    private static final int NOTIFY_ID = 1001;
    private static final long WAKE_MS = 60L * 60L * 1000L;

    public static volatile boolean running = false;
    private static volatile String curTitle = "PRISM 正在后台运行";
    private static volatile String curText = "托管服务在后台运行，息屏也不中断";

    private PowerManager.WakeLock wake;

    /** 任何位置都能安全拉起前台服务 */
    public static void ensure(Context c) {
        try {
            Intent i = new Intent(c, KeepAliveService.class);
            if (Build.VERSION.SDK_INT >= 26) c.startForegroundService(i);
            else c.startService(i);
        } catch (Throwable ignore) {
        }
    }

    /** 运行状态文案（刷课开始/停止时可由 MainActivity 更新） */
    public static void setText(String title, String text) {
        if (title != null) curTitle = title;
        if (text != null) curText = text;
    }

    @Override public void onCreate() {
        super.onCreate();
        running = true;
        if (Build.VERSION.SDK_INT >= 26) {
            NotificationChannel ch = new NotificationChannel(CH, "后台保活", NotificationManager.IMPORTANCE_LOW);
            ch.setShowBadge(false);
            ch.setSound(null, null);
            NotificationManager nm = getSystemService(NotificationManager.class);
            if (nm != null) nm.createNotificationChannel(ch);
        }
        startForeground(NOTIFY_ID, buildNotice());
        acquireWake();
    }

    private Notification buildNotice() {
        Notification.Builder b = Build.VERSION.SDK_INT >= 26
                ? new Notification.Builder(this, CH) : new Notification.Builder(this);
        Intent open = new Intent(this, MainActivity.class);
        open.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
        PendingIntent pi = PendingIntent.getActivity(this, 0, open,
                Build.VERSION.SDK_INT >= 23 ? PendingIntent.FLAG_IMMUTABLE : 0);
        return b.setContentTitle(curTitle)
                .setContentText(curText)
                .setSmallIcon(android.R.drawable.stat_sys_download_done)
                .setOngoing(true)
                .setOnlyAlertOnce(true)
                .setContentIntent(pi)
                .build();
    }

    private void acquireWake() {
        try {
            PowerManager pm = (PowerManager) getSystemService(Context.POWER_SERVICE);
            if (pm == null) return;
            if (wake == null) {
                wake = pm.newWakeLock(PowerManager.PARTIAL_WAKE_LOCK, "cxhelper:keepalive");
                wake.setReferenceCounted(false);
            }
            if (!wake.isHeld()) wake.acquire(WAKE_MS);
        } catch (Throwable ignore) {
        }
    }

    @Override public int onStartCommand(Intent intent, int flags, int startId) {
        acquireWake();
        try { startForeground(NOTIFY_ID, buildNotice()); } catch (Throwable ignore) {}
        return START_STICKY;
    }

    @Override public void onTaskRemoved(Intent rootIntent) {
        // 被从最近任务里划掉：1 秒后自动重新拉起
        try {
            Intent i = new Intent(this, KeepAliveService.class);
            PendingIntent pi = PendingIntent.getService(this, 2, i,
                    Build.VERSION.SDK_INT >= 23 ? PendingIntent.FLAG_IMMUTABLE : 0);
            AlarmManager am = (AlarmManager) getSystemService(Context.ALARM_SERVICE);
            if (am != null) {
                am.set(AlarmManager.ELAPSED_REALTIME, SystemClock.elapsedRealtime() + 1000, pi);
            }
        } catch (Throwable ignore) {
        }
        super.onTaskRemoved(rootIntent);
    }

    @Override public void onDestroy() {
        running = false;
        try { if (wake != null && wake.isHeld()) wake.release(); } catch (Throwable ignore) {}
        super.onDestroy();
    }

    @Override public IBinder onBind(Intent intent) { return null; }
}