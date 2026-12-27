package de.cybersnip.app

import android.net.Uri
import android.provider.OpenableColumns
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.border
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Switch
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.key
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import kotlinx.coroutines.launch

@Composable
fun SettingsScreen(fleet: Fleet) {
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    var file by remember { mutableStateOf<ByteArray?>(null) }
    var fileName by remember { mutableStateOf("") }
    var password by remember { mutableStateOf("") }
    var failure by remember { mutableStateOf<String?>(null) }
    var working by remember { mutableStateOf(false) }
    var confirmRemove by remember { mutableStateOf(false) }
    var scanning by remember { mutableStateOf(false) }

    val picker = rememberLauncherForActivityResult(ActivityResultContracts.OpenDocument()) { uri: Uri? ->
        if (uri != null) {
            try {
                file = context.contentResolver.openInputStream(uri)?.use { it.readBytes() }
                fileName = context.contentResolver.query(uri, arrayOf(OpenableColumns.DISPLAY_NAME), null, null, null)
                    ?.use { if (it.moveToFirst()) it.getString(0) else null } ?: "the certificate"
                password = ""
            } catch (e: Exception) {
                failure = e.message ?: "The file could not be read."
            }
        }
    }

    Column(
        Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(horizontal = 16.dp),
        verticalArrangement = Arrangement.spacedBy(4.dp),
    ) {
        Text("Settings", color = Style.Text, fontSize = 32.sp, fontWeight = FontWeight.Bold, modifier = Modifier.padding(top = 24.dp, bottom = 8.dp))

        // The certificate is all the app needs: it names the server and identifies this phone.
        val credential = fleet.credential
        Section(
            "Certificate",
            footer = if (credential == null)
                "Choose the .p12 file you were given, or scan the code the dashboard shows when it issues a certificate, and enter the password. The certificate names the server and identifies this phone; there is no user name and no password for the server."
            else "The certificate is kept in the private storage of this phone.",
        ) {
            if (credential != null) {
                Line("Server", credential.server.host)
                Line("Certificate", credential.name)
                fleet.tenant?.let { Line("Tenant", it) }
                fleet.role?.let { Line("Role", it) }
                Entry {
                    val ok = fleet.problem == null && fleet.tenant != null
                    Box(Modifier.size(9.dp).background(if (ok) Style.Live else Style.Cut, CircleShape))
                    Text(
                        fleet.problem ?: if (fleet.tenant != null) "Connected" else "Connecting…",
                        color = if (fleet.problem == null) Style.Text else Style.Cut, modifier = Modifier.padding(start = 8.dp),
                    )
                }
                Entry(onClick = { confirmRemove = true }) { Text("Remove certificate", color = Style.Cut) }
            } else {
                Entry(onClick = { if (!working) picker.launch(arrayOf("application/x-pkcs12", "application/octet-stream", "*/*")) }) {
                    Text(if (working) "Importing…" else "Import certificate…", color = Style.Live)
                }
                Entry(onClick = { if (!working) scanning = true }) { Text("Scan certificate…", color = Style.Live) }
            }
        }

        // Levels and groups as set up in the dashboard; they cannot be changed in the app.
        var opened by remember { mutableStateOf<Pair<Int, Int>?>(null) }
        // a command or update that was not accepted is reported here as well as on the control screen
        fleet.lastCommand?.let { Text(it, color = Style.Cut, fontSize = 13.sp, modifier = Modifier.padding(horizontal = 20.dp, vertical = 6.dp)) }
        if (fleet.tenant != null) {
            fleet.levels.forEach { level ->
                Section(
                    "Level ${level.id} · ${level.name}",
                    footer = if (level.id == fleet.levels.lastOrNull()?.id) "Levels and groups are set up in the dashboard." else null,
                ) {
                    level.groups.forEach { group ->
                        // a tap on a group with cybersnips lists them below it
                        val key = level.id to group.id
                        val open = opened == key && group.members.isNotEmpty()
                        Entry(onClick = if (group.members.isEmpty()) null else ({ opened = if (open) null else key })) {
                            Text("${group.id}", color = Style.Mute, modifier = Modifier.width(24.dp))
                            Text(
                                if (group.used) group.name else "unused",
                                color = if (group.used) Style.Text else Style.Cable, modifier = Modifier.weight(1f),
                            )
                            if (group.used) {
                                Text(
                                    "${group.devices} device${if (group.devices == 1) "" else "s"}" +
                                        if (group.members.isEmpty()) "" else if (open) "  ▴" else "  ▾",
                                    color = if (group.members.isEmpty()) Style.Mute else Style.Live, fontSize = 14.sp,
                                )
                            }
                        }
                        if (open) group.members.forEach { device -> key(device.devEui) { DeviceRow(fleet, device) } }
                    }
                }
            }
        }

        Section("Safety", footer = "The hold time is fixed.") {
            Line("Hold time", "${Fleet.HOLD_SECONDS} seconds")
            Entry {
                Text("Cover closes after ${fleet.coverCloseSeconds} s", color = Style.Text, modifier = Modifier.weight(1f))
                TextButton(onClick = { fleet.changeCoverCloseSeconds(fleet.coverCloseSeconds - 2) }) { Text("−", fontSize = 20.sp) }
                TextButton(onClick = { fleet.changeCoverCloseSeconds(fleet.coverCloseSeconds + 2) }) { Text("+", fontSize = 20.sp) }
            }
            Entry {
                Text("Haptic feedback", color = Style.Text, modifier = Modifier.weight(1f))
                Switch(checked = fleet.haptics, onCheckedChange = { fleet.changeHaptics(it) })
            }
        }
    }

    if (scanning) {
        CertificateScanner(
            found = { file = it; fileName = "the scanned certificate"; password = ""; scanning = false },
            close = { scanning = false },
        )
    }

    val picked = file
    if (picked != null) {
        val close = { file = null; password = "" }
        AlertDialog(
            onDismissRequest = close,
            title = { Text("Password of $fileName") },
            text = {
                Column(verticalArrangement = Arrangement.spacedBy(12.dp)) {
                    Text("The password was set when the certificate was issued.")
                    OutlinedTextField(
                        value = password, onValueChange = { password = it }, singleLine = true, label = { Text("Password") },
                        visualTransformation = PasswordVisualTransformation(),
                        keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Password),
                    )
                }
            },
            confirmButton = {
                TextButton(onClick = {
                    val secret = password
                    close()
                    working = true
                    scope.launch {
                        try {
                            fleet.importCertificate(picked, secret)
                        } catch (e: Exception) {
                            failure = e.message ?: "The certificate could not be imported."
                        }
                        working = false
                    }
                }) { Text("Import") }
            },
            dismissButton = { TextButton(onClick = close) { Text("Cancel") } },
        )
    }

    failure?.let { text ->
        AlertDialog(
            onDismissRequest = { failure = null },
            title = { Text("Certificate not imported") },
            text = { Text(text) },
            confirmButton = { TextButton(onClick = { failure = null }) { Text("OK") } },
        )
    }

    if (confirmRemove) {
        AlertDialog(
            onDismissRequest = { confirmRemove = false },
            title = { Text("Remove the certificate from this phone?") },
            text = { Text("The app can no longer switch until a certificate is imported again.") },
            confirmButton = {
                TextButton(onClick = { confirmRemove = false; fleet.removeCertificate() }) { Text("Remove certificate", color = Style.Cut) }
            },
            dismissButton = { TextButton(onClick = { confirmRemove = false }) { Text("Cancel") } },
        )
    }
}

