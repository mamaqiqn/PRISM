# ===== 流明 · LUMEN v3.3 加固混淆规则 =====
-keepattributes SourceFile,LineNumberTable,Signature,InnerClasses,EnclosingMethod
-renamesourcefileattribute SourceFile

# JS 桥：网页通过 CX.call / CX.toast 等名字调用，必须保留成员名
-keep class com.cxhelper.multi.WebBridge { *; }
-keepclassmembers class * {
    @android.webkit.JavascriptInterface <methods>;
}

# Android 组件与入口（反射/系统调用）
-keep class com.cxhelper.multi.MainActivity { *; }
-keep class com.cxhelper.multi.KeepAliveService { *; }
-keep class com.cxhelper.multi.AutoSearchService { *; }
-keep class com.cxhelper.multi.BootReceiver { *; }
-keep class com.cxhelper.multi.SplashView { *; }
-keep class com.cxhelper.multi.AssetsGuard { *; }
-keep class com.cxhelper.multi.SecurityGuard { *; }
-keep class com.cxhelper.multi.Theme { *; }
-keep class com.cxhelper.multi.ChaptersDialog { *; }
-keep class com.cxhelper.multi.HomeworkDialog { *; }

# Chaquopy（Python 运行时，反射较多）
-keep class com.chaquo.python.** { *; }
-dontwarn com.chaquo.python.**

# 反射/序列化相关的通用保留
-keepclassmembers class * implements java.io.Serializable {
    static final long serialVersionUID;
    private static final java.io.ObjectStreamField[] serialPersistentFields;
    !static !transient <fields>;
}
-dontwarn org.slf4j.**
-dontwarn org.apache.**
-dontwarn javax.**
