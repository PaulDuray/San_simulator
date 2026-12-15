import java.util.Properties

plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
    id("com.chaquo.python")
}

val keystoreProps = Properties().apply {
    val f = rootProject.file("keystore.properties")
    if (f.isFile) f.inputStream().use { load(it) }
}

android {
    namespace = "com.sanarena.app"
    compileSdk = 35

    defaultConfig {
        applicationId = "com.sanarena.app"
        minSdk = 24
        targetSdk = 35
        versionCode = 3
        versionName = "1.2"
        // 真机 arm64；如需模拟器再加 "x86_64"
        ndk { abiFilters += listOf("arm64-v8a") }
    }

    signingConfigs {
        create("release") {
            storeFile = rootProject.file(keystoreProps.getProperty("storeFile", "release.keystore"))
            storePassword = keystoreProps.getProperty("storePassword", "")
            keyAlias = keystoreProps.getProperty("keyAlias", "sanarena")
            keyPassword = keystoreProps.getProperty("keyPassword", "")
        }
    }

    buildTypes {
        release {
            isMinifyEnabled = false
            signingConfig = signingConfigs.getByName("release")
        }
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
    kotlinOptions {
        jvmTarget = "17"
    }
}

chaquopy {
    defaultConfig {
        // 与 PC venv 同版本（引擎零第三方依赖，无需 pip 安装任何包）
        version = "3.14"
    }
}

dependencies {
    // 仅用于将应用私有音乐目录安全地授权给系统文件管理器。
    implementation("androidx.core:core:1.15.0")
}
