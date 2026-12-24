plugins {
    id("com.android.application")
}

android {
    namespace = "net.interstellarai.guttracker"
    compileSdk = 36

    defaultConfig {
        applicationId = "net.interstellarai.guttracker"
        minSdk = 31
        targetSdk = 36
        // CI passes the commit count of main, so each release is newer than the last.
        versionCode = providers.environmentVariable("VERSION_CODE").map(String::toInt).getOrElse(1)
        versionName = "0.1.$versionCode"
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
}
