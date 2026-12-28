package io.github.diwashleo.kurakani.audio

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.Service
import android.content.Context
import android.content.Intent
import android.content.pm.ServiceInfo
import android.os.Handler
import android.os.IBinder
import android.os.Looper
import io.github.diwashleo.kurakani.R
import io.github.diwashleo.kurakani.watch.Diary
import io.github.diwashleo.kurakani.watch.safely
import java.util.concurrent.LinkedBlockingQueue
import java.util.concurrent.ThreadPoolExecutor
import java.util.concurrent.TimeUnit

/**
 * Records, asks ElevenLabs or Groq and writes the text, so that the service of the bubble has
 * nothing to do with it. Runs only for one dictation. Android lets an app that is not in front
 * use the microphone only with such a service, and shows the user that it does.
 */
class ListeningService : Service() {
    override fun onBind(intent: Intent?): IBinder? = null

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        val work = now
        if (work == null) { // already over
            stopSelf(startId)
            return START_NOT_STICKY
        }
        running = this
        show(R.string.listening_title)
        work.begin()
        return START_NOT_STICKY
    }

    /** Android may refuse this. Then it is tried without, as the accessibility service may be enough. */
    private fun show(title: Int) = safely("the microphone service") {
        getSystemService(NotificationManager::class.java).createNotificationChannel(
            NotificationChannel(CHANNEL, getString(R.string.listening_channel), NotificationManager.IMPORTANCE_LOW)
        )
        val notification = Notification.Builder(this, CHANNEL)
            .setSmallIcon(R.drawable.ic_listening)
            .setContentTitle(getString(title))
            .setOngoing(true)
            .build()
        startForeground(1, notification, ServiceInfo.FOREGROUND_SERVICE_TYPE_MICROPHONE)
    }

    override fun onDestroy() {
        if (running === this) running = null
    }

    private fun end() = safely("ending the microphone service") {
        stopForeground(STOP_FOREGROUND_REMOVE)
        stopSelf()
    }

    /** For the main thread. */
    companion object {
        private const val CHANNEL = "listening"
        private const val PATIENCE_MS = 700L
        private val main = Handler(Looper.getMainLooper())
        private val worker = ThreadPoolExecutor(1, 1, 10, TimeUnit.SECONDS, LinkedBlockingQueue()).apply { allowCoreThreadTimeOut(true) }
        private var now: Work? = null
        private var running: ListeningService? = null

        fun begin(context: Context, work: Work) {
            now = work
            try {
                // Not startForegroundService(): Android ends the whole app, with the bubble, if
                // such a service then may not use the microphone.
                context.startService(Intent(context, ListeningService::class.java))
                main.postDelayed({ if (now === work) work.begin() }, PATIENCE_MS) // if the service does not come
            } catch (error: Exception) {
                Diary.error("starting the microphone service", error)
                work.begin()
            }
        }

        /** done gets the text on the main thread. */
        fun finish(work: Work, done: (Outcome) -> Unit) {
            running?.show(R.string.writing_title)
            worker.execute {
                val outcome = work.write()
                main.post {
                    release(work)
                    safely("the end of a dictation") { done(outcome) }
                }
            }
        }

        fun cancel(work: Work) {
            work.cancel()
            release(work)
        }

        private fun release(work: Work) {
            if (now !== work) return
            now = null
            running?.end()
        }
    }
}
