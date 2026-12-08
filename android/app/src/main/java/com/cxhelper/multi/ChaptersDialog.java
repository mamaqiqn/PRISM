package com.cxhelper.multi;

import android.app.Activity;
import android.app.Dialog;
import android.graphics.Color;
import android.graphics.drawable.ColorDrawable;
import android.view.Gravity;
import android.view.ViewGroup;
import android.view.Window;
import android.widget.Button;
import android.widget.FrameLayout;
import android.widget.CheckBox;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;
import android.widget.Toast;

import com.chaquo.python.Python;

import org.json.JSONArray;
import org.json.JSONObject;

import java.util.ArrayList;
import java.util.List;

/** 原生「选择章节」弹层。 */
public class ChaptersDialog {

    public static void open(final Activity act, final String uid, final JSONObject acc,
                            final String cid, final String pw, final Runnable onDone) {
        final Dialog dlg = new Dialog(act);
        dlg.requestWindowFeature(Window.FEATURE_NO_TITLE);
        final FrameLayout wrap = new FrameLayout(act);
        wrap.setPadding(Theme.dp(act, 16), Theme.dp(act, 18), Theme.dp(act, 16), Theme.dp(act, 18));
        final LinearLayout root = Theme.column(act);
        root.setPadding(Theme.dp(act, 16), Theme.dp(act, 16), Theme.dp(act, 16), Theme.dp(act, 16));
        root.setBackground(Theme.dialogCard(act));
        wrap.addView(root, new FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT));
        dlg.setContentView(wrap);

        String title = cid;
        JSONArray courses = acc.optJSONArray("courses");
        if (courses != null) {
            for (int i = 0; i < courses.length(); i++) {
                JSONObject c = courses.optJSONObject(i);
                if (c != null && cid.equals(c.optString("id"))) { title = c.optString("title", cid); break; }
            }
        }
        TextView head = Theme.text(act, "选择章节", 18, Theme.TEXT, true);
        root.addView(head);
        TextView courseName = Theme.text(act, title, 12, Theme.ACC2, true);
        courseName.setMaxLines(2);
        courseName.setEllipsize(android.text.TextUtils.TruncateAt.END);
        root.addView(courseName, marginTop(act, 2));

        JSONArray cache = acc.optJSONObject("chapter_cache") == null ? null : acc.optJSONObject("chapter_cache").optJSONArray(cid);
        JSONArray sel = acc.optJSONObject("chapter_map") == null ? null : acc.optJSONObject("chapter_map").optJSONArray(cid);
        boolean allMode = sel == null || sel.length() == 0;
        int done = 0;
        if (cache != null) for (int i = 0; i < cache.length(); i++) {
            JSONObject p = cache.optJSONObject(i);
            if (p != null && p.optBoolean("finished")) done++;
        }
        String sub = cache == null ? "还没有章节列表，点「从学习通刷新章节」" :
                "共 " + cache.length() + " 个章节点，其中 " + done + " 个图标显示已完成（不一定可信）。不勾选任何项 = 刷全部。";
        TextView subT = Theme.text(act, sub, 11, Theme.SUB, false);
        subT.setLineSpacing(Theme.dp(act, 2), 1f);
        root.addView(subT, marginTop(act, 6));

