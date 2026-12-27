package de.cybersnip.app

import android.Manifest
import android.content.pm.PackageManager
import android.util.Size
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.camera.core.CameraSelector
import androidx.camera.core.ImageAnalysis
import androidx.camera.core.ImageProxy
import androidx.camera.core.Preview
import androidx.camera.core.resolutionselector.ResolutionSelector
import androidx.camera.core.resolutionselector.ResolutionStrategy
import androidx.camera.lifecycle.ProcessCameraProvider
import androidx.camera.view.PreviewView
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.compose.ui.viewinterop.AndroidView
import androidx.compose.ui.window.Dialog
import androidx.compose.ui.window.DialogProperties
import androidx.core.content.ContextCompat
import androidx.lifecycle.compose.LocalLifecycleOwner
import com.google.zxing.BarcodeFormat
import com.google.zxing.BinaryBitmap
import com.google.zxing.DecodeHintType
import com.google.zxing.NotFoundException
import com.google.zxing.PlanarYUVLuminanceSource
import com.google.zxing.ReaderException
import com.google.zxing.common.HybridBinarizer
import com.google.zxing.qrcode.QRCodeReader
import java.util.concurrent.Executors

/**
 * A certificate file carried by a QR code: a fixed prefix, then the PKCS#12 file in Base45 (RFC 9285).
 * The dashboard shows this code when it issues a certificate. The file stays protected by its password.
 */
object CertificateCode {
    const val PREFIX = "CYBERSNIP-P12:"
    private const val ALPHABET = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ \$%*+-./:"

    /** The certificate file in a scanned text, or null if the text is no cybersnip certificate code. */
    fun file(text: String): ByteArray? {
        if (!text.startsWith(PREFIX)) return null
        val digits = text.substring(PREFIX.length).map { ALPHABET.indexOf(it).also { d -> if (d < 0) return null } }
        if (digits.isEmpty() || digits.size % 3 == 1) return null
        val bytes = ArrayList<Byte>(digits.size / 3 * 2 + 1)
        var i = 0
        while (i + 2 < digits.size) {
            val value = digits[i] + digits[i + 1] * 45 + digits[i + 2] * 2025
            if (value > 0xFFFF) return null
            bytes.add((value shr 8).toByte()); bytes.add((value and 0xFF).toByte())
            i += 3
        }
        if (i < digits.size) {
            val value = digits[i] + digits[i + 1] * 45
            if (value > 0xFF) return null
            bytes.add(value.toByte())
        }
        return bytes.toByteArray()
    }
}

/** Full-screen camera picture; calls [found] with the certificate file of the first fitting code. */
@Composable
fun CertificateScanner(found: (ByteArray) -> Unit, close: () -> Unit) {
    val context = LocalContext.current
    var allowed by remember {
        mutableStateOf(ContextCompat.checkSelfPermission(context, Manifest.permission.CAMERA) == PackageManager.PERMISSION_GRANTED)
    }
    var asked by remember { mutableStateOf(false) }
    var foreign by remember { mutableStateOf(false) }   // a QR code was read, but it is not a certificate code
    val permission = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) { allowed = it; asked = true }
    LaunchedEffect(Unit) { if (!allowed) permission.launch(Manifest.permission.CAMERA) }

    Dialog(onDismissRequest = close, properties = DialogProperties(usePlatformDefaultWidth = false)) {
        Box(Modifier.fillMaxSize().background(Style.Ink)) {
            if (allowed) {
                Camera { text ->
                    val file = CertificateCode.file(text)
                    if (file != null) found(file) else foreign = true
                }
            }
            Column(
                Modifier.align(Alignment.BottomCenter).fillMaxWidth().padding(16.dp),
                horizontalAlignment = Alignment.CenterHorizontally, verticalArrangement = Arrangement.spacedBy(8.dp),
            ) {
                Text(
                    when {
                        !allowed && asked -> "The camera is not allowed for cybersnip. Allow it in the system settings, or import the certificate as a file."
                        foreign -> "This is not a cybersnip certificate code."
                        else -> "Point the camera at the code the dashboard shows after issuing a certificate."
                    },
                    color = if (foreign || (!allowed && asked)) Style.Cut else Style.Text, fontSize = 14.sp, textAlign = TextAlign.Center,
                    modifier = Modifier.background(Style.Ink.copy(alpha = 0.8f), RoundedCornerShape(10.dp)).padding(12.dp),
                )
                TextButton(onClick = close) { Text("Cancel", color = Style.Live) }
            }
        }
    }
}

/** Live camera picture that reports the text of every QR code it reads, on the main thread. */
@Composable
private fun Camera(read: (String) -> Unit) {
    val context = LocalContext.current
    val owner = LocalLifecycleOwner.current
    val worker = remember { Executors.newSingleThreadExecutor() }
    val view = remember { PreviewView(context) }

    DisposableEffect(owner) {
        val providers = ProcessCameraProvider.getInstance(context)
        val main = ContextCompat.getMainExecutor(context)
        providers.addListener({
            val provider = providers.get()
            val preview = Preview.Builder().build().also { it.setSurfaceProvider(view.surfaceProvider) }
            // the code holds a whole file and is dense: analyse a large picture
            val analysis = ImageAnalysis.Builder()
                .setResolutionSelector(
                    ResolutionSelector.Builder().setResolutionStrategy(
                        ResolutionStrategy(Size(1920, 1080), ResolutionStrategy.FALLBACK_RULE_CLOSEST_LOWER_THEN_HIGHER)
                    ).build()
                )
                .setBackpressureStrategy(ImageAnalysis.STRATEGY_KEEP_ONLY_LATEST)
                .build()
            var last = ""
            analysis.setAnalyzer(worker) { image ->
                val text = decode(image)
                image.close()
                if (text != null && text != last) {
                    last = text
                    main.execute { read(text) }
                }
            }
            try {
                provider.unbindAll()
                provider.bindToLifecycle(owner, CameraSelector.DEFAULT_BACK_CAMERA, preview, analysis)
            } catch (_: Exception) {
                // no usable camera: the picture stays dark and the file import remains
            }
        }, main)
        onDispose {
            if (providers.isDone) providers.get().unbindAll()
            worker.shutdown()
        }
    }
    AndroidView(factory = { view }, modifier = Modifier.fillMaxSize())
}

private val hints = mapOf(
    DecodeHintType.POSSIBLE_FORMATS to listOf(BarcodeFormat.QR_CODE),
    DecodeHintType.TRY_HARDER to true,
    DecodeHintType.CHARACTER_SET to "ISO-8859-1",
)

/** Text of a QR code in the brightness plane of a camera picture, or null. */
private fun decode(image: ImageProxy): String? {
    val plane = image.planes[0]
    val width = image.width
    val height = image.height
    val stride = plane.rowStride
    val buffer = plane.buffer
    val luminance = ByteArray(width * height)
    for (row in 0 until height) {
        buffer.position(row * stride)
        buffer.get(luminance, row * width, minOf(width, buffer.remaining()))
    }
    val source = PlanarYUVLuminanceSource(luminance, width, height, 0, 0, width, height, false)
    val reader = QRCodeReader()
    return try {
        reader.decode(BinaryBitmap(HybridBinarizer(source)), hints).text
    } catch (_: NotFoundException) {
        null
    } catch (_: ReaderException) {
        null
    }
}
