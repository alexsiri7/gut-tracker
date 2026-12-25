// The acceptance tests of openspec/specs/android-app. They drive the phone from
// outside the app, because tests inside :app would replace the copy Play installed.
plugins {
    id("com.android.library")
}

android {
    namespace = "net.interstellarai.guttracker.acceptance"
    compileSdk = 36

    defaultConfig {
        minSdk = 31
        testInstrumentationRunner = "androidx.test.runner.AndroidJUnitRunner"
    }
}

dependencies {
    androidTestImplementation("androidx.test:runner:1.7.0")
    androidTestImplementation("androidx.test.ext:junit:1.3.0")
    androidTestImplementation("androidx.test.uiautomator:uiautomator:2.4.1")
}
