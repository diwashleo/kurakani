package io.github.diwashleo.kurakani

import org.json.JSONObject

class ParityTest : Parity() {
    override val cases get() = saved

    companion object {
        private val saved by lazy {
            Repository.use()
            JSONObject(Repository.root.resolve("tests/parity/cases.json").readText())
        }
    }

    init {
        Repository.use()
    }
}