        final List<CheckBox> boxes = new ArrayList<>();
        ScrollView sv = new ScrollView(act);
        sv.setBackground(Theme.inputBg(act));
        sv.setPadding(Theme.dp(act, 6), Theme.dp(act, 4), Theme.dp(act, 6), Theme.dp(act, 4));
        LinearLayout list = Theme.column(act);
        if (cache != null) {
            for (int i = 0; i < cache.length(); i++) {
                JSONObject p = cache.optJSONObject(i);
                if (p == null) continue;
                CheckBox cb = new CheckBox(act);
                cb.setText(p.optString("title"));
                cb.setTextColor(Theme.TEXT);
                cb.setTextSize(13);
                cb.setButtonTintList(android.content.res.ColorStateList.valueOf(Theme.ACC2));
                cb.setPadding(Theme.dp(act, 2), Theme.dp(act, 3), 0, Theme.dp(act, 3));
                cb.setTag(p.optString("id"));
                boolean on = allMode;
                if (!allMode && sel != null) {
                    for (int k = 0; k < sel.length(); k++) if (p.optString("id").equals(sel.optString(k))) { on = true; break; }
                }
                cb.setChecked(on);
                boxes.add(cb);
                list.addView(cb);
                if (i < cache.length() - 1) list.addView(Theme.divider(act));
            }
        }
        sv.addView(list);
        int screenDp = (int) (act.getResources().getDisplayMetrics().heightPixels / act.getResources().getDisplayMetrics().density);
        int listDp = Math.min(380, Math.max(240, (int) (screenDp * 0.40)));
        LinearLayout.LayoutParams slp = new LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, Theme.dp(act, listDp));
        slp.topMargin = Theme.dp(act, 12);
        root.addView(sv, slp);

        final Dialog[] holder = {dlg};
        Button bAll = Theme.button(act, "全选", false, 12);
        Button bNone = Theme.button(act, "全不选", false, 12);
        Button bRef = Theme.button(act, "刷新章节", false, 12);
        Button bSave = Theme.button(act, "保存选择", true, 12);
        Button bClose = Theme.button(act, "关闭", false, 12);
        bAll.setOnClickListener(v -> { for (CheckBox c : boxes) c.setChecked(true); });
        bNone.setOnClickListener(v -> { for (CheckBox c : boxes) c.setChecked(false); });
        bClose.setOnClickListener(v -> holder[0].dismiss());
        bRef.setOnClickListener(v -> {
            Toast.makeText(act, "正在从学习通刷新章节…", Toast.LENGTH_SHORT).show();
            new Thread(() -> {
                String r = "";
                try {
                    JSONArray one = new JSONArray();
                    one.put(cid);
                    r = Python.getInstance().getModule("bridge")
                            .callAttr("chapters", uid, pw == null ? "" : pw, one.toString()).toString();
                } catch (Throwable ignored) {}
                final String rr = r;
                act.runOnUiThread(() -> {
                    try {
                        JSONObject o = new JSONObject(rr);
                        if (!o.optBoolean("ok", true)) Toast.makeText(act, o.optString("error", "刷新失败"), Toast.LENGTH_SHORT).show();
                    } catch (Exception ignored) {}
                    holder[0].dismiss();
                    if (onDone != null) onDone.run();
                });
            }).start();
        });
        bSave.setOnClickListener(v -> {
            List<String> ids = new ArrayList<>();
            for (CheckBox c : boxes) if (c.isChecked()) ids.add(String.valueOf(c.getTag()));
            boolean all = boxes.isEmpty() || ids.size() >= boxes.size();
            try {
                JSONObject map = new JSONObject();
                JSONObject allMap = new JSONObject();
                JSONObject src = acc.optJSONObject("chapter_map");
                if (src != null) {
                    java.util.Iterator<String> it = src.keys();
                    while (it.hasNext()) { String k = it.next(); allMap.put(k, src.optJSONArray(k)); }
                }
                if (all) allMap.remove(cid);
                else allMap.put(cid, new JSONArray(ids));
                new Thread(() -> {
                    String r = "";
                    try {
                        r = Python.getInstance().getModule("bridge")
                                .callAttr("chapter_select", uid, allMap.toString()).toString();
                    } catch (Throwable ignored) {}
                    final String rr = r;
                    act.runOnUiThread(() -> {
                        try {
                            JSONObject o = new JSONObject(rr);
                            if (!o.optBoolean("ok", true)) { Toast.makeText(act, o.optString("error", "保存失败"), Toast.LENGTH_SHORT).show(); return; }
                            Toast.makeText(act, all ? "该课程将刷全部章节" : ("已保存：只刷所选 " + ids.size() + " 章"), Toast.LENGTH_SHORT).show();
                        } catch (Exception ignored) {}
                        holder[0].dismiss();
                        if (onDone != null) onDone.run();
                    });
                }).start();
            } catch (Exception ignored) {}
        });

        LinearLayout row1 = Theme.row(act);
        row1.addView(bAll, weightBtn(act, 1, 6, 0));
        row1.addView(bNone, weightBtn(act, 1, 6, 6));
        row1.addView(bRef, weightBtn(act, 1, 0, 6));
        root.addView(row1, marginTop(act, 14));
        LinearLayout row2 = Theme.row(act);
        row2.addView(bClose, weightBtn(act, 1, 6, 0));
        row2.addView(bSave, weightBtn(act, 1, 0, 6));
        root.addView(row2, marginTop(act, 8));

        dlg.show();
        Window w = dlg.getWindow();
        if (w != null) {
            w.setBackgroundDrawable(new ColorDrawable(Color.TRANSPARENT));
            w.setDimAmount(0.65f);
            w.setLayout(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT);
        }
        holder[0] = dlg;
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
}