// SPDX-License-Identifier: GPL-3.0-or-later
package io.github.killroy2nd.pcinterlink.app

import android.annotation.SuppressLint
import android.content.Context
import android.graphics.ImageFormat
import android.graphics.SurfaceTexture
import android.hardware.camera2.*
import android.hardware.camera2.params.OutputConfiguration
import android.hardware.camera2.params.SessionConfiguration
import android.media.ImageReader
import android.os.Handler
import android.os.HandlerThread
import android.os.SystemClock
import android.view.Surface
import android.view.TextureView
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.viewinterop.AndroidView
import com.google.zxing.*
import com.google.zxing.common.HybridBinarizer
import io.github.killroy2nd.pcinterlink.Code

private const val W = 1280; private const val H_ = 720

/** Reads the code from the PC's screen. Pictures stay in memory for a moment and go nowhere. */
@Composable fun Scanner(m: Modifier, found: (Code) -> Unit, trouble: () -> Unit) =
    AndroidView({ c -> Eye(c, found, trouble) }, m, onRelease = { it.close() })

@SuppressLint("ViewConstructor", "MissingPermission") // shown only after the permission was given
private class Eye(c: Context, val found: (Code) -> Unit, val trouble: () -> Unit) : TextureView(c), TextureView.SurfaceTextureListener {
    private val thread = HandlerThread("eye").apply { start() }; private val on = Handler(thread.looper)
    private val pictures = ImageReader.newInstance(W, H_, ImageFormat.YUV_420_888, 2)
    private val reader = MultiFormatReader().apply { setHints(mapOf(DecodeHintType.POSSIBLE_FORMATS to listOf(BarcodeFormat.QR_CODE), DecodeHintType.TRY_HARDER to true, DecodeHintType.ALSO_INVERTED to true)) }
    private var camera: CameraDevice? = null; @Volatile private var over = false; private var told = -6000L; private var bytes = ByteArray(0)

    init { surfaceTextureListener = this; pictures.setOnImageAvailableListener(::look, on) }

    private fun look(r: ImageReader) {
        val i = r.acquireLatestImage() ?: return
        val p: PlanarYUVLuminanceSource
        try {
            val y = i.planes[0]; if (bytes.size < y.buffer.remaining()) bytes = ByteArray(y.buffer.remaining())
            val n = y.buffer.remaining(); y.buffer.get(bytes, 0, n)
            p = PlanarYUVLuminanceSource(bytes, y.rowStride, (n + y.rowStride - 1) / y.rowStride, 0, 0, minOf(i.width, y.rowStride), minOf(i.height, n / y.rowStride), false)
        } finally { i.close() }
        val text = try { reader.decodeWithState(BinaryBitmap(HybridBinarizer(p))).text } catch (_: ReaderException) { return } finally { reader.reset() }
        val code = Code.parse(text)
        if (code == null && Code.newer(text) && !over && SystemClock.elapsedRealtime() - told > 6000) { told = SystemClock.elapsedRealtime(); Link.newerCode() }
        if (code != null && !over) { over = true; post { found(code) } }
    }
    private fun failed() { if (!over) post { trouble() } }

    override fun onSurfaceTextureAvailable(s: SurfaceTexture, w: Int, h: Int) {
        val m = context.getSystemService(CameraManager::class.java)
        try {
            val id = m.cameraIdList.firstOrNull { m.getCameraCharacteristics(it)[CameraCharacteristics.LENS_FACING] == CameraCharacteristics.LENS_FACING_BACK } ?: m.cameraIdList.first()
            s.setDefaultBufferSize(W, H_)
            m.openCamera(id, object : CameraDevice.StateCallback() {
                override fun onOpened(d: CameraDevice) { camera = d; if (over) d.close() else try { film(d, Surface(s)) } catch (_: Exception) { failed() } }
                override fun onDisconnected(d: CameraDevice) { d.close(); failed() }
                override fun onError(d: CameraDevice, e: Int) { d.close(); failed() }
            }, on)
        } catch (_: Exception) { failed() }
    }
    private fun film(d: CameraDevice, screen: Surface) = d.createCaptureSession(SessionConfiguration(SessionConfiguration.SESSION_REGULAR, listOf(OutputConfiguration(screen), OutputConfiguration(pictures.surface)), { on.post(it) }, object : CameraCaptureSession.StateCallback() {
        override fun onConfigured(s: CameraCaptureSession) { try { s.setRepeatingRequest(d.createCaptureRequest(CameraDevice.TEMPLATE_PREVIEW).apply { addTarget(screen); addTarget(pictures.surface); set(CaptureRequest.CONTROL_AF_MODE, CaptureRequest.CONTROL_AF_MODE_CONTINUOUS_PICTURE) }.build(), null, on) } catch (_: Exception) { failed() } }
        override fun onConfigureFailed(s: CameraCaptureSession) = failed()
    }))
    override fun onSurfaceTextureSizeChanged(s: SurfaceTexture, w: Int, h: Int) { }
    override fun onSurfaceTextureUpdated(s: SurfaceTexture) { }
    override fun onSurfaceTextureDestroyed(s: SurfaceTexture) = true
    fun close() { over = true; on.post { camera?.close(); pictures.close(); thread.quitSafely() } }
}
