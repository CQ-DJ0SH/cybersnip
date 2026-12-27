package de.cybersnip.app

import android.Manifest
import android.content.pm.PackageManager
import android.hardware.camera2.CameraCharacteristics
import android.util.Size
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.camera.camera2.interop.Camera2CameraInfo
import androidx.camera.camera2.interop.ExperimentalCamera2Interop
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
import androidx.compose.foundation.layout.Row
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
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.platform.LocalView
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.compose.ui.viewinterop.AndroidView
import androidx.compose.ui.window.Dialog
import androidx.compose.ui.window.DialogProperties
import androidx.core.content.ContextCompat
import androidx.core.view.ViewCompat
import androidx.core.view.WindowInsetsCompat
import androidx.lifecycle.compose.LocalLifecycleOwner
import com.google.zxing.BarcodeFormat
import com.google.zxing.BinaryBitmap
import com.google.zxing.DecodeHintType
import com.google.zxing.PlanarYUVLuminanceSource
import com.google.zxing.ReaderException
import com.google.zxing.common.GlobalHistogramBinarizer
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
    var lens by remember { mutableStateOf(0) }           // which of the back cameras
    var lenses by remember { mutableStateOf(1) }
    var zoomStep by remember { mutableStateOf(0) }       // position in the zoom steps of that camera
    var zoomLabel by remember { mutableStateOf("") }
    val permission = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) { allowed = it; asked = true }
    LaunchedEffect(Unit) { if (!allowed) permission.launch(Manifest.permission.CAMERA) }

    // The dialog window starts below the status bar and reaches under the navigation bar:
    // keep the buttons above both, or they lie outside the visible screen.
    val bars = ViewCompat.getRootWindowInsets(LocalView.current)?.getInsets(WindowInsetsCompat.Type.systemBars())
    val clear = with(LocalDensity.current) { ((bars?.top ?: 0) + (bars?.bottom ?: 0)).toDp() } + 24.dp

    Dialog(onDismissRequest = close, properties = DialogProperties(usePlatformDefaultWidth = false)) {
        Box(Modifier.fillMaxSize().background(Style.Ink)) {
            if (allowed) {
                Camera(lens, zoomStep, report = { count, label -> lenses = count; zoomLabel = label }) { text ->
                    val file = CertificateCode.file(text)
                    if (file != null) found(file) else foreign = true
                }
            }
            Column(
                Modifier.align(Alignment.BottomCenter).fillMaxWidth().padding(start = 16.dp, end = 16.dp, top = 16.dp, bottom = clear),
                horizontalAlignment = Alignment.CenterHorizontally, verticalArrangement = Arrangement.spacedBy(8.dp),
            ) {
                Text(
                    when {
                        !allowed && asked -> "The camera is not allowed for cybersnip. Allow it in the system settings, or import the certificate as a file."
                        foreign -> "This is not a cybersnip certificate code."
                        else -> "Point the camera at the code the dashboard shows after issuing a certificate. If it is not read, try another zoom step or camera."
                    },
                    color = if (foreign || (!allowed && asked)) Style.Cut else Style.Text, fontSize = 14.sp, textAlign = TextAlign.Center,
                    modifier = Modifier.background(Style.Ink.copy(alpha = 0.8f), RoundedCornerShape(10.dp)).padding(12.dp),
                )
                // phones differ in which lens gets a dense code sharp: the main one from a distance,
                // or a wide or macro one close up
                Row(
                    Modifier.background(Style.Ink.copy(alpha = 0.8f), RoundedCornerShape(10.dp)).padding(horizontal = 8.dp),
                    horizontalArrangement = Arrangement.spacedBy(8.dp), verticalAlignment = Alignment.CenterVertically,
                ) {
                    if (allowed && lenses > 1) {
                        TextButton(onClick = { lens = (lens + 1) % lenses; zoomStep = 0 }) {
                            Text("Camera ${lens + 1}/$lenses", color = Style.Live)
                        }
                    }
                    if (allowed && zoomLabel.isNotEmpty()) {
                        TextButton(onClick = { zoomStep += 1 }) { Text("Zoom $zoomLabel", color = Style.Live) }
                    }
                    TextButton(onClick = close) { Text("Cancel", color = Style.Live) }
                }
            }
        }
    }
}

/**
 * Live camera picture that reports the text of every QR code it reads, on the main thread.
 * [lens] chooses among the back cameras, [zoomStep] among the zoom steps of the chosen one;
 * [report] tells how many back cameras there are and which zoom step is set.
 */
