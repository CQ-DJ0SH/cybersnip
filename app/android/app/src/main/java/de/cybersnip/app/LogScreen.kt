package de.cybersnip.app

import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import java.text.DateFormat
import java.util.Date

/** Entries per request, as the server sends them: a full page means there may be older ones. */
private const val LOG_PAGE = 200
private const val LOG_REFRESH_MS = 10_000L

/** The server's log: the last commands and changes of the setup, newest first. */
@Composable
fun LogScreen(fleet: Fleet) {
    var entries by remember { mutableStateOf<List<LogEntry>?>(null) }
    var more by remember { mutableStateOf(false) }      // older entries may exist
    var loading by remember { mutableStateOf(false) }
    var failure by remember { mutableStateOf<String?>(null) }
    val scope = rememberCoroutineScope()
    val format = remember { DateFormat.getDateTimeInstance(DateFormat.SHORT, DateFormat.MEDIUM) }
    fun text(e: Exception) = if (e is ServerFailure) e.message else "Server not reachable: ${e.message ?: e.javaClass.simpleName}"

    // read while the tab is shown; later readings only put new entries on top, so the place in the list is kept
    LaunchedEffect(fleet.credential) {
        entries = null
        while (true) {
            try {
                val page = fleet.log()
                val known = entries
                if (page == null) entries = null
                else if (known == null) { entries = page; more = page.size >= LOG_PAGE }
                else entries = page.filter { it.id > (known.firstOrNull()?.id ?: 0) } + known
                failure = null
            } catch (e: Exception) {
                failure = text(e)
            }
            delay(LOG_REFRESH_MS)
        }
    }

    Column(Modifier.fillMaxSize().padding(horizontal = 18.dp)) {
        Text("Log", color = Style.Text, fontSize = 32.sp, fontWeight = FontWeight.Bold, modifier = Modifier.padding(top = 24.dp, bottom = 8.dp))
        Text("Commands and changes of the setup, newest first.", color = Style.Mute, fontSize = 13.sp, modifier = Modifier.padding(bottom = 12.dp))
        failure?.let { Text(it, color = Style.Cut, fontSize = 13.sp, modifier = Modifier.padding(bottom = 8.dp)) }
        val list = entries
        when {
            fleet.credential == null -> Text("Import a certificate in Settings to see the log.", color = Style.Mute, fontSize = 15.sp)
            list == null -> if (failure == null) Text("Loading\u2026", color = Style.Mute, fontSize = 15.sp)
            list.isEmpty() -> Text("Nothing yet.", color = Style.Mute, fontSize = 15.sp)
            else -> LazyColumn(Modifier.fillMaxSize(), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                items(list, key = { it.id }) { entry ->
                    val shape = RoundedCornerShape(12.dp)
                    Column(Modifier.fillMaxWidth().background(Style.Deck, shape).border(1.dp, Style.Rule, shape).padding(horizontal = 14.dp, vertical = 10.dp)) {
                        Text("${entry.action} \u2013 ${entry.detail}", color = Style.Text, fontSize = 15.sp)
                        Text("${format.format(Date(entry.time * 1000))} \u00b7 ${entry.who}", color = Style.Mute, fontSize = 12.sp, modifier = Modifier.padding(top = 2.dp))
                    }
                }
                if (more) item(key = "older") {
                    Box(
                        Modifier.fillMaxWidth().height(48.dp).clickable(enabled = !loading) {
                            scope.launch {
                                loading = true
                                try {
                                    val older = fleet.log(before = list.last().id) ?: emptyList()
                                    entries = (entries ?: emptyList()) + older
                                    more = older.size >= LOG_PAGE
                                    failure = null
                                } catch (e: Exception) {
                                    failure = text(e)
                                }
                                loading = false
                            }
                        },
                        contentAlignment = Alignment.Center,
                    ) {
                        Text(if (loading) "Loading\u2026" else "Load older", color = Style.Live, fontSize = 15.sp, fontWeight = FontWeight.SemiBold, textAlign = TextAlign.Center)
                    }
                }
                item(key = "end") { Box(Modifier.height(8.dp)) }
            }
        }
    }
}
