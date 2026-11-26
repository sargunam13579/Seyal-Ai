package ai.seyal.companion.service

import android.app.Service
import android.content.Intent
import android.os.IBinder
import ai.seyal.companion.network.CompanionApiClient
import ai.seyal.companion.security.KeyStoreManager
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.cancel
import kotlinx.coroutines.delay
import kotlinx.coroutines.isActive
import kotlinx.coroutines.launch

/**
 * Background service maintaining periodic ONLINE presence heartbeats with Seyal AI host.
 */
class CompanionSyncService : Service() {

    private val serviceScope = CoroutineScope(SupervisorJob() + Dispatchers.IO)
    private var heartbeatJob: Job? = null

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        startHeartbeatLoop()
        return START_STICKY
    }

    private fun startHeartbeatLoop() {
        if (heartbeatJob?.isActive == true) return
        val keyStore = KeyStoreManager(applicationContext)
        heartbeatJob = serviceScope.launch {
            while (isActive) {
                val url = keyStore.getServerUrl()
                val deviceId = keyStore.getDeviceId()
                val token = keyStore.getDeviceToken()
                if (!url.isNullOrBlank() && !deviceId.isNullOrBlank()) {
                    CompanionApiClient(url).sendHeartbeat(deviceId, "ONLINE", token)
                }
                delay(HEARTBEAT_INTERVAL_MS)
            }
        }
    }

    override fun onDestroy() {
        heartbeatJob?.cancel()
        serviceScope.cancel()
        super.onDestroy()
    }

    override fun onBind(intent: Intent?): IBinder? = null

    companion object {
        private const val HEARTBEAT_INTERVAL_MS = 15_000L
    }
}
