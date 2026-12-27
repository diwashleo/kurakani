package io.github.diwashleo.kurakani

import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import org.junit.runner.RunWith
import java.io.InputStream

@RunWith(AndroidJUnit4::class)
class PhoneParityTest : Parity() {
    override fun openCases(): InputStream = InstrumentationRegistry.getInstrumentation().context.assets.open("cases.json")
}
