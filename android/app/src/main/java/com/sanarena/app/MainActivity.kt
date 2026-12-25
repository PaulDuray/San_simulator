package com.sanarena.app

import android.annotation.SuppressLint
import android.app.Activity
import android.app.AlertDialog
import android.app.PendingIntent
import android.content.Context
import android.content.Intent
import android.graphics.drawable.ColorDrawable
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.os.Handler
import android.os.HandlerThread
import android.os.Looper
import android.provider.DocumentsContract
import android.provider.OpenableColumns
import android.view.Menu
import android.view.MenuItem
import android.view.View
import android.view.WindowInsets
import android.view.WindowInsetsController
import android.webkit.JavascriptInterface
import android.webkit.ValueCallback
import android.webkit.WebChromeClient
import android.webkit.WebView
import android.webkit.WebViewClient
import androidx.core.content.FileProvider
import com.chaquo.python.PyException
import com.chaquo.python.Python
import com.chaquo.python.android.AndroidPlatform
import org.json.JSONObject
import java.io.File
import java.net.HttpURLConnection
import java.net.URL
import java.util.zip.ZipInputStream

/**
 * APK 壳（v4.99 计划）：Chaquopy 起 Python 网页服务 + WebView 载入 +
 * 代码热更新入口（GitHub / zip 导入）。
 *
 * - filesDir/code = 仓库 battle_arena/ 内容（引擎+数据+前端）；
 * - 首启从 assets/bootstrap/initial_code.zip 释放（离线可用）；
 * - 更新走 battle_arena.app_update（apply 管线 + 保护清单 + 回滚）。
 */
class MainActivity : Activity() {

    companion object {
        private const val PORT = 8000
        private const val BASE_URL = "http://127.0.0.1:$PORT"
        private const val PICK_ZIP = 41001       // 原生菜单 zip 导入
        private const val PICK_ZIP_WEB = 41002   // 网页 <input type=file>（本地更新）
        private const val PICK_MUSIC_IMPORT = 41003
        private const val CREATE_MUSIC_EXPORT = 41004
        private const val OPEN_MUSIC_TREE = 41005
        private const val TAG = "SanArena"
        // 深铜窗口背景（网页顶栏同色系）：insets 留白区与启动加载页的底色
        private val BAR_BACKGROUND_COLOR = 0xFF14110D.toInt()
        // v5.03：code 有效性判定 + 保护性重建清单（与 app_update 同语义）
        private val REQUIRED_CODE_FILES = arrayOf(
            "battle_arena/__init__.py",
            "battle_arena/app_update.py",
            "battle_arena/web_server.py",
        )
        // v5.33 装备库纯本地数据：更新保留，不随包覆盖
        private val PROTECT_FILES = arrayOf("data/general_data.json", ".ai_settings.json", "data/equipment_data.json")
        private val PROTECT_DIRECTORIES = arrayOf("data/立绘", "data/music")
    }

