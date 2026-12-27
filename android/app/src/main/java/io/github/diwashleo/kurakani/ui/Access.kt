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
import android.provider.Settings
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

    fun openWeb(context: Context, address: String) = open(context, Intent(Intent.ACTION_VIEW, Uri.parse(address)))

    private fun open(context: Context, intent: Intent) {
        try {
            context.startActivity(intent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
        } catch (_: ActivityNotFoundException) {
            // Some phones do not have the page.
            context.startActivity(Intent(Settings.ACTION_SETTINGS).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
        }
    }
}

/** How a maker of phones calls the settings that let an app keep running, on the page App info. */
enum class Maker(val title: String, private val names: List<String>, val steps: List<String>) {
    SAMSUNG("Samsung", listOf("samsung"), listOf("Tap Battery, and choose Unrestricted.")),
    XIAOMI(
        "Xiaomi, Redmi, POCO", listOf("xiaomi", "redmi", "poco"),
        listOf("Turn on Autostart, also called Background autostart.", "Tap Battery saver, and choose No restrictions."),
    ),
    VIVO("Vivo, iQOO", listOf("vivo", "iqoo"), listOf("Tap Battery, and allow background use.", "Turn on Autostart, if it is there.")),
    OPPO(
        "Oppo, Realme, OnePlus", listOf("oppo", "realme", "oneplus"),
        listOf("Tap Battery usage.", "Turn on \"Allow background activity\" and \"Allow auto launch\"."),
    ),
    STOCK("Other phones (Pixel, Motorola, Nokia...)", emptyList(), listOf("Tap App battery usage (or Battery), and choose Unrestricted."));

    companion object {
        fun ofThisPhone(): Maker {
            val here = "${Build.MANUFACTURER} ${Build.BRAND}".lowercase()
            return entries.firstOrNull { maker -> maker.names.any { it in here } } ?: STOCK
        }
    }
}
