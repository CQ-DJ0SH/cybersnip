package de.cybersnip.app

import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalUriHandler
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp

@Composable
fun InfoScreen() {
    Column(
        Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(horizontal = 18.dp),
        horizontalAlignment = Alignment.CenterHorizontally,
        verticalArrangement = Arrangement.spacedBy(18.dp),
    ) {
        Logo(symbol = 150.dp, wordmark = 280.dp, modifier = Modifier.padding(top = 12.dp))
        Text("Air gap during a cyber attack, via LoRaWAN®.", color = Style.Text, fontSize = 17.sp, fontWeight = FontWeight.SemiBold, textAlign = TextAlign.Center)
        Text("Version ${BuildConfig.VERSION_NAME}", color = Style.Mute, fontSize = 13.sp)

        Card("How it works") {
            Point("Hold the lip on the lower edge of a protective cover for 1 second to lift it.")
            Point("Hold the button for ${Fleet.HOLD_SECONDS} seconds. Letting go earlier cancels.")
            Point("The command goes out via LoRaWAN, independently of the affected network.")
            Point("Battery devices receive it with their next heartbeat, by default within 5 minutes.")
            Point("Latching relays open the cable. The state is kept without power.")
        }

        Card("Project") {
            Link("cybersnip.de", "https://cybersnip.de/en/")
            Link("Source files on GitHub", "https://github.com/CQ-DJ0SH/cybersnip")
            Text("Firmware: MIT License. Hardware: CERN-OHL-P-2.0.", color = Style.Mute, fontSize = 13.sp)
        }

        // only in builds that update themselves; a store build shows nothing here
        UpdateCard()

        Text(
            "LoRaWAN® is a mark used under license from the LoRa Alliance®.",
            color = Style.Cable, fontSize = 11.sp, textAlign = TextAlign.Center, modifier = Modifier.padding(bottom = 16.dp),
        )
    }
}

@Composable
internal fun Card(title: String, content: @Composable ColumnScope.() -> Unit) {
    val shape = RoundedCornerShape(14.dp)
    Column(
        Modifier.fillMaxWidth().background(Style.Deck, shape).border(1.dp, Style.Rule, shape).padding(16.dp),
        verticalArrangement = Arrangement.spacedBy(12.dp),
    ) {
        Text(title.uppercase(), color = Style.Live, fontSize = 12.sp, fontWeight = FontWeight.Bold, letterSpacing = 1.2.sp)
        content()
    }
}

@Composable
private fun Point(text: String) {
    Row(horizontalArrangement = Arrangement.spacedBy(12.dp)) {
        Box(Modifier.padding(top = 7.dp).size(7.dp).background(Style.Live, CircleShape))
        Text(text, color = Style.Text, fontSize = 15.sp)
    }
}

@Composable
private fun Link(title: String, url: String) {
    val handler = LocalUriHandler.current
    Row(Modifier.fillMaxWidth().clickable { handler.openUri(url) }, verticalAlignment = Alignment.CenterVertically) {
        Text(title, color = Style.Live, fontSize = 15.sp, fontWeight = FontWeight.SemiBold, modifier = Modifier.weight(1f))
        Text("↗", color = Style.Live, fontSize = 15.sp)
    }
}
