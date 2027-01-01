package ai.seyal.companion

import ai.seyal.companion.network.CompanionApiClient
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

class PairingPayloadTest {

    @Test
    fun verifyPairingPayloadTrimsWhitespace() {
        val json = CompanionApiClient.buildVerifyPairingPayload(" sess_123 ", " 849201 ")
        assertEquals("sess_123", json.getString("session_id"))
        assertEquals("849201", json.getString("pin"))
    }

    @Test
    fun registrationPayloadIncludesCompanionBridgeCapability() {
        val json = CompanionApiClient.buildRegistrationPayload(
            deviceId = "dev_pixel8",
            deviceName = "Pixel 8",
            osInfo = "Android 15"
        )
        assertEquals("dev_pixel8", json.getString("device_id"))
        assertEquals("phone", json.getString("device_type"))
        val caps = json.getJSONArray("capabilities")
        assertTrue(caps.length() >= 5)
        assertEquals("companion_bridge", caps.getString(0))
    }

    @Test
    fun parsePendingCommandsExtractsParametersAndAckPayload() {
        val sampleResponse = """
            {
              "device_id": "dev_pixel8",
              "count": 1,
              "commands": [
                {
                  "command_id": "cmd_abc123",
                  "command_type": "flashlight",
                  "parameters": { "enabled": "true" }
                }
              ]
            }
        """.trimIndent()
        val parsed = CompanionApiClient.parsePendingCommands(sampleResponse)
        assertEquals(1, parsed.size)
        assertEquals("cmd_abc123", parsed[0].commandId)
        assertEquals("flashlight", parsed[0].commandType)
        assertEquals("true", parsed[0].parameters["enabled"])

        val ack = CompanionApiClient.buildCommandAckPayload("cmd_abc123", true, "Flashlight enabled")
        assertEquals("cmd_abc123", ack.getString("command_id"))
        assertTrue(ack.getBoolean("success"))
        assertEquals("Flashlight enabled", ack.getString("message"))
    }
}
