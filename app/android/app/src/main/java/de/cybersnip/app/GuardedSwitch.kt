package de.cybersnip.app

import androidx.compose.animation.animateColorAsState
import androidx.compose.animation.core.Animatable
import androidx.compose.animation.core.LinearEasing
import androidx.compose.animation.core.animateFloatAsState
import androidx.compose.animation.core.spring
import androidx.compose.animation.core.tween
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.gestures.awaitEachGesture
import androidx.compose.foundation.gestures.awaitFirstDown
import androidx.compose.foundation.gestures.waitForUpOrCancellation
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.rememberUpdatedState
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.CornerRadius
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.RoundRect
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.ColorFilter
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.PathEffect
import androidx.compose.ui.graphics.Shadow
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.TransformOrigin
import androidx.compose.ui.graphics.drawscope.DrawScope
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.graphics.drawscope.clipPath
import androidx.compose.ui.graphics.drawscope.scale
import androidx.compose.ui.graphics.drawscope.translate
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.graphics.painter.Painter
import androidx.compose.ui.hapticfeedback.HapticFeedbackType
import androidx.compose.ui.input.pointer.AwaitPointerEventScope
import androidx.compose.ui.input.pointer.PointerEventTimeoutCancellationException
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.platform.LocalHapticFeedback
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.semantics.stateDescription
import androidx.compose.ui.text.TextMeasurer
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.drawText
import androidx.compose.ui.text.rememberTextMeasurer
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlin.math.ceil
import kotlin.math.cos
import kotlin.math.max
import kotlin.math.sin

/**
 * A push button under a hinged protective cover. The cover is lifted by holding its grip lip;
 * the button underneath has to be held for [Fleet.HOLD_SECONDS] before it fires.
 * The layout is [side] wide and a little taller, so that the lip below the plate can be touched.
 */
@Composable
fun GuardedSwitch(
    title: String,
    disconnected: Boolean,
    side: Dp,
    modifier: Modifier = Modifier,
    enabled: Boolean = true,
    haptics: Boolean = true,
    coverCloseSeconds: Int = 8,
    onFire: () -> Unit,
) {
    var coverOpen by remember { mutableStateOf(false) }
    var pressing by remember { mutableStateOf(false) }
    // set once the switch has fired; the cover then stays open until it is closed by hand
    var fired by remember { mutableStateOf(false) }
    val progress = remember { Animatable(0f) }
    val scope = rememberCoroutineScope()
    val feedback = LocalHapticFeedback.current
    val fire by rememberUpdatedState(onFire)
    val buzz by rememberUpdatedState(haptics)
    val angle by animateFloatAsState(if (coverOpen) 101f else 0f, spring(dampingRatio = 0.72f, stiffness = 300f), label = "cover")
    val lamp by animateColorAsState(if (disconnected) Style.Cut else Style.Live, tween(250), label = "lamp")
    val large = side > 150.dp
    val measurer = rememberTextMeasurer()
    val scissors = painterResource(R.drawable.ic_scissors)

    // the cover falls shut again if the switch is left alone
    LaunchedEffect(coverOpen, pressing, fired, coverCloseSeconds, enabled) {
        if (!enabled) coverOpen = false
        if (coverOpen && !pressing && !fired) {
            delay(coverCloseSeconds * 1000L)
            coverOpen = false
        }
    }

    Box(
        modifier
            .width(side)
            .height(side * 1.1f)
            .semantics {
                contentDescription = "${if (disconnected) "Reconnect" else "Disconnect"} $title"
                stateDescription = "protective cover ${if (coverOpen) "open" else "closed"}"
            }
            .pointerInput(enabled) {
                if (!enabled) return@pointerInput
                val s = side.toPx()
                awaitEachGesture {
                    val at = awaitFirstDown().position
                    if (!coverOpen) {
                        // touch area of the grip lip at the free edge, somewhat larger than the lip itself
                        val onLip = at.y > s * 0.86f && at.x > s * 0.22f && at.x < s * 0.78f
                        if (onLip && heldFor(Fleet.LIP_MILLIS)) {
                            fired = false
                            coverOpen = true
                            if (buzz) feedback.performHapticFeedback(HapticFeedbackType.LongPress)
                        }
                    } else if ((at - Offset(s / 2, s / 2)).getDistance() > s * 0.33f) {
                        // a tap on the plate beside the button closes the cover
                        if (waitForUpOrCancellation() != null && at.y <= s) coverOpen = false
                    } else {
                        fired = false
                        pressing = true
                        if (buzz) feedback.performHapticFeedback(HapticFeedbackType.TextHandleMove)
                        val hold = scope.launch {
                            progress.snapTo(0f)
                            progress.animateTo(1f, tween(Fleet.HOLD_SECONDS * 1000, easing = LinearEasing))
                            fired = true
                            pressing = false
                            if (buzz) feedback.performHapticFeedback(HapticFeedbackType.LongPress)
                            fire()
                            progress.animateTo(0f, tween(250))
                        }
                        waitForUpOrCancellation()
                        pressing = false
                        if (!fired) {
                            // let go too early: nothing is sent
                            hold.cancel()
                            scope.launch { progress.animateTo(0f, tween(250)) }
                        }
                    }
                }
            }
    ) {
        Canvas(Modifier.size(side)) {
            plate()
            button(
                lamp = lamp, action = if (disconnected) Style.Live else Style.Cut, legend = if (disconnected) "CUT" else "LINK",
                pressed = pressing, progress = progress.value, large = large, measurer = measurer, scissors = scissors,
            )
        }
        // The cover is hinged at the top edge. Closed it lies over the switch, open it stands up
        // and shows its hollow inside.
        Canvas(
            Modifier
                .size(side)
                .graphicsLayer {
                    rotationX = angle
                    transformOrigin = TransformOrigin(0.5f, 0f)
                    // far enough away that the raised cover is only slightly widened by perspective
                    cameraDistance = side.value * 0.3f
                }
        ) {
            if (angle < 50f) coverOutside() else coverInside(measurer)
        }
        Canvas(Modifier.size(side)) { hinge() }
    }
}

