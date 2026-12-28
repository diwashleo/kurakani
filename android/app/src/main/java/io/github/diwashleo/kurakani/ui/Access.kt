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
import android.os.Bundle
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

    /** Android does not let apps open the page of one service, but many phones scroll to it and highlight it. */
    fun accessibilityPage(context: Context): Intent {
        val name = ComponentName(context, KurakaniService::class.java).flattenToString()
        return Intent(Settings.ACTION_ACCESSIBILITY_SETTINGS).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
            .putExtra(":settings:fragment_args_key", name)
            .putExtra(":settings:show_fragment_args", Bundle().apply { putString(":settings:fragment_args_key", name) })
    }

    fun openAccessibility(context: Context) = open(context, accessibilityPage(context))

    fun openNotifications(context: Context) = open(
        context, Intent(Settings.ACTION_APP_NOTIFICATION_SETTINGS).putExtra(Settings.EXTRA_APP_PACKAGE, context.packageName),
    )

    /** The makers do not describe this page and sometimes move or close it. Then App info has the switch. */
    fun openAutostart(context: Context, maker: Maker) = openOneOf(context, maker.autostart)

    fun openBattery(context: Context, maker: Maker) = openOneOf(context, maker.battery)

    private fun openOneOf(context: Context, pages: List<ComponentName>) {
        for (page in pages) {
            try {
                context.startActivity(
                    Intent().setComponent(page).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
                        .putExtra("package_name", context.packageName).putExtra("package_label", "Kurakani") // for the battery page
                )
                return
            } catch (_: ActivityNotFoundException) {
            } catch (_: SecurityException) {
            }
        }
        openAppInfo(context)
    }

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

/** How a maker of phones calls the settings that let an app keep running, and where its page Autostart may be. */
enum class Maker(
    val title: String, private val names: List<String>, val steps: List<String>, val autostart: List<ComponentName> = emptyList(),
    val battery: List<ComponentName> = emptyList(),
) {
    SAMSUNG(
        "Samsung", listOf("samsung"),
        listOf(
            "Open App info with the button below. Tap Battery, and choose Unrestricted.",
            "Open your recent apps, tap the Kurakani icon above its picture, and choose \"Keep open\".",
        ),
    ),
    XIAOMI(
        "Xiaomi, Redmi, POCO", listOf("xiaomi", "redmi", "poco"),
        listOf(
            AUTOSTART, "Open App info. Tap Battery saver, and choose No restrictions.",
            "Open your recent apps, hold the picture of Kurakani, and tap the lock.",
        ),
        listOf(ComponentName("com.miui.securitycenter", "com.miui.permcenter.autostart.AutoStartManagementActivity")),
        listOf(ComponentName("com.miui.powerkeeper", "com.miui.powerkeeper.ui.HiddenAppsConfigActivity")),
    ),
    VIVO(
        "Vivo, iQOO", listOf("vivo", "iqoo"),
        listOf(AUTOSTART, "Open App info. Tap Battery, and allow background use.", LOCK),
        listOf(
            ComponentName("com.vivo.permissionmanager", "com.vivo.permissionmanager.activity.BgStartUpManagerActivity"),
            ComponentName("com.iqoo.secure", "com.iqoo.secure.ui.phoneoptimize.BgStartUpManager"),
        ),
    ),
    OPPO(
        "Oppo, Realme, OnePlus", listOf("oppo", "realme", "oneplus"),
        listOf(
            AUTOSTART, "Open App info. Tap Battery usage, and turn on \"Allow background activity\" and \"Allow auto launch\".", LOCK,
        ),
        listOf(
            ComponentName("com.coloros.safecenter", "com.coloros.safecenter.permission.startup.StartupAppListActivity"),
            ComponentName("com.coloros.safecenter", "com.coloros.safecenter.startupapp.StartupAppListActivity"),
            ComponentName("com.oppo.safe", "com.oppo.safe.permission.startup.StartupAppListActivity"),
            ComponentName("com.oneplus.security", "com.oneplus.security.chainlaunch.view.ChainLaunchAppListActivity"),
        ),
    ),
    STOCK(
        "Other phones (Pixel, Motorola, Nokia...)", emptyList(),
        listOf(
            "Open App info with the button below. Tap App battery usage (or Battery), and choose Unrestricted.",
            "Do not close Kurakani with \"Force stop\", or with an app that cleans the memory.",
        ),
    );

    companion object {
        fun ofThisPhone(): Maker {
            val here = "${Build.MANUFACTURER} ${Build.BRAND}".lowercase()
            return entries.firstOrNull { maker -> maker.names.any { it in here } } ?: STOCK
        }
    }
}

private const val AUTOSTART = "Open Autostart with the button below, and turn on Kurakani. If App info opens instead, look for Autostart there."
private const val LOCK = "Open your recent apps, and lock Kurakani there, so that it is not closed."
