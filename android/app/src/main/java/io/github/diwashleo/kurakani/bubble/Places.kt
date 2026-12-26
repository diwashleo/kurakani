package io.github.diwashleo.kurakani.bubble

import android.text.InputType

/** Where the bubble must not appear. */
object Places {
    /** Banking and payment apps, by the name of their package. "*" at the end means that more
     * can follow. */
    private val apps = """
        com.f1soft.* com.esewa.* com.khalti* com.fonepay* com.swifttechnology.* com.swifttech.*
        com.ime.swifttech.* com.paynep.moru com.infodev.nchl_android com.nchl* com.mobile.smartcard
        com.nmb.mobile com.hbl.* com.lcode.* com.rbb.* com.adbl.*
        com.phonepe.* net.one97.paytm* com.google.android.apps.nbu.paisa.* com.dreamplug.androidapp
        com.mobikwik* com.freecharge* com.sbi.* com.snapwork.* com.axis.* com.csam.* com.kotak*
        com.fss.* com.bkash.* com.konasl.nagad com.iexceed.*
        com.revolut.* co.uk.getmondo com.transferwise.* com.starlingbank* com.monese* de.number26.android
        com.chase.* com.wf.* com.infonow.bofa com.citi.* com.americanexpress* com.usaa.* com.konylabs.capitalone
        com.discoverfinancial* com.venmo com.squareup.cash com.nu.production com.grppl.* com.barclays*
        com.rbs.* com.nab.* au.com.nab.* org.stgeorge.* com.anz.* com.dbs.* com.ocbc.* com.maybank* com.cimb*
        com.moneybookers.* com.westernunion* com.moneygram* com.taptapsend com.worldremit* com.safaricom.mpesa*
        com.binance* com.coinbase* piuk.blockchain* com.kraken* io.metamask* com.robinhood*
        com.kakaobank.* com.kbstar.* viva.republica.toss com.truelayer* com.oneplus.pay
    """.split(Regex("\\s+")).filter { it.isNotEmpty() }

    // Most others say what they are: com.everestbankltd.mbanking, com.samsung.android.spay.
    private val anywhere = listOf("bank", "wallet", "remit", "paisa")
    private val partEnds = listOf("pay", "upi")
    private val partStarts = listOf("paypal", "paytm", "payment", "upi")

    fun isBankOrPayment(packageName: String): Boolean {
        val name = packageName.lowercase()
        if (apps.any { if (it.endsWith("*")) name.startsWith(it.dropLast(1)) else name == it }) return true
        if (anywhere.any { it in name }) return true
        return name.split('.', '_').any { part -> partEnds.any(part::endsWith) || partStarts.any(part::startsWith) }
    }

    fun isPassword(inputType: Int): Boolean {
        val variation = inputType and InputType.TYPE_MASK_VARIATION
        return when (inputType and InputType.TYPE_MASK_CLASS) {
            InputType.TYPE_CLASS_TEXT -> variation == InputType.TYPE_TEXT_VARIATION_PASSWORD ||
                variation == InputType.TYPE_TEXT_VARIATION_VISIBLE_PASSWORD ||
                variation == InputType.TYPE_TEXT_VARIATION_WEB_PASSWORD
            InputType.TYPE_CLASS_NUMBER -> variation == InputType.TYPE_NUMBER_VARIATION_PASSWORD
            else -> false
        }
    }

    // Fields that are secret without saying so to Android: "Enter your PIN", "otp_code".
    private val secret = Regex(
        "pass(word|code|wd|phrase)|(^|[^a-z])(m?pin|otp|cvv|cvc|tpin)([^a-z]|$)|card.?number|पासवर्ड|पिन नम्बर",
        RegexOption.IGNORE_CASE,
    )

    fun soundsSecret(vararg names: CharSequence?): Boolean = names.any { it != null && secret.containsMatchIn(it) }
}