/** True if the finger stays down for [millis]. */
private suspend fun AwaitPointerEventScope.heldFor(millis: Long): Boolean = try {
    withTimeout(millis) { waitForUpOrCancellation() }
    false
} catch (e: PointerEventTimeoutCancellationException) {
    true
}

private fun grey(white: Float, alpha: Float = 1f) = Color(white, white, white, alpha)

/** Grey of the mounting plate, between the deck and the cable grey of the style. */
private val PlateGrey = Color(0.25f, 0.29f, 0.36f)
private val PlateStripe = Color(0.68f, 0.59f, 0.24f)

/** Colours of the cover: the live green of the style, matte and darkened. */
private object Guard {
    val top = Color(0.17f, 0.60f, 0.42f)
    val body = Color(0.14f, 0.52f, 0.36f)
    val inside = Color(0.05f, 0.21f, 0.15f)
    val line = Color(0.07f, 0.29f, 0.20f)
    val mark = Color(0.86f, 1.0f, 0.93f)
}

/**
 * Mounting plate with diagonal stripes in a muted yellow and a socket screw in each corner.
 * A light bevel, a thin side below and a soft shadow make it stand out from the surface.
 */
private fun DrawScope.plate() {
    val s = size.width
    val corner = CornerRadius(s * 0.07f)
    val depth = s * 0.022f
    drawRoundRect(Color.Black.copy(alpha = 0.22f), Offset(-depth * 0.4f, depth * 0.6f), Size(s + depth * 0.8f, s + depth * 1.6f), CornerRadius(s * 0.085f))
    drawRoundRect(Color.Black.copy(alpha = 0.3f), Offset(0f, depth * 1.5f), Size(s, s), corner)
    drawRoundRect(Color(0.15f, 0.18f, 0.22f), Offset(0f, depth), Size(s, s), corner)   // side of the plate
    drawRoundRect(PlateGrey, cornerRadius = corner)
    clipPath(Path().apply { addRoundRect(RoundRect(0f, 0f, s, s, corner)) }) {
        var x = -s
        while (x < s) {
            drawLine(PlateStripe.copy(alpha = 0.32f), Offset(x, s), Offset(x + s, 0f), strokeWidth = s * 0.09f)
            x += s * 0.26f
        }
        // light from the upper left
        drawRect(Brush.linearGradient(listOf(Color.White.copy(alpha = 0.12f), Color.Transparent, Color.Black.copy(alpha = 0.18f)), Offset(0f, 0f), Offset(s * 0.6f, s)))
    }
    // bevelled edge: lit at the top, in shadow at the bottom
    val edge = max(1.dp.toPx(), s * 0.012f)
    drawRoundRect(
        Brush.verticalGradient(listOf(Color.White.copy(alpha = 0.4f), Style.Cable, Color.Black.copy(alpha = 0.5f)), 0f, s),
        Offset(edge / 2, edge / 2), Size(s - edge, s - edge), CornerRadius(s * 0.07f - edge / 2), style = Stroke(edge),
    )
    val inset = s * 0.13f
    listOf(12f, 41f, 27f, 53f).forEachIndexed { i, turn ->
        screw(Offset(if (i % 2 == 0) inset else s - inset, if (i < 2) inset else s - inset), s * 0.105f, turn)
    }
}

