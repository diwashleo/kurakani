package io.github.diwashleo.kurakani.data

import android.content.Context
import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyProperties
import android.util.Base64
import androidx.core.content.edit
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.update
import java.security.KeyStore
import javax.crypto.Cipher
import javax.crypto.KeyGenerator
import javax.crypto.SecretKey
import javax.crypto.spec.GCMParameterSpec
import kotlin.concurrent.thread

enum class Service(val title: String) {
    ELEVENLABS("ElevenLabs") {
        override fun looksRight(key: String) = key.startsWith("sk_") && super.looksRight(key)
        override val wrong = "That is not an ElevenLabs key: they start with sk_. Copy the key that is " +
            "shown when you create it, not its ID."
    },
    GROQ("Groq") {
        override val wrong = "That does not look like a Groq key. Copy the whole key. It starts with gsk_."
    };

    /** Visible ASCII characters only. */
    open fun looksRight(key: String): Boolean = key.length >= 8 && key.all { it in '!'..'~' }
    abstract val wrong: String
}

/** Which key belongs to a service, or null. */
interface KeySource {
    fun get(service: Service): String?
    fun has(service: Service): Boolean = get(service) != null
}

/**
 * The user's API keys. They are encrypted with a key that never leaves the Android Keystore,
 * so what is in the file is of no use to anyone. They are never logged.
 */
class Keys(context: Context) : KeySource {
    private val file = context.getSharedPreferences("keys", Context.MODE_PRIVATE)
    private val cache = HashMap<Service, String?>()
    private val _saved = MutableStateFlow(Service.entries.filter { file.contains(it.name) }.toSet())

    /** For which services there is a key. */
    val saved: StateFlow<Set<Service>> = _saved

    init {
        // The Keystore of a cheap phone can take long, so the start of the app does not wait for it.
        thread(name = "keys") {
            for (service in _saved.value) if (get(service) == null) _saved.update { it - service }
        }
    }

    override fun has(service: Service): Boolean = service in _saved.value

    @Synchronized
    override fun get(service: Service): String? = cache.getOrPut(service) {
        val stored = file.getString(service.name, null) ?: return@getOrPut null
        try {
            val bytes = Base64.decode(stored, Base64.NO_WRAP)
            val cipher = Cipher.getInstance(CIPHER)
            cipher.init(Cipher.DECRYPT_MODE, secret(), GCMParameterSpec(128, bytes, 0, IV_BYTES))
            cipher.doFinal(bytes, IV_BYTES, bytes.size - IV_BYTES).toString(Charsets.UTF_8)
        } catch (_: Exception) {
            null // the Keystore was reset, so the key has to be added again
        }
    }

    /** Raises an exception if the Keystore does not work. */
    @Synchronized
    fun save(service: Service, key: String) {
        val cipher = Cipher.getInstance(CIPHER)
        cipher.init(Cipher.ENCRYPT_MODE, secret())
        val bytes = cipher.iv + cipher.doFinal(key.toByteArray())
        file.edit { putString(service.name, Base64.encodeToString(bytes, Base64.NO_WRAP)) }
        cache[service] = key
        _saved.update { it + service }
    }

    @Synchronized
    fun remove(service: Service) {
        file.edit { remove(service.name) }
        cache[service] = null
        _saved.update { it - service }
    }

    private fun secret(): SecretKey {
        val store = KeyStore.getInstance(STORE).apply { load(null) }
        (store.getKey(ALIAS, null) as? SecretKey)?.let { return it }
        val generator = KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES, STORE)
        generator.init(
            KeyGenParameterSpec.Builder(ALIAS, KeyProperties.PURPOSE_ENCRYPT or KeyProperties.PURPOSE_DECRYPT)
                .setBlockModes(KeyProperties.BLOCK_MODE_GCM)
                .setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE)
                .setKeySize(256)
                .build()
        )
        return generator.generateKey()
    }

    private companion object {
        const val STORE = "AndroidKeyStore"
        const val ALIAS = "kurakani-keys"
        const val CIPHER = "AES/GCM/NoPadding"
        const val IV_BYTES = 12
    }
}
