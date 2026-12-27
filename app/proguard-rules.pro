# ProGuard / R8 keep rules for Release APK builds

# Kotlin metadata + annotations are required by Moshi's reflective KotlinJsonAdapterFactory
# and by Retrofit/OkHttp runtime annotations.
-keepattributes *Annotation*,AnnotationDefault,Signature,InnerClasses,EnclosingMethod
-keepattributes RuntimeVisibleAnnotations,RuntimeVisibleParameterAnnotations
-keep class kotlin.Metadata { *; }

# Retrofit & OkHttp
-keepclassmembers,allowshrinking,allowobfuscation interface * {
    @retrofit2.http.* <methods>;
}
-dontwarn okhttp3.**
-dontwarn okio.**
-dontwarn retrofit2.**
-dontwarn org.jetbrains.annotations.**

# Moshi JSON adapters & DTOs (all DTOs are kept so reflection never fails at runtime)
-keepclasseswithmembers class * {
    @com.squareup.moshi.* <methods>;
}
-keep @com.squareup.moshi.JsonClass class * { *; }
-keep class com.example.data.remote.** { *; }
-keep class com.example.data.model.** { *; }

# Room entities, DAOs and generated database implementations
-keep class com.example.data.local.** { *; }
-keep class * extends androidx.room.RoomDatabase
-keep class * extends androidx.room.RoomDatabase_Impl { *; }
-keep class androidx.room.RoomDatabase_Impl { *; }
-dontwarn androidx.room.paging.**

# Preferences DataStore / Proto / Kotlinx coroutines internals are covered by their AAR rules.
