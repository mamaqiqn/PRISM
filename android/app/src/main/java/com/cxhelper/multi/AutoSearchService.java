package com.cxhelper.multi;

import android.accessibilityservice.AccessibilityService;
import android.accessibilityservice.AccessibilityServiceInfo;
import android.os.Build;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.view.accessibility.AccessibilityEvent;
import android.view.accessibility.AccessibilityNodeInfo;

import java.util.ArrayDeque;
import java.util.concurrent.ConcurrentHashMap;

/**
 * 自动搜索辅助（无障碍服务，可选开启）。
 *
 * 只在抖音 / 迅雷这两个目标应用内工作：识别到目标应用进入前台，且 App 里已经安排了待搜索关键词，
 * 就去点开搜索框、写入关键词、触发搜索。没有开启此服务时，主程序会退化为「深链直达 / 复制关键词 + 打开 App」。
 *
 * 不使用 root，不使用任何私有接口，只做公开 API 能做的输入与点击。
 */
public class AutoSearchService extends AccessibilityService {

    /** 待搜索任务：包名 -> 关键词 + 过期时间 */
    private static final class Job {
        final String keyword;
        final long expireAt;
        Job(String k, long e) { keyword = k; expireAt = e; }
    }

    private static final ConcurrentHashMap<String, Job> PENDING = new ConcurrentHashMap<>();
    private static final long TTL_MS = 90_000L;

    private final Handler ui = new Handler(Looper.getMainLooper());
    private long lastFillAt = 0L;
    private int attempt = 0;

    /** 由主程序调用：登记一个待自动搜索任务 */
    public static void arm(String pkg, String keyword) {
        if (pkg == null || keyword == null || keyword.trim().length() == 0) return;
        PENDING.put(pkg, new Job(keyword.trim(), System.currentTimeMillis() + TTL_MS));
    }

    public static void disarm(String pkg) {
        if (pkg != null) PENDING.remove(pkg);
    }

    @Override
    protected void onServiceConnected() {
        super.onServiceConnected();
        try {
            AccessibilityServiceInfo info = getServiceInfo();
            if (info != null) {
                info.eventTypes = AccessibilityEvent.TYPE_WINDOW_STATE_CHANGED
                        | AccessibilityEvent.TYPE_WINDOW_CONTENT_CHANGED;
                info.feedbackType = AccessibilityServiceInfo.FEEDBACK_GENERIC;
                info.flags |= AccessibilityServiceInfo.FLAG_RETRIEVE_INTERACTIVE_WINDOWS;
                info.notificationTimeout = 90;
                setServiceInfo(info);
            }
        } catch (Throwable ignore) {
        }
    }

    @Override
    public void onAccessibilityEvent(AccessibilityEvent ev) {
        if (ev == null) return;
        CharSequence pn = ev.getPackageName();
        if (pn == null) return;
        String pkg = pn.toString();
        Job job = PENDING.get(pkg);
        if (job == null) return;
        if (System.currentTimeMillis() > job.expireAt) { PENDING.remove(pkg); return; }
        int type = ev.getEventType();
        if (type != AccessibilityEvent.TYPE_WINDOW_STATE_CHANGED
                && type != AccessibilityEvent.TYPE_WINDOW_CONTENT_CHANGED) return;
        if (System.currentTimeMillis() - lastFillAt < 1500L) return;
        startAttempts(pkg, job.keyword, 0);
    }

    private void startAttempts(final String pkg, final String keyword, final int n) {
        if (n > 5) return;
        if (!PENDING.containsKey(pkg)) return;
        long delay = n == 0 ? 260L : (n == 1 ? 700L : 900L);
        ui.postDelayed(() -> {
            boolean ok = tryFill(keyword);
            if (ok) {
                lastFillAt = System.currentTimeMillis();
                PENDING.remove(pkg);
            } else if (PENDING.containsKey(pkg)) {
                startAttempts(pkg, keyword, n + 1);
            }
        }, delay);
    }

    private boolean tryFill(String keyword) {
        AccessibilityNodeInfo root = null;
        try {
            root = getRootInActiveWindow();
        } catch (Throwable ignore) {
        }
        if (root == null) return false;
        try {
            AccessibilityNodeInfo box = findSearchBox(root);
            if (box == null) {
                // 先点开一个“搜索”入口，再找输入框
                AccessibilityNodeInfo entry = findSearchEntry(root);
                if (entry != null) {
                    clickSelfOrParent(entry);
                }
                return false;
            }
            boolean filled = fill(box, keyword);
            if (filled) fireEnter(root, keyword);
            return filled;
        } catch (Throwable ignore) {
            return false;
        } finally {
            try { root.recycle(); } catch (Throwable ignore) {
            }
        }
    }

    /** 广度遍历找可编辑的搜索输入框 */
    private AccessibilityNodeInfo findSearchBox(AccessibilityNodeInfo root) {
        ArrayDeque<AccessibilityNodeInfo> q = new ArrayDeque<>();
        q.add(root);
        int visited = 0;
        while (!q.isEmpty() && visited < 420) {
            AccessibilityNodeInfo n = q.poll();
            if (n == null) continue;
            visited++;
            if (isEditBox(n)) return n;
            int cnt = n.getChildCount();
            for (int i = 0; i < cnt; i++) {
                AccessibilityNodeInfo c = null;
                try {
                    c = n.getChild(i);
                } catch (Throwable ignore) {
                }
                if (c != null) q.add(c);
            }
        }
        return null;
    }

