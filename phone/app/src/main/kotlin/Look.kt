// SPDX-License-Identifier: GPL-3.0-or-later
package io.github.killroy2nd.pcinterlink.app

import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.BasicText
import androidx.compose.foundation.text.BasicTextField
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.runtime.*
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.alpha
import androidx.compose.ui.draw.clip
import androidx.compose.ui.focus.FocusRequester
import androidx.compose.ui.focus.focusRequester
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.*
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.graphics.drawscope.scale
import androidx.compose.ui.graphics.vector.PathParser
import androidx.compose.ui.semantics.*
import androidx.compose.ui.text.AnnotatedString
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.Font
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.TextUnit
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import kotlinx.serialization.json.*
import kotlin.math.abs
import kotlin.math.sin

/* Colours, typeface, icons, the rope and the small parts of every screen, all after the design page. */

class Colors(val bg: Color, val surface: Color, val raised: Color, val line: Color, val ink: Color, val soft: Color, val slack: Color, val edge: Color, val bad: Color, val badBg: Color, val mark: Color, val good: Color) {
    val rope = Color(0xFFFFB81C); val dark = Color(0xFFA86400); val onRope = Color(0xFF1D1400)
    fun named(k: String) = when (k) { "bg" -> bg; "surface" -> surface; "raised" -> raised; "line" -> line; "ink" -> ink; "soft" -> soft; "slack" -> slack; "rope" -> rope; "rope-dark" -> dark; "on-rope" -> onRope; "bad" -> bad; else -> Color.Transparent }
}
val Dark = Colors(Color(0xFF0E1C21), Color(0xFF16282E), Color(0xFF1F353C), Color(0xFF35505A), Color(0xFFEEF4F2), Color(0xFFA9BCBE), Color(0xFF7D959B), Color(0xFF0E1C21), Color(0xFFFF8C70), Color(0xFF3A211C), Color(0xFFFFB81C), Color(0xFF7FD79A))
val Light = Colors(Color(0xFFE7EDEC), Color(0xFFFFFFFF), Color(0xFFEDF2F1), Color(0xFFC0CFCF), Color(0xFF10242B), Color(0xFF4A6067), Color(0xFF7A9097), Color(0xFF6B4200), Color(0xFFA8340F), Color(0xFFFBE6DE), Color(0xFFA86400), Color(0xFF1F7A43))
val LocalColors = staticCompositionLocalOf { Dark }
val C: Colors @Composable @ReadOnlyComposable get() = LocalColors.current

private val assets get() = Link.app.assets
val body by lazy { FontFamily(Font("fonts/Barlow-Medium.ttf", assets, FontWeight.Medium), Font("fonts/Barlow-SemiBold.ttf", assets, FontWeight.SemiBold)) }
private val head by lazy { FontFamily(Font("fonts/BarlowSemiCondensed-Bold.ttf", assets, FontWeight.Bold)) }

private class Shape(val path: Path, val fill: String, val stroke: String, val width: Float)
private val shapes by lazy { Json.parseToJsonElement(assets.open("shapes.json").use { it.readBytes().decodeToString() }).jsonObject }
private fun path(d: String) = PathParser().parsePathString(d).toPath()
private val icons by lazy { shapes["icons"]!!.jsonObject.mapValues { path(it.value.jsonPrimitive.content) } }
private val pictures by lazy { shapes["pictures"]!!.jsonObject.mapValues { (_, l) -> l.jsonArray.map { it.jsonObject }.map { p -> Shape(path(p["d"]!!.jsonPrimitive.content), p["fill"]!!.jsonPrimitive.content, p["stroke"]!!.jsonPrimitive.content, p["width"]!!.jsonPrimitive.float) } } }
val KINDS = listOf("phone", "tower", "handheld", "laptop", "tv")
fun pictureOf(pic: String, kind: String) = pic.takeIf { it in KINDS } ?: when (kind) { "pc" -> "tower"; "deck" -> "handheld"; else -> "phone" }

// ---- words ----

