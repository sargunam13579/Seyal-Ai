package ai.seyal.companion

import android.content.Intent
import android.os.Build
import android.os.Bundle
import android.widget.Button
import android.widget.EditText
import android.widget.LinearLayout
import android.widget.TextView
import androidx.appcompat.app.AppCompatActivity
import ai.seyal.companion.actions.DeviceActionExecutor
import ai.seyal.companion.network.CompanionApiClient
import ai.seyal.companion.security.KeyStoreManager
import ai.seyal.companion.service.CompanionSyncService
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.cancel
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

/**
 * Main pairing & ecosystem status screen for the Seyal AI Android Companion app.
 */
class MainActivity : AppCompatActivity() {

    private val uiScope = CoroutineScope(SupervisorJob() + Dispatchers.Main)
    private lateinit var keyStore: KeyStoreManager
    private lateinit var actionExecutor: DeviceActionExecutor

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        keyStore = KeyStoreManager(this)
        actionExecutor = DeviceActionExecutor(this)

        val statusView = TextView(this).apply {
            text = currentStatusSummary()
            textSize = 15f
        }
        val urlInput = EditText(this).apply {
            hint = "Host API URL (e.g. http://192.168.1.10:8000)"
            setText(keyStore.getServerUrl() ?: "http://10.0.2.2:8000")
        }
        val sessionInput = EditText(this).apply {
            hint = "Pairing Session ID"
        }
        val pinInput = EditText(this).apply {
            hint = "6-Digit Pairing PIN"
        }
        val pairButton = Button(this).apply {
            text = "Pair with Seyal AI"
        }
        val notifyTestButton = Button(this).apply {
            text = "Test Companion Notification"
        }

        pairButton.setOnClickListener {
            val serverUrl = urlInput.text.toString().trim()
            val sessionId = sessionInput.text.toString().trim()
            val pin = pinInput.text.toString().trim()
            if (serverUrl.isEmpty() || sessionId.isEmpty() || pin.length != 6) {
                statusView.text = "Enter valid Host URL, Session ID, and 6-digit PIN."
                return@setOnClickListener
            }

            statusView.text = "Verifying PIN..."
            uiScope.launch {
                val client = CompanionApiClient(serverUrl)
                val result = withContext(Dispatchers.IO) {
                    val verify = client.verifyPairing(sessionId, pin)
                    if (verify.success && verify.deviceToken.isNotEmpty()) {
                        keyStore.saveDeviceCredentials(serverUrl, verify.deviceId, verify.deviceToken)
                        client.registerDevice(verify.deviceId, Build.MODEL ?: "Android Phone", verify.deviceToken)
                    }
                    verify
                }
                if (result.success) {
                    startService(Intent(this@MainActivity, CompanionSyncService::class.java))
                    statusView.text = "Paired as ${result.deviceName} (${result.deviceId})"
                } else {
                    statusView.text = "Pairing failed: ${result.error ?: "Invalid PIN"}"
                }
            }
        }

        notifyTestButton.setOnClickListener {
            val res = actionExecutor.execute(
                "notify",
                mapOf("title" to "Seyal AI", "message" to "Companion device bridge active")
            )
            statusView.text = res.message
        }

        val layout = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            val pad = 48
            setPadding(pad, pad, pad, pad)
            addView(statusView)
            addView(urlInput)
            addView(sessionInput)
            addView(pinInput)
            addView(pairButton)
            addView(notifyTestButton)
        }
        setContentView(layout)
    }

    private fun currentStatusSummary(): String {
        val deviceId = keyStore.getDeviceId()
        return if (deviceId != null) {
            "Connected Device ID: $deviceId"
        } else {
            "Not paired. Initiate pairing on Seyal AI host to get a Session ID & 6-digit PIN."
        }
    }

    override fun onDestroy() {
        uiScope.cancel()
        super.onDestroy()
    }
}
