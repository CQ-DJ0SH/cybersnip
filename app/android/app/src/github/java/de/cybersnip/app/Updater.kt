package de.cybersnip.app

import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.os.Build
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.sp
import androidx.core.content.FileProvider
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import org.json.JSONObject
import java.io.File
import java.net.URL
import javax.net.ssl.HttpsURLConnection

/**
 * Updates of this build come from the releases of the project on GitHub: the newest release is asked
 * for its version and its .apk file. Android itself accepts the file only if it is signed with the
 * key of the installed app.
 */
object Updater {
    private const val LATEST = "https://api.github.com/repos/CQ-DJ0SH/cybersnip/releases/latest"
    private const val DOWNLOADS = "https://github.com/CQ-DJ0SH/cybersnip/releases/download/"

    class Release(val version: String, val url: String, val size: Long)

    sealed interface State {
        data object Idle : State
        data object Checking : State
        data object Current : State
        class Available(val release: Release) : State
        class Loading(val release: Release, val percent: Int) : State
        class Failed(val message: String) : State
    }

    var state by mutableStateOf<State>(State.Idle)
        private set

    /** True if version [a] is newer than [b]; both are dotted numbers such as 1.2 or 1.10.3. */
    fun newer(a: String, b: String): Boolean {
        val x = a.split('.').map { it.toIntOrNull() ?: 0 }
        val y = b.split('.').map { it.toIntOrNull() ?: 0 }
        for (i in 0 until maxOf(x.size, y.size)) {
            val p = x.getOrElse(i) { 0 }
            val q = y.getOrElse(i) { 0 }
            if (p != q) return p > q
        }
        return false
    }

    /** Asks GitHub for the newest release. Only ever called on a tap: the app does not ask on its own. */
    suspend fun check() {
        if (state is State.Checking || state is State.Loading) return
        state = State.Checking
        state = try {
            val release = withContext(Dispatchers.IO) { latest() }
            if (release != null && newer(release.version, BuildConfig.VERSION_NAME)) State.Available(release) else State.Current
        } catch (e: Exception) {
            State.Failed("The releases on GitHub could not be read: ${e.message ?: e.javaClass.simpleName}")
        }
    }

    private fun latest(): Release? {
        val connection = URL(LATEST).openConnection() as HttpsURLConnection
        connection.connectTimeout = 10_000
        connection.readTimeout = 10_000
        connection.setRequestProperty("Accept", "application/vnd.github+json")
        connection.setRequestProperty("User-Agent", "cybersnip-android")
        try {
            if (connection.responseCode != 200) throw IllegalStateException("answer ${connection.responseCode}")
            val json = JSONObject(connection.inputStream.bufferedReader().use { it.readText() })
            val version = json.getString("tag_name").trimStart('v', 'V')
            val assets = json.getJSONArray("assets")
            for (i in 0 until assets.length()) {
                val asset = assets.getJSONObject(i)
                val url = asset.getString("browser_download_url")
                // only packages of this project's own releases
                if (asset.getString("name").endsWith(".apk") && url.startsWith(DOWNLOADS)) {
                    return Release(version, url, asset.optLong("size", 0))
                }
            }
            return null   // a release without a package is none for this app
        } finally {
            connection.disconnect()
        }
    }

