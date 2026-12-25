package de.cybersnip.app

import android.content.Context
import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyProperties
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import org.json.JSONObject
import java.io.File
import java.net.URL
import java.security.KeyStore
import java.security.cert.X509Certificate
import javax.crypto.Cipher
import javax.crypto.KeyGenerator
import javax.crypto.SecretKey
import javax.crypto.spec.GCMParameterSpec
import javax.net.ssl.HttpsURLConnection
import javax.net.ssl.KeyManagerFactory
import javax.net.ssl.SSLContext
import javax.net.ssl.SSLSocketFactory

/** Why a certificate file could not be used; the message is shown to the user. */
class ImportException(message: String) : Exception(message)

/** An answer of the server that is not a success; the message is shown to the user. */
class ServerFailure(message: String) : Exception(message)

/**
 * The client certificate of this phone: the only thing the app needs to reach its server.
 * The certificate names the server (URI in the subject alternative name); the server knows
 * from the certificate which tenant the phone belongs to. No user name, no password.
 */
class Credential(p12: ByteArray, password: String) {
    val server: URL
    val name: String
    val socketFactory: SSLSocketFactory

    init {
        val secret = password.toCharArray()
        val store = KeyStore.getInstance("PKCS12")
        try {
            store.load(p12.inputStream(), secret)
        } catch (e: Exception) {
            throw ImportException("The password does not fit, or this is not a certificate file (.p12).")
        }
        val alias = store.aliases().asSequence().firstOrNull { store.isKeyEntry(it) }
            ?: throw ImportException("The file holds no certificate with its private key.")
        val certificate = store.getCertificate(alias) as? X509Certificate
            ?: throw ImportException("The file holds no certificate with its private key.")
        // general name type 6 is a URI
        val uri = certificate.subjectAlternativeNames
            ?.firstOrNull { it.size >= 2 && it[0] == 6 && (it[1] as? String)?.startsWith("https://") == true }
            ?.get(1) as? String
            ?: throw ImportException("The certificate names no server. Issue a new one in the dashboard.")
        server = URL(uri.trimEnd('/'))
        name = Regex("(?:^|,)CN=([^,]+)").find(certificate.subjectX500Principal.name)?.groupValues?.get(1) ?: "certificate"
        val keys = KeyManagerFactory.getInstance(KeyManagerFactory.getDefaultAlgorithm())
        keys.init(store, secret)
        // trust managers stay the default ones: the server's own certificate is checked as usual
        socketFactory = SSLContext.getInstance("TLS").apply { init(keys.keyManagers, null, null) }.socketFactory
    }
}

/**
 * Keeps the certificate file and its password in the private storage of the app.
 * The password is encrypted with a key that never leaves the Android Keystore of this device.
 */
class CredentialStore(context: Context) {
    private val file = File(context.filesDir, "certificate.p12")
    private val sealed = File(context.filesDir, "certificate.key")

    private fun key(): SecretKey {
        val store = KeyStore.getInstance("AndroidKeyStore").apply { load(null) }
        (store.getKey(ALIAS, null) as? SecretKey)?.let { return it }
        val generator = KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES, "AndroidKeyStore")
        generator.init(
            KeyGenParameterSpec.Builder(ALIAS, KeyProperties.PURPOSE_ENCRYPT or KeyProperties.PURPOSE_DECRYPT)
                .setBlockModes(KeyProperties.BLOCK_MODE_GCM)
                .setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE)
                .build()
        )
        return generator.generateKey()
    }

    fun save(p12: ByteArray, password: String) {
        val cipher = Cipher.getInstance(TRANSFORMATION).apply { init(Cipher.ENCRYPT_MODE, key()) }
        val text = cipher.doFinal(password.toByteArray())
        file.writeBytes(p12)
        sealed.writeBytes(byteArrayOf(cipher.iv.size.toByte()) + cipher.iv + text)
    }

    fun load(): Credential? = try {
        val blob = sealed.readBytes()
        val iv = blob.copyOfRange(1, 1 + blob[0])
        val cipher = Cipher.getInstance(TRANSFORMATION).apply { init(Cipher.DECRYPT_MODE, key(), GCMParameterSpec(128, iv)) }
        Credential(file.readBytes(), String(cipher.doFinal(blob.copyOfRange(1 + blob[0], blob.size))))
    } catch (e: Exception) {
        null
    }

    fun remove() {
        file.delete()
        sealed.delete()
        runCatching { KeyStore.getInstance("AndroidKeyStore").apply { load(null) }.deleteEntry(ALIAS) }
    }

    private companion object {
        const val ALIAS = "cybersnip-certificate"
        const val TRANSFORMATION = "AES/GCM/NoPadding"
    }
}

/** One line of the server's log: a command or a change of the setup. */
data class LogEntry(val id: Long, val time: Long, val who: String, val action: String, val detail: String)

/** What the server sends: three levels with eight positions each. See server/README.md. */
data class ServerConfig(val tenant: String, val role: String, val levels: List<SnipLevel>)

