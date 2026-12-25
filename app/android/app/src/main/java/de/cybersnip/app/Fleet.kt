package de.cybersnip.app

import android.app.Application
import android.content.Context
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.viewModelScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import java.text.DateFormat
import java.util.Date

/**
 * One of the eight positions of a level: a group of cybersnips that is switched together.
 * A position the dashboard has not given a group is unused and shown greyed out.
 */
/** Firmware update of one cybersnip as the server reports it. */
data class SnipUpdate(
    val available: Int? = null,     // newer version on offer
    val state: String? = null,      // requested, receiving, ready, failed
    val progress: Int? = null,      // per cent
    val target: Int? = null,        // version being installed
    val error: String? = null,
)

/** One cybersnip as the server reports it; shown in the settings. */
data class SnipDevice(
    val devEui: String,         // LoRaWAN DevEUI
    val name: String,
    val batteryV: Double?,
    val firmware: Int?,         // firmware version, null: not reported yet
    val update: SnipUpdate = SnipUpdate(),
    val lastSeen: Long?,        // seconds since 1970, null: never heard
    val offline: Boolean,
    val disconnected: Boolean,
)

data class SnipGroup(
    val id: Int,            // position 1...8
    val name: String,
    val devices: Int,
    val cut: Int = 0,       // devices of the group that are disconnected
    val used: Boolean = true,
    val members: List<SnipDevice> = emptyList(),
) {
    val disconnected: Boolean get() = devices > 0 && cut == devices

    /** Something to switch: a named position with at least one cybersnip. */
    val usable: Boolean get() = used && devices > 0
}

/** One level of the control screen: a main switch and eight positions. The levels are swiped through sideways. */
data class SnipLevel(
    val id: Int,
    val name: String,
    val groups: List<SnipGroup>,
    val devices: Int = 0,
    val cut: Int = 0,
    val offline: Int = 0,
) {
    val allDisconnected: Boolean get() = devices > 0 && cut == devices
}

/** State of the app: the certificate, and the levels as the server reports them. */
class Fleet(application: Application) : AndroidViewModel(application) {
    private val store = CredentialStore(application)
    private val preferences = application.getSharedPreferences("settings", Context.MODE_PRIVATE)
    private var link: ServerLink? = null

    var levels by mutableStateOf(EMPTY)
        private set
    var lastCommand by mutableStateOf<String?>(null)
        private set

    /** Certificate in use; null until one has been imported. */
    var credential by mutableStateOf<Credential?>(null)
        private set
    var tenant by mutableStateOf<String?>(null)
        private set
    var role by mutableStateOf<String?>(null)
        private set

    /** Why the server cannot be read at the moment; null while it answers. */
    var problem by mutableStateOf<String?>(null)
        private set
    var haptics by mutableStateOf(preferences.getBoolean("haptics", true))
        private set
    var coverCloseSeconds by mutableStateOf(preferences.getInt("coverCloseSeconds", 8))
        private set

    val connected: Boolean get() = credential != null && problem == null && tenant != null

    init {
        viewModelScope.launch {
            withContext(Dispatchers.IO) { store.load() }?.let { use(it) }
            refresh()
        }
    }

    private fun use(credential: Credential) {
        this.credential = credential
        link = ServerLink(credential)
        problem = null
    }

    /** Opens a certificate file, keeps it on the device and reads the server. Throws [ImportException]. */
    suspend fun importCertificate(p12: ByteArray, password: String) {
        val credential = withContext(Dispatchers.IO) {
            Credential(p12, password).also { store.save(p12, password) }
        }
        use(credential)
        refresh()
    }

    fun removeCertificate() {
        store.remove()
        link = null
        credential = null
        tenant = null
        role = null
        problem = null
        levels = EMPTY
        lastCommand = null
    }

    /** A page of the server's log; null without a certificate. Throws when the server cannot be read. */
    suspend fun log(before: Long? = null): List<LogEntry>? = link?.log(before)

    suspend fun refresh() {
        val link = link ?: return
        try {
            val config = link.config()
            if (link !== this.link) return
            tenant = config.tenant
            role = config.role
            problem = null
            levels = config.levels.take(MAX_LEVELS)
        } catch (e: Exception) {
            if (link !== this.link) return
            problem = if (e is ServerFailure) e.message else "Server not reachable: ${e.message ?: e.javaClass.simpleName}"
        }
    }

    fun setAll(level: Int, disconnected: Boolean) {
        val l = levels.firstOrNull { it.id == level } ?: return
        send(disconnected, level, null, "all cybersnips of ${l.name}")
    }

    fun toggle(level: Int, group: Int) {
        val g = levels.firstOrNull { it.id == level }?.groups?.firstOrNull { it.id == group } ?: return
        send(!g.disconnected, level, group, g.name)
    }

    /** Only an admin certificate may start or abort firmware updates. */
    val admin: Boolean get() = role == "admin"

    /** Starts (or, with `start` false, aborts or clears) the firmware update of one cybersnip. */
    fun update(device: SnipDevice, start: Boolean) {
        val link = link ?: return
        viewModelScope.launch {
            try {
                link.update(device.devEui, start)
                lastCommand = null
            } catch (e: Exception) {
                note("Update of ${device.name} not ${if (start) "started" else "aborted"}: ${e.message ?: e.javaClass.simpleName}")
            }
            refresh()
        }
    }

    /** Switches one cybersnip; used by the device list in the settings. */
    fun toggle(device: SnipDevice) = send(!device.disconnected, 0, null, device.name, device.devEui)

    private fun send(disconnect: Boolean, level: Int, position: Int?, what: String, devEui: String? = null) {
        val link = link ?: return
        viewModelScope.launch {
            try {
                if (devEui != null) link.send(disconnect, devEui) else link.send(disconnect, level, position)
                lastCommand = null   // a command that went through needs no line; the switch shows the new state
            } catch (e: Exception) {
                note("${if (disconnect) "Disconnect" else "Reconnect"} of $what not sent: ${e.message ?: e.javaClass.simpleName}")
            }
            refresh()
        }
    }

    private fun note(text: String) {
        lastCommand = "$text · ${DateFormat.getTimeInstance(DateFormat.SHORT).format(Date())}"
    }

    fun changeHaptics(on: Boolean) {
        haptics = on
        preferences.edit().putBoolean("haptics", on).apply()
    }

    fun changeCoverCloseSeconds(seconds: Int) {
        coverCloseSeconds = seconds.coerceIn(4, 30)
        preferences.edit().putInt("coverCloseSeconds", coverCloseSeconds).apply()
    }

    companion object {
        /** At most this many levels can be set up. */
        const val MAX_LEVELS = 3

        /** Seconds the switch under the cover has to be held. */
        const val HOLD_SECONDS = 3

        /** How long the grip lip of a cover has to be held before the cover opens, in milliseconds. */
        const val LIP_MILLIS = 1000L

        /** Milliseconds between two readings of the server while the app is in front. */
        const val REFRESH_MILLIS = 5000L

        /** Three levels with eight unused positions: what is shown without a certificate. */
        private val EMPTY = (1..MAX_LEVELS).map { no ->
            SnipLevel(no, "Level $no", (1..8).map { SnipGroup(it, "", 0, used = false) })
        }
    }
}
