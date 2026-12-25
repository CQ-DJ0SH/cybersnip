package de.cybersnip.app

import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.interaction.MutableInteractionSource
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.offset
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.pager.HorizontalPager
import androidx.compose.foundation.pager.rememberPagerState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.key
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.alpha
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import kotlinx.coroutines.launch

/**
 * Main screen: the logo on top, below it up to three levels that are swiped through sideways.
 * Each level has a central switch for all of its groups and one small switch per group.
 */
@Composable
fun ControlScreen(fleet: Fleet) {
    val levels = fleet.levels
    val pager = rememberPagerState { levels.size }
    val scope = rememberCoroutineScope()
    val level = levels.getOrNull(pager.currentPage)

    Column(Modifier.fillMaxSize(), horizontalAlignment = Alignment.CenterHorizontally) {
        Logo(symbol = 84.dp, wordmark = 190.dp, modifier = Modifier.padding(top = 4.dp))

        // name and state of the level shown, with one mark per level
        if (level != null) {
            val cut = level.cut
            Row(
                Modifier.padding(top = 8.dp, start = 16.dp, end = 16.dp),
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.spacedBy(8.dp),
            ) {
                Box(
                    Modifier.size(9.dp).background(
                        if (!fleet.connected) Style.Cable else if (cut == 0) Style.Live else Style.Cut, CircleShape
                    )
                )
                Text(
                    when {
                        fleet.credential == null -> "No certificate"
                        !fleet.connected -> "Not connected to the server"
                        cut == 0 -> "${level.name} · ${level.devices} cybersnips connected"
                        else -> "${level.name} · $cut of ${level.devices} disconnected"
                    },
                    color = if (fleet.connected && cut > 0) Style.Cut else Style.Mute,
                    fontSize = 15.sp, fontWeight = FontWeight.Medium, maxLines = 1, overflow = TextOverflow.Ellipsis,
                )
            }
        }

        Box(Modifier.weight(1f).fillMaxWidth()) {
            HorizontalPager(pager, Modifier.fillMaxSize()) { page ->
                LevelPage(fleet, levels[page])
            }
            // large arrows beside the main switch show that there are further levels; a tap goes there
            if (pager.currentPage > 0) {
                Arrow(left = true, Modifier.align(Alignment.CenterStart)) {
                    scope.launch { pager.animateScrollToPage(pager.currentPage - 1) }
                }
            }
            if (pager.currentPage < levels.size - 1) {
                Arrow(left = false, Modifier.align(Alignment.CenterEnd)) {
                    scope.launch { pager.animateScrollToPage(pager.currentPage + 1) }
                }
            }
        }

        // a line appears only when there is something to say: no certificate, no connection, a command not sent
        val footer = when {
            fleet.credential == null -> "Import your certificate in Settings to connect."
            fleet.problem != null -> fleet.problem
            else -> fleet.lastCommand
        }
        if (footer != null) {
            Text(
                footer,
                color = if (fleet.credential == null) Style.Mute else Style.Cut,
                fontSize = 12.sp, textAlign = TextAlign.Center, maxLines = 2, overflow = TextOverflow.Ellipsis,
                modifier = Modifier.padding(start = 20.dp, end = 20.dp, bottom = 8.dp),
            )
        } else {
            Spacer(Modifier.height(8.dp))
        }
        // page indicator at the bottom, directly above the tab bar
        Row(
            Modifier.padding(bottom = 8.dp).semantics { contentDescription = "Level ${pager.currentPage + 1} of ${levels.size}" },
            horizontalArrangement = Arrangement.spacedBy(7.dp),
        ) {
            levels.indices.forEach { i ->
                val current = i == pager.currentPage
                Box(Modifier.size(if (current) 18.dp else 7.dp, 7.dp).background(if (current) Style.Live else Style.Rule, CircleShape))
            }
        }
    }
}

