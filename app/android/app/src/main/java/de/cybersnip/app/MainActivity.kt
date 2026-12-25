package de.cybersnip.app

import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.SystemBarStyle
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.activity.viewModels
import androidx.compose.foundation.Image
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.selection.selectable
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.unit.sp
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Text
import androidx.compose.material3.darkColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.semantics.clearAndSetSemantics
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.text.font.Font
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.lifecycleScope
import androidx.lifecycle.repeatOnLifecycle
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch

/** Colours and typeface of the cybersnip style, as on cybersnip.de. */
object Style {
    val Ink = Color(0xFF0B1220)
    val Deck = Color(0xFF101A2C)
    val Rule = Color(0xFF24324A)
    val Cable = Color(0xFF5B6B82)
    val Text = Color(0xFFE6EDF7)
    val Mute = Color(0xFFA9B6C8)
    val Live = Color(0xFF2BE38F)
    val Cut = Color(0xFFFF5A4E)

    /** Neuropol, the typeface of the wordmark. */
    val Display = FontFamily(Font(R.font.neuropol))
}

class MainActivity : ComponentActivity() {
    private val fleet: Fleet by viewModels()

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        val clear = android.graphics.Color.TRANSPARENT
        enableEdgeToEdge(SystemBarStyle.dark(clear), SystemBarStyle.dark(clear))
        // read the server every few seconds while the app is in front
        lifecycleScope.launch {
            repeatOnLifecycle(Lifecycle.State.STARTED) {
                while (true) {
                    fleet.refresh()
                    delay(Fleet.REFRESH_MILLIS)
                }
            }
        }
        setContent {
            MaterialTheme(
                colorScheme = darkColorScheme(
                    primary = Style.Live, onPrimary = Style.Ink, secondary = Style.Live, error = Style.Cut,
                    background = Style.Ink, onBackground = Style.Text, surface = Style.Deck, onSurface = Style.Text,
                    surfaceVariant = Style.Deck, onSurfaceVariant = Style.Mute, outline = Style.Cable, outlineVariant = Style.Rule,
                    surfaceContainer = Style.Deck, surfaceContainerHigh = Style.Deck, surfaceContainerHighest = Style.Rule,
                )
            ) {
                App(fleet)
            }
        }
    }
}

@Composable
private fun App(fleet: Fleet) {
    var tab by rememberSaveable { mutableIntStateOf(0) }
    val tabs = listOf("Control" to R.drawable.ic_power, "Settings" to R.drawable.ic_settings,
        "Log" to R.drawable.ic_clock, "Info" to R.drawable.ic_info)
    Scaffold(
        containerColor = Style.Ink,
        bottomBar = {
            // a slim bar: icon and label in one short row instead of the tall Material bar
            Row(
                Modifier.fillMaxWidth().background(Style.Deck).navigationBarsPadding().height(50.dp),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                tabs.forEachIndexed { index, (label, icon) ->
                    val colour = if (tab == index) Style.Live else Style.Text
                    Column(
                        Modifier.weight(1f).fillMaxHeight()
                            .selectable(selected = tab == index, role = Role.Tab, onClick = { tab = index }),
                        horizontalAlignment = Alignment.CenterHorizontally, verticalArrangement = Arrangement.Center,
                    ) {
                        Icon(painterResource(icon), contentDescription = null, tint = colour, modifier = Modifier.size(20.dp))
                        Text(label, color = colour, fontSize = 11.sp, lineHeight = 14.sp)
                    }
                }
            }
        },
    ) { padding ->
        Box(Modifier.fillMaxSize().padding(padding)) {
            when (tab) {
                0 -> ControlScreen(fleet)
                1 -> SettingsScreen(fleet)
                2 -> LogScreen(fleet)
                else -> InfoScreen()
            }
        }
    }
}

/** Symbol above the wordmark, as in the main logo. */
@Composable
fun Logo(symbol: Dp, wordmark: Dp, modifier: Modifier = Modifier) {
    Column(
        modifier.clearAndSetSemantics { contentDescription = "cybersnip" },
        horizontalAlignment = Alignment.CenterHorizontally,
        verticalArrangement = Arrangement.spacedBy(4.dp),
    ) {
        Image(painterResource(R.drawable.symbol), contentDescription = null, modifier = Modifier.height(symbol).width(symbol))
        Image(painterResource(R.drawable.wordmark), contentDescription = null, modifier = Modifier.width(wordmark).height(wordmark * 93f / 612f))
    }
}
