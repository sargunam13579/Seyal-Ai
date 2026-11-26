package ai.seyal.companion.network

import android.os.Build
import org.json.JSONArray
import org.json.JSONObject
import java.io.BufferedReader
import java.io.InputStreamReader
import java.io.OutputStreamWriter
import java.net.HttpURLConnection
import java.net.URL

data class PairingVerificationResult(
    val success: Boolean,
    val deviceId: String = "",
    val deviceName: String = "",
    val deviceToken: String = "",
    val error: String? = null
)

/**
 * Lightweight HTTP client communicating with Seyal AI's /api/pairing and /api/devices endpoints.
 */
class CompanionApiClient(private val baseUrl: String) {

    fun verifyPairing(sessionId: String, pin: String): PairingVerificationResult {
        val payload = buildVerifyPairingPayload(sessionId, pin)
        val response = postJson("/api/pairing/verify", payload.toString())
            ?: return PairingVerificationResult(success = false, error = "Network request failed")

        val json = JSONObject(response)
        return PairingVerificationResult(
            success = json.optBoolean("success", false),
            deviceId = json.optString("device_id", ""),
            deviceName = json.optString("device_name", ""),
            deviceToken = json.optString("device_token", ""),
            error = json.optString("detail").takeIf { it.isNotBlank() }
        )
    }

    fun registerDevice(deviceId: String, deviceName: String, token: String? = null): Boolean {
        val payload = buildRegistrationPayload(
            deviceId = deviceId,
            deviceName = deviceName,
            osInfo = "Android ${Build.VERSION.RELEASE} (SDK ${Build.VERSION.SDK_INT})"
        )
        val response = postJson("/api/devices/register", payload.toString(), bearerToken = token)
        return response != null
    }

    fun sendHeartbeat(deviceId: String, status: String = "ONLINE", token: String? = null): Boolean {
        val payload = JSONObject().apply {
            put("device_id", deviceId)
            put("status", status)
        }
        val response = postJson("/api/devices/status", payload.toString(), bearerToken = token)
        return response != null
    }

    private fun postJson(path: String, body: String, bearerToken: String? = null): String? {
        val normalized = baseUrl.trimEnd('/')
        val conn = (URL("$normalized$path").openConnection() as HttpURLConnection).apply {
            requestMethod = "POST"
            connectTimeout = 8_000
            readTimeout = 8_000
            doOutput = true
            setRequestProperty("Content-Type", "application/json")
            if (!bearerToken.isNullOrBlank()) {
                setRequestProperty("Authorization", "Bearer $bearerToken")
            }
        }
        return try {
            OutputStreamWriter(conn.outputStream, Charsets.UTF_8).use { it.write(body) }
            val stream = if (conn.responseCode in 200..299) conn.inputStream else conn.errorStream
            val text = BufferedReader(InputStreamReader(stream, Charsets.UTF_8)).use { it.readText() }
            if (conn.responseCode in 200..299) text else null
        } catch (_: Exception) {
            null
        } finally {
            conn.disconnect()
        }
    }

    companion object {
        fun buildVerifyPairingPayload(sessionId: String, pin: String): JSONObject =
            JSONObject().apply {
                put("session_id", sessionId.trim())
                put("pin", pin.trim())
            }

        fun buildRegistrationPayload(deviceId: String, deviceName: String, osInfo: String): JSONObject =
            JSONObject().apply {
                put("device_id", deviceId)
                put("name", deviceName)
                put("device_type", "phone")
                put("os_info", osInfo)
                put("capabilities", JSONArray(listOf("notifications", "flashlight", "app_launch", "clipboard")))
            }
    }
}