@Composable fun T(s: String, m: Modifier = Modifier, size: TextUnit = 16.sp, color: Color = C.ink, bold: Boolean = false, center: Boolean = false, lines: Int = Int.MAX_VALUE) =
    BasicText(s, m, TextStyle(color, size, if (bold) FontWeight.SemiBold else FontWeight.Medium, fontFamily = body, textAlign = if (center) TextAlign.Center else TextAlign.Start, lineHeight = size * 1.3), maxLines = lines, overflow = TextOverflow.Ellipsis)
@Composable fun H(s: String, m: Modifier = Modifier, size: TextUnit = 21.sp, color: Color = C.ink, center: Boolean = false, lines: Int = Int.MAX_VALUE) =
    BasicText(s, m.semantics { heading() }, TextStyle(color, size, FontWeight.Bold, fontFamily = head, textAlign = if (center) TextAlign.Center else TextAlign.Start, lineHeight = size * 1.15), maxLines = lines, overflow = TextOverflow.Ellipsis)
@Composable fun Soft(s: String, m: Modifier = Modifier, center: Boolean = false, lines: Int = Int.MAX_VALUE) = T(s, m, 15.sp, C.soft, center = center, lines = lines)

// ---- drawings ----

@Composable fun Icon(name: String, size: Dp = 24.dp, color: Color = C.ink) = Canvas(Modifier.size(size)) {
    scale(this.size.width / 24, Offset.Zero) { drawPath(icons.getValue(name), color, style = Stroke(2f, cap = StrokeCap.Round, join = StrokeJoin.Round)) }
}
@Composable fun Picture(kind: String, big: Boolean = false, m: Modifier = Modifier) {
    val c = C; val s = if (big) 74.dp else 56.dp
    Box(m.size(s).background(c.raised, RoundedCornerShape(if (big) 18.dp else 14.dp)), Alignment.Center) {
        Canvas(Modifier.size(if (big) 50.dp else 40.dp)) { scale(size.width / 48, Offset.Zero) {
            pictures[kind].orEmpty().forEach { p ->
                if (p.fill.isNotEmpty()) drawPath(p.path, c.named(p.fill))
                if (p.stroke.isNotEmpty()) drawPath(p.path, c.named(p.stroke), style = Stroke(p.width, cap = StrokeCap.Round, join = StrokeJoin.Round))
            }
        } }
    }
}

/** Tight when connected, slack when not; a parcel runs along it while a file is on its way. */
@Composable fun Rope(state: String, parcel: Float?, m: Modifier = Modifier) {
    val c = C; val goal = if (state == "on") .04f else if (state == "trying") .5f else 1f
    var sag by remember { mutableFloatStateOf(goal) }
    LaunchedEffect(state) {
        var v = 0f; var last = 0L
        while (true) {
            val t = withFrameNanos { it }; val dt = minOf(.03f, if (last == 0L) .016f else (t - last) / 1e9f); last = t
            val g = if (state == "trying") .45f + .25f * sin(t / 1e9f * 6) else goal
            v += ((g - sag) * 190 - v * 13) * dt; sag += v * dt
            if (state != "trying" && abs(v) < .002f && abs(g - sag) < .002f) { sag = g; break }
        }
    }
    Canvas(m.fillMaxWidth().height(70.dp)) {
        val k = density; val w = size.width; val y0 = 10 * k; val y1 = y0 + sag * (size.height - 18 * k) * 1.9f
        val p = Path().apply { moveTo(6 * k, y0); quadraticTo(w / 2, y1, w - 6 * k, y0) }; val on = state != "off"
        drawPath(p, c.edge, style = Stroke(12 * k, cap = StrokeCap.Round)); drawPath(p, if (on) c.rope else c.slack, style = Stroke(9 * k, cap = StrokeCap.Round))
        drawPath(p, if (on) c.dark else c.bg, style = Stroke(9 * k, pathEffect = PathEffect.dashPathEffect(floatArrayOf(2.5f * k, 8 * k))))
        for (x in listOf(8 * k, w - 8 * k)) { drawCircle(c.edge, 9 * k, Offset(x, y0)); drawCircle(if (on) c.rope else c.slack, 7.5f * k, Offset(x, y0)) }
        if (parcel != null && on) {
            val f = parcel.coerceIn(0f, 1f); val x = 6 * k + (w - 12 * k) * f; val y = (1 - f) * (1 - f) * y0 + 2 * f * (1 - f) * y1 + f * f * y0
            drawRoundRect(c.bg, Offset(x - 11 * k, y - 11 * k), Size(22 * k, 22 * k), androidx.compose.ui.geometry.CornerRadius(4 * k)); drawRoundRect(c.ink, Offset(x - 9 * k, y - 9 * k), Size(18 * k, 18 * k), androidx.compose.ui.geometry.CornerRadius(3 * k))
        }
    }
}

