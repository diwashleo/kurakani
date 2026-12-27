package io.github.diwashleo.kurakani

import java.io.InputStream

class ParityTest : Parity() {
    init {
        Repository.use()
    }

    override fun openCases(): InputStream = Repository.root.resolve("tests/parity/cases.json").inputStream()
}
