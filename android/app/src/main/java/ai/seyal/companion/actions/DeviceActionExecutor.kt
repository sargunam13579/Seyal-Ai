package ai.seyal.companion.actions

import android.app.NotificationChannel
import android.app.NotificationManager
import android.content.ClipData
import android.content.ClipboardManager
import android.content.Context
import android.content.Intent
import android.hardware.camera2.CameraManager
import android.os.Build
import androidx.core.app.NotificationCompat

data class ActionExecutionResult(
    val success: Boolean,
    val message: String
)

/**
 * Executes cross-device commands dispatched from the Seyal AI host on the Android device.
 */
class DeviceActionExecutor(private val context: Context) {

    fun execute(commandType: String, parameters: Map<String, String> = emptyMap()): ActionExecutionResult {
        return when (commandType.lowercase()) {
            "flashlight" -> toggleFlashlight(parameters["enabled"]?.toBooleanStrictOrNull() ?: true)
            "notify" -> showNotification(
                title = parameters["title"] ?: "Seyal AI",
                body = parameters["message"] ?: ""
            )
            "clipboard" -> copyToClipboard(parameters["text"] ?: "")
            "open_app" -> launchPackage(parameters["package_name"] ?: "")
            else -> ActionExecutionResult(false, "Unsupported command type: $commandType")
        }
    }

    private fun toggleFlashlight(enabled: Boolean): ActionExecutionResult {
        return runCatching {
            val cameraManager = context.getSystemService(Context.CAMERA_SERVICE) as CameraManager
            val cameraId = cameraManager.cameraIdList.firstOrNull()
                ?: return ActionExecutionResult(false, "No camera flash available")
            cameraManager.setTorchMode(cameraId, enabled)
            ActionExecutionResult(true, "Flashlight ${if (enabled) "enabled" else "disabled"}")
        }.getOrElse { err ->
            ActionExecutionResult(false, "Flashlight error: ${err.message}")
        }
    }

    private fun showNotification(title: String, body: String): ActionExecutionResult {
        val manager = context.getSystemService(Context.NOTIFICATION_SERVICE) as NotificationManager
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            val channel = NotificationChannel(
                CHANNEL_ID,
                "Seyal AI Alerts",
                NotificationManager.IMPORTANCE_DEFAULT
            )
            manager.createNotificationChannel(channel)
        }
        val notification = NotificationCompat.Builder(context, CHANNEL_ID)
            .setSmallIcon(android.R.drawable.ic_dialog_info)
            .setContentTitle(title)
            .setContentText(body)
            .setAutoCancel(true)
            .build()
        manager.notify(System.currentTimeMillis().toInt(), notification)
        return ActionExecutionResult(true, "Notification dispatched")
    }

    private fun copyToClipboard(text: String): ActionExecutionResult {
        if (text.isEmpty()) return ActionExecutionResult(false, "Clipboard text is empty")
        val clipboard = context.getSystemService(Context.CLIPBOARD_SERVICE) as ClipboardManager
        clipboard.setPrimaryClip(ClipData.newPlainText("Seyal AI", text))
        return ActionExecutionResult(true, "Copied text to clipboard")
    }

    private fun launchPackage(packageName: String): ActionExecutionResult {
        if (packageName.isBlank()) return ActionExecutionResult(false, "Missing package_name")
        val intent = context.packageManager.getLaunchIntentForPackage(packageName)
            ?: return ActionExecutionResult(false, "App not installed: $packageName")
        intent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
        context.startActivity(intent)
        return ActionExecutionResult(true, "Launched $packageName")
    }

    companion object {
        private const val CHANNEL_ID = "seyal_ai_companion_alerts"
    }
}