/** Socket head cap screw seen from above: raised head with a chamfered rim and a recessed hexagon. */
private fun DrawScope.screw(center: Offset, d: Float, turn: Float) {
    val r = d / 2
    drawCircle(Color.Black.copy(alpha = 0.35f), r * 1.12f, center + Offset(d * 0.05f, d * 0.1f))
    // side of the head, seen as a rim below the top face
    drawCircle(Brush.verticalGradient(listOf(grey(0.55f), grey(0.12f)), center.y - r, center.y + r), r, center + Offset(0f, d * 0.07f))
    val diagonal = Offset(r * 0.7f, r * 0.7f)
    drawCircle(Brush.linearGradient(listOf(grey(0.86f), grey(0.5f)), center - diagonal, center + diagonal), r, center)
    val chamfer = max(0.6.dp.toPx(), d * 0.09f)
    drawCircle(
        Brush.linearGradient(listOf(grey(1f, 0.9f), grey(0.3f)), center - diagonal, center + diagonal),
        r - chamfer / 2, center, style = Stroke(chamfer),
    )
    // socket: dark recess, its upper walls in shadow, the lower ones catching light
    val socket = Path().apply {
        for (i in 0 until 6) {
            val a = Math.toRadians(turn + i * 60.0)
            val x = center.x + d * 0.28f * cos(a).toFloat()
            val y = center.y + d * 0.28f * sin(a).toFloat()
            if (i == 0) moveTo(x, y) else lineTo(x, y)
        }
        close()
    }
    drawPath(socket, Brush.verticalGradient(listOf(grey(0.02f), grey(0.22f)), center.y - d * 0.28f, center.y + d * 0.28f))
    drawPath(
        socket, Brush.verticalGradient(listOf(grey(0.1f), grey(0.75f)), center.y - d * 0.28f, center.y + d * 0.28f),
        style = Stroke(max(0.5.dp.toPx(), d * 0.05f)),
    )
}

/**
 * Round push button with its markings. It is lit green while connected and red once snipped;
 * the dashed ring around it shows how long it has been held.
 */
