package com.cxhelper.multi;

import android.animation.ValueAnimator;
import android.content.Context;
import android.graphics.Bitmap;
import android.graphics.BitmapFactory;
import android.graphics.Canvas;
import android.graphics.Color;
import android.graphics.LinearGradient;
import android.graphics.Paint;
import android.graphics.Path;
import android.graphics.RectF;
import android.graphics.SweepGradient;
import android.graphics.Shader;
import android.graphics.Typeface;
import android.os.SystemClock;
import android.view.View;
import android.view.animation.LinearInterpolator;

/**
 * 启动页（v3.13）：与 App 图标联动的入场动画。
 * 节奏：图标从 0.55 缩放回弹浮现（easeOutBack）→ 玻璃扫光掠过图标 → 图标外光环扩散 +
 * 环形扫光绕图标旋转 → 粒子从图标边缘迸散 → PRISM 回弹淡入 → 紫线弹性展开 →
 * 副标题 / 说明 / 版本号。入场结束后图标轻微呼吸、光环与扫光持续，等待主界面期间不定格。
 */
public class SplashView extends View {

    private final Paint fill = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final Paint tp = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final Paint ip = new Paint(Paint.ANTI_ALIAS_FLAG | Paint.FILTER_BITMAP_FLAG);
    private final Paint sheen = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final Path wave = new Path();
    private final Path clipPath = new Path();
    private final RectF iconDst = new RectF();
    private final RectF iconR = new RectF();
    private final float d;

    private Bitmap icon;
    private ValueAnimator ticker;
    private long t0 = -1;
    private float vw, vh;
    private String ver = "v3.13";

    private static final float ENTER_MS = 2600f;

    private static final int INK = Color.parseColor("#231A38");
    private static final int GREY = Color.parseColor("#8E87A6");
    private static final int ACC = Color.parseColor("#7C3AED");
    private static final int ACC_SOFT = Color.parseColor("#CBB7FA");
    private static final int BG1 = Color.parseColor("#FCFBFF");
    private static final int BG2 = Color.parseColor("#EFE6FD");

    public SplashView(Context c) {
        super(c);
        d = c.getResources().getDisplayMetrics().density;
        setBackgroundColor(BG1);
        tp.setTypeface(Typeface.DEFAULT_BOLD);
        tp.setTextAlign(Paint.Align.CENTER);
        ip.setFilterBitmap(true);
        try {
            icon = BitmapFactory.decodeResource(c.getResources(), R.mipmap.ic_launcher);
        } catch (Throwable ignore) {
            icon = null;
        }
        try {
            ver = "v" + c.getPackageManager().getPackageInfo(c.getPackageName(), 0).versionName;
        } catch (Throwable ignore) {
            // 取不到就沿用常量
        }
    }

    public void start() {
        if (ticker != null) return;
        t0 = SystemClock.uptimeMillis();
        ticker = ValueAnimator.ofFloat(0f, 1f);
        ticker.setDuration(1000);
        ticker.setRepeatCount(ValueAnimator.INFINITE);
        ticker.setInterpolator(new LinearInterpolator());
        ticker.addUpdateListener(a -> invalidate());
        ticker.start();
        invalidate();
    }

    public void stop() {
        try {
            if (ticker != null) {
                ticker.cancel();
                ticker = null;
            }
        } catch (Throwable ignore) {
        }
    }

    public long elapsedMs() {
        return t0 < 0 ? 0 : (SystemClock.uptimeMillis() - t0);
    }

    @Override
    protected void onSizeChanged(int w, int h, int ow, int oh) {
        super.onSizeChanged(w, h, ow, oh);
        vw = w;
        vh = h;
    }

    private static float clamp(float x) {
        return x < 0 ? 0 : (x > 1 ? 1 : x);
    }

    private static float smooth(float x) {
        x = clamp(x);
        return x * x * (3f - 2f * x);
    }

    /** 回弹缓动：值会略微超过 1 再回落到 1 */
    private static float easeOutBack(float x) {
        x = clamp(x);
        float c1 = 1.70158f;
        float c3 = c1 + 1f;
        return 1f + c3 * (float) Math.pow(x - 1f, 3) + c1 * (float) Math.pow(x - 1f, 2);
    }

    private static float easeOutCubic(float x) {
        x = clamp(x);
        return 1f - (float) Math.pow(1f - x, 3);
    }