// ---- parts ----

private val round = RoundedCornerShape(12.dp)
/** kind: "go" (the one thing to do here), "line" (quiet), "" (usual). Never lower than 52 dp. */
@Composable fun Btn(label: String, m: Modifier = Modifier, icon: String? = null, kind: String = "", on: Boolean = true, high: Dp = 52.dp, back: Color? = null, press: () -> Unit) {
    val c = C; val fg = if (kind == "go") c.onRope else c.ink
    Row(m.heightIn(min = high).alpha(if (on) 1f else .45f).clip(round).background(back ?: when (kind) { "go" -> c.rope; "line" -> Color.Transparent; else -> c.raised })
        .then(if (kind == "line") Modifier.border(1.5.dp, c.line, round) else Modifier).clickable(on, role = Role.Button, onClick = press).padding(horizontal = 16.dp, vertical = 8.dp),
        Arrangement.spacedBy(10.dp, Alignment.CenterHorizontally), Alignment.CenterVertically) {
        if (icon != null) Icon(icon, color = fg)
        T(label, Modifier.weight(1f, false), if (high > 60.dp) 18.sp else 16.sp, fg, bold = true, center = icon == null)
    }
}
@Composable fun Big(label: String, sub: String, icon: String, on: Boolean = true, press: () -> Unit) {
    val c = C
    Row(Modifier.fillMaxWidth().heightIn(min = 112.dp).alpha(if (on) 1f else .8f).clip(RoundedCornerShape(20.dp)).background(c.rope).clickable(on, role = Role.Button, onClick = press).padding(24.dp, 16.dp), Arrangement.spacedBy(20.dp), Alignment.CenterVertically) {
        Icon(icon, 40.dp, c.onRope); Column { H(label, size = 29.sp, color = c.onRope); T(sub, color = c.onRope) }
    }
}
@Composable fun IconBtn(icon: String, label: String, m: Modifier = Modifier, press: () -> Unit) =
    Box(m.size(52.dp).clip(round).clickable(role = Role.Button, onClick = press).semantics { contentDescription = label }, Alignment.Center) { Icon(icon) }
@Composable fun Card(m: Modifier = Modifier, back: Color = C.surface, pad: PaddingValues = PaddingValues(16.dp), gap: Dp = 10.dp, inside: @Composable ColumnScope.() -> Unit) =
    Column(m.fillMaxWidth().clip(RoundedCornerShape(16.dp)).background(back).padding(pad), Arrangement.spacedBy(gap), content = inside)