private fun DrawScope.button(
    lamp: Color, action: Color, legend: String, pressed: Boolean, progress: Float, large: Boolean,
    measurer: TextMeasurer, scissors: Painter,
) {
    val s = size.width
    val c = Offset(s / 2, s / 2)

    // illuminated state sign above the button: LINK in green, CUT in red;
    // the sign has the same width for both words
    val signStyle = TextStyle(fontFamily = Style.Display, fontSize = max(7.dp.toPx(), s * 0.085f).toSp(), color = lamp,
                              shadow = Shadow(lamp, blurRadius = s * 0.025f))
    val sign = measurer.measure(legend, signStyle)
    val widest = max(measurer.measure("LINK", signStyle).size.width, measurer.measure("CUT", signStyle).size.width)
    val signSize = Size(widest + s * 0.1f, sign.size.height + s * 0.036f)
    val signAt = Offset(c.x - signSize.width / 2, c.y - s * 0.355f - signSize.height / 2)
    val signCorner = CornerRadius(s * 0.025f)
    drawRoundRect(lamp.copy(alpha = 0.18f), signAt - Offset(s * 0.015f, s * 0.015f),
                  Size(signSize.width + s * 0.03f, signSize.height + s * 0.03f), CornerRadius(s * 0.04f))
    drawRoundRect(grey(0.03f), signAt, signSize, signCorner)
    drawRoundRect(lamp.copy(alpha = 0.16f), signAt, signSize, signCorner)
    drawRoundRect(grey(0.32f), signAt, signSize, signCorner, style = Stroke(max(0.5.dp.toPx(), s * 0.006f)))
    drawText(sign, topLeft = Offset(c.x - sign.size.width / 2f, c.y - s * 0.355f - sign.size.height / 2f))

    // plain marking below the button: white scissors, "snip" in the lamp colour
    val markPx = max(9.dp.toPx(), s * 0.1f)
    val mark = measurer.measure(
        "snip", TextStyle(fontFamily = Style.Display, fontSize = markPx.toSp(), letterSpacing = (s * 0.01f).toSp(), color = lamp)
    )
    val gap = s * 0.025f
    val left = c.x - (markPx + gap + mark.size.width) / 2
    val markY = c.y + s * 0.355f
    translate(left, markY - markPx / 2) {
        with(scissors) { draw(Size(markPx, markPx), colorFilter = ColorFilter.tint(Style.Text)) }
    }
    drawText(mark, topLeft = Offset(left + markPx + gap, markY - mark.size.height / 2f))

    // hold progress around the button
    if (progress > 0f) {
        val ring = s * 0.53f
        drawArc(
            action, startAngle = -90f, sweepAngle = 360f * progress, useCenter = false,
            topLeft = Offset(c.x - ring / 2, c.y - ring / 2), size = Size(ring, ring),
            style = Stroke(
                width = (if (large) 3.dp else 2.dp).toPx(), cap = StrokeCap.Butt,
                pathEffect = PathEffect.dashPathEffect(floatArrayOf(s * 0.03f, s * 0.022f)),
            ),
        )
    }

    // bezel, dark gap and the domed cap that glows in the lamp colour; pressed, the cap sits lower
    drawCircle(Color.Black.copy(alpha = 0.4f), s * 0.225f, c + Offset(0f, s * 0.015f))
    drawCircle(Brush.verticalGradient(listOf(grey(0.85f), grey(0.38f)), c.y - s * 0.22f, c.y + s * 0.22f), s * 0.22f, c)
    drawCircle(grey(0.07f), s * 0.18f, c)
    val cap = s * 0.16f * (if (pressed) 0.93f else 1f)
    drawCircle(
        Brush.radialGradient(listOf(lamp, lamp.copy(alpha = 0.55f)), center = c + Offset(-cap * 0.24f, -cap * 0.36f), radius = s * 0.2f),
        cap, c,
    )
    if (pressed) drawCircle(Color.Black.copy(alpha = 0.28f), cap, c)
    val rim = max(0.6.dp.toPx(), s * 0.012f)
    drawCircle(
        Brush.verticalGradient(listOf(Color.White.copy(alpha = 0.55f), Color.Black.copy(alpha = 0.4f)), c.y - cap, c.y + cap),
        cap - rim / 2, c, style = Stroke(rim),
    )

    // seconds left while the button is held, to its right; otherwise the hint on the large switch
    if (pressed) {
        val left = ceil(Fleet.HOLD_SECONDS * (1f - progress)).toInt().coerceAtLeast(0)
        val number = measurer.measure(
            left.toString(), TextStyle(fontFamily = Style.Display, fontSize = max(9.dp.toPx(), s * 0.12f).toSp(), color = Style.Text)
        )
        drawText(number, topLeft = Offset(c.x + s * 0.395f - number.size.width / 2f, c.y - number.size.height / 2f))
    } else if (large) {
        val hint = measurer.measure(
            "HOLD\n${Fleet.HOLD_SECONDS} s",
            TextStyle(fontFamily = Style.Display, fontSize = (s * 0.045f).toSp(), color = Style.Mute, textAlign = TextAlign.Center),
        )
        // beside the button, but never over the edge of the plate
        val x = max(s * 0.07f, c.x - s * 0.335f - hint.size.width / 2f)
        drawText(hint, topLeft = Offset(x, c.y - hint.size.height / 2f))
    }
}

/**
 * Outer face of the cover: a clear, green-tinted shell of moulded plastic. Thick walls, their inner
 * edge, a hard reflection and the shadow of the rim on the plate give it depth; the button stays
 * visible through it.
 */
