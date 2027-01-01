// SPDX-License-Identifier: GPL-3.0-or-later
package io.github.killroy2nd.pcinterlink.app

import android.graphics.Bitmap
import android.graphics.Canvas
import androidx.activity.compose.setContent
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.*
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.semantics.SemanticsActions
import androidx.compose.ui.semantics.SemanticsProperties
import androidx.compose.ui.test.*
import androidx.compose.ui.test.junit4.createAndroidComposeRule
import androidx.compose.ui.text.TextLayoutResult
import androidx.compose.ui.unit.dp
import org.junit.Assert.*
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config as With
import org.robolectric.annotation.GraphicsMode
import org.robolectric.shadows.ShadowLooper
import java.io.File

/** The guided setup on a small phone (360 x 640 dp), as it is and with Android's largest text: everything readable and reachable. */
@RunWith(RobolectricTestRunner::class) @GraphicsMode(GraphicsMode.Mode.NATIVE) @With(sdk = [36], application = TestApp::class, shadows = [PretendModem::class])
class SmallTest {
    @get:Rule val r = createAndroidComposeRule<MainActivity>()
    private val out = File(System.getProperty("pictures")!!).apply { mkdirs() }
    private fun settle() { repeat(3) { ShadowLooper.idleMainLooper(); r.mainClock.advanceTimeBy(600); ShadowLooper.idleMainLooper() } }
    private fun shot(n: String) { val v = r.activity.window.decorView; val b = Bitmap.createBitmap(v.width, v.height, Bitmap.Config.ARGB_8888); v.draw(Canvas(b)); File(out, "$n.png").outputStream().use { b.compress(Bitmap.CompressFormat.PNG, 100, it) } }

    /** The remote: two things beside each other that must not look like one. */
    private fun remote(size: String) {
        val p = io.github.killroy2nd.pcinterlink.Peer("f".repeat(64), "Workbench", "pc"); val s = io.github.killroy2nd.pcinterlink.State(name = "Pocket", peers = listOf(p))
        fun v(vararg x: Pair<String, Any?>) = io.github.killroy2nd.pcinterlink.msg("x", *x)
        Far.media[p.fp] = v("vol" to 60); Far.light[p.fp] = v("pct" to 70, "night" to "dim")
        // the title and the row at the bottom take about as much as this
        r.runOnUiThread { Link.keep("remote", "pad"); r.activity.setContent { CompositionLocalProvider(LocalColors provides Dark) { Column(Modifier.fillMaxSize().background(C.bg).safeDrawingPadding()) { Spacer(Modifier.height(76.dp)); RemoteBody(s, p, Modifier.weight(1f), true, true, true, { }) { }; Spacer(Modifier.height(76.dp)) } } } }
        for (i in 0..1) { if (i == 1) r.onNodeWithContentDescription("Brightness").performSemanticsAction(SemanticsActions.OnClick); settle(); shot("61-$size-$i")
            val m = r.onNodeWithContentDescription("Mute").fetchSemanticsNode().boundsInRoot; val l = r.onNodeWithContentDescription("Volume of Workbench").fetchSemanticsNode().boundsInRoot; val b = r.onNodeWithContentDescription("Brightness").fetchSemanticsNode().boundsInRoot; val d = r.density.density
            assertTrue("$b beside $l", (b.left >= l.right + 16 * d || b.top >= l.bottom + 8 * d) && b.right <= r.activity.resources.configuration.screenWidthDp * d && b.height >= 48 * d && m.width >= 48 * d && l.width > 110 * d)
            val words = mutableListOf<TextLayoutResult>(); r.onNodeWithText("Brightness", useUnmergedTree = true).let { if (i == 0) it.performSemanticsAction(SemanticsActions.GetTextLayoutResult) { g -> g(words) } }
            for (w in listOf("Touchpad", "Keys", "Media", "Power")) r.onNodeWithText(w, useUnmergedTree = true).performSemanticsAction(SemanticsActions.GetTextLayoutResult) { g -> g(words) }
            if (i == 0) r.onNodeWithContentDescription("Touchpad").fetchSemanticsNode().boundsInRoot.let { assertTrue("touchpad $it", it.height > 110 * d) }
            assertTrue("the whole word", words.all { it.lineCount == 1 && !it.isLineEllipsized(0) })
        }
        r.onNodeWithContentDescription("Brightness of Workbench").assertExists(); r.onNodeWithText("Dim for the night").assertExists()
    }

