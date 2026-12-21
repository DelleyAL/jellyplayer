// JellyPlayer for Android TV (Swisscom TV box, Google TV, Shield…).
// The UI is the web app (../web, copied into the APK); playback is native (libVLC),
// reading the original file like the PC app: Direct Play, no transcoding.
plugins {
    id("com.android.application")
}

android {
    namespace = "ch.jellyplayer.tv"
    compileSdk = 36

    defaultConfig {
        applicationId = "ch.jellyplayer.tv"
        minSdk = 24
        targetSdk = 36
        versionCode = 1
        versionName = "0.1.0"
        ndk { abiFilters += listOf("armeabi-v7a", "arm64-v8a", "x86_64") }
    }

    buildTypes {
        release {
            isMinifyEnabled = false
            // Signed with the debug key so the APK installs as is (personal sideload).
            signingConfig = signingConfigs.getByName("debug")
        }
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }

    sourceSets["main"].assets.directories.add(layout.buildDirectory.dir("generated/webassets").get().asFile.path)
}

val copyWeb by tasks.registering(Sync::class) {
    from("../../web") {
        exclude("tests/**", "Dockerfile", "nginx.conf", ".dockerignore")
    }
    into(layout.buildDirectory.dir("generated/webassets/web"))
}
tasks.named("preBuild") { dependsOn(copyWeb) }

dependencies {
    implementation("org.videolan.android:libvlc-all:3.7.8")
    implementation("androidx.webkit:webkit:1.18.0")
}

dependencies {
    testImplementation("junit:junit:4.13.2")
}
