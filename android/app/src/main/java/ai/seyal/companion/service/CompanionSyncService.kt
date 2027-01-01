package ai.seyal.companion.service

import android.app.Service
import android.content.Intent
import android.os.IBinder
import ai.seyal.companion.actions.DeviceActionExecutor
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
 * Background service maintaining two-way presence heartbeats and polling/executing
 * inbound cross-device commands dispatched from the Seyal AI host.
 */
class CompanionSyncService : Service() {

    private val serviceScope = CoroutineScope(SupervisorJob() + Dispatchers.IO)
    private var syncJob: Job? = null

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        startSyncLoop()
        return START_STICKY
    }

    private fun startSyncLoop() {
        if (syncJob?.isActive == true) return
        val keyStore = KeyStoreManager(applicationContext)
        val executor = DeviceActionExecutor(applicationContext)

        syncJob = serviceScope.launch {
            while (isActive) {
                val url = keyStore.getServerUrl()
                val deviceId = keyStore.getDeviceId()
                val token = keyStore.getDeviceToken()
                if (!url.isNullOrBlank() && !deviceId.isNullOrBlank()) {
                    val client = CompanionApiClient(url)
                    client.sendHeartbeat(deviceId, "ONLINE", token)

                    val commands = client.fetchPendingCommands(deviceId, token)
                    for (cmd in commands) {
                        val outcome = executor.execute(cmd.commandType, cmd.parameters)
                        client.acknowledgeCommand(
                            deviceId = deviceId,
                            commandId = cmd.commandId,
                            success = outcome.success,
                            message = outcome.message,
                            token = token
                        )
                    }
                }
                delay(SYNC_INTERVAL_MS)
            }
        }
    }

    override fun onDestroy() {
        syncJob?.cancel()
        serviceScope.cancel()
        super.onDestroy()
    }

    override fun onBind(intent: Intent?): IBinder? = null

    companion object {
        private const val SYNC_INTERVAL_MS = 5_000L
    }
}