    /** Downloads the package of [release] and hands it to the system installer. */
    suspend fun install(context: Context, release: Release) {
        state = State.Loading(release, 0)
        try {
            val file = withContext(Dispatchers.IO) { download(context, release) }
            foreignKey(context, file)?.let { state = State.Failed(it); return }
            val uri = FileProvider.getUriForFile(context, "${context.packageName}.update", file)
            context.startActivity(
                Intent(Intent.ACTION_VIEW).setDataAndType(uri, "application/vnd.android.package-archive")
                    .addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION or Intent.FLAG_ACTIVITY_NEW_TASK)
            )
            state = State.Available(release)
        } catch (e: Exception) {
            state = State.Failed("The update could not be loaded: ${e.message ?: e.javaClass.simpleName}")
        }
    }

    private fun download(context: Context, release: Release): File {
        val folder = File(context.cacheDir, "update").apply { mkdirs() }
        folder.listFiles()?.forEach { it.delete() }
        val file = File(folder, "cybersnip-${release.version}.apk")
        // GitHub answers with a redirect to its file store; HttpsURLConnection follows it
        val connection = URL(release.url).openConnection() as HttpsURLConnection
        connection.connectTimeout = 15_000
        connection.readTimeout = 30_000
        connection.setRequestProperty("User-Agent", "cybersnip-android")
        try {
            if (connection.responseCode != 200) throw IllegalStateException("answer ${connection.responseCode}")
            val total = connection.contentLengthLong.takeIf { it > 0 } ?: release.size
            connection.inputStream.use { input ->
                file.outputStream().use { output ->
                    val buffer = ByteArray(64 * 1024)
                    var done = 0L
                    while (true) {
                        val n = input.read(buffer)
                        if (n < 0) break
                        output.write(buffer, 0, n)
                        done += n
                        if (total > 0) state = State.Loading(release, (done * 100 / total).toInt().coerceIn(0, 100))
                    }
                }
            }
        } finally {
            connection.disconnect()
        }
        return file
    }

    /**
     * A message if the package is not signed with the key of the installed app, else null.
     * Android would refuse such a package anyway; this says why before the installer opens.
     */
    private fun foreignKey(context: Context, file: File): String? {
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.P) return null
        val pm = context.packageManager
        fun keys(info: android.content.pm.PackageInfo?) =
            info?.signingInfo?.apkContentsSigners?.map { it.toByteArray().contentHashCode() }?.toSet().orEmpty()
        val own = keys(pm.getPackageInfo(context.packageName, PackageManager.GET_SIGNING_CERTIFICATES))
        val other = keys(pm.getPackageArchiveInfo(file.path, PackageManager.GET_SIGNING_CERTIFICATES))
        if (other.isEmpty()) return null   // not readable here: the installer decides
        return if (own == other) null
        else "The release is signed with another key than this installation (a test build?). Remove the app and install the release by hand."
    }
}

/** Card of the info screen: the installed version against the newest release, and the update itself. */
@Composable
fun UpdateCard() {
    val context = LocalContext.current
    val scope = rememberCoroutineScope()

    Card("Update") {
        when (val state = Updater.state) {
            is Updater.State.Idle ->
                Action("Check for updates") { scope.launch { Updater.check() } }
            is Updater.State.Checking ->
                Text("Looking for a newer release…", color = Style.Mute, fontSize = 15.sp)
            is Updater.State.Current -> {
                Text("Version ${BuildConfig.VERSION_NAME} is the newest release.", color = Style.Text, fontSize = 15.sp)
                Action("Check again") { scope.launch { Updater.check() } }
            }
            is Updater.State.Available -> {
                Text("Version ${state.release.version} is available.", color = Style.Text, fontSize = 15.sp)
                Action("Download and install") { scope.launch { Updater.install(context, state.release) } }
            }
            is Updater.State.Loading ->
                Text("Loading version ${state.release.version}: ${state.percent} %", color = Style.Text, fontSize = 15.sp)
            is Updater.State.Failed -> {
                Text(state.message, color = Style.Cut, fontSize = 15.sp)
                Action("Check again") { scope.launch { Updater.check() } }
            }
        }
        Text(
            "Updates come from the releases of the project on GitHub. The app asks there only when you tap; nothing about you or your devices is sent.",
            color = Style.Mute, fontSize = 13.sp,
        )
    }
}

@Composable
private fun Action(title: String, run: () -> Unit) {
    Row(Modifier.fillMaxWidth().clickable(onClick = run), verticalAlignment = Alignment.CenterVertically) {
        Text(title, color = Style.Live, fontSize = 15.sp, fontWeight = FontWeight.SemiBold, modifier = Modifier.weight(1f))
        Text("↓", color = Style.Live, fontSize = 15.sp)
    }
}