    private lateinit var webView: WebView
    private lateinit var pyThread: HandlerThread
    private lateinit var pyHandler: Handler
    private val mainHandler = Handler(Looper.getMainLooper())
    private lateinit var codeDir: File
    private var filePathCallback: ValueCallback<Array<Uri>>? = null
    // 音乐操作只允许一个在途请求；状态仅在主线程读写。
    private var pendingMusicCallback: String? = null
    private var pendingMusicExport: File? = null

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        // v5.19：后台更新完成后的「点击重启应用」通知入口——直接重启进程
        //（code 已是新版：更新在服务里完成换码后才发通知）。
        if (intent?.getBooleanExtra(UpdateService.EXTRA_RESTART, false) == true) {
            restartApp()
            return
        }
        codeDir = File(filesDir, "code")
        Python.start(AndroidPlatform(this))
        if (!hasCode()) {
            extractInitialZip()
        } else if (!isSameApkCodeVersion()) {
            // v5.06：APK versionCode 变化（覆盖安装新版）→ 保护性重建 code——
            // 首发 zip 是构建时点的最新 push，消除 Kotlin 新调用与旧 Python 的错位
            extractInitialZip()
        }
        markCurrentCodeVersion()
        ensureMusicDirectory()
        startServer()
        webView = WebView(this)
        setupWebView(webView)
        setContentView(webView)
        webView.loadData("三战模拟器启动中……", "text/plain; charset=utf-8", "utf-8")
        waitForServerThenLoad()
    }

    /** v5.06：记录 APK versionCode 的偏好（对齐判定用）。 */
    private fun codeVersionPrefs() =
        getSharedPreferences("sanarena_code", Context.MODE_PRIVATE)

    private fun isSameApkCodeVersion(): Boolean {
        val current = packageManager.getPackageInfo(packageName, 0).versionCode
        return codeVersionPrefs().getInt("last_code_version", -1) == current
    }

    private fun markCurrentCodeVersion() {
        val current = packageManager.getPackageInfo(packageName, 0).versionCode
        codeVersionPrefs().edit().putInt("last_code_version", current).apply()
    }

    // ---------------------------------------------------------------- Python 服务

    /** v5.03：关键文件齐全才算有效 code——旧首发 zip 因 make_zip 只收 git
     *  tracked 漏了 app_update.py（untracked），手机端更新模块整体缺失；
     *  缺任一关键文件时保护性重建（本地数据回填）。 */
    private fun hasCode(): Boolean =
        REQUIRED_CODE_FILES.all { File(codeDir, it).isFile }

    private fun extractInitialZip() {
        // v5.03：重建前备份本地数据（general_data.json / AI 设置整文件 +
        // data/立绘/、data/music/ 全量），重建后回填（普通文件 zip 同名以 zip
        // 为准；音乐同名以本地为准——与 app_update 保护清单同语义）。
        val backup = protectLocalState()
        try {
            // zip 根 = 项目目录内容（包 battle_arena/ 与 data/ 同级），直接解压到 code/
            if (codeDir.isDirectory) codeDir.deleteRecursively()
            codeDir.mkdirs()
            assets.open("bootstrap/initial_code.zip").use { input ->
                ZipInputStream(input.buffered()).use { zis ->
                    while (true) {
                        val entry = zis.nextEntry ?: break
                        val target = File(codeDir, entry.name)
                        if (entry.isDirectory) {
                            target.mkdirs()
                        } else {
                            target.parentFile?.mkdirs()
                            target.outputStream().buffered().use { out ->
                                zis.copyTo(out)
                            }
                        }
                        zis.closeEntry()
                    }
                }
            }
        } finally {
            restoreLocalState(backup)
        }
        if (!hasCode()) {
            throw IllegalStateException("initial_code.zip 缺少关键文件（$REQUIRED_CODE_FILES）")
        }
    }

    /** 把受保护的本地文件/立绘拷到 cacheDir（返回 null = 无可保护内容）。 */
    private fun protectLocalState(): File? {
        if (!codeDir.isDirectory) return null
        val backup = File(cacheDir, "code_rebuild_backup")
        if (backup.isDirectory) backup.deleteRecursively()
        var saved = false
        val copyIn = { src: File ->
            if (src.isFile) {
                val dst = File(backup, src.relativeTo(codeDir).path)
                dst.parentFile?.mkdirs()
                src.copyTo(dst, overwrite = true)
                saved = true
            }
        }
        PROTECT_FILES.forEach { rel -> copyIn(File(codeDir, rel)) }
        PROTECT_DIRECTORIES.forEach { rel ->
            val directory = File(codeDir, rel)
            if (directory.isDirectory) {
                directory.walkTopDown().filter { it.isFile }.forEach { copyIn(it) }
            }
        }
        return if (saved) backup else null
    }

    /** 重建后回填：普通文件合并不覆盖；本地音乐同名优先且绝不删除。 */
    private fun restoreLocalState(backup: File?) {
        if (backup == null || !backup.isDirectory) return
        backup.walkTopDown().filter { it.isFile }.forEach { f ->
            val relative = f.relativeTo(backup).invariantSeparatorsPath
            val dst = File(codeDir, relative)
            val localMusicWins = relative.startsWith("data/music/")
            if (dst.isFile && !localMusicWins) return@forEach
            dst.parentFile?.mkdirs()
            f.copyTo(dst, overwrite = localMusicWins)
        }
    }

    /** 在专用线程跑 loader.start（serve_forever 阻塞即专职服务）。 */
    private fun startServer(retried: Boolean = false) {
        ensurePyThread()
        pyHandler.post {
            var result = -1
            try {
                val py = Python.getInstance()
                result = py.getModule("loader")
                    .callAttr("start", codeDir.absolutePath, PORT).toInt()
            } catch (exc: PyException) {
                android.util.Log.e(TAG, "serve 启动异常", exc)
            }
            if (result != 0 && !retried) {
                // 启动失败 → 尝试回滚上一版再来一次
                try {
                    Python.getInstance()
                        .getModule("battle_arena.app_update")
                        .callAttr("rollback_if_broken", codeDir.absolutePath)
                } catch (_: PyException) {
                }
                if (hasCode()) {
                    startServer(retried = true)
                }
            }
        }
    }

    private fun ensurePyThread() {
        if (this::pyThread.isInitialized && pyThread.isAlive) return
        pyThread = HandlerThread("python-main").also { it.start() }
        pyHandler = Handler(pyThread.looper)
    }

    // ---------------------------------------------------------------- WebView

    @SuppressLint("SetJavaScriptEnabled")
    private fun setupWebView(view: WebView) {
        view.settings.javaScriptEnabled = true
        view.settings.domStorageEnabled = true  // 前端 localStorage（分组折叠等）
        view.webViewClient = WebViewClient()
        // 网页「设置 → 本地更新」的 <input type=file>：拦截选择器，Kotlin 侧直接
        // 处理 zip（不把文件喂回网页，结果经 evaluateJavascript 回调）。
        view.webChromeClient = object : WebChromeClient() {
            override fun onShowFileChooser(
                webView: WebView?,
                callback: ValueCallback<Array<Uri>>,
                params: FileChooserParams
            ): Boolean {
                filePathCallback?.onReceiveValue(null)
                filePathCallback = callback
                val intent = params.createIntent().apply {
                    addCategory(Intent.CATEGORY_OPENABLE)
                    type = "application/zip"
                }
                return try {
                    startActivityForResult(
                        Intent.createChooser(intent, "选择更新包 zip"), PICK_ZIP_WEB
                    )
                    true
                } catch (_: Exception) {
                    filePathCallback = null
                    false
                }
            }
        }
        // v5.01：状态栏/小白条适配（详见 applySystemBarInsets）
        applySystemBarInsets(view)
        // v5.00：网页 ↔ 壳 桥（设置页：版本号 / 在线更新 / 本地更新）
        view.addJavascriptInterface(AppBridge(), "SanArenaBridge")
    }

    /**
     * v5.02：系统栏适配三路冗余（v5.00 挂 WebView、v5.01 挂 decorView 在
     * 荣耀 Android 16 / MagicOS 10 真机均未生效——不再依赖单一分发路径）：
     * 路 1 decorView 监听 + 路 2 content view（官方推荐位置）监听 + 路 3
     * onWindowFocusChanged/onResume 从 decorView.rootWindowInsets 补读；
     * 状态栏 top 读到 0 时用系统资源 status_bar_height 兜底（导航栏不兜底——
     * 关闭小白条时 bottom=0 是真实状态，资源值反而会多留边）。
     * padding 幂等覆盖，多路命中无害。设置页「系统栏诊断」可见各路读值。
     */
    private var insetsDecorCalls = 0
    private var insetsContentCalls = 0

    @SuppressLint("NewApi")
    private fun applySystemBarInsets(content: View) {
        window.setBackgroundDrawable(ColorDrawable(BAR_BACKGROUND_COLOR))
        if (Build.VERSION.SDK_INT >= 30) {
            // 30~34 主动 opt-in edge-to-edge（35+ 已强制），各版本行为一致
            window.setDecorFitsSystemWindows(false)
            window.decorView.setOnApplyWindowInsetsListener { _, insets ->
                insetsDecorCalls++
                applyInsetsTo(content, insets)
                insets
            }
            // 官方文档推荐的挂点：content view 本身（与 decor 双保险，幂等）
            content.setOnApplyWindowInsetsListener { _, insets ->
                insetsContentCalls++
                applyInsetsTo(content, insets)
                insets
            }
            // 监听晚于首次分发时强制重派一次
            window.decorView.post { window.decorView.requestApplyInsets() }
            // 深色背景下系统栏图标浅色化
            window.insetsController?.setSystemBarsAppearance(
                0,
                WindowInsetsController.APPEARANCE_LIGHT_STATUS_BARS
                    or WindowInsetsController.APPEARANCE_LIGHT_NAVIGATION_BARS
            )
        } else {
            // 老系统默认 decor 已 fit（内容不会画到状态栏下）：只染色 + 浅色图标
            @Suppress("DEPRECATION")
            window.statusBarColor = BAR_BACKGROUND_COLOR
            @Suppress("DEPRECATION")
            window.decorView.systemUiVisibility =
                window.decorView.systemUiVisibility and
                    View.SYSTEM_UI_FLAG_LIGHT_STATUS_BAR.inv()
        }
    }

    /**
     * 统一落 padding：systemBars∪cutout，状态栏 top 为 0 时用系统资源兜底。
     * v5.03：**落在 WebView 的父容器（android.R.id.content）上**——Chromium
     * WebView 长期不渲染自身 padding（真机诊断「已留白 138」却仍重叠即此因），
     * 三轮取值路径其实都成功，落点一直是错的。父容器 padding 会缩小 WebView
     * 的布局边界，留白区露出窗口深铜背景。
     */
    @SuppressLint("NewApi")
    private fun applyInsetsTo(content: View, insets: WindowInsets) {
        val bars = insets.getInsets(
            WindowInsets.Type.systemBars() or WindowInsets.Type.displayCutout()
        )
        val top = if (bars.top > 0) bars.top else systemBarDimen("status_bar_height")
        insetsHost(content).setPadding(bars.left, top, bars.right, bars.bottom)
    }

    /** padding 宿主：优先 WebView 的父容器（setContentView 之后必有）。 */
    private fun insetsHost(content: View): View =
        (content.parent as? View) ?: content

    /** 系统资源尺寸（ROM 均维护，insets 分发异常时的兜底）。 */
    private fun systemBarDimen(name: String): Int = try {
        val id = resources.getIdentifier(name, "dimen", "android")
        if (id > 0) resources.getDimensionPixelSize(id) else 0
    } catch (_: Exception) {
        0
    }

    /** 路 3：不依赖监听分发，窗口拿到焦点时直接读 decor 已持有的 insets。 */
    @SuppressLint("NewApi")
    override fun onWindowFocusChanged(hasFocus: Boolean) {
        super.onWindowFocusChanged(hasFocus)
        if (!hasFocus || Build.VERSION.SDK_INT < 30 || !this::webView.isInitialized) return
        val root = window.decorView.rootWindowInsets
        if (root != null) applyInsetsTo(webView, root)
    }

    @SuppressLint("NewApi")
    override fun onResume() {
        super.onResume()
        if (Build.VERSION.SDK_INT >= 30 && this::webView.isInitialized) {
            window.decorView.post { window.decorView.requestApplyInsets() }
        }
        // v5.19：注册更新状态监听并补发当前快照（切后台期间暂停，回前台恢复）。
        registerUpdateStateListener()
    }

    override fun onPause() {
        unregisterUpdateStateListener()
        super.onPause()
    }

    private var updateStateListener: ((UpdateCenter.Snapshot) -> Unit)? = null

    private fun registerUpdateStateListener() {
        if (!this::webView.isInitialized) return
        if (updateStateListener == null) {
            updateStateListener = { snapshot -> pushUpdateState(snapshot) }
        }
        UpdateCenter.addListener(updateStateListener!!)
        UpdateCenter.current()?.let { pushUpdateState(it) }
    }

    private fun unregisterUpdateStateListener() {
        updateStateListener?.let { UpdateCenter.removeListener(it) }
    }

    /** UpdateCenter 快照 → window.__onAppUpdateState（v5.19 状态通道）。 */
    private fun pushUpdateState(snapshot: UpdateCenter.Snapshot) {
        if (!this::webView.isInitialized) return
        try {
            val payload = JSONObject()
                .put("phase", snapshot.phase)
                .put("stage", snapshot.stage)
                .put("done", snapshot.done)
                .put("total", snapshot.total)
                .put("source", snapshot.source)
            if (snapshot.resultJson != null) {
                payload.put("result", JSONObject(snapshot.resultJson))
            }
            val json = payload.toString().replace("\\", "\\\\").replace("'", "\\'")
            webView.evaluateJavascript(
                "(function(){var cb=window['__onAppUpdateState'];" +
                    "if(typeof cb==='function'){cb(JSON.parse('$json'));}})()",
                null
            )
        } catch (_: Exception) {
            // WebView 尚未就绪 / 已销毁：忽略本轮推送。
        }
    }

    /** v5.19：在线更新需要常驻通知（前台服务）；首次发起时请求权限
     *（不阻塞——被拒时服务照常运行，只是通知不可见）。 */
    private fun maybeRequestNotificationPermission() {
        if (Build.VERSION.SDK_INT < 33) return
        if (checkSelfPermission(android.Manifest.permission.POST_NOTIFICATIONS) ==
            android.content.pm.PackageManager.PERMISSION_GRANTED
        ) {
            return
        }
        requestPermissions(
            arrayOf(android.Manifest.permission.POST_NOTIFICATIONS), 42010
        )
    }

    /** 网页可见的壳能力（仅本机页面使用；方法在 WebView JavaBridge 线程执行）。 */
    private inner class AppBridge {

        /** 当前版本信息（JSON 字符串）：首发无 version.json 时 source=initial。 */
        @JavascriptInterface
        fun getVersion(): String = try {
            val py = Python.getInstance()
            val versionObj = py.getModule("battle_arena.app_update")
                .callAttr("read_version", codeDir.absolutePath)
            val raw = pyDictToJson(py, versionObj)
            if (raw.isEmpty() || raw == "{}") {
                JSONObject().put("source", "initial").toString()
            } else {
                raw
            }
        } catch (exc: Exception) {
            JSONObject().put("error", exc.message ?: "unknown").toString()
        }

        /**
         * v5.02：系统栏适配诊断（设置页显示）。真机再出问题时按这行数字定位：
         * sbTop=-1 → rootWindowInsets 拿不到；sbTop=0 且 resStatus>0 → ROM 报 0、
         * 资源兜底生效；padTop>0 仍见重叠 → 渲染层问题。
         */
        @JavascriptInterface
        @SuppressLint("NewApi")
        fun getInsetsDebug(): String = try {
            // v5.03：padding 落在宿主容器（WebView 自身 padding 不渲染）
            val host: View? =
                if (this@MainActivity::webView.isInitialized) insetsHost(webView) else null
            val payload = JSONObject()
                .put("sdk", Build.VERSION.SDK_INT)
                .put("decorCalls", insetsDecorCalls)
                .put("contentCalls", insetsContentCalls)
                .put("resStatus", systemBarDimen("status_bar_height"))
                .put("resNav", systemBarDimen("navigation_bar_height"))
                .put("padTop", host?.paddingTop ?: -1)
                .put("padBottom", host?.paddingBottom ?: -1)
            val root = if (Build.VERSION.SDK_INT >= 23) window.decorView.rootWindowInsets else null
            if (root != null && Build.VERSION.SDK_INT >= 30) {
                val bars = root.getInsets(
                    WindowInsets.Type.systemBars() or WindowInsets.Type.displayCutout()
                )
                payload.put("sbTop", bars.top)
                    .put("sbBottom", bars.bottom)
                    .put("cutout", true)
            } else {
                payload.put("sbTop", -1).put("sbBottom", -1).put("cutout", false)
            }
            payload.toString()
        } catch (exc: Exception) {
            JSONObject().put("error", exc.message ?: "unknown").toString()
        }

        /** 应用私有音乐目录的绝对路径。 */
        @JavascriptInterface
        fun getMusicDirectory(): String = ensureMusicDirectory().absolutePath

        /** 优先把音乐目录授权给文件管理器定位，不支持时回退 SAF 目录界面。 */
        @JavascriptInterface
        fun openMusicFolder(callback: String) {
            mainHandler.post {
                if (!beginMusicRequest(callback)) return@post
                try {
                    val directory = ensureMusicDirectory()
                    val contentUri = try {
                        FileProvider.getUriForFile(
                            this@MainActivity,
                            "$packageName.music-provider",
                            directory,
                        )
                    } catch (_: Exception) {
                        null
                    }
                    if (contentUri != null) {
                        val viewIntent = Intent(Intent.ACTION_VIEW).apply {
                            setDataAndType(contentUri, DocumentsContract.Document.MIME_TYPE_DIR)
                            addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
                        }
                        try {
                            startActivity(viewIntent)
                            finishMusicRequest(musicResult(message = "已打开音乐目录"))
                            return@post
                        } catch (_: Exception) {
                            // 文件管理器不接受目录 content Uri 时继续走 SAF。
                        }
                    }
                    val treeIntent = Intent(Intent.ACTION_OPEN_DOCUMENT_TREE).apply {
                        addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
                        if (Build.VERSION.SDK_INT >= 26 && contentUri != null) {
                            putExtra(DocumentsContract.EXTRA_INITIAL_URI, contentUri)
                        }
                    }
                    startActivityForResult(treeIntent, OPEN_MUSIC_TREE)
                } catch (exc: Exception) {
                    finishMusicRequest(
                        musicResult(
                            ok = false,
                            message = musicErrorMessage("打开目录失败", exc),
                        )
                    )
                }
            }
        }

        /** SAF 选择音频并复制到音乐目录；不进入 zip 更新管线。 */
        @JavascriptInterface
        fun importMusic(callback: String) {
            mainHandler.post {
                if (!beginMusicRequest(callback)) return@post
                try {
                    val intent = Intent(Intent.ACTION_OPEN_DOCUMENT).apply {
                        addCategory(Intent.CATEGORY_OPENABLE)
                        type = "audio/*"
                    }
                    startActivityForResult(
                        Intent.createChooser(intent, "选择要导入的音乐"),
                        PICK_MUSIC_IMPORT,
                    )
                } catch (exc: Exception) {
                    finishMusicRequest(
                        musicResult(
                            ok = false,
                            message = musicErrorMessage("导入失败", exc),
                        )
                    )
                }
            }
        }

        /** SAF 创建目标文档，再把目录内指定音乐流式复制出去。 */
        @JavascriptInterface
        fun exportMusic(filename: String, callback: String) {
            mainHandler.post {
                if (!beginMusicRequest(callback)) return@post
                try {
                    val source = resolveMusicFile(filename)
                    pendingMusicExport = source
                    val intent = Intent(Intent.ACTION_CREATE_DOCUMENT).apply {
                        addCategory(Intent.CATEGORY_OPENABLE)
                        type = musicMimeType(source.name)
                        putExtra(Intent.EXTRA_TITLE, source.name)
                    }
                    startActivityForResult(
                        Intent.createChooser(intent, "选择音乐导出位置"),
                        CREATE_MUSIC_EXPORT,
                    )
                } catch (exc: Exception) {
                    finishMusicRequest(
                        musicResult(
                            ok = false,
                            message = musicErrorMessage("导出失败", exc),
                        )
                    )
                }
            }
        }

        /** v5.05：探测 GitHub 两端点连通性；结果回调 window[callback](json)。 */
        @JavascriptInterface
        fun testGithub(callback: String) {
            Thread {
                val payload = try {
                    val py = Python.getInstance()
                    val result = py.getModule("battle_arena.app_update")
                        .callAttr("ping_github")
                    pyDictToJson(py, result)
                } catch (exc: Exception) {
                    JSONObject()
                        .put("error", exc.message ?: "unknown")
                        .toString()
                }
                val json = payload.replace("\\", "\\\\").replace("'", "\\'")
                webView.post {
                    webView.evaluateJavascript(
                        "(function(){var cb=window['$callback'];" +
                            "if(typeof cb==='function'){cb(JSON.parse('$json'));}})()",
                        null
                    )
                }
            }.start()
        }

        /** 在线更新（GitHub）；v5.19 起改经前台服务后台执行（切应用/熄屏
         *  不中断），进度与结果经 UpdateCenter → window.__onAppUpdateState
         *  推送。callback/progressCallback 参数保留兼容旧前端（不再使用）。 */
        @JavascriptInterface
        fun updateFromGithub(callback: String, progressCallback: String) {
            mainHandler.post { maybeRequestNotificationPermission() }
            val intent = Intent(this@MainActivity, UpdateService::class.java)
            androidx.core.content.ContextCompat
                .startForegroundService(this@MainActivity, intent)
        }

        /** v5.19：网页触发的自动重启（更新完成后；前台完成或回到应用时调用）。 */
        @JavascriptInterface
        fun restartApp() {
            mainHandler.post { this@MainActivity.restartApp() }
        }

        /** v5.19：后台更新完成后的一次性提示（进程被杀后重开时网页 toast 用）。 */
        @JavascriptInterface
        fun takeUpdateNotice(): String? = try {
            val prefs = getSharedPreferences(
                UpdateService.PREFS, Context.MODE_PRIVATE
            )
            val label = prefs.getString(UpdateService.KEY_NOTICE, null)
            if (label != null) {
                prefs.edit().remove(UpdateService.KEY_NOTICE).apply()
            }
            label?.let { JSONObject().put("version", it).toString() }
        } catch (_: Exception) {
            null
        }

        /** 本地更新：路径来自 onShowFileChooser 选中的 zip（cache 副本）。 */
        @JavascriptInterface
        fun updateFromZip(zipPath: String, callback: String) {
            applyUpdateAsync(callback) { py ->
                py.getModule("battle_arena.app_update")
                    .callAttr("apply_from_zip", zipPath, codeDir.absolutePath)
            }
        }
    }

    // ---------------------------------------------------------------- 音乐文件桥

    private fun ensureMusicDirectory(): File {
        val directory = File(codeDir, "data/music")
        if (!directory.isDirectory && !directory.mkdirs() && !directory.isDirectory) {
            throw IllegalStateException("无法创建音乐目录：${directory.absolutePath}")
        }
        return directory
    }

    /** 忙碌时只拒绝新请求，不影响在途操作及其原回调。 */
    private fun beginMusicRequest(callback: String): Boolean {
        if (pendingMusicCallback != null) {
            dispatchMusicCallback(
                callback,
                musicResult(ok = false, message = "另一个音乐文件操作尚未结束"),
            )
            return false
        }
        pendingMusicCallback = callback
        return true
    }

    /** 先清在途状态再通知 JS，取消与失败也一律解除 busy。 */
    private fun finishMusicRequest(payload: JSONObject) {
        val callback = pendingMusicCallback
        pendingMusicCallback = null
        pendingMusicExport = null
        if (callback != null) dispatchMusicCallback(callback, payload)
    }

    private fun musicResult(
        ok: Boolean = true,
        cancelled: Boolean = false,
        message: String,
        filename: String? = null,
    ): JSONObject = JSONObject()
        .put("ok", ok)
        .put("cancelled", cancelled)
        .put("message", message)
        .apply {
            if (filename != null) put("filename", filename)
        }

    private fun musicErrorMessage(prefix: String, exc: Exception): String {
        val detail = exc.message?.takeIf { it.isNotBlank() } ?: "未知错误"
        return "$prefix：$detail"
    }

    /** callback 收到 JSON 字符串；quote 同时避免文件名和回调名造成 JS 注入。 */
    private fun dispatchMusicCallback(callback: String, payload: JSONObject) {
        val callbackName = JSONObject.quote(callback)
        val json = JSONObject.quote(payload.toString())
        mainHandler.post {
            if (!this::webView.isInitialized) return@post
            webView.evaluateJavascript(
                "(function(){var cb=window[$callbackName];" +
                    "if(typeof cb==='function'){cb($json);}})()",
                null,
            )
        }
    }

    /** 导出只接受音乐目录直属文件；canonical 校验同时拦截符号链接逃逸。 */
    private fun resolveMusicFile(filename: String): File {
        if (
            filename.isBlank() || filename == "." || filename == ".." ||
            filename.contains('/') || filename.contains('\\') ||
            filename.indexOf('\u0000') >= 0 || File(filename).name != filename
        ) {
            throw IllegalArgumentException("文件名无效，只能使用音乐目录内的文件名")
        }
        val directory = ensureMusicDirectory().canonicalFile
        val source = File(directory, filename).canonicalFile
        if (source.parentFile != directory) {
            throw IllegalArgumentException("文件名无效，不能访问音乐目录以外的文件")
        }
        if (!source.isFile) throw IllegalArgumentException("音乐文件不存在：$filename")
        return source
    }

    private fun musicMimeType(filename: String): String =
        when (filename.substringAfterLast('.', "").lowercase()) {
            "mp3" -> "audio/mpeg"
            "ogg", "oga" -> "audio/ogg"
            "wav" -> "audio/wav"
            "m4a" -> "audio/mp4"
            "aac" -> "audio/aac"
            "flac" -> "audio/flac"
            else -> "audio/*"
        }

    private fun readMusicDisplayName(uri: Uri): String {
        var displayName: String? = null
        contentResolver.query(
            uri,
            arrayOf(OpenableColumns.DISPLAY_NAME),
            null,
            null,
            null,
        )?.use { cursor ->
            val index = cursor.getColumnIndex(OpenableColumns.DISPLAY_NAME)
            if (index >= 0 && cursor.moveToFirst()) displayName = cursor.getString(index)
        }
        val basename = (displayName ?: uri.lastPathSegment ?: "未命名音频")
            .replace('\\', '/')
            .substringAfterLast('/')
            .trim()
        if (basename.isEmpty() || basename == "." || basename == ".." ||
            basename.indexOf('\u0000') >= 0
        ) {
            throw IllegalArgumentException("无法识别音频文件名")
        }
        return basename
    }

    /** createNewFile 原子占位，同名自动生成“名称 (n).扩展名”，绝不覆盖。 */
    private fun reserveUniqueMusicFile(displayName: String): File {
        val directory = ensureMusicDirectory().canonicalFile
        val dot = displayName.lastIndexOf('.')
        val stem = if (dot > 0) displayName.substring(0, dot) else displayName
        val extension = if (dot > 0) displayName.substring(dot) else ""
        var index = 0
        while (true) {
            val name = if (index == 0) displayName else "$stem ($index)$extension"
            val candidate = File(directory, name)
            if (candidate.canonicalFile.parentFile != directory) {
                throw IllegalArgumentException("音频文件名无效")
            }
            if (candidate.createNewFile()) return candidate
            if (!candidate.exists()) throw IllegalStateException("无法创建音乐文件：$name")
            if (index == Int.MAX_VALUE) throw IllegalStateException("无法生成唯一音乐文件名")
            index++
        }
    }

    private fun importMusicFrom(uri: Uri): String {
        val destination = reserveUniqueMusicFile(readMusicDisplayName(uri))
        var completed = false
        try {
            val input = contentResolver.openInputStream(uri)
                ?: throw IllegalStateException("无法读取所选音频")
            input.use { source ->
                destination.outputStream().buffered().use { target -> source.copyTo(target) }
            }
            completed = true
            return destination.name
        } finally {
            if (!completed) destination.delete()
        }
    }

    private fun exportMusicTo(source: File, uri: Uri) {
        source.inputStream().buffered().use { input ->
            val output = contentResolver.openOutputStream(uri, "wt")
                ?: throw IllegalStateException("无法写入导出位置")
            output.buffered().use { target -> input.copyTo(target) }
        }
    }

    /** 更新统一管线（v5.00）：callbackJs 非空 → 结果回网页；空 → 原生弹窗（菜单兜底）。 */
    private fun applyUpdateAsync(
        callbackJs: String?,
        block: (Python) -> Any?,
    ) {
        if (callbackJs == null) {
            // 菜单路径：沿用原生弹窗流程
            runUpdate { py, _ -> block(py) }
            return
        }
        Thread {
            val payload = JSONObject()
            try {
                val py = Python.getInstance()
                val resultObj = block(py) as? com.chaquo.python.PyObject
                val map: org.json.JSONObject? =
                    if (resultObj != null) org.json.JSONObject(pyDictToJson(py, resultObj)) else null
                payload.put("ok", map?.optBoolean("ok") == true)
                payload.put("restart_required", map?.optBoolean("restart_required") == true)
                payload.put("already_latest", map?.optBoolean("already_latest") == true)
                val message = map?.optString("message")
                if (!message.isNullOrEmpty()) payload.put("message", message)
                val version = map?.optJSONObject("version")
                val label = version?.optString("version") ?: ""
                if (label.isNotEmpty()) {
                    payload.put("version_label", label)
                } else if (version != null) {
                    payload.put("version", version.toString())
                }
            } catch (exc: Exception) {
                payload.put("ok", false)
                payload.put("message", exc.message ?: "unknown")
            }
            val json = payload.toString().replace("\\", "\\\\").replace("'", "\\'")
            webView.post {
                webView.evaluateJavascript(
                    "(function(){var cb=window['$callbackJs'];" +
                        "if(typeof cb==='function'){cb(JSON.parse('$json'));}})()",
                    null
                )
            }
        }.start()
    }

    /**
     * Python dict → JSON 字符串（v5.04）：Chaquopy 的 toJava(Map) 不支持
     * Python dict（TypeError: Cannot convert dict object to java.util.Map），
     * 一律经 json.dumps 走字符串。
     */
    private fun pyDictToJson(py: Python, obj: com.chaquo.python.PyObject): String =
        py.getModule("json").callAttr("dumps", obj)
            .toJava(String::class.java) ?: "{}"

    private fun waitForServerThenLoad() {
        Thread {
            val deadline = System.currentTimeMillis() + 60_000
            var ready = false
            while (System.currentTimeMillis() < deadline) {
                ready = try {
                    val conn = URL("$BASE_URL/api/health").openConnection()
                            as HttpURLConnection
                    conn.connectTimeout = 1000
                    conn.readTimeout = 1000
                    conn.responseCode == 200
                } catch (_: Exception) {
                    false
                }
                if (ready) break
                Thread.sleep(300)
            }
            mainHandler.post {
                if (ready) {
                    webView.loadUrl("$BASE_URL/")
                } else {
                    webView.loadData(
                        "服务启动失败。请尝试菜单中的「重启 APP」；若持续失败，" +
                            "请导入更新包覆盖后重启。", "text/plain; charset=utf-8", "utf-8"
                    )
                }
            }
        }.start()
    }

    // ---------------------------------------------------------------- 菜单与更新

    override fun onCreateOptionsMenu(menu: Menu): Boolean {
        menu.add(0, 1, 0, "检查更新（GitHub）")
        menu.add(0, 2, 1, "从 zip 导入更新")
        menu.add(0, 3, 2, "重启 APP")
        return true
    }

    override fun onOptionsItemSelected(item: MenuItem): Boolean {
        when (item.itemId) {
            1 -> runUpdate { py, cb -> py.getModule("battle_arena.app_update")
                .callAttr("apply_from_github", codeDir.absolutePath) }
            2 -> pickZip()
            3 -> confirmRestart()
        }
        return true
    }

    /** 更新统一入口：独立线程跑 Python（与 serve 并发安全——只动文件不动已加载模块）。 */
    private fun runUpdate(block: (com.chaquo.python.Python, String?) -> Any?) {
        val dialog = AlertDialog.Builder(this)
            .setMessage("正在更新……")
            .setCancelable(false)
            .show()
        Thread {
            var message: String
            var needRestart = false
            try {
                val py = Python.getInstance()
                val result = block(py, codeDir.absolutePath)
                val resultObj = result as? com.chaquo.python.PyObject
                val map: org.json.JSONObject? =
                    if (resultObj != null) org.json.JSONObject(pyDictToJson(py, resultObj)) else null
                needRestart = map?.optBoolean("restart_required") == true
                val version = map?.opt("version")
                message = if (version != null && version != org.json.JSONObject.NULL) {
                    "更新成功：$version"
                } else {
                    "更新成功"
                }
            } catch (exc: PyException) {
                message = "更新失败：${exc.message}"
            } catch (exc: Exception) {
                message = "更新失败：${exc.message}"
            }
            mainHandler.post {
                dialog.dismiss()
                if (needRestart) {
                    AlertDialog.Builder(this)
                        .setTitle("更新完成")
                        .setMessage("$message\n\n重启 APP 后生效（本地加点/立绘已保留）。")
                        .setPositiveButton("立即重启") { _, _ -> restartApp() }
                        .setNegativeButton("稍后") { _, _ -> }
                        .show()
                } else {
                    AlertDialog.Builder(this)
                        .setTitle("更新")
                        .setMessage(message)
                        .setPositiveButton("好", null)
                        .show()
                }
            }
        }.start()
    }

    private fun pickZip() {
        val intent = Intent(Intent.ACTION_OPEN_DOCUMENT)
        intent.addCategory(Intent.CATEGORY_OPENABLE)
        intent.type = "application/zip"
        startActivityForResult(Intent.createChooser(intent, "选择更新包 zip"), PICK_ZIP)
    }

    @Deprecated("Deprecated in Java")
    override fun onActivityResult(requestCode: Int, resultCode: Int, data: Intent?) {
        super.onActivityResult(requestCode, resultCode, data)

        if (requestCode == OPEN_MUSIC_TREE) {
            finishMusicRequest(
                if (resultCode == RESULT_OK) {
                    musicResult(message = "已打开系统目录界面")
                } else {
                    musicResult(cancelled = true, message = "已取消")
                }
            )
            return
        }

        if (requestCode == PICK_MUSIC_IMPORT) {
            if (resultCode != RESULT_OK) {
                finishMusicRequest(musicResult(cancelled = true, message = "已取消"))
                return
            }
            val uri = data?.data
            if (uri == null) {
                finishMusicRequest(
                    musicResult(ok = false, message = "导入失败：未获取到所选音频")
                )
                return
            }
            Thread {
                try {
                    val filename = importMusicFrom(uri)
                    mainHandler.post {
                        finishMusicRequest(
                            musicResult(
                                filename = filename,
                                message = "导入成功：$filename",
                            )
                        )
                    }
                } catch (exc: Exception) {
                    mainHandler.post {
                        finishMusicRequest(
                            musicResult(
                                ok = false,
                                message = musicErrorMessage("导入失败", exc),
                            )
                        )
                    }
                }
            }.start()
            return
        }

        if (requestCode == CREATE_MUSIC_EXPORT) {
            if (resultCode != RESULT_OK) {
                finishMusicRequest(musicResult(cancelled = true, message = "已取消"))
                return
            }
            val uri = data?.data
            val source = pendingMusicExport
            if (uri == null || source == null) {
                finishMusicRequest(
                    musicResult(ok = false, message = "导出失败：未获取到目标文件")
                )
                return
            }
            Thread {
                try {
                    exportMusicTo(source, uri)
                    mainHandler.post {
                        finishMusicRequest(
                            musicResult(
                                filename = source.name,
                                message = "导出成功：${source.name}",
                            )
                        )
                    }
                } catch (exc: Exception) {
                    mainHandler.post {
                        finishMusicRequest(
                            musicResult(
                                ok = false,
                                message = musicErrorMessage("导出失败", exc),
                            )
                        )
                    }
                }
            }.start()
            return
        }

        if (requestCode != PICK_ZIP && requestCode != PICK_ZIP_WEB) return
        if (requestCode == PICK_ZIP_WEB) {
            // 网页路径：必须解除 file chooser 回调（否则后续 input 失效）
            filePathCallback?.onReceiveValue(null)
            filePathCallback = null
        }
        if (resultCode != RESULT_OK) return
        val uri: Uri = data?.data ?: return
        val cacheZip = File(cacheDir, "update_import.zip")
        Thread {
            try {
                contentResolver.openInputStream(uri)?.use { input ->
                    cacheZip.outputStream().use { input.copyTo(it) }
                } ?: throw IllegalStateException("无法读取所选文件")
                if (requestCode == PICK_ZIP_WEB) {
                    // 网页路径：结果回 JS 回调
                    applyUpdateAsync("__onLocalUpdateResult") { py ->
                        py.getModule("battle_arena.app_update")
                            .callAttr("apply_from_zip", cacheZip.absolutePath, codeDir.absolutePath)
                    }
                } else {
                    mainHandler.post {
                        runUpdate { py, path ->
                            py.getModule("battle_arena.app_update")
                                .callAttr("apply_from_zip", cacheZip.absolutePath, path)
                        }
                    }
                }
            } catch (exc: Exception) {
                mainHandler.post {
                    AlertDialog.Builder(this)
                        .setMessage("读取更新包失败：${exc.message}")
                        .setPositiveButton("好", null)
                        .show()
                }
            }
        }.start()
    }

    // ---------------------------------------------------------------- 重启

    private fun confirmRestart() {
        AlertDialog.Builder(this)
            .setMessage("立即重启三战模拟器？")
            .setPositiveButton("重启") { _, _ -> restartApp() }
            .setNegativeButton("取消", null)
            .show()
    }

    private fun restartApp() {
        val intent = packageManager.getLaunchIntentForPackage(packageName)
        if (intent != null) {
            intent.addFlags(
                Intent.FLAG_ACTIVITY_CLEAR_TASK or Intent.FLAG_ACTIVITY_NEW_TASK
            )
            val pending = PendingIntent.getActivity(
                this, 0, intent,
                PendingIntent.FLAG_CANCEL_CURRENT or PendingIntent.FLAG_IMMUTABLE
            )
            val alarm = getSystemService(Context.ALARM_SERVICE) as android.app.AlarmManager
            alarm.set(
                android.app.AlarmManager.RTC,
                System.currentTimeMillis() + 500, pending
            )
        }
        finishAffinity()
        Runtime.getRuntime().exit(0)
    }

    // ---------------------------------------------------------------- 生命周期

    override fun onDestroy() {
        // 服务线程随进程存续（后台被杀时一起死）；显式停 WebView
        if (this::webView.isInitialized) {
            webView.destroy()
        }
        super.onDestroy()
    }
}
