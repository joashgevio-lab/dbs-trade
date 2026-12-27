# DBS TRADE ProGuard / R8 Keep Rules (DBS-SEC-018)
-keepattributes *Annotation*, Signature, InnerClasses, EnclosingMethod

# Keep JavascriptInterface bridge methods exposed to local WebView origin
-keepclassmembers class com.dbstrade.app.hybrid.DbsNativeBridge {
    @android.webkit.JavascriptInterface <methods>;
}

# Keep Kotlinx Serialization & Retrofit/OkHttp models
-keep class com.dbstrade.app.core.network.** { *; }
-keep class com.dbstrade.app.data.remote.** { *; }
-keep class com.dbstrade.app.domain.model.** { *; }
-keepattributes RuntimeVisibleAnnotations,AnnotationDefault
-keepclassmembers class kotlinx.serialization.json.** {
    *** Companion;
}
-keepclasseswithmembers class kotlinx.serialization.json.** {
    kotlinx.serialization.KSerializer serializer(...);
}
-dontwarn okhttp3.**
-dontwarn okio.**
