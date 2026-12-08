package com.cxhelper.multi;

import android.app.Activity;
import android.app.Dialog;
import android.graphics.Color;
import android.graphics.drawable.ColorDrawable;
import android.os.Handler;
import android.os.Looper;
import android.view.Gravity;
import android.view.ViewGroup;
import android.view.Window;
import android.widget.FrameLayout;
import android.widget.ArrayAdapter;
import android.widget.Button;
import android.widget.CheckBox;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.Spinner;
import android.widget.TextView;
import android.widget.Toast;

import com.chaquo.python.Python;

import org.json.JSONArray;
import org.json.JSONObject;

import java.util.ArrayList;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Set;

/** 原生「课程作业」弹层：老师布置的课程作业，可筛选、勾选、单独开始/停止。 */
public class HomeworkDialog {
    private static JSONArray items = new JSONArray();
    private static String currentUid = "";

    public static void open(final Activity act, final String uid, final String pw, final Runnable onDone) {
        currentUid = uid;
        final Dialog dlg = new Dialog(act);
        dlg.requestWindowFeature(Window.FEATURE_NO_TITLE);
        final FrameLayout wrap = new FrameLayout(act);
        wrap.setPadding(Theme.dp(act, 16), Theme.dp(act, 18), Theme.dp(act, 16), Theme.dp(act, 18));
        final LinearLayout root = Theme.column(act);
        root.setPadding(Theme.dp(act, 16), Theme.dp(act, 16), Theme.dp(act, 16), Theme.dp(act, 16));
        root.setBackground(Theme.dialogCard(act));
        wrap.addView(root, new FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT));
        dlg.setContentView(wrap);

        root.addView(Theme.text(act, "课程作业", 18, Theme.TEXT, true));
        TextView tip = Theme.text(act, "这里列出老师布置的课程作业；勾选后点「开始作业」，不需要先刷课，随时可停。",
                11, Theme.SUB, false);
        tip.setLineSpacing(Theme.dp(act, 2), 1f);
        root.addView(tip, marginTop(act, 6));

        LinearLayout bar = Theme.row(act);
        final Spinner spCourse = new Spinner(act);
        final Spinner spStatus = new Spinner(act);
        spCourse.setAdapter(darkAdapter(act, new String[]{"全部课程"}));
        spStatus.setAdapter(darkAdapter(act, new String[]{"只看未交/可做", "全部作业", "只看已完成"}));
        bar.addView(spCourse, new LinearLayout.LayoutParams(0, Theme.dp(act, 42), 1f));
        LinearLayout.LayoutParams slp = new LinearLayout.LayoutParams(0, Theme.dp(act, 42), 1f);
        slp.leftMargin = Theme.dp(act, 8);
        bar.addView(spStatus, slp);
        root.addView(bar, marginTop(act, 12));

