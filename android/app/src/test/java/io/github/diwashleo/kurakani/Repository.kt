package io.github.diwashleo.kurakani

import io.github.diwashleo.kurakani.data.KeySource
import io.github.diwashleo.kurakani.data.Service
import io.github.diwashleo.kurakani.data.Settings
import io.github.diwashleo.kurakani.data.SettingsSource
import io.github.diwashleo.kurakani.text.Shared
import java.io.File

/** The folder with both apps. */
object Repository {
    val root = File(System.getProperty("kurakani.root")!!)

    fun use() {
        Shared.open = { root.resolve("shared/$it").inputStream() }
    }
}

class FakeKeys(vararg keys: Pair<Service, String>) : KeySource {
    val all = keys.toMap().toMutableMap()
    override fun get(service: Service): String? = all[service]
}

class FakeSettings(override var now: Settings = Settings()) : SettingsSource {
    override fun change(edit: (Settings) -> Settings) {
        now = edit(now)
    }
}
