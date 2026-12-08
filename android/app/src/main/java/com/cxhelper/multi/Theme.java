package com.cxhelper.multi;

import android.content.Context;
import android.content.res.ColorStateList;
import android.graphics.Color;
import android.graphics.drawable.ClipDrawable;
import android.graphics.drawable.Drawable;
import android.graphics.drawable.GradientDrawable;
import android.graphics.drawable.LayerDrawable;
import android.graphics.drawable.RippleDrawable;
import android.util.TypedValue;
import android.view.Gravity;
import android.view.View;
import android.view.ViewGroup;
import android.widget.Button;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.TextView;

/** 深色玻璃风格基础控件：统一圆角、层级与按钮主次。 */
public class Theme {
    public static final int BG = Color.parseColor("#070B14");
    public static final int TEXT = Color.parseColor("#EEF2FA");
    public static final int SUB = Color.parseColor("#93A0B8");
    public static final int MUTED = Color.parseColor("#6E7A90");
    public static final int ACC1 = Color.parseColor("#7C5CFF");
    public static final int ACC2 = Color.parseColor("#4AA8FF");
    public static final int DANGER = Color.parseColor("#F2707E");
    public static final int OK = Color.parseColor("#5AD97A");
    public static final int CARD = Color.parseColor("#E60D1424");
    public static final int CARD_SOFT = Color.parseColor("#A6121A2C");

    // 弹层（浅色玻璃）
    public static final int LIGHT_BG = Color.parseColor("#F5F7FD");
    public static final int LIGHT_TEXT = Color.parseColor("#232935");
    public static final int LIGHT_SUB = Color.parseColor("#5C6579");

    public static int dp(Context c, float v) {
        return (int) TypedValue.applyDimension(TypedValue.COMPLEX_UNIT_DIP, v, c.getResources().getDisplayMetrics());
    }

    /** 普通卡片：足够不透，避免背景干扰文字。 */
    public static GradientDrawable card(Context c) {
        GradientDrawable g = new GradientDrawable(GradientDrawable.Orientation.TOP_BOTTOM,
                new int[]{Color.parseColor("#F20E1526"), Color.parseColor("#E60B1220")});
        g.setCornerRadius(dp(c, 18));
        g.setStroke(dp(c, 1), Color.argb(38, 255, 255, 255));
        return g;
    }

    /** 弹层专用：完全不透明，避免主界面文字透出来。 */
    public static GradientDrawable dialogCard(Context c) {
        GradientDrawable g = new GradientDrawable(GradientDrawable.Orientation.TOP_BOTTOM,
                new int[]{Color.parseColor("#141C30"), Color.parseColor("#0B1220")});
        g.setCornerRadius(dp(c, 20));
        g.setStroke(dp(c, 1), Color.argb(44, 255, 255, 255));
        return g;
    }

    /** 顶部主卡片：带一点品牌紫的深色渐变。 */
    public static GradientDrawable hero(Context c) {
        GradientDrawable g = new GradientDrawable(GradientDrawable.Orientation.TL_BR,
                new int[]{Color.parseColor("#F2141A33"), Color.parseColor("#F20C1222")});
        g.setCornerRadius(dp(c, 20));
        g.setStroke(dp(c, 1), Color.argb(46, 124, 92, 255));
        return g;
    }

    public static GradientDrawable inputBg(Context c) {
        GradientDrawable g = new GradientDrawable();
        g.setColor(Color.parseColor("#80121A2B"));
        g.setCornerRadius(dp(c, 12));
        g.setStroke(dp(c, 1), Color.argb(34, 255, 255, 255));
        return g;
    }

    public static GradientDrawable pill(Context c, int color, int alpha) {
        GradientDrawable g = new GradientDrawable();
        g.setColor(Color.argb(alpha, Color.red(color), Color.green(color), Color.blue(color)));
        g.setCornerRadius(dp(c, 20));
        return g;
    }

    public static TextView text(Context c, String s, float sp, int color, boolean bold) {
        TextView t = new TextView(c);
        t.setText(s);
        t.setTextSize(sp);
        t.setTextColor(color);
        t.setLineSpacing(dp(c, 2), 1f);
        if (bold) t.setTypeface(t.getTypeface(), android.graphics.Typeface.BOLD);
        return t;
    }

    public static TextView label(Context c, String s) {
        TextView t = text(c, s, 11, MUTED, false);
        t.setPadding(dp(c, 2), 0, 0, dp(c, 5));
        return t;
    }

