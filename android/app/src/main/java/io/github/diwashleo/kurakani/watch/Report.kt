package io.github.diwashleo.kurakani.watch

import android.app.ActivityManager
import android.content.ClipData
import android.content.Context
import android.content.Intent
import android.os.Build
import android.os.PowerManager
import android.os.SystemClock
import androidx.core.content.FileProvider
import io.github.diwashleo.kurakani.BuildConfig
import io.github.diwashleo.kurakani.bubble.KurakaniService
import io.github.diwashleo.kurakani.kurakani
import io.github.diwashleo.kurakani.ui.Access
import java.io.File

/** The diary as a text file, with what else matters. The user chooses where it goes. */
object Report {
    /** Reads files, so not on the main thread. */
    fun write(context: Context): String = buildString {
        val activities = context.getSystemService(ActivityManager::class.java)
        val memory = ActivityManager.MemoryInfo().also(activities::getMemoryInfo)
        val settings = context.kurakani.settings.now
        val installed = context.packageManager.getPackageInfo(context.packageName, 0)
        appendLine("Kurakani diagnostic report. It has no dictated text, no keys and nothing from your screen.")
        appendLine()
        appendLine("Written: ${Diary.time(System.currentTimeMillis())}")
        appendLine("Kurakani: ${BuildConfig.VERSION_NAME} (${BuildConfig.VERSION_CODE})")
        appendLine("Installed: ${Diary.time(installed.firstInstallTime)}, updated: ${Diary.time(installed.lastUpdateTime)}")
        appendLine("Phone: ${Build.MANUFACTURER} ${Build.MODEL} (${Build.DEVICE}), Android ${Build.VERSION.RELEASE} (${Build.VERSION.SDK_INT}), ${Build.DISPLAY}")
        appendLine("Phone started: ${Diary.time(System.currentTimeMillis() - SystemClock.elapsedRealtime())}")
        appendLine("Memory: ${memory.totalMem shr 20} MB, free ${memory.availMem shr 20} MB, low now: ${memory.lowMemory}, low-memory phone: ${activities.isLowRamDevice}, for each app: ${activities.memoryClass} MB")
        appendLine("Kurakani's ${Diary.memory()}")
        appendLine()
        appendLine("Accessibility turned on: ${Access.accessibility(context)}, service running: ${KurakaniService.running.value}")
        appendLine("Microphone allowed: ${Access.microphone(context)}, bubble allowed: ${Access.overlay(context)}, notifications allowed: ${Watch.mayTell(context)}")
        appendLine("Battery limit lifted: ${context.getSystemService(PowerManager::class.java).isIgnoringBatteryOptimizations(context.packageName)}, background use restricted: ${activities.isBackgroundRestricted}")
        appendLine("Bubble size: ${settings.bubbleSize}, paused: ${settings.pauseLeft() > 0}, English only: ${settings.language}, clean up: ${settings.cleanUp}")
        appendLine()
        appendLine("--- What happened, oldest first")
        append(Diary.read())
    }

    /** Lets the user choose an app to send it with. For the main thread. */
    fun share(context: Context, text: String) {
        val file = File(context.cacheDir, "report").apply { mkdirs() }.resolve("kurakani-report.txt")
        file.writeText(text)
        val at = FileProvider.getUriForFile(context, "${context.packageName}.report", file)
        val send = Intent(Intent.ACTION_SEND).setType("text/plain").putExtra(Intent.EXTRA_STREAM, at)
            .putExtra(Intent.EXTRA_SUBJECT, "Kurakani diagnostic report").addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
        send.clipData = ClipData.newRawUri(null, at)
        context.startActivity(Intent.createChooser(send, "Send diagnostic report"))
    }
}
