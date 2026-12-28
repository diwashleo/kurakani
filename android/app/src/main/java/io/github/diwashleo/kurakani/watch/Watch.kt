package io.github.diwashleo.kurakani.watch

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.app.job.JobInfo
import android.app.job.JobParameters
import android.app.job.JobScheduler
import android.app.job.JobService
import android.content.BroadcastReceiver
import android.content.ComponentName
import android.content.Context
import android.content.Intent
import android.os.Handler
import android.os.Looper
import androidx.core.content.edit
import io.github.diwashleo.kurakani.BuildConfig
import io.github.diwashleo.kurakani.R
import io.github.diwashleo.kurakani.bubble.KurakaniService
import io.github.diwashleo.kurakani.ui.Access

/** Notices that the bubble's service has stopped although the user wants it, and says so. */
object Watch {
    private const val CHANNEL = "stopped"
    private const val NOTICE = 2
    private const val JOB = 1

    /** Android needs a moment to start the service after the app itself. */
    private const val PATIENCE_MS = 20_000L
    private const val EVERY_MS = 15 * 60 * 1000L // Android does not allow it more often

    private fun file(context: Context) = context.getSharedPreferences("watch", Context.MODE_PRIVATE)

    /** Whether the service was running and nobody has turned it off since. */
    private fun wanted(context: Context) = file(context).getBoolean("wanted", false)

    /** Whether the service has not run since this version was installed. */
    fun afterUpdate(context: Context): Boolean =
        file(context).getInt("ran_in", BuildConfig.VERSION_CODE) != BuildConfig.VERSION_CODE

    fun connected(context: Context) {
        file(context).edit {
            putBoolean("wanted", true)
            putInt("ran_in", BuildConfig.VERSION_CODE)
        }
        hideNotice(context)
        val jobs = context.getSystemService(JobScheduler::class.java)
        if (jobs.getPendingJob(JOB) != null) return
        jobs.schedule(
            JobInfo.Builder(JOB, ComponentName(context, WatchJob::class.java)).setPeriodic(EVERY_MS).setPersisted(true).build()
        )
    }

    /** Android has ended the service properly. If the switch is off too, that was in its settings. */
    fun disconnected(context: Context) {
        if (Access.accessibility(context)) {
            Diary.add("Service disconnected, although Accessibility is still turned on")
            showNotice(context)
        } else {
            Diary.add("Service disconnected: Accessibility was turned off in the settings")
            file(context).edit { putBoolean("wanted", false) }
            context.getSystemService(JobScheduler::class.java).cancel(JOB)
        }
    }

    /** Whether the service is there. Otherwise the user is told. For the main thread. */
    fun check(context: Context, why: String) {
        if (KurakaniService.running.value) return hideNotice(context)
        val on = Access.accessibility(context)
        if (!on && !wanted(context)) return
        Diary.add("The service is NOT running ($why). Accessibility is turned ${if (on) "on" else "off"}")
        showNotice(context)
    }

    fun checkSoon(context: Context, why: String) {
        Handler(Looper.getMainLooper()).postDelayed({ safely("checking the service") { check(context, why) } }, PATIENCE_MS)
    }

    fun mayTell(context: Context): Boolean = context.getSystemService(NotificationManager::class.java).areNotificationsEnabled()

    fun showNotice(context: Context) {
        if (mayTell(context)) safely("the notice") { tell(context) }
    }

    private fun tell(context: Context) {
        val manager = context.getSystemService(NotificationManager::class.java)
        manager.createNotificationChannel(
            NotificationChannel(CHANNEL, context.getString(R.string.stopped_channel), NotificationManager.IMPORTANCE_DEFAULT)
        )
        val open = PendingIntent.getActivity(
            context, 0, Access.accessibilityPage(context), PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT,
        )
        val text = context.getString(if (Access.accessibility(context)) R.string.stopped_text_on else R.string.stopped_text_off)
        manager.notify(
            NOTICE,
            Notification.Builder(context, CHANNEL).setSmallIcon(R.drawable.ic_problem)
                .setContentTitle(context.getString(R.string.stopped_title)).setContentText(text)
                .setStyle(Notification.BigTextStyle().bigText(text)).setContentIntent(open).setAutoCancel(true).build(),
        )
    }

    private fun hideNotice(context: Context) = context.getSystemService(NotificationManager::class.java).cancel(NOTICE)

    /** The number of a dictation or so, for the note that Android gives back if it kills Kurakani. */
    fun phase(context: Context, text: String) = Exits.leaveNote(context, "$text; ${Diary.memory()}")
}

/** Looks now and then, because Kurakani cannot notice that it was killed. */
class WatchJob : JobService() {
    override fun onStartJob(params: JobParameters): Boolean {
        // Maybe Android has only just started the app for this. Then the service needs a moment.
        Handler(Looper.getMainLooper()).postDelayed({
            safely("the regular check") { Watch.check(this, "regular check") }
            jobFinished(params, false)
        }, if (KurakaniService.running.value) 0L else 20_000L)
        return true
    }

    override fun onStopJob(params: JobParameters) = false
}

/** Android starts the app for this after an update. The rest is done when the app starts. */
class UpdatedReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        if (intent.action == Intent.ACTION_MY_PACKAGE_REPLACED) Diary.add("Updated to ${BuildConfig.VERSION_NAME}")
    }
}

/** Saves why Kurakani crashes, and tells the user, before Android ends it. */
class CrashHandler(private val context: Context, private val next: Thread.UncaughtExceptionHandler?) :
    Thread.UncaughtExceptionHandler {
    override fun uncaughtException(thread: Thread, error: Throwable) {
        try {
            Diary.crash(thread, error)
            if (Access.accessibility(context)) Watch.showNotice(context) // goes away if Android starts it again
        } catch (_: Throwable) {
            // Nothing more can be done.
        }
        next?.uncaughtException(thread, error)
    }
}
