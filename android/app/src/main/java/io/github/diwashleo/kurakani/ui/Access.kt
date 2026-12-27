package io.github.diwashleo.kurakani.ui

import android.Manifest
import android.content.ActivityNotFoundException
import android.content.ComponentName
import android.content.Context
import android.content.Intent
import android.content.pm.PackageInstaller
import android.content.pm.PackageManager
import android.net.Uri
import android.os.Build
import android.os.PowerManager
import android.provider.Settings
import io.github.diwashleo.kurakani.BuildConfig
import io.github.diwashleo.kurakani.bubble.KurakaniService
import io.github.diwashleo.kurakani.kurakani

/** What Android allows Kurakani to do, and the pages of its settings where that is changed. */
object Access {
    fun microphone(context: Context): Boolean =
        context.checkSelfPermission(Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED

    fun overlay(context: Context): Boolean = Settings.canDrawOverlays(context)

    /** Turned on in the settings. KurakaniService.running tells whether it also works. */
    fun accessibility(context: Context): Boolean {
        val own = ComponentName(context, KurakaniService::class.java)
        return Settings.Secure.getString(context.contentResolver, Settings.Secure.ENABLED_ACCESSIBILITY_SERVICES)
            .orEmpty().split(':').any { ComponentName.unflattenFromString(it) == own }
    }

    fun battery(context: Context): Boolean =
        context.getSystemService(PowerManager::class.java).isIgnoringBatteryOptimizations(context.packageName)

    fun allDone(context: Context): Boolean = microphone(context) && overlay(context) && accessibility(context) &&
        context.kurakani.keys.saved.value.isNotEmpty()

    /** Android 13 and later first refuses some settings for an app that is not from a store. */
    fun mayBeRestricted(context: Context): Boolean = Build.VERSION.SDK_INT >= 33 && runCatching {
        context.packageManager.getInstallSourceInfo(context.packageName).packageSource !=
            PackageInstaller.PACKAGE_SOURCE_STORE
    }.getOrDefault(true)

    private fun own(context: Context) = Uri.fromParts("package", context.packageName, null)

    fun openAppInfo(context: Context) = open(context, Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS, own(context)))

    fun openOverlay(context: Context) = open(context, Intent(Settings.ACTION_MANAGE_OVERLAY_PERMISSION, own(context)))

    fun openAccessibility(context: Context) = open(context, Intent(Settings.ACTION_ACCESSIBILITY_SETTINGS))

    fun openBattery(context: Context) = open(context, Intent(Settings.ACTION_IGNORE_BATTERY_OPTIMIZATION_SETTINGS))

    fun openWeb(context: Context, address: String) = open(context, Intent(Intent.ACTION_VIEW, Uri.parse(address)))

    fun writeEmail(context: Context, address: String) = open(
        context,
        Intent(Intent.ACTION_SENDTO, Uri.parse("mailto:")).putExtra(Intent.EXTRA_EMAIL, arrayOf(address))
            .putExtra(Intent.EXTRA_SUBJECT, "Kurakani ${BuildConfig.VERSION_NAME} on Android ${Build.VERSION.RELEASE}"),
    )

    private fun open(context: Context, intent: Intent) {
        try {
            context.startActivity(intent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
        } catch (_: ActivityNotFoundException) {
            // Some phones do not have the page.
            context.startActivity(Intent(Settings.ACTION_SETTINGS).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
        }
    }
}

/** How a maker of phones calls the setting that lets an app keep running. */
enum class Maker(val title: String, private val names: List<String>, val steps: List<String>) {
    SAMSUNG(
        "Samsung", listOf("samsung"),
        listOf(
            "Open Settings > Battery > Background usage limits.",
            "Open \"Never auto sleeping apps\", tap + and add Kurakani.",
            "Then Settings > Apps > Kurakani > Battery, and choose Unrestricted.",
        ),
    ),
    XIAOMI(
        "Xiaomi, Redmi, POCO", listOf("xiaomi", "redmi", "poco"),
        listOf(
            "Hold the Kurakani icon and open App info.",
            "Turn on Autostart (or Background autostart).",
            "Open Battery saver and choose No restrictions.",
            "Open Other permissions and allow \"Display pop-up windows while running in the background\".",
        ),
    ),
    VIVO(
        "Vivo, iQOO", listOf("vivo", "iqoo"),
        listOf(
            "Open Settings > Battery > Background power consumption management.",
            "Choose Kurakani and then \"Don't restrict background power usage\".",
            "Open Settings > Apps > Autostart (or Permission management > Autostart) and turn on Kurakani.",
        ),
    ),
    OPPO(
        "Oppo, Realme, OnePlus", listOf("oppo", "realme", "oneplus"),
        listOf(
            "Open Settings > Apps > App management > Kurakani > Battery usage.",
            "Turn on \"Allow background activity\" and \"Allow auto launch\".",
        ),
    ),
    STOCK(
        "Other phones (Pixel, Motorola, Nokia...)", emptyList(),
        listOf(
            "Open Settings > Apps > Kurakani > App battery usage (or Battery).",
            "Choose Unrestricted.",
        ),
    );

    companion object {
        fun ofThisPhone(): Maker {
            val here = "${Build.MANUFACTURER} ${Build.BRAND}".lowercase()
            return entries.firstOrNull { maker -> maker.names.any { it in here } } ?: STOCK
        }
    }
}
