import java.util.Properties

plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
    id("com.chaquo.python")
}

// release 自签名（2026-12-07 比赛上传）：keystore 与口令在 android/keystore.properties
// （gitignore，不入仓库）；缺文件时 release 回退 debug 签名（本地试验可构建）
val ksProps = Properties()
val ksFile = rootProject.file("keystore.properties")
if (ksFile.exists()) ksFile.inputStream().use { ksProps.load(it) }

android {
    namespace = "com.softwaresop.houseadvisor"
    compileSdk = 34

    defaultConfig {
        applicationId = "com.softwaresop.houseadvisor"
        minSdk = 26
        targetSdk = 34
        versionCode = 8
        versionName = "1.2.5"
        ndk { abiFilters += listOf("arm64-v8a") }
    }

    signingConfigs {
        create("release") {
            if (ksProps.isNotEmpty()) {
                storeFile = rootProject.file(ksProps.getProperty("storeFile"))
                storePassword = ksProps.getProperty("storePassword")
                keyAlias = ksProps.getProperty("keyAlias")
                keyPassword = ksProps.getProperty("keyPassword")
            }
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
    kotlinOptions { jvmTarget = "17" }
}

chaquopy {
    defaultConfig {
        version = "3.11"
        pip {
            // APK 依赖线（2026-12-06 本地 .venv_apk 全链验证）：pydantic v2 带 Rust 二进制
            // 无 Android wheel，走 fastapi 0.99 + pydantic 1.10 纯 Python 线
            install("fastapi==0.99.1")
            install("pydantic==1.10.22")
            install("httpx==0.27.2")
            install("uvicorn==0.30.6")
            options("--index-url", "https://pypi.tuna.tsinghua.edu.cn/simple",
                    "--extra-index-url", "https://mirrors.aliyun.com/pypi/simple/",
                    "--extra-index-url", "https://pypi.org/simple")
        }
    }
    sourceSets {
        // 04_program 作为 Python 源根（api/ rules/ datapack/ 与桌面版同一份代码）；
        // main srcDir 默认还含 app/src/main/python（apk_backend.py 所在）
        getByName("main") {
            srcDir(file("../../"))
            include("api/**", "rules/**", "datapack/**", "apk_backend.py")
            exclude("datapack/raw/**")
        }
    }
}

dependencies {
    // 零 AndroidX：纯 Activity + WebView 壳，最小依赖面
}
