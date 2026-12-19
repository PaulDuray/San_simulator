package com.sanarena.app

import android.os.Handler
import android.os.Looper

/**
 * v5.19 更新状态中心（壳 ↔ 网页通道）。
 *
 * [UpdateService] 在执行在线更新时写入快照（进度 / 终态）；MainActivity
 * 在 onResume 注册监听并推给网页（``window.__onAppUpdateState``），onPause
 * 注销——切后台期间暂停推送，回前台时先补发当前快照，网页据此把弹窗从
 * 「进度条」恢复或直接进入「完成 → 重启」「失败」态。
 */
object UpdateCenter {

    /** phase：running（stage/done/total 有效）| done | failed（resultJson 有效）。
     * v5.22：source = 下载源标注（Gitee / GitHub，测速择优后写入）。 */
    data class Snapshot(
        val phase: String,
        val stage: String = "",
        val done: Int = 0,
        val total: Int = 0,
        val source: String = "",
        val resultJson: String? = null,
    )

    @Volatile
    private var snapshot: Snapshot? = null

    private val listeners = mutableSetOf<(Snapshot) -> Unit>()
    private val mainHandler = Handler(Looper.getMainLooper())

    fun update(value: Snapshot) {
        snapshot = value
        val targets = synchronized(listeners) { listeners.toList() }
        mainHandler.post { targets.forEach { it(value) } }
    }

    fun current(): Snapshot? = snapshot

    fun addListener(listener: (Snapshot) -> Unit) {
        synchronized(listeners) { listeners.add(listener) }
    }

    fun removeListener(listener: (Snapshot) -> Unit) {
        synchronized(listeners) { listeners.remove(listener) }
    }
}