private fun DrawScope.coverOutside() {
    val s = size.width
    val radius = s * 0.07f
    val wall = s * 0.06f
    val corner = CornerRadius(radius)
    val innerCorner = CornerRadius(max(1f, radius - wall * 0.6f))
    val innerAt = Offset(wall, wall)
    val innerSize = Size(s - 2 * wall, s - 2 * wall)
    val shape = Path().apply { addRoundRect(RoundRect(0f, 0f, s, s, corner)) }
    // shadow of the rim on the plate below
    clipPath(shape) {
        drawRoundRect(Color.Black.copy(alpha = 0.3f), Offset(wall / 2 + s * 0.012f, wall / 2 + s * 0.03f),
                      Size(s - wall, s - wall), corner, style = Stroke(wall))
    }
    // top face
    drawRoundRect(Guard.body.copy(alpha = 0.2f), cornerRadius = corner)
    // hard reflection running diagonally across the top face
    drawRoundRect(
        Brush.linearGradient(
            0.26f to Color.Transparent, 0.265f to Color.White.copy(alpha = 0.26f), 0.39f to Color.White.copy(alpha = 0.14f),
            0.395f to Color.Transparent, 0.46f to Color.Transparent, 0.465f to Color.White.copy(alpha = 0.16f),
            0.51f to Color.White.copy(alpha = 0.09f), 0.515f to Color.Transparent,
            start = innerAt, end = Offset(s - wall, s - wall),
        ),
        innerAt, innerSize, innerCorner,
    )
    // walls, seen through their thickness: lit from above, dark below
    drawRoundRect(
        Brush.verticalGradient(listOf(Guard.mark.copy(alpha = 0.75f), Guard.top.copy(alpha = 0.6f), Guard.line.copy(alpha = 0.85f)), 0f, s),
        Offset(wall / 2, wall / 2), Size(s - wall, s - wall), CornerRadius(radius - wall / 2), style = Stroke(wall),
    )
    val hair = max(0.5.dp.toPx(), s * 0.008f)
    // inner edge of the walls
    drawRoundRect(
        Brush.verticalGradient(listOf(Color.Black.copy(alpha = 0.4f), Color.White.copy(alpha = 0.35f)), wall, s - wall),
        innerAt, innerSize, innerCorner, style = Stroke(hair),
    )
    // outer edge
    drawRoundRect(Brush.verticalGradient(listOf(Color.White.copy(alpha = 0.8f), Guard.line), 0f, s), cornerRadius = corner, style = Stroke(hair))
    // grip lip at the free edge
    drawRoundRect(
        Brush.verticalGradient(listOf(Guard.mark.copy(alpha = 0.8f), Guard.top.copy(alpha = 0.85f), Guard.line), s * 0.975f, s * 1.025f),
        Offset(s * 0.32f, s * 0.975f), Size(s * 0.36f, s * 0.05f), CornerRadius(s * 0.015f),
    )
}

/** Inner face, seen when the cover stands open. */
private fun DrawScope.coverInside(measurer: TextMeasurer) {
    val s = size.width
    val radius = s * 0.07f
    val wall = s * 0.06f
    drawRoundRect(Guard.body.copy(alpha = 0.4f), cornerRadius = CornerRadius(radius))
    drawRoundRect(Guard.inside.copy(alpha = 0.6f), Offset(wall, wall), Size(s - 2 * wall, s - 2 * wall), CornerRadius(radius / 2))
    // The raised cover is seen from below and strongly foreshortened, so the warning is drawn
    // upside down and stretched to read normally.
    val warning = measurer.measure(
        "DANGER", TextStyle(fontFamily = Style.Display, fontSize = (s * 0.085f).toSp(), letterSpacing = (s * 0.03f).toSp(), color = Guard.mark)
    )
    scale(1f, -4f, pivot = center) {
        drawText(warning, topLeft = Offset(center.x - warning.size.width / 2f, center.y - warning.size.height / 2f))
    }
    drawRoundRect(
        Brush.verticalGradient(listOf(Guard.line.copy(alpha = 0.9f), Guard.top.copy(alpha = 0.7f), Guard.mark.copy(alpha = 0.8f)), 0f, s),
        Offset(wall / 2, wall / 2), Size(s - wall, s - wall), CornerRadius(radius - wall / 2), style = Stroke(wall),
    )
}

/** Hinge: a steel pin through two brackets at the top edge. */
private fun DrawScope.hinge() {
    val s = size.width
    val pin = max(2f, s * 0.028f)
    drawRect(Brush.verticalGradient(listOf(grey(0.75f), grey(0.38f)), -pin / 2, pin / 2), Offset(s * 0.19f, -pin / 2), Size(s * 0.62f, pin))
    for (x in listOf(s * 0.24f, s * 0.65f)) {
        val at = Offset(x, -s * 0.0375f)
        val bracket = Size(s * 0.11f, s * 0.075f)
        drawRect(grey(0.09f), at, bracket)
        drawRect(grey(0.3f), at, bracket, style = Stroke(0.5.dp.toPx()))
    }
}