    private fun all(size: String) {
        assertEquals(360, r.activity.resources.configuration.screenWidthDp); var page by mutableStateOf("0")
        r.runOnUiThread { r.activity.setContent { CompositionLocalProvider(LocalColors provides Dark) { Box(Modifier.fillMaxSize().background(C.bg).safeDrawingPadding()) { key(page) { page.toIntOrNull()?.let { SetupPage(it) } ?: BlockedPage(page) } } } } }
        val bad = mutableListOf<String>()
        for (p in listOf("0", "1", "2", "3", "4", "notes", "texts")) {
            r.runOnUiThread { page = p }; settle(); shot("60-$size-$p")
            val screen = r.onRoot().fetchSemanticsNode().boundsInRoot
            // the buttons at the bottom: on the screen, at least 48 dp high, nothing of their words cut off
            for (n in listOf("Later", "Open App info", "Try again", "Allow it", "Let it stay awake", "Turn on notifications", "Turn on text messages", "Next", "Done")) for (b in r.onAllNodes(hasText(n) and hasClickAction()).fetchSemanticsNodes(false)) {
                val x = b.boundsInRoot; val d = r.density.density
                if (x.bottom > screen.bottom + 1 || x.left < 0 || x.right > screen.right + 1 || x.height < 48 * d || b.size.height > x.height + 1) bad += "$p: button $n $x in $screen"
            }
            // every word can be brought onto the screen, and none is broken in the middle
            val texts = r.onAllNodes(SemanticsMatcher.keyIsDefined(SemanticsProperties.Text), useUnmergedTree = true)
            for (i in texts.fetchSemanticsNodes().indices) {
                val t = texts.fetchSemanticsNodes()[i].config[SemanticsProperties.Text].joinToString(); val l = mutableListOf<TextLayoutResult>()
                texts.fetchSemanticsNodes()[i].config.getOrElseNullable(SemanticsActions.GetTextLayoutResult) { null }?.action?.invoke(l)
                for (x in l) { if (x.multiParagraph.height > x.size.height + 2 || (0 until x.lineCount).any { x.getLineRight(it) - x.getLineLeft(it) > x.size.width + 2 || x.isLineEllipsized(it) }) bad += "$p: cut off: $t"; for (k in 1 until x.lineCount) { val s = x.getLineStart(k); if (s < t.length && t[s - 1].isLetter() && t[s].isLetter()) bad += "$p: broken in a word: $t" } }
            }
            val s = r.onAllNodes(hasScrollAction()); if (s.fetchSemanticsNodes().size != 1) { bad += "$p: not one scrolling part"; continue }
            val range = { s[0].fetchSemanticsNode().config[SemanticsProperties.VerticalScrollAxisRange] }; val more = { r.onAllNodesWithContentDescription("More below").fetchSemanticsNodes(false).isNotEmpty() }
            val room = s[0].fetchSemanticsNode().boundsInRoot.height / r.density.density; if (room < 200) bad += "$p: only $room dp left to read in"
            if (more() != (range().maxValue() > 0)) bad += "$p: arrow ${more()}, to scroll ${range().maxValue()}"
            var n = 0; while (more() && n++ < 30) { r.onNodeWithContentDescription("More below").performSemanticsAction(SemanticsActions.OnClick); settle() }
            if (range().value() < range().maxValue() - 1) bad += "$p: the arrow does not reach the end"
            if (n > 0) shot("60-$size-$p-end")
            println("SMALL $size $p: $n steps down, $room dp to read in")
        }
        assertTrue(bad.joinToString("\n"), bad.isEmpty())
    }
    @Test @With(qualifiers = "w360dp-h640dp-night-320dpi") fun small() = all("small")
    @Test @With(qualifiers = "w360dp-h640dp-night-320dpi", fontScale = 2f) fun large() = all("large")
    @Test @With(qualifiers = "w360dp-h640dp-night-320dpi") fun smallRemote() = remote("small")
    @Test @With(qualifiers = "w360dp-h640dp-night-320dpi", fontScale = 2f) fun largeRemote() = remote("large")
    @Test @With(qualifiers = "w411dp-h891dp-night-420dpi") fun usualRemote() = remote("usual")
}
