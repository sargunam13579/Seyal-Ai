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
    fun registrationPayloadIncludesPhoneCapabilities() {
        val json = CompanionApiClient.buildRegistrationPayload(
            deviceId = "dev_pixel8",
            deviceName = "Pixel 8",
            osInfo = "Android 15"
        )
        assertEquals("dev_pixel8", json.getString("device_id"))
        assertEquals("phone", json.getString("device_type"))
        val caps = json.getJSONArray("capabilities")
        assertTrue(caps.length() >= 4)
    }
}