/** One cybersnip of an opened group: name, DevEUI, battery voltage, last contact. */
@Composable
private fun DeviceRow(fleet: Fleet, device: SnipDevice) {
    Row(
        Modifier.fillMaxWidth().background(Style.Ink.copy(alpha = 0.45f)).padding(start = 14.dp, end = 16.dp, top = 8.dp, bottom = 8.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
    // the same guarded switch as on the control screen, for this one cybersnip
    GuardedSwitch(
        title = device.name, disconnected = device.disconnected, side = 64.dp,
        haptics = fleet.haptics, coverCloseSeconds = fleet.coverCloseSeconds,
    ) { fleet.toggle(device) }
    Column(Modifier.weight(1f).padding(start = 12.dp)) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            Box(Modifier.size(8.dp).background(
                // the dot follows the switch: red while the cybersnip has cut its network
                if (device.disconnected) Style.Cut else if (device.offline) Style.Cable else Style.Live, CircleShape))
            Text(device.name, color = Style.Text, fontSize = 14.sp, fontWeight = FontWeight.Medium,
                 modifier = Modifier.padding(start = 8.dp).weight(1f), maxLines = 1)
            // radio contact of the cybersnip itself; whether it has cut its network is shown by the switch
            StatusSign(device.offline)
        }
        Text("DevEUI: ${device.devEui.uppercase()}", color = Style.Mute, fontSize = 12.sp,
             fontFamily = androidx.compose.ui.text.font.FontFamily.Monospace)
        Row(verticalAlignment = Alignment.CenterVertically) {
            // a battery symbol instead of the word
            androidx.compose.material3.Icon(
                androidx.compose.ui.res.painterResource(R.drawable.ic_battery), contentDescription = "Battery",
                tint = Style.Mute, modifier = Modifier.size(15.dp),
            )
            Text(" ${device.batteryV?.let { String.format(java.util.Locale.US, "%.2f V", it) } ?: "–"} · FW ${device.firmware ?: "–"} · ${ago(device.lastSeen)}",
                 color = Style.Mute, fontSize = 12.sp)
        }
        var ask by remember(device.devEui) { mutableStateOf(false) }
        // a newer version on offer gets a line of its own under the installed one
        val offer = device.update.available
        if (offer != null && device.update.state == null) {
            if (fleet.admin) {
                Text("update to FW $offer", color = Style.Live, fontSize = 12.sp, fontWeight = FontWeight.SemiBold,
                     maxLines = 1, modifier = Modifier.clickable { ask = true })
            } else {
                Text("FW $offer available", color = Style.Live, fontSize = 12.sp, maxLines = 1)
            }
        }
        UpdateLine(fleet, device, ask) { ask = it }
    }
    }
    HorizontalDivider(color = Style.Rule)
}

