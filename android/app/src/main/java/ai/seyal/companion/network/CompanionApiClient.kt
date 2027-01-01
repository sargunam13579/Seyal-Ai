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

data class PendingCompanionCommand(
    val commandId: String,
    val commandType: String,
    val parameters: Map<String, String>
)

/**
 * Lightweight HTTP client communicating with Seyal AI's /api/pairing and /api/devices endpoints.
 */
class CompanionApiClient(private val baseUrl: String) {

    fun verifyPairing(sessionId: String, pin: String): PairingVerificationResult {
        val payload = buildVerifyPairingPayload(sessionId, pin)
        val response = requestJson("POST", "/api/pairing/verify", payload.toString())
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
        val response = requestJson("POST", "/api/devices/register", payload.toString(), deviceId = deviceId, deviceToken = token)
        return response != null
    }

    fun sendHeartbeat(deviceId: String, status: String = "ONLINE", token: String? = null): Boolean {
        val payload = JSONObject().apply {
            put("device_id", deviceId)
            put("status", status)
        }
        val response = requestJson("POST", "/api/devices/status", payload.toString(), deviceId = deviceId, deviceToken = token)
        return response != null
    }

    fun fetchPendingCommands(deviceId: String, token: String? = null): List<PendingCompanionCommand> {
        val response = requestJson("GET", "/api/devices/commands/$deviceId", null, deviceId = deviceId, deviceToken = token)
            ?: return emptyList()
        return parsePendingCommands(response)
    }

    fun acknowledgeCommand(
        deviceId: String,
        commandId: String,
        success: Boolean,
        message: String,
        token: String? = null
    ): Boolean {
        val payload = buildCommandAckPayload(commandId, success, message)
        val response = requestJson(
            "POST",
            "/api/devices/commands/$deviceId/ack",
            payload.toString(),
            deviceId = deviceId,
            deviceToken = token
        )
        return response != null
    }

    private fun requestJson(
        method: String,
        path: String,
        body: String?,
        deviceId: String? = null,
        deviceToken: String? = null
    ): String? {
        val normalized = baseUrl.trimEnd('/')
        val conn = (URL("$normalized$path").openConnection() as HttpURLConnection).apply {
            requestMethod = method
            connectTimeout = 8_000
            readTimeout = 8_000
            doOutput = body != null
            setRequestProperty("Content-Type", "application/json")
            if (!deviceId.isNullOrBlank() && !deviceToken.isNullOrBlank()) {
                setRequestProperty("X-Device-ID", deviceId)
                setRequestProperty("X-Device-Token", deviceToken)
            }
        }
        return try {
            if (body != null) {
                OutputStreamWriter(conn.outputStream, Charsets.UTF_8).use { it.write(body) }
            }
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
                put(
                    "capabilities",
                    JSONArray(listOf("companion_bridge", "notifications", "flashlight", "app_launch", "clipboard"))
                )
            }

        fun buildCommandAckPayload(commandId: String, success: Boolean, message: String): JSONObject =
            JSONObject().apply {
                put("command_id", commandId)
                put("success", success)
                put("message", message)
            }

        fun parsePendingCommands(rawJson: String): List<PendingCompanionCommand> {
            val root = JSONObject(rawJson)
            val arr = root.optJSONArray("commands") ?: return emptyList()
            val results = mutableListOf<PendingCompanionCommand>()
            for (i in 0 until arr.length()) {
                val obj = arr.optJSONObject(i) ?: continue
                val cmdId = obj.optString("command_id")
                val cmdType = obj.optString("command_type")
                if (cmdId.isBlank() || cmdType.isBlank()) continue

                val paramsObj = obj.optJSONObject("parameters")
                val params = mutableMapOf<String, String>()
                if (paramsObj != null) {
                    val keys = paramsObj.keys()
                    while (keys.hasNext()) {
                        val k = keys.next()
                        params[k] = paramsObj.optString(k, "")
                    }
                }
                results.add(PendingCompanionCommand(cmdId, cmdType, params))
            }
            return results
        }
    }
}