    private boolean isEditBox(AccessibilityNodeInfo n) {
        if (!n.isVisibleToUser()) return false;
        boolean editable = false;
        try {
            editable = n.isEditable();
        } catch (Throwable ignore) {
        }
        String cls = n.getClassName() == null ? "" : n.getClassName().toString();
        String rid = "";
        if (Build.VERSION.SDK_INT >= 18) {
            CharSequence r = n.getViewIdResourceName();
            rid = r == null ? "" : r.toString().toLowerCase();
        }
        boolean looksEdit = cls.contains("EditText") || editable;
        boolean looksSearch = rid.contains("search") || rid.contains("query") || rid.contains("input");
        return (looksEdit && n.isEnabled()) || (looksSearch && n.isEnabled());
    }

    /** 找“搜索”入口（图标 / 文字 / 提示语） */
    private AccessibilityNodeInfo findSearchEntry(AccessibilityNodeInfo root) {
        ArrayDeque<AccessibilityNodeInfo> q = new ArrayDeque<>();
        q.add(root);
        int visited = 0;
        while (!q.isEmpty() && visited < 380) {
            AccessibilityNodeInfo n = q.poll();
            if (n == null) continue;
            visited++;
            String cd = n.getContentDescription() == null ? "" : n.getContentDescription().toString();
            String rid = "";
            if (Build.VERSION.SDK_INT >= 18) {
                CharSequence r = n.getViewIdResourceName();
                rid = r == null ? "" : r.toString().toLowerCase();
            }
            CharSequence txt = n.getText();
            String tx = txt == null ? "" : txt.toString();
            boolean hit = cd.contains("搜索") || tx.contains("搜索")
                    || rid.contains("search") || cd.toLowerCase().contains("search");
            if (hit && n.isVisibleToUser()) return n;
            int cnt = n.getChildCount();
            for (int i = 0; i < cnt; i++) {
                AccessibilityNodeInfo c = null;
                try {
                    c = n.getChild(i);
                } catch (Throwable ignore) {
                }
                if (c != null) q.add(c);
            }
        }
        return null;
    }

    private boolean fill(AccessibilityNodeInfo box, String keyword) {
        try {
            box.performAction(AccessibilityNodeInfo.ACTION_FOCUS);
        } catch (Throwable ignore) {
        }
        try {
            if (Build.VERSION.SDK_INT >= 21) {
                Bundle args = new Bundle();
                args.putCharSequence(AccessibilityNodeInfo.ACTION_ARGUMENT_SET_TEXT_CHARSEQUENCE, keyword);
                if (box.performAction(AccessibilityNodeInfo.ACTION_SET_TEXT, args)) return true;
            }
        } catch (Throwable ignore) {
        }
        // 退一步：模拟点击后粘贴
        try {
            clickSelfOrParent(box);
            return false;
        } catch (Throwable ignore) {
        }
        return false;
    }

    /** 尝试触发搜索：先点“搜索”按钮，其次软键盘搜索键 */
    private void fireEnter(AccessibilityNodeInfo root, String keyword) {
        ui.postDelayed(() -> {
            AccessibilityNodeInfo btn = findSearchButton(root, keyword);
            if (btn != null) {
                clickSelfOrParent(btn);
                return;
            }
            if (Build.VERSION.SDK_INT >= 30) {
                try {
                    AccessibilityNodeInfo box = findSearchBox(root);
                    if (box != null) {
                        box.performAction(AccessibilityNodeInfo.AccessibilityAction.ACTION_IME_ENTER.getId());
                    }
                } catch (Throwable ignore) {
                }
            }
        }, 320L);
    }

    private AccessibilityNodeInfo findSearchButton(AccessibilityNodeInfo root, String keyword) {
        ArrayDeque<AccessibilityNodeInfo> q = new ArrayDeque<>();
        q.add(root);
        int visited = 0;
        while (!q.isEmpty() && visited < 420) {
            AccessibilityNodeInfo n = q.poll();
            if (n == null) continue;
            visited++;
            CharSequence txt = n.getText();
            String tx = txt == null ? "" : txt.toString().trim();
            String cd = n.getContentDescription() == null ? "" : n.getContentDescription().toString().trim();
            if (n.isEnabled() && n.isVisibleToUser()
                    && ("搜索".equals(tx) || "搜索".equals(cd) || "搜 索".equals(tx))) {
                return n;
            }
            int cnt = n.getChildCount();
            for (int i = 0; i < cnt; i++) {
                AccessibilityNodeInfo c = null;
                try {
                    c = n.getChild(i);
                } catch (Throwable ignore) {
                }
                if (c != null) q.add(c);
            }
        }
        return null;
    }

    private void clickSelfOrParent(AccessibilityNodeInfo n) {
        if (n == null) return;
        AccessibilityNodeInfo cur = n;
        for (int i = 0; i < 4 && cur != null; i++) {
            try {
                if (cur.isClickable() && cur.performAction(AccessibilityNodeInfo.ACTION_CLICK)) return;
                cur = cur.getParent();
            } catch (Throwable ignore) {
                return;
            }
        }
    }

    @Override
    public void onInterrupt() {
    }
}