/**
 * Firmware update of one cybersnip: the progress while an image is transferred, or why it failed,
 * and the question before one is started. Starting and aborting need an admin certificate; others only see the state.
 */
/**
 * Radio contact as a small illuminated sign, like the LINK/CUT sign on the switch:
 * ONLINE glows green, OFFLINE stays dark.
 */
@Composable
private fun StatusSign(offline: Boolean) {
    val shape = androidx.compose.foundation.shape.RoundedCornerShape(3.dp)
    val colour = if (offline) Style.Cable else Style.Live
    val style = androidx.compose.ui.text.TextStyle(
        fontFamily = Style.Display, fontSize = 8.sp, lineHeight = 10.sp, color = colour,
        shadow = if (offline) null else androidx.compose.ui.graphics.Shadow(Style.Live.copy(alpha = 0.6f), blurRadius = 3f),
    )
    Box(
        Modifier
            .background(androidx.compose.ui.graphics.Color(0xFF080808), shape)
            .background(if (offline) androidx.compose.ui.graphics.Color.Transparent else Style.Live.copy(alpha = 0.08f), shape)
            .border(0.7.dp, androidx.compose.ui.graphics.Color(0xFF525252), shape)
            .padding(horizontal = 6.dp, vertical = 3.dp),
        contentAlignment = Alignment.Center,
    ) {
        Text(if (offline) "OFFLINE" else "ONLINE", style = style)
    }
}

