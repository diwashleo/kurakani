package io.github.diwashleo.kurakani

import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import org.json.JSONObject
import org.junit.runner.RunWith

@RunWith(AndroidJUnit4::class)
class PhoneParityTest : Parity() {
    override val cases get() = saved

    companion object {
        private val saved by lazy {
            val assets = InstrumentationRegistry.getInstrumentation().context.assets
            JSONObject(assets.open("cases.json").use { it.readBytes().toString(Charsets.UTF_8) })
        }
    }
}