        final LinearLayout listBox = Theme.column(act);
        ScrollView sv = new ScrollView(act);
        sv.setBackground(Theme.inputBg(act));
        sv.setPadding(Theme.dp(act, 6), Theme.dp(act, 4), Theme.dp(act, 6), Theme.dp(act, 4));
        sv.addView(listBox);
        int screenDp = (int) (act.getResources().getDisplayMetrics().heightPixels / act.getResources().getDisplayMetrics().density);
        int listDp = Math.min(360, Math.max(220, (int) (screenDp * 0.36)));
        LinearLayout.LayoutParams listLp = new LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, Theme.dp(act, listDp));
        listLp.topMargin = Theme.dp(act, 12);
        root.addView(sv, listLp);

        final TextView prog = Theme.text(act, "", 11, Theme.SUB, false);
        root.addView(prog, marginTop(act, 10));

        final Button bScan = Theme.button(act, "从学习通刷新", false, 12);
        final Button bStart = Theme.button(act, "开始作业", true, 12);
        final Button bStop = Theme.button(act, "停止", false, 12);
        final Button bClose = Theme.button(act, "关闭", false, 12);

        final List<CheckBox> boxes = new ArrayList<>();
        final Handler ui = new Handler(Looper.getMainLooper());
        final Dialog[] holder = {dlg};

        final Runnable render = () -> {
            listBox.removeAllViews();
            boxes.clear();
            String course = spCourse.getSelectedItem() == null ? "" : String.valueOf(spCourse.getSelectedItem());
            int st = spStatus.getSelectedItemPosition();
            Set<String> seen = new LinkedHashSet<>();
            for (int i = 0; i < items.length(); i++) {
                JSONObject it = items.optJSONObject(i);
                if (it == null) continue;
                String c = it.optString("course");
                String s = it.optString("status");
                if (!course.isEmpty() && !course.equals(c)) continue;
                if (st == 0 && "done".equals(s)) continue;
                if (st == 2 && !"done".equals(s)) continue;
                LinearLayout row = Theme.row(act);
                row.setPadding(Theme.dp(act, 2), Theme.dp(act, 5), 0, Theme.dp(act, 5));
                CheckBox cb = new CheckBox(act);
                cb.setText(it.optString("title"));
                cb.setTextColor(Theme.TEXT);
                cb.setTextSize(13);
                cb.setButtonTintList(android.content.res.ColorStateList.valueOf(Theme.ACC2));
                cb.setTag(it.optString("id"));
                cb.setEnabled(!"done".equals(s));
                cb.setChecked(!"done".equals(s));
                boxes.add(cb);
                row.addView(cb, new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f));
                String label = "done".equals(s) ? "已完成" : ("todo".equals(s) ? "未交" : "未知");
                TextView tag = Theme.text(act, c + " · " + label, 10, "done".equals(s) ? Theme.OK : Theme.SUB, false);
                row.addView(tag);
                listBox.addView(row);
                if (i < items.length() - 1) listBox.addView(Theme.divider(act));
            }
            if (boxes.isEmpty()) {
                TextView none = Theme.text(act, "没有符合条件的作业，点「从学习通刷新」读取。", 12, Theme.SUB, false);
                none.setPadding(Theme.dp(act, 4), Theme.dp(act, 12), Theme.dp(act, 4), Theme.dp(act, 12));
                listBox.addView(none);
            }
        };

        final Runnable fillCourses = () -> {
            Set<String> names = new LinkedHashSet<>();
            for (int i = 0; i < items.length(); i++) {
                JSONObject it = items.optJSONObject(i);
                if (it != null) names.add(it.optString("course"));
            }
            List<String> opts = new ArrayList<>();
            opts.add("全部课程");
            opts.addAll(names);
            List<String> optList = new ArrayList<>(opts);
            spCourse.setAdapter(darkAdapter(act, optList.toArray(new String[0])));
            spCourse.setOnItemSelectedListener(null);
        };

        final Runnable load = () -> new Thread(() -> {
            String r = "";
            try {
                r = Python.getInstance().getModule("bridge").callAttr("hw_state", uid).toString();
            } catch (Throwable ignored) {}
            final String rr = r;
            ui.post(() -> {
                try {
                    JSONObject o = new JSONObject(rr);
                    if (!o.optBoolean("ok", true)) { Toast.makeText(act, o.optString("error", "读取失败"), Toast.LENGTH_SHORT).show(); return; }
                    items = o.optJSONArray("items") == null ? new JSONArray() : o.optJSONArray("items");
                } catch (Exception ignored) {}
                fillCourses.run();
                render.run();
                updateProg(prog, null);
            });
        }).start();

        final Runnable poll = new Runnable() { public void run() {
            if (!holder[0].isShowing()) return;
            new Thread(() -> {
                String r = "";
                try { r = Python.getInstance().getModule("bridge").callAttr("hw_state", uid).toString(); } catch (Throwable ignored) {}
                final String rr = r;
                ui.post(() -> {
                    try {
                        JSONObject o = new JSONObject(rr);
                        updateProg(prog, o.optJSONObject("homework"));
                    } catch (Exception ignored) {}
                    ui.postDelayed(this, 2000);
                });
            }).start();
        }};

        spStatus.setOnItemSelectedListener(new android.widget.AdapterView.OnItemSelectedListener() {
            public void onItemSelected(android.widget.AdapterView<?> p, android.view.View v, int pos, long id) { render.run(); }
            public void onNothingSelected(android.widget.AdapterView<?> p) {}
        });

        bScan.setOnClickListener(v -> {
            Toast.makeText(act, "正在从学习通读取作业…", Toast.LENGTH_SHORT).show();
            new Thread(() -> {
                String r = "";
                try {
                    r = Python.getInstance().getModule("bridge")
                            .callAttr("hw_scan", uid, pw == null ? "" : pw).toString();
                } catch (Throwable ignored) {}
                final String rr = r;
                ui.post(() -> {
                    try {
                        JSONObject o = new JSONObject(rr);
                        if (!o.optBoolean("ok", true)) { Toast.makeText(act, o.optString("error", "读取失败"), Toast.LENGTH_SHORT).show(); return; }
                        items = o.optJSONArray("items") == null ? new JSONArray() : o.optJSONArray("items");
                        Toast.makeText(act, "已读取 " + items.length() + " 条作业", Toast.LENGTH_SHORT).show();
                    } catch (Exception ignored) {}
                    fillCourses.run();
                    render.run();
                });
            }).start();
        });

        bStart.setOnClickListener(v -> {
            List<String> ids = new ArrayList<>();
            for (CheckBox c : boxes) if (c.isChecked()) ids.add(String.valueOf(c.getTag()));
            if (ids.isEmpty()) { Toast.makeText(act, "先勾选要做作业", Toast.LENGTH_SHORT).show(); return; }
            new Thread(() -> {
                String r = "";
                try {
                    r = Python.getInstance().getModule("bridge")
                            .callAttr("hw_start", uid, new JSONArray(ids).toString()).toString();
                } catch (Throwable ignored) {}
                final String rr = r;
                ui.post(() -> {
                    try {
                        JSONObject o = new JSONObject(rr);
                        Toast.makeText(act, o.optBoolean("ok", false)
                                ? ("开始做作业，共 " + o.optInt("total") + " 条")
                                : o.optString("error", "启动失败"), Toast.LENGTH_SHORT).show();
                    } catch (Exception ignored) {}
                });
            }).start();
        });

        bStop.setOnClickListener(v -> new Thread(() -> {
            try { Python.getInstance().getModule("bridge").callAttr("hw_stop", uid); } catch (Throwable ignored) {}
            ui.post(() -> Toast.makeText(act, "已停止作业", Toast.LENGTH_SHORT).show());
        }).start());

        bClose.setOnClickListener(v -> holder[0].dismiss());

        LinearLayout row1 = Theme.row(act);
        row1.addView(bScan, weightBtn(act, 1, 6, 0));
        row1.addView(bClose, weightBtn(act, 1, 0, 6));
        root.addView(row1, marginTop(act, 12));
        LinearLayout row2 = Theme.row(act);
        row2.addView(bStop, weightBtn(act, 1, 6, 0));
        row2.addView(bStart, weightBtn(act, 1, 0, 6));
        root.addView(row2, marginTop(act, 8));

        dlg.setOnDismissListener(d -> { if (onDone != null) onDone.run(); });
        dlg.show();
        Window w = dlg.getWindow();
        if (w != null) {
            w.setBackgroundDrawable(new ColorDrawable(Color.TRANSPARENT));
            w.setDimAmount(0.65f);
            w.setLayout(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT);
        }
        holder[0] = dlg;
        load.run();
        ui.postDelayed(poll, 2000);
    }

    private static LinearLayout.LayoutParams marginTop(Activity act, int dp) {
        LinearLayout.LayoutParams p = new LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT);
        p.topMargin = Theme.dp(act, dp);
        return p;
    }

    private static LinearLayout.LayoutParams weightBtn(Activity act, float weight, int right, int left) {
        LinearLayout.LayoutParams p = new LinearLayout.LayoutParams(0, Theme.dp(act, 40), weight);
        p.rightMargin = Theme.dp(act, right);
        p.leftMargin = Theme.dp(act, left);
        return p;
    }

    private static ArrayAdapter<String> darkAdapter(final Activity act, final String[] items) {
        return new ArrayAdapter<String>(act, 0, items) {
            @Override public android.view.View getView(int pos, android.view.View cv, android.view.ViewGroup parent) {
                TextView t = Theme.text(act, getItem(pos) == null ? "" : getItem(pos), 12, Theme.TEXT, false);
                t.setSingleLine(true);
                t.setEllipsize(android.text.TextUtils.TruncateAt.END);
                t.setGravity(Gravity.CENTER_VERTICAL);
                t.setPadding(Theme.dp(act, 10), 0, Theme.dp(act, 8), 0);
                t.setBackground(Theme.inputBg(act));
                t.setMinHeight(Theme.dp(act, 42));
                return t;
            }
            @Override public android.view.View getDropDownView(int pos, android.view.View cv, android.view.ViewGroup parent) {
                TextView t = Theme.text(act, getItem(pos) == null ? "" : getItem(pos), 12, Theme.TEXT, false);
                t.setPadding(Theme.dp(act, 12), Theme.dp(act, 10), Theme.dp(act, 12), Theme.dp(act, 10));
                t.setBackgroundColor(Theme.CARD);
                return t;
            }
        };
    }

    private static void updateProg(TextView t, JSONObject h) {
        if (t == null) return;
        if (h == null) { t.setText(""); return; }
        if (h.optBoolean("running")) {
            t.setText("进行中 · " + h.optString("current"));
        } else if (h.optInt("total") > 0) {
            t.setText("上次完成 " + h.optInt("done") + "/" + h.optInt("total")
                    + (h.optString("error").isEmpty() ? "" : " · " + h.optString("error")));
        } else {
            t.setText("");
        }
    }
}