    @Override
    protected void onDraw(Canvas cv) {
        float w = vw > 0 ? vw : getWidth(), h = vh > 0 ? vh : getHeight();
        if (w <= 0 || h <= 0) return;
        long now = t0 < 0 ? 0 : (SystemClock.uptimeMillis() - t0);
        float ms = Math.min(ENTER_MS, now);
        float tt = now / 1000f;

        /* ---- 底色 ---- */
        fill.setStyle(Paint.Style.FILL);
        fill.setShader(new LinearGradient(0, 0, 0, h, BG1, BG2, Shader.TileMode.CLAMP));
        cv.drawRect(0, 0, w, h, fill);
        fill.setShader(null);

        /* ---- 波浪 ---- */
        float drift = ((tt % 6f) / 6f) * w * 0.28f;
        drawWave(cv, w, h * 0.15f, h * 0.048f, drift, ms);
        drawWave(cv, w, h * 0.80f, h * 0.042f, drift * 0.72f + w * 0.1f, ms);

        /* ================= 图标（主视觉） ================= */
        float cx = w / 2f;
        float iconCy = h * 0.34f;
        float baseSize = Math.min(132 * d, w * 0.36f);
        float pop = clamp((ms - 60f) / 820f);
        float ipScale = easeOutBack(pop);
        float ia = smooth((ms - 60f) / 380f);
        float breathe = ms >= ENTER_MS ? 1f + (float) Math.sin(tt * 1.5f) * 0.016f : 1f;
        float size = baseSize * (0.55f + 0.45f * ipScale) * breathe;
        float radius = size * 0.235f;

        /* 图标下方的柔和投影 */
        if (ia > 0.05f) {
            fill.setStyle(Paint.Style.FILL);
            fill.setColor(Color.parseColor("#7C3AED"));
            fill.setAlpha((int) (46 * ia));
            RectF sh = new RectF(cx - size * 0.40f, iconCy + size * 0.42f, cx + size * 0.40f, iconCy + size * 0.56f);
            cv.drawOval(sh, fill);
        }

        /* 图标外光环扩散（两圈错相，围绕图标） */
        if (ms > 520 && ia > 0.2f) {
            for (int k = 0; k < 2; k++) {
                float tk = ((ms - 520f - k * 420f) / 1750f);
                if (tk <= 0 || tk >= 1) continue;
                float r = size * (0.62f + tk * 0.85f);
                fill.setColor(ACC_SOFT);
                fill.setAlpha((int) (86 * (1f - tk) * ia));
                cv.drawCircle(cx, iconCy, r, fill);
            }
        }

        /* 环形扫光绕图标旋转 */
        float ringR = size * 0.78f;
        fill.setStyle(Paint.Style.STROKE);
        fill.setStrokeWidth(2.2f * d);
        fill.setAlpha((int) (80 * smooth((ms - 700f) / 700f)));
        fill.setShader(new SweepGradient(cx, iconCy,
                new int[]{Color.TRANSPARENT, Color.argb(170, 167, 139, 250), Color.TRANSPARENT},
                new float[]{0f, 0.08f, 0.18f}));
        cv.save();
        cv.rotate((tt * 78f) % 360f, cx, iconCy);
        cv.drawCircle(cx, iconCy, ringR, fill);
        cv.restore();
        fill.setShader(null);
        fill.setStyle(Paint.Style.FILL);

        /* 图标本体 + 玻璃扫光 */
        if (icon != null && ia > 0) {
            iconDst.set(cx - size / 2f, iconCy - size / 2f, cx + size / 2f, iconCy + size / 2f);
            clipPath.reset();
            clipPath.addRoundRect(iconDst, radius, radius, Path.Direction.CW);
            ip.setAlpha((int) (255 * ia));
            cv.save();
            cv.clipPath(clipPath);
            cv.drawBitmap(icon, null, iconDst, ip);

            /* 扫光：t=680..1360 从左到右掠过 */
            float st = clamp((ms - 680f) / 680f);
            if (st > 0 && st < 1) {
                float band = size * 0.55f;
                float sx = iconDst.left - band + st * (size + band * 2f);
                sheen.setShader(new LinearGradient(sx, iconDst.top, sx + band, iconDst.bottom,
                        new int[]{Color.TRANSPARENT, Color.argb(190, 255, 255, 255), Color.TRANSPARENT},
                        new float[]{0f, 0.5f, 1f}, Shader.TileMode.CLAMP));
                cv.rotate(-18f, cx, iconCy);
                cv.drawRect(iconDst, sheen);
                cv.rotate(18f, cx, iconCy);
                sheen.setShader(null);
            }
            /* 图标高光描边 */
            fill.setStyle(Paint.Style.STROKE);
            fill.setStrokeWidth(1.4f * d);
            fill.setColor(Color.argb((int) (70 * ia), 255, 255, 255));
            cv.drawRoundRect(iconDst, radius, radius, fill);
            fill.setStyle(Paint.Style.FILL);
            cv.restore();
        }

        /* 粒子从图标边缘迸散 */
        float pT = clamp((ms - 900f) / 1200f);
        if (pT > 0 && pT < 1) {
            for (int i = 0; i < 26; i++) {
                float seed = ((i * 0.6180339f) % 1f);
                float ang = seed * 6.2832f + i * 0.4f;
                float speed = 50 + seed * 145;
                float dist = easeOutCubic(pT) * speed * d;
                float px = cx + (float) Math.cos(ang) * (size * 0.42f + dist);
                float py = iconCy + (float) Math.sin(ang) * (size * 0.42f + dist) * 0.72f;
                fill.setColor(i % 3 == 0 ? ACC : ACC_SOFT);
                fill.setAlpha((int) (205 * (1f - pT) * (0.5f + seed * 0.5f)));
                cv.drawCircle(px, py, (1.2f + seed * 1.8f) * d, fill);
            }
        }

        /* ================= 文案区 ================= */
        float titleY = iconCy + size * 0.5f + 62 * d;

        /* ---- 品牌小字 ---- */
        float a0 = smooth(ms / 420f);
        float bx = 24 * d, by = (h * 0.055f) + 8 * d;
        fill.setColor(ACC);
        fill.setAlpha((int) (255 * a0));
        cv.drawCircle(bx + 3 * d, by - 4 * d, 3.2f * d, fill);
        tp.setTextAlign(Paint.Align.LEFT);
        tp.setTypeface(Typeface.DEFAULT_BOLD);
        tp.setTextSize(11.5f * d);
        tp.setColor(GREY);
        tp.setAlpha((int) (255 * a0));
        cv.drawText("PRISM  /  本机环境", bx + 12 * d, by, tp);

        /* ---- 大标题 ---- */
        tp.setTextAlign(Paint.Align.CENTER);
        tp.setTypeface(Typeface.DEFAULT_BOLD);
        tp.setTextSize(38 * d);
        tp.setColor(INK);
        float tx = clamp((ms - 1080f) / 720f);
        float a1 = easeOutCubic(tx);
        float back = easeOutBack(tx);
        tp.setAlpha((int) (255 * a1));
        float br = ms >= ENTER_MS ? (float) Math.sin(tt * 1.6f) * 0.7f * d : 0f;
        float tY = titleY + (1f - back) * 18 * d + br;
        cv.drawText("PRISM", w / 2f, tY, tp);

        /* ---- 紫线弹性展开 ---- */
        float a2 = clamp((ms - 1500f) / 550f);
        float lineW = easeOutBack(a2);
        float lw = 100 * d;
        float lx = w / 2f - lw / 2f;
        float ly = tY + 15 * d;
        fill.setShader(new LinearGradient(lx, ly, lx + lw, ly, ACC, ACC_SOFT, Shader.TileMode.CLAMP));
        fill.setAlpha((int) (255 * clamp(a2 * 2f)));
        cv.drawRect(lx, ly, lx + lw * lineW, ly + 2.4f * d, fill);
        fill.setShader(null);

        /* ---- 副标题与说明 ---- */
        float a3 = clamp((ms - 1650f) / 620f);
        tp.setTypeface(Typeface.DEFAULT_BOLD);
        tp.setTextSize(15.5f * d);
        tp.setColor(INK);
        tp.setAlpha((int) (255 * a3));
        cv.drawText("PRISM · Multi-account", w / 2f, tY + 46 * d + (1f - a3) * 9 * d, tp);

        tp.setTypeface(Typeface.DEFAULT);
        tp.setTextSize(11.8f * d);
        tp.setColor(GREY);
        tp.setAlpha((int) (255 * clamp((ms - 1850f) / 650f)));
        cv.drawText("Multi-account study console", w / 2f, tY + 69 * d, tp);

        /* ---- 紫光点漂移 ---- */
        float dot = ms >= 1800 ? (float) ((1 - Math.cos(tt * 0.9f)) / 2) : easeOutCubic(clamp((ms - 400f) / 1400f));
        float px2 = w * 0.50f + w * 0.33f * dot;
        float py2 = h * 0.30f + (float) Math.sin(tt * 1.9f) * 11 * d;
        fill.setAlpha((int) (255 * smooth((ms - 400f) / 320f)));
        fill.setColor(ACC_SOFT);
        cv.drawCircle(px2, py2, 9.5f * d, fill);
        fill.setColor(ACC);
        cv.drawCircle(px2, py2, 3.6f * d, fill);

        /* ---- 底部版本 ---- */
        tp.setTextAlign(Paint.Align.CENTER);
        tp.setTypeface(Typeface.DEFAULT);
        tp.setTextSize(11 * d);
        tp.setColor(GREY);
        tp.setAlpha((int) (255 * clamp((ms - 2100f) / 500f)));
        cv.drawText(ver, w / 2f, h - 42 * d, tp);
    }

    private void drawWave(Canvas cv, float w, float y, float amp, float drift, float ms) {
        wave.reset();
        wave.moveTo(-w * 0.3f + drift, y - amp * 0.6f);
        wave.cubicTo(w * 0.15f + drift, y - amp * 1.9f,
                w * 0.42f + drift, y + amp * 1.9f,
                w * 0.66f + drift, y - amp * 0.3f);
        wave.cubicTo(w * 0.84f + drift, y - amp * 1.5f,
                w * 1.0f + drift, y + amp * 0.9f,
                w * 1.3f + drift, y - amp * 0.4f);
        wave.lineTo(w * 1.3f + drift, y + amp * 4f);
        wave.lineTo(-w * 0.3f + drift, y + amp * 4f);
        wave.close();

        fill.setShader(new LinearGradient(0, y - amp * 2f, 0, y + amp * 4f,
                Color.parseColor("#F6F0FE"), Color.parseColor("#EADFFC"), Shader.TileMode.CLAMP));
        fill.setAlpha((int) (255 * smooth(ms / 620f) * 0.9f));
        cv.drawPath(wave, fill);
        fill.setShader(null);
    }
}