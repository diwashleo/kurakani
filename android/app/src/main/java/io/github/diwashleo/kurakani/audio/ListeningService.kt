package io.github.diwashleo.kurakani.audio

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.Service
import android.content.Context
import android.content.Intent
import android.content.pm.ServiceInfo
import android.os.IBinder
import io.github.diwashleo.kurakani.R

/** Runs only while Kurakani listens. Android lets an app that is not in front use the
 * microphone only with such a service, and shows the user that it does. */
class ListeningService : Service() {
    override fun onBind(intent: Intent?): IBinder? = null

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        // Has to be called even if the recording has already ended, or Android ends the app.
        try {
            val manager = getSystemService(NotificationManager::class.java)
            manager.createNotificationChannel(
                NotificationChannel(CHANNEL, getString(R.string.listening_channel), NotificationManager.IMPORTANCE_LOW)
            )
            val notification = Notification.Builder(this, CHANNEL)
                .setSmallIcon(R.drawable.ic_listening)
                .setContentTitle(getString(R.string.listening_title))
                .setOngoing(true)
                .build()
            startForeground(1, notification, ServiceInfo.FOREGROUND_SERVICE_TYPE_MICROPHONE)
        } catch (_: Exception) {
            stopSelf() // the accessibility service may be enough
            return START_NOT_STICKY
        }
        running = this
        if (!wanted) end()
        return START_NOT_STICKY
    }

    override fun onDestroy() {
        if (running === this) running = null
    }

    private fun end() {
        stopForeground(STOP_FOREGROUND_REMOVE)
        stopSelf()
    }

    /** For the main thread. */
    companion object {
        private const val CHANNEL = "listening"
        private var wanted = false
        private var running: ListeningService? = null

        fun start(context: Context) {
            wanted = true
            try {
                context.startForegroundService(Intent(context, ListeningService::class.java))
            } catch (_: Exception) {
                // Not allowed at this moment. Then it is tried without.
            }
        }

        fun stop() {
            wanted = false
            running?.end()
        }
    }
}