@Composable
private fun Arrow(left: Boolean, modifier: Modifier, onClick: () -> Unit) {
    Box(
        modifier
            .padding(horizontal = 10.dp)
            .offset(y = (-10).dp)   // level with the main switch
            .size(48.dp, 120.dp)
            .semantics { contentDescription = if (left) "Previous level" else "Next level" }
            .clickable(remember { MutableInteractionSource() }, indication = null, onClick = onClick),
        contentAlignment = Alignment.Center,
    ) {
        Canvas(Modifier.size(22.dp, 44.dp)) {
            val tip = Offset(if (left) 0f else size.width, size.height / 2)
            val back = if (left) size.width else 0f
            drawLine(Style.Cable, Offset(back, 0f), tip, strokeWidth = 2.5.dp.toPx(), cap = StrokeCap.Round)
            drawLine(Style.Cable, tip, Offset(back, size.height), strokeWidth = 2.5.dp.toPx(), cap = StrokeCap.Round)
        }
    }
}

/** One level: four group switches, the main switch, four group switches. */
@Composable
private fun LevelPage(fleet: Fleet, level: SnipLevel) {
    BoxWithConstraints(Modifier.fillMaxSize()) {
        // size of the iOS layout, reduced on narrow screens
        val small = minOf(76.dp, (maxWidth - 16.dp - 8.dp * 3) / 4 - 4.dp)
        val width = maxWidth
        // some air between the title line and the first row of switches
        Column(Modifier.fillMaxSize().padding(top = 24.dp, bottom = 8.dp), horizontalAlignment = Alignment.CenterHorizontally) {
            GroupRow(fleet, level, level.groups.take(4), small)
            // the main switch takes the height the two rows leave, whatever the text size of the phone
            BoxWithConstraints(Modifier.weight(1f).fillMaxWidth(), contentAlignment = Alignment.Center) {
                val big = minOf(176.dp, (maxHeight - 40.dp) / 1.1f, width - 150.dp).coerceAtLeast(72.dp)
                Column(horizontalAlignment = Alignment.CenterHorizontally) {
                    GuardedSwitch(
                        title = "all groups of ${level.name}", disconnected = level.allDisconnected, side = big,
                        modifier = Modifier.alpha(if (level.devices > 0) 1f else 0.3f),
                        enabled = level.devices > 0, haptics = fleet.haptics, coverCloseSeconds = fleet.coverCloseSeconds,
                    ) { fleet.setAll(level.id, !level.allDisconnected) }
                    Text(
                        "ALL GROUPS", color = Style.Text, fontSize = 12.sp, fontWeight = FontWeight.SemiBold,
                        fontFamily = FontFamily.Monospace, letterSpacing = 2.sp, lineHeight = 14.sp, maxLines = 1,
                        // the switch reserves room below its lip; move the label up into it
                        modifier = Modifier.offset(y = -big * 0.05f),
                    )
                }
            }
            GroupRow(fleet, level, level.groups.drop(4).take(4), small)
        }
    }
}

@Composable
private fun GroupRow(fleet: Fleet, level: SnipLevel, groups: List<SnipGroup>, side: Dp) {
    Row(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalAlignment = Alignment.Top) {
        groups.forEach { group ->
            key(level.id, group.id) {
                // a position without a group, or a group without cybersnips, is greyed out
                Column(
                    Modifier.width(side + 4.dp).alpha(if (group.usable) 1f else 0.3f),
                    horizontalAlignment = Alignment.CenterHorizontally,
                ) {
                    GuardedSwitch(
                        title = group.name, disconnected = group.disconnected, side = side, enabled = group.usable,
                        haptics = fleet.haptics, coverCloseSeconds = fleet.coverCloseSeconds,
                    ) { fleet.toggle(level.id, group.id) }
                    Text(
                        if (group.used) group.name else "unused",
                        color = Style.Text, fontSize = 12.sp, lineHeight = 15.sp, fontWeight = FontWeight.SemiBold, maxLines = 1, overflow = TextOverflow.Ellipsis,
                    )
                    Text(
                        when {
                            !group.used -> " "
                            group.disconnected -> "disconnected"
                            group.cut > 0 -> "${group.cut} of ${group.devices} cut"
                            else -> "${group.devices} device${if (group.devices == 1) "" else "s"}"
                        },
                        color = if (group.cut > 0) Style.Cut else Style.Mute, fontSize = 11.sp, lineHeight = 14.sp, maxLines = 1,
                    )
                }
            }
        }
    }
}