@Composable
private fun Camera(lens: Int, zoomStep: Int, report: (Int, String) -> Unit, read: (String) -> Unit) {
    val context = LocalContext.current
    val owner = LocalLifecycleOwner.current
    val worker = remember { Executors.newSingleThreadExecutor() }
    val view = remember { PreviewView(context) }
    var camera by remember { mutableStateOf<androidx.camera.core.Camera?>(null) }
    var count by remember { mutableStateOf(1) }

    DisposableEffect(Unit) { onDispose { worker.shutdown() } }

    DisposableEffect(owner, lens) {
        val providers = ProcessCameraProvider.getInstance(context)
        val main = ContextCompat.getMainExecutor(context)
        providers.addListener({
            val provider = providers.get()
            val options = backCameras(provider)
            count = maxOf(1, options.size)
            val selector = options.getOrNull(lens % count) ?: CameraSelector.DEFAULT_BACK_CAMERA
            val preview = Preview.Builder().build().also { it.setSurfaceProvider(view.surfaceProvider) }
            // the code holds a whole file and is dense: analyse a large picture, larger than the default
            val analysis = ImageAnalysis.Builder()
                .setResolutionSelector(
                    ResolutionSelector.Builder()
                        .setAllowedResolutionMode(ResolutionSelector.PREFER_HIGHER_RESOLUTION_OVER_CAPTURE_RATE)
                        .setResolutionStrategy(
                            ResolutionStrategy(Size(3264, 2448), ResolutionStrategy.FALLBACK_RULE_CLOSEST_LOWER_THEN_HIGHER)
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
                camera = provider.bindToLifecycle(owner, selector, preview, analysis)
            } catch (_: Exception) {
                // no usable camera: the picture stays dark and the file import remains
                camera = null
            }
        }, main)
        onDispose {
            camera = null
            if (providers.isDone) providers.get().unbindAll()
        }
    }

    // Zoom steps of the bound camera: 1x first, then the widest setting, which on phones with several
    // lenses behind one camera is the wide or macro lens, then 2x (sharp from a distance with the main lens).
    LaunchedEffect(camera, zoomStep) {
        val bound = camera ?: return@LaunchedEffect
        val state = bound.cameraInfo.zoomState.value
        val least = state?.minZoomRatio ?: 1f
        val most = state?.maxZoomRatio ?: 1f
        val steps = buildList {
            add(1f)
            if (least < 0.95f) add(least)
            if (most >= 2f) add(2f)
        }
        val ratio = steps[zoomStep % steps.size]
        bound.cameraControl.setZoomRatio(ratio)
        report(count, if (steps.size > 1) String.format(java.util.Locale.US, "%.1f×", ratio) else "")
    }
    AndroidView(factory = { view }, modifier = Modifier.fillMaxSize())
}

/**
 * The back cameras a code can be read with: each camera the system lists, and behind a camera that
 * combines several lenses each single lens too (wide, macro, tele). Phones differ in which of them
 * gets a dense code sharp, so the scan screen lets the user step through them.
 */
@androidx.annotation.OptIn(ExperimentalCamera2Interop::class)
private fun backCameras(provider: ProcessCameraProvider): List<CameraSelector> {
    val result = ArrayList<CameraSelector>()
    val seen = HashSet<String>()   // one entry per lens: phones list the same lens under several cameras
    fun lensOf(info: androidx.camera.core.CameraInfo): String = try {
        val c = Camera2CameraInfo.from(info)
        val focal = c.getCameraCharacteristic(CameraCharacteristics.LENS_INFO_AVAILABLE_FOCAL_LENGTHS)?.firstOrNull()
        val near = c.getCameraCharacteristic(CameraCharacteristics.LENS_INFO_MINIMUM_FOCUS_DISTANCE)
        "$focal/$near"
    } catch (_: Exception) { "?" + result.size }
    for (info in provider.availableCameraInfos.filter { it.lensFacing == CameraSelector.LENS_FACING_BACK }) {
        if (seen.add(lensOf(info))) result.add(info.cameraSelector)
        val lenses = try { info.physicalCameraInfos } catch (_: Exception) { emptySet() }
        for (lens in lenses) {
            try {
                if (!seen.add(lensOf(lens))) continue
                val id = Camera2CameraInfo.from(lens).cameraId
                result.add(CameraSelector.Builder().requireLensFacing(CameraSelector.LENS_FACING_BACK).setPhysicalCameraId(id).build())
            } catch (_: Exception) {
                // a lens that cannot be addressed on its own is reached through its camera's zoom
            }
        }
    }
    return result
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
    // the code is held in the middle: the centre square is enough and quicker to search
    val side = minOf(width, height)
    val source = PlanarYUVLuminanceSource(luminance, width, height, (width - side) / 2, (height - side) / 2, side, side, false)
    val reader = QRCodeReader()
    // two ways of telling dark from light; a screen with glare often suits only one of them
    for (bitmap in listOf(BinaryBitmap(HybridBinarizer(source)), BinaryBitmap(GlobalHistogramBinarizer(source)))) {
        try {
            return reader.decode(bitmap, hints).text
        } catch (_: ReaderException) {
            reader.reset()
        }
    }
    return null
}