    /** 区块标题：左侧品牌色竖条 + 主标题 + 右侧浅色说明。 */
    public static LinearLayout section(Context c, String title, String hint) {
        LinearLayout row = row(c);
        View bar = new View(c);
        bar.setBackground(pill(c, ACC1, 235));
        row.addView(bar, new LinearLayout.LayoutParams(dp(c, 3), dp(c, 14)));
        TextView t = text(c, title, 15, TEXT, true);
        LinearLayout.LayoutParams tp = new LinearLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT);
        tp.leftMargin = dp(c, 8);
        row.addView(t, tp);
        if (hint != null && hint.length() > 0) {
            TextView h = text(c, hint, 11, MUTED, false);
            LinearLayout.LayoutParams hp = new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f);
            hp.leftMargin = dp(c, 8);
            h.setGravity(Gravity.END);
            row.addView(h, hp);
        }
        return row;
    }

    public static View divider(Context c) {
        View v = new View(c);
        v.setBackgroundColor(Color.argb(20, 255, 255, 255));
        v.setLayoutParams(new LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, dp(c, 1)));
        return v;
    }

    public static Button button(Context c, String label, boolean primary, float sp) {
        return makeButton(c, label, primary ? 0 : 1, sp, TEXT);
    }

    /** 小号胶囊按钮：用于「选章」等次级操作。 */
    public static Button chip(Context c, String label, float sp) {
        Button b = makeButton(c, label, 1, sp, TEXT);
        b.setPadding(dp(c, 10), 0, dp(c, 10), 0);
        b.setMinHeight(dp(c, 32));
        b.setMinimumHeight(dp(c, 32));
        return b;
    }

    /** 无底色文字按钮：用于「删除」等破坏性但低频操作。 */
    public static Button quiet(Context c, String label, int color, float sp) {
        Button b = makeButton(c, label, 2, sp, color);
        b.setPadding(dp(c, 8), 0, dp(c, 8), 0);
        return b;
    }

    private static Button makeButton(Context c, String label, int kind, float sp, int textColor) {
        Button b = new Button(c);
        b.setText(label);
        b.setTextSize(sp);
        b.setAllCaps(false);
        b.setTypeface(b.getTypeface(), android.graphics.Typeface.BOLD);
        b.setTextColor(kind == 0 ? Color.WHITE : textColor);
        b.setPadding(dp(c, 14), 0, dp(c, 14), 0);
        GradientDrawable g = new GradientDrawable();
        int ripple;
        if (kind == 0) {
            g.setColors(new int[]{ACC1, ACC2});
            g.setOrientation(GradientDrawable.Orientation.LEFT_RIGHT);
            g.setCornerRadius(dp(c, 12));
            ripple = Color.argb(60, 255, 255, 255);
        } else if (kind == 1) {
            g.setColor(Color.parseColor("#26FFFFFF"));
            g.setCornerRadius(dp(c, 12));
            g.setStroke(dp(c, 1), Color.argb(56, 255, 255, 255));
            ripple = Color.argb(36, 255, 255, 255);
        } else {
            g.setColor(Color.TRANSPARENT);
            g.setCornerRadius(dp(c, 12));
            ripple = Color.argb(24, 255, 255, 255);
        }
        b.setBackground(new RippleDrawable(ColorStateList.valueOf(ripple), g, null));
        b.setClickable(true);
        b.setFocusable(true);
        b.setEnabled(true);
        b.setMinHeight(dp(c, 40));
        b.setMinimumHeight(dp(c, 40));
        b.setMinWidth(0);
        b.setMinimumWidth(0);
        b.setStateListAnimator(null);
        return b;
    }

    public static EditText edit(Context c, String hint) {
        EditText e = new EditText(c);
        e.setHint(hint);
        e.setTextSize(13);
        e.setTextColor(TEXT);
        e.setHintTextColor(MUTED);
        e.setSingleLine(true);
        e.setBackground(inputBg(c));
        e.setPadding(dp(c, 12), dp(c, 9), dp(c, 12), dp(c, 9));
        e.setMinHeight(dp(c, 42));
        e.setMinimumHeight(dp(c, 42));
        return e;
    }

    /** 圆角进度条：背景与进度都按 3dp 圆角裁切。 */
    public static Drawable progress(Context c, int color) {
        GradientDrawable bg = new GradientDrawable();
        bg.setColor(Color.argb(28, 255, 255, 255));
        bg.setCornerRadius(dp(c, 3));
        GradientDrawable fg = new GradientDrawable(GradientDrawable.Orientation.LEFT_RIGHT,
                new int[]{ACC1, color});
        fg.setCornerRadius(dp(c, 3));
        ClipDrawable clip = new ClipDrawable(fg, Gravity.START, ClipDrawable.HORIZONTAL);
        LayerDrawable ld = new LayerDrawable(new Drawable[]{bg, clip});
        ld.setId(0, android.R.id.background);
        ld.setId(1, android.R.id.progress);
        return ld;
    }

    public static LinearLayout row(Context c) {
        LinearLayout l = new LinearLayout(c);
        l.setOrientation(LinearLayout.HORIZONTAL);
        l.setGravity(Gravity.CENTER_VERTICAL);
        return l;
    }

    public static LinearLayout column(Context c) {
        LinearLayout l = new LinearLayout(c);
        l.setOrientation(LinearLayout.VERTICAL);
        return l;
    }

    public static View spacer(Context c, int h) {
        View v = new View(c);
        v.setLayoutParams(new LinearLayout.LayoutParams(1, dp(c, h)));
        return v;
    }
}