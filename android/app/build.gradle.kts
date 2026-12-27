plugins {
    id("com.android.application")
}

android {
    namespace = "net.interstellarai.guttracker"
    compileSdk = 36
    testOptions.unitTests.isIncludeAndroidResources = true

    defaultConfig {
        applicationId = "net.interstellarai.guttracker"
        minSdk = 31
        targetSdk = 36
        // CI passes the commit count of main; Play refuses a code it has seen.
        versionCode = providers.environmentVariable("VERSION_CODE").map(String::toInt).getOrElse(1)
        versionName = "0.1.$versionCode"
    }
}

dependencies {
    implementation("com.google.androidbrowserhelper:androidbrowserhelper:2.8.0")
    implementation("com.google.android.play:app-update:2.1.0")
    testImplementation("junit:junit:4.13.2")
    testImplementation("org.robolectric:robolectric:4.18.1")
}