/** HTTPS to the cybersnip server, authenticated with the client certificate. */
class ServerLink(private val credential: Credential) {

    private suspend fun call(method: String, path: String, body: JSONObject? = null): String = withContext(Dispatchers.IO) {
        val connection = URL("${credential.server}/api/v1/$path").openConnection() as HttpsURLConnection
        try {
            connection.sslSocketFactory = credential.socketFactory
            connection.requestMethod = method
            connection.connectTimeout = 15_000
            connection.readTimeout = 15_000
            connection.setRequestProperty("User-Agent", "Cybersnip/${BuildConfig.VERSION_NAME} Android")
            if (body != null) {
                connection.doOutput = true
                connection.setRequestProperty("Content-Type", "application/json")
                connection.outputStream.use { it.write(body.toString().toByteArray()) }
            }
            val status = connection.responseCode
            val text = (if (status == 200) connection.inputStream else connection.errorStream)
                ?.bufferedReader()?.use { it.readText() } ?: ""
            if (status != 200) {
                val detail = runCatching { JSONObject(text).optString("detail") }.getOrNull()?.takeIf { it.isNotEmpty() }
                throw ServerFailure(
                    detail ?: if (status in listOf(400, 401, 403)) "The server does not accept this certificate."
                    else "The server answered with error $status."
                )
            }
            text
        } finally {
            connection.disconnect()
        }
    }

    suspend fun config(): ServerConfig {
        val root = JSONObject(call("GET", "config"))
        val levels = root.getJSONArray("levels")
        return ServerConfig(
            tenant = root.getString("tenant"),
            role = root.getString("role"),
            levels = (0 until levels.length()).map { i ->
                val level = levels.getJSONObject(i)
                val groups = level.getJSONArray("groups")
                val snips = level.getJSONArray("snips")
                val states = (0 until snips.length()).map { snips.getJSONObject(it) }
                SnipLevel(
                    id = level.getInt("no"),
                    name = level.getString("name"),
                    groups = (0 until groups.length()).map { g ->
                        val group = groups.getJSONObject(g)
                        SnipGroup(
                            id = group.getInt("position"),
                            name = if (group.isNull("name")) "" else group.getString("name"),
                            devices = group.getInt("devices"),
                            cut = group.getInt("disconnected"),
                            used = group.getBoolean("used"),
                            members = states.filter { !it.isNull("position") && it.optInt("position") == group.getInt("position") }.map {
                                SnipDevice(
                                    devEui = it.optString("dev_eui"),
                                    name = it.optString("name"),
                                    batteryV = if (it.isNull("battery_v")) null else it.optDouble("battery_v"),
                                    firmware = if (it.isNull("version")) null else it.optInt("version"),
                                    update = it.optJSONObject("update")?.let { u ->
                                        SnipUpdate(
                                            available = if (u.isNull("available")) null else u.optInt("available"),
                                            state = if (u.isNull("state")) null else u.optString("state"),
                                            progress = if (u.isNull("progress")) null else u.optInt("progress"),
                                            target = if (u.isNull("target")) null else u.optInt("target"),
                                            error = if (u.isNull("error")) null else u.optString("error"),
                                        )
                                    } ?: SnipUpdate(),
                                    lastSeen = if (it.isNull("last_seen")) null else it.optLong("last_seen"),
                                    offline = it.optBoolean("offline"),
                                    disconnected = it.optString("state") == "disconnected",
                                )
                            },
                        )
                    },
                    devices = states.size,
                    cut = states.count { it.optString("state") == "disconnected" },
                    offline = states.count { it.optBoolean("offline") },
                )
            },
        )
    }

    /** The newest entries of the log; with `before` the ones older than that entry. A full page means there may be more. */
    suspend fun log(before: Long? = null): List<LogEntry> {
        val rows = org.json.JSONArray(call("GET", if (before == null) "log" else "log?before=$before"))
        return (0 until rows.length()).map { rows.getJSONObject(it) }.map {
            LogEntry(it.getLong("id"), it.getLong("ts"), it.optString("who"), it.optString("action"), it.optString("detail"))
        }
    }

    /** `position` null: all cybersnips of the level. */
    suspend fun send(disconnect: Boolean, level: Int, position: Int?) {
        val body = JSONObject()
            .put("target", if (position == null) "level" else "group")
            .put("level", level)
            .put("action", if (disconnect) "disconnect" else "connect")
        if (position != null) body.put("position", position)
        call("POST", "command", body)
    }

    /** Starts the firmware update of one cybersnip over LoRaWAN, or aborts it. Admin certificates only. */
    suspend fun update(devEui: String, start: Boolean) {
        call(if (start) "POST" else "DELETE", "snips/$devEui/update")
    }

    /** One cybersnip, named by its DevEUI. */
    suspend fun send(disconnect: Boolean, devEui: String) {
        call("POST", "command", JSONObject().put("target", "device").put("dev_eui", devEui)
            .put("action", if (disconnect) "disconnect" else "connect"))
    }
}