@Composable fun Line() = Box(Modifier.fillMaxWidth().height(1.dp).background(C.line))
@Composable fun SwitchRow(title: String, sub: String?, on: Boolean, flip: (Boolean) -> Unit) {
    val c = C
    Row(Modifier.fillMaxWidth().heightIn(min = 64.dp).clickable(role = Role.Switch) { flip(!on) }.semantics { toggleableState = androidx.compose.ui.state.ToggleableState(on) }.padding(vertical = 8.dp), Arrangement.spacedBy(14.dp), Alignment.CenterVertically) {
        Column(Modifier.weight(1f)) { T(title, bold = true); if (sub != null) Soft(sub) }
        Box(Modifier.size(64.dp, 36.dp).clip(CircleShape).background(if (on) c.rope else c.raised).then(if (on) Modifier else Modifier.border(2.dp, c.slack, CircleShape)).padding(6.dp), if (on) Alignment.CenterEnd else Alignment.CenterStart) {
            Box(Modifier.size(24.dp).background(if (on) c.onRope else c.slack, CircleShape)) }
    }
}
@Composable fun Choice(title: String, sub: String?, on: Boolean, press: () -> Unit) {
    val c = C; val s = RoundedCornerShape(14.dp)
    Row(Modifier.fillMaxWidth().heightIn(min = 72.dp).clip(s).background(c.surface).then(if (on) Modifier.border(2.5.dp, c.rope, s) else Modifier).clickable(role = Role.RadioButton, onClick = press).semantics { selected = on }.padding(16.dp, 10.dp), Arrangement.spacedBy(14.dp), Alignment.CenterVertically) {
        Box(Modifier.size(25.dp).border(if (on) 7.dp else 2.dp, if (on) c.rope else c.slack, CircleShape)); Column { T(title, size = 18.sp, bold = true); if (sub != null) Soft(sub) }
    }
}
@Composable fun Segment(all: List<Pair<String, String>>, now: String, pick: (String) -> Unit) {
    val c = C
    Row(Modifier.fillMaxWidth().clip(RoundedCornerShape(13.dp)).background(c.surface).padding(4.dp)) { all.forEach { (k, l) ->
        Box(Modifier.weight(1f).heightIn(min = 50.dp).clip(RoundedCornerShape(10.dp)).background(if (k == now) c.ink else Color.Transparent).clickable(role = Role.Tab) { pick(k) }.semantics { selected = k == now }.padding(5.dp, 6.dp), Alignment.Center) { BasicText(l, style = TextStyle(if (k == now) c.bg else c.soft, fontWeight = FontWeight.SemiBold, fontFamily = body, textAlign = TextAlign.Center), maxLines = 1, overflow = TextOverflow.Ellipsis,
            autoSize = androidx.compose.foundation.text.TextAutoSize.StepBased(6.5.sp, 16.sp, .5.sp)) /* the whole word, also with Android's largest text */ } } }
}
@Composable fun Place(words: String, before: String = "") = Row(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalAlignment = Alignment.CenterVertically) { Icon("files", 20.dp, C.mark); T(before + words.replace("/", " / "), bold = true, lines = 2) }
@Composable fun Step(n: Int, strong: String, rest: String) = Row(horizontalArrangement = Arrangement.spacedBy(12.dp)) {
    Box(Modifier.size(with(LocalDensity.current) { maxOf(28.dp, 24.sp.toDp()) }).border(2.dp, C.ink, CircleShape), Alignment.Center) { H("$n", size = 16.sp) }
    Column { T(strong, bold = true); if (rest.isNotEmpty()) T(rest) }
}
@Composable fun Bar(f: Float, m: Modifier = Modifier) { val c = C; Canvas(m.fillMaxWidth().height(8.dp)) { val r = androidx.compose.ui.geometry.CornerRadius(4.dp.toPx()); drawRoundRect(c.raised, cornerRadius = r); drawRoundRect(c.rope, size = Size(size.width * f.coerceIn(0f, 1f), size.height), cornerRadius = r) } }
@Composable fun Field(value: String, m: Modifier = Modifier, focus: Boolean = true, change: (String) -> Unit, done: () -> Unit) {
    val c = C; val f = remember { FocusRequester() }
    BasicTextField(value, { change(it.take(24)) }, m.fillMaxWidth().focusRequester(f).semantics { contentDescription = "Name" }, textStyle = TextStyle(c.ink, 18.sp, FontWeight.Medium, fontFamily = body), singleLine = true, cursorBrush = SolidColor(c.rope),
        keyboardOptions = KeyboardOptions(imeAction = ImeAction.Done), keyboardActions = KeyboardActions { done() }) { inner -> Box(Modifier.heightIn(min = 52.dp).border(1.5.dp, c.slack, RoundedCornerShape(11.dp)).padding(14.dp, 8.dp), Alignment.CenterStart) { inner() } }
    if (focus) LaunchedEffect(Unit) { f.requestFocus() }
}
