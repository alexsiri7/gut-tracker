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

// AssetLinkTest reads the web app's half of the link, so a change to it must run the tests again.
tasks.withType<Test>().configureEach {
    inputs.file("../../web/frontend/public/.well-known/assetlinks.json")
        .withPropertyName("assetLinks")
        .withPathSensitivity(PathSensitivity.RELATIVE)
}

dependencies {
    implementation("com.google.androidbrowserhelper:androidbrowserhelper:2.8.0")
    implementation("com.google.android.play:app-update:2.1.0")
    constraints {
        // androidbrowserhelper 2.8.0 brings a version with CVE-2026-102554.
        implementation("com.google.guava:guava:33.7.2-android")
    }
    testImplementation("junit:junit:4.13.2")
    testImplementation("org.robolectric:robolectric:4.18.1")
}
