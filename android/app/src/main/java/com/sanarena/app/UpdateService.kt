package com.sanarena.app

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.app.Service
import android.content.Context
import android.content.Intent
import android.content.pm.ServiceInfo
import android.os.Build
import android.os.Handler
import android.os.IBinder
import android.os.Looper
import android.os.PowerManager
import com.chaquo.python.Kwarg
import com.chaquo.python.Python
import org.json.JSONObject
import java.io.File

/**
 * v5.19：在线更新前台服务（foregroundServiceType="dataSync"）。
 *
 * 此前在线更新在网页桥线程里直接跑 Python——切到其他应用后进程失去前台
 * 优先级，系统切断其网络（errno 103）。带常驻通知的前台服务保持前台
 * 优先级：切应用 / 回桌面 / 熄屏都能继续下载与换码；期间持有部分唤醒锁
 * 防止熄屏后 CPU 休眠使下载读超时。
 *
 * - 进度：经 [UpdateCenter] 推给网页（页面可见时）+ 通知栏；
 * - 完成且在前台：网页经 ``SanArenaBridge.restartApp`` 自动重启；
 * - 完成且在后台：常驻通知换成「更新完成，点击重启应用」（Android 10+
 *   禁止后台拉起界面），并记录一次性提示（回到应用时网页 toast）；
 * - 失败：通知 + 回到应用后弹窗显示原因。
 *
 * 本地 zip 更新与原生菜单路径不走本服务（无网络 / 兜底入口，保持原样）。
 */
class UpdateService : Service() {

    companion object {
        const val CHANNEL_PROGRESS = "update_progress"
        const val CHANNEL_RESULT = "update_result"
        const val NOTICE_PROGRESS = 42001
        const val NOTICE_DONE = 42002
        const val EXTRA_RESTART = "sanarena.restart"
        const val PREFS = "sanarena_update"
        const val KEY_NOTICE = "pending_update_notice"
        private const val WAKE_TIMEOUT_MS = 15 * 60 * 1000L
    }

    private val mainHandler = Handler(Looper.getMainLooper())
    private var wakeLock: PowerManager.WakeLock? = null

    /** v5.22：当前下载源标注（Gitee / GitHub，ProgressForwarder 写入）。 */
    @Volatile
    private var sinkSource: String = ""