@Composable
private fun UpdateLine(fleet: Fleet, device: SnipDevice, ask: Boolean, setAsk: (Boolean) -> Unit) {
    val u = device.update
    when {
        u.state == "failed" -> Row(verticalAlignment = Alignment.CenterVertically) {
            Text("Update failed${u.error?.let { ": $it" } ?: ""}", color = Style.Cut, fontSize = 12.sp, modifier = Modifier.weight(1f))
            if (fleet.admin) TextButton(onClick = { fleet.update(device, start = false) }) { Text("Clear", color = Style.Live, fontSize = 13.sp) }
        }
        u.state != null -> Row(verticalAlignment = Alignment.CenterVertically) {
            Text(
                when (u.state) {
                    "ready" -> "Update to FW ${u.target ?: "–"}: restarting"
                    "requested" -> "Update to FW ${u.target ?: "–"}: waiting"
                    else -> "Update to FW ${u.target ?: "–"}: ${u.progress ?: 0} %"
                },
                color = Style.Live, fontSize = 12.sp, modifier = Modifier.weight(1f),
            )
            if (fleet.admin) TextButton(onClick = { fleet.update(device, start = false) }) { Text("Abort", color = Style.Cut, fontSize = 13.sp) }
        }
        else -> {}   // an offer is shown beside the firmware version
    }
    if (ask) {
        AlertDialog(
            onDismissRequest = { setAsk(false) },
            containerColor = Style.Deck, titleContentColor = Style.Text, textContentColor = Style.Mute,
            title = { Text("Update ${device.name}") },
            text = {
                Text("Install firmware version ${u.available} over LoRaWAN? The cybersnip keeps its switching state. " +
                     "On battery power the transfer takes hours to days and costs battery charge.")
            },
            confirmButton = { TextButton(onClick = { setAsk(false); fleet.update(device, start = true) }) { Text("Start update", color = Style.Live) } },
            dismissButton = { TextButton(onClick = { setAsk(false) }) { Text("Cancel", color = Style.Mute) } },
        )
    }
}

/** "just now", "12 min ago", "3 h ago", "5 d ago". */
private fun ago(seconds: Long?): String {
    if (seconds == null) return "never"
    val d = System.currentTimeMillis() / 1000 - seconds
    return when {
        d < 90 -> "just now"
        d < 5400 -> "${(d + 30) / 60} min ago"
        d < 172800 -> "${(d + 1800) / 3600} h ago"
        else -> "${d / 86400} d ago"
    }
}

/** A titled card of rows, with an optional note below it. */
@Composable
private fun Section(title: String, footer: String? = null, content: @Composable ColumnScope.() -> Unit) {
    Text(title, color = Style.Mute, fontSize = 15.sp, fontWeight = FontWeight.SemiBold, modifier = Modifier.padding(start = 12.dp, top = 14.dp, bottom = 4.dp))
    Column(Modifier.fillMaxWidth().background(Style.Deck, RoundedCornerShape(18.dp)), content = content)
    if (footer != null) Text(footer, color = Style.Mute, fontSize = 13.sp, modifier = Modifier.padding(horizontal = 12.dp, vertical = 4.dp))
}

/** One row of a section. */
@Composable
private fun ColumnScope.Entry(onClick: (() -> Unit)? = null, content: @Composable androidx.compose.foundation.layout.RowScope.() -> Unit) {
    Row(
        Modifier
            .fillMaxWidth()
            .then(if (onClick != null) Modifier.clickable(onClick = onClick) else Modifier)
            .heightIn(min = 48.dp)
            .padding(horizontal = 16.dp, vertical = 6.dp),
        verticalAlignment = Alignment.CenterVertically,
        content = content,
    )
    HorizontalDivider(color = Style.Rule.copy(alpha = 0.6f), modifier = Modifier.padding(start = 16.dp))
}

/** A row with a label on the left and its value on the right. */
@Composable
private fun ColumnScope.Line(label: String, value: String) {
    Entry {
        Text(label, color = Style.Text, modifier = Modifier.weight(1f))
        Text(value, color = Style.Mute)
    }
}
