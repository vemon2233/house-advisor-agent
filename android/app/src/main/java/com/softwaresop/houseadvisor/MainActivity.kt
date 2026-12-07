package com.softwaresop.houseadvisor

import android.annotation.SuppressLint
import android.app.Activity
import android.graphics.Color
import android.os.Bundle
import android.view.View
import android.webkit.WebResourceRequest
import android.webkit.WebSettings
import android.webkit.WebView
import android.webkit.WebViewClient
import com.chaquo.python.Python
import com.chaquo.python.android.AndroidPlatform
import java.io.File
import java.net.HttpURLConnection
import java.net.URL
import kotlin.concurrent.thread

/**
 * 买房参谋 APK 壳（Chaquopy 方案，backlog「APK 打包」落地）：
 * 1. 首启把 assets 的 home 目录（数据包/配置/前端/.env）拷到 filesDir/home，版本变化则重拷；
 * 2. Python 侧 apk_backend.start() 在后台线程起 uvicorn（127.0.0.1:8080），
 *    api/rules/datapack 与桌面版同一份代码，路径经 HA_HOME 指向 filesDir/home；
 * 3. WebView 全屏加载本机服务——零 AndroidX 依赖。
 */
class MainActivity : Activity() {

    private lateinit var webView: WebView

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)

        if (!Python.isStarted()) {
            Python.start(AndroidPlatform(this))
        }
        syncAssetsHome()

        val home = File(filesDir, "home")
        val py = Python.getInstance()
        val port = py.getModule("apk_backend")
            .callAttr("start", home.absolutePath, 8080).toInt()

        webView = WebView(this)
        setupWebView()
        setContentView(webView)
        window.statusBarColor = Color.parseColor("#2E5AAC")
        waitForServerThenLoad(port)
    }

    /** assets/home → filesDir/home；stamp（versionCode）不匹配即整目录重建（DB/前端随 APK 升级）。 */
    private fun syncAssetsHome() {
        val home = File(filesDir, "home")
        val stamp = File(home, "stamp.txt")
        val want = packageManager.getPackageInfo(packageName, 0).longVersionCode.toString()
        if (!stamp.exists() || stamp.readText().trim() != want) {
            home.deleteRecursively()
            home.mkdirs()
            copyTree("home", home)
            // assets 不打包点开头文件：env.txt 落地为 .env（api.llm.load_env 读 HA_HOME/.env）
            File(home, "env.txt").renameTo(File(home, ".env"))
            File(home, "stamp.txt").writeText(want)
        }
    }

    private fun copyTree(assetPath: String, dst: File) {
        val children = assets.list(assetPath).orEmpty()
        if (children.isEmpty()) {
            dst.parentFile?.mkdirs()
            assets.open(assetPath).use { input ->
                dst.outputStream().use { input.copyTo(it) }
            }
        } else {
            dst.mkdirs()
            for (name in children) copyTree("$assetPath/$name", File(dst, name))
        }
    }

    @SuppressLint("SetJavaScriptEnabled")
    private fun setupWebView() {
        webView.settings.apply {
            javaScriptEnabled = true
            domStorageEnabled = true
            mediaPlaybackRequiresUserGesture = false
            mixedContentMode = WebSettings.MIXED_CONTENT_ALWAYS_ALLOW
            cacheMode = WebSettings.LOAD_DEFAULT
        }
        webView.webViewClient = object : WebViewClient() {
            override fun shouldOverrideUrlLoading(view: WebView, request: WebResourceRequest): Boolean {
                val url = request.url.toString()
                return if (url.startsWith("http://127.0.0.1")) false else true  // 站外链接交系统
            }
        }
        webView.systemUiVisibility = (View.SYSTEM_UI_FLAG_LAYOUT_STABLE)
    }

    private fun waitForServerThenLoad(port: Int) {
        thread(name = "server-wait") {
            val health = URL("http://127.0.0.1:$port/api/health")
            val t0 = System.currentTimeMillis()
            var ok = false
            while (!ok && System.currentTimeMillis() - t0 < 30_000) {
                try {
                    val conn = health.openConnection() as HttpURLConnection
                    conn.connectTimeout = 1000
                    conn.readTimeout = 1000
                    ok = conn.responseCode == 200
                    conn.disconnect()
                } catch (_: Exception) {
                }
                if (!ok) Thread.sleep(200)
            }
            runOnUiThread {
                webView.loadUrl(if (ok) "http://127.0.0.1:$port/" else "about:blank")
            }
        }
    }

    @Deprecated("Deprecated in Java")
    override fun onBackPressed() {
        if (webView.canGoBack()) webView.goBack() else super.onBackPressed()
    }

    override fun onDestroy() {
        webView.destroy()
        super.onDestroy()
    }
}
