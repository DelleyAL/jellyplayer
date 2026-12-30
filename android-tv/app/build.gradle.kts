// JellyPlayer for Android TV (Swisscom TV box, Google TV, Shield…).
// The UI is the web app (../web, copied into the APK); playback is native (ExoPlayer, libVLC as a fallback),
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
        // Releases: -PappVersion=0.5.146 (scripts/release.py), the last number is the build.
        val appVersion = providers.gradleProperty("appVersion").getOrElse("0.0.1")
        versionCode = appVersion.substringAfterLast(".").toInt()
        versionName = appVersion
        ndk { abiFilters += listOf("armeabi-v7a", "arm64-v8a", "x86_64") }
    }

    buildFeatures { buildConfig = true }

    buildTypes {
        debug {
            ndk { abiFilters += "x86" } // Android TV emulator images are 32-bit x86
        }
        release {
            isMinifyEnabled = false
            // Signed with the debug key so the APK installs as is. The releases use the owner's one
            // (secret of the repository): Android refuses an update signed by another key.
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
    // Same version for the three: the FFmpeg module (DTS, TrueHD…) is built for it. GPL-3.
    implementation("androidx.media3:media3-exoplayer:1.9.0")
    implementation("androidx.media3:media3-ui:1.9.0")
    implementation("org.jellyfin.media3:media3-ffmpeg-decoder:1.9.0+1")
    implementation("androidx.webkit:webkit:1.18.0")
}

dependencies {
    testImplementation("junit:junit:4.13.2")
}