    override fun onBind(intent: Intent?): IBinder? = null

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        ensureChannels()
        startForegroundCompat(progressNotification("准备更新……"))
        Thread { runUpdate() }.start()
        // 进程被杀后不凭空重建（服务里不初始化 Python——只从已启动的进程发起）。
        return START_NOT_STICKY
    }

    override fun onDestroy() {
        releaseWake()
        super.onDestroy()
    }

    // ---------------------------------------------------------------- 更新执行

    private fun runUpdate() {
        acquireWake()
        sinkSource = ""
        val codeDir = File(filesDir, "code")
        val sink = ProgressForwarder()
        var payload = JSONObject()
        try {
            val py = Python.getInstance()
            val resultObj = py.getModule("battle_arena.app_update")
                .callAttr(
                    "apply_from_github", codeDir.absolutePath,
                    Kwarg("progress", sink),
                )
            val raw = py.getModule("json").callAttr("dumps", resultObj)
                .toJava(String::class.java)
            val map = JSONObject(raw ?: "{}")
            payload.put("ok", map.optBoolean("ok") == true)
                .put("restart_required", map.optBoolean("restart_required") == true)
                .put("already_latest", map.optBoolean("already_latest") == true)
            val version = map.optJSONObject("version")
            val label = version?.optString("version") ?: ""
            if (label.isNotEmpty()) payload.put("version_label", label)
            val message = map.optString("message")
            if (message.isNotEmpty()) payload.put("message", message)
        } catch (exc: Exception) {
            payload = JSONObject()
                .put("ok", false)
                .put("message", exc.message ?: "unknown")
        }
        mainHandler.post { finish(payload) }
    }

    private fun finish(payload: JSONObject) {
        val ok = payload.optBoolean("ok")
        val restartRequired = payload.optBoolean("restart_required")
        UpdateCenter.update(
            UpdateCenter.Snapshot(
                phase = if (ok) "done" else "failed",
                resultJson = payload.toString(),
            )
        )
        if (ok && restartRequired) {
            val label = payload.optString("version_label")
            getSharedPreferences(PREFS, Context.MODE_PRIVATE)
                .edit().putString(KEY_NOTICE, label).apply()
            showDoneNotification(label)
        } else if (!ok) {
            showFailedNotification(payload.optString("message"))
        }
        releaseWake()
        stopForeground(STOP_FOREGROUND_REMOVE)
        stopSelf()
    }

    // ---------------------------------------------------------------- 进度

    /** Python apply_from_github(progress=…) 的鸭子回调（节流后转发）。 */
    private inner class ProgressForwarder {
        private var lastPushAt = 0L
        private var lastPercent = -1

        @Volatile
        private var source: String = ""

        fun report(stage: String, done: Int, total: Int) {
            val now = System.currentTimeMillis()
            val percent = if (total > 0) done * 100 / total else -1
            if (now - lastPushAt < 300 && percent == lastPercent) return
            lastPushAt = now
            lastPercent = percent
            UpdateCenter.update(
                UpdateCenter.Snapshot(
                    phase = "running", stage = stage, done = done, total = total,
                    source = source,
                )
            )
            mainHandler.post { updateProgressNotification(stage, done, total) }
        }

        /** v5.22：Python 侧测速择优后标注下载源（Gitee / GitHub）。
         * 方法名即 Python 鸭子协议名（set_download_source）。 */
        fun set_download_source(label: String) {
            source = label ?: ""
            sinkSource = source
            UpdateCenter.update(
                UpdateCenter.Snapshot(phase = "running", source = source)
            )
        }
    }

    // ---------------------------------------------------------------- 通知

    private fun ensureChannels() {
        if (Build.VERSION.SDK_INT < 26) return
        val manager = getSystemService(NotificationManager::class.java) ?: return
        manager.createNotificationChannel(
            NotificationChannel(
                CHANNEL_PROGRESS, "更新进度", NotificationManager.IMPORTANCE_LOW,
            ).apply {
                description = "在线更新的下载与安装进度"
                setShowBadge(false)
            }
        )
        manager.createNotificationChannel(
            NotificationChannel(
                CHANNEL_RESULT, "更新结果", NotificationManager.IMPORTANCE_DEFAULT,
            ).apply {
                description = "更新完成或失败的提醒"
                setShowBadge(false)
            }
        )
    }

    private fun baseBuilder(channel: String, text: String): Notification.Builder {
        val builder = if (Build.VERSION.SDK_INT >= 26) {
            Notification.Builder(this, channel)
        } else {
            @Suppress("DEPRECATION")
            Notification.Builder(this)
        }
        return builder
            .setSmallIcon(android.R.drawable.stat_sys_download)
            .setContentTitle("三战模拟器正在更新")
            .setContentText(text)
            .setOnlyAlertOnce(true)
            .setOngoing(true)
    }

    private fun progressNotification(text: String): Notification =
        baseBuilder(CHANNEL_PROGRESS, text).build()

    private fun startForegroundCompat(notification: Notification) {
        if (Build.VERSION.SDK_INT >= 29) {
            startForeground(
                NOTICE_PROGRESS, notification,
                ServiceInfo.FOREGROUND_SERVICE_TYPE_DATA_SYNC,
            )
        } else {
            startForeground(NOTICE_PROGRESS, notification)
        }
    }

    private fun updateProgressNotification(stage: String, done: Int, total: Int) {
        val manager = getSystemService(NotificationManager::class.java) ?: return
        val sourceLabel = sinkSource
        val downloadPrefix = if (sourceLabel.isEmpty()) "下载中"
            else "正在从${sourceLabel}下载更新"
        when (stage) {
            "download" -> {
                val percent = if (total > 0) done * 100 / total else -1
                val builder = baseBuilder(
                    CHANNEL_PROGRESS,
                    if (percent >= 0) "$downloadPrefix · $percent%"
                    else "$downloadPrefix · ${done / 1024 / 1024} MB",
                )
                if (percent >= 0) builder.setProgress(100, percent, false)
                else builder.setProgress(0, 0, true)
                manager.notify(NOTICE_PROGRESS, builder.build())
            }
            "extract", "apply" -> {
                val builder = baseBuilder(CHANNEL_PROGRESS, "安装更新中……")
                    .setProgress(0, 0, true)
                manager.notify(NOTICE_PROGRESS, builder.build())
            }
        }
    }

    private fun restartPendingIntent(): PendingIntent {
        val intent = packageManager.getLaunchIntentForPackage(packageName)
            ?.apply {
                addFlags(
                    Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_CLEAR_TASK
                )
                putExtra(EXTRA_RESTART, true)
            }
            ?: Intent(this, MainActivity::class.java)
                .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
                .putExtra(EXTRA_RESTART, true)
        return PendingIntent.getActivity(
            this, 1, intent,
            PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE,
        )
    }

    private fun showDoneNotification(label: String) {
        val manager = getSystemService(NotificationManager::class.java) ?: return
        val builder = (
            if (Build.VERSION.SDK_INT >= 26) {
                Notification.Builder(this, CHANNEL_RESULT)
            } else {
                @Suppress("DEPRECATION")
                Notification.Builder(this)
            }
            )
            .setSmallIcon(android.R.drawable.stat_sys_download_done)
            .setContentTitle("更新完成")
            .setContentText(
                if (label.isEmpty()) "点击重启应用" else "已更新到 $label，点击重启应用"
            )
            .setContentIntent(restartPendingIntent())
            .setAutoCancel(true)
        manager.notify(NOTICE_DONE, builder.build())
    }

    private fun showFailedNotification(message: String) {
        val manager = getSystemService(NotificationManager::class.java) ?: return
        val builder = (
            if (Build.VERSION.SDK_INT >= 26) {
                Notification.Builder(this, CHANNEL_RESULT)
            } else {
                @Suppress("DEPRECATION")
                Notification.Builder(this)
            }
            )
            .setSmallIcon(android.R.drawable.stat_notify_error)
            .setContentTitle("更新失败")
            .setContentText(message)
            .setAutoCancel(true)
        manager.notify(NOTICE_DONE, builder.build())
    }

    // ---------------------------------------------------------------- 唤醒锁

    private fun acquireWake() {
        if (wakeLock != null) return
        val power = getSystemService(Context.POWER_SERVICE) as PowerManager
        wakeLock = power
            .newWakeLock(PowerManager.PARTIAL_WAKE_LOCK, "SanArena:UpdateService")
            .apply {
                setReferenceCounted(false)
                acquire(WAKE_TIMEOUT_MS)
            }
    }

    private fun releaseWake() {
        wakeLock?.let { if (it.isHeld) it.release() }
        wakeLock = null
    }
}
