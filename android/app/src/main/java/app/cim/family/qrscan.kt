package app.cim.family

import android.content.Context
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.net.Uri
import com.google.zxing.BarcodeFormat
import com.google.zxing.BinaryBitmap
import com.google.zxing.DecodeHintType
import com.google.zxing.LuminanceSource
import com.google.zxing.RGBLuminanceSource
import com.google.zxing.common.GlobalHistogramBinarizer
import com.google.zxing.common.HybridBinarizer
import com.google.zxing.qrcode.QRCodeReader

/**
 * @brief Reads a QR code out of a photo: the server shows its pairing code as a QR
 * (Settings -> My devices -> Code for the app) and the phone photographs the screen
 * with the system camera. No camera permission and no camera library: the camera app
 * takes the picture, zxing core (already used here) reads it.
 */
object QrScan {
    private val HINTS = mapOf(
        DecodeHintType.TRY_HARDER to true,
        DecodeHintType.CHARACTER_SET to "UTF-8",
        DecodeHintType.POSSIBLE_FORMATS to listOf(BarcodeFormat.QR_CODE))

    /** Parts of the picture tried after the whole one: the middle (where people aim) at
     *  two sizes, so the rest of the screen, a window or a keyboard in the shot doesn't
     *  throw the finder off. (left, top, width, height) as fractions. */
    private val CROPS = listOf(
        floatArrayOf(0f, 0f, 1f, 1f), floatArrayOf(0.15f, 0.15f, 0.7f, 0.7f),
        floatArrayOf(0.25f, 0.25f, 0.5f, 0.5f), floatArrayOf(0f, 0f, 0.6f, 1f), floatArrayOf(0.4f, 0f, 0.6f, 1f))

    /** @brief The text of the first QR code in the image at uri, or null. Tries a few
     *  sizes: a 12 MP photo of a monitor reads best scaled down (moire, speed), a small
     *  QR in a wide shot needs more pixels. */
    fun decode(ctx: Context, uri: Uri): String? {
        val b = BitmapFactory.Options().apply { inJustDecodeBounds = true }
        ctx.contentResolver.openInputStream(uri)?.use { BitmapFactory.decodeStream(it, null, b) } ?: return null
        val big = maxOf(b.outWidth, b.outHeight)
        if (big <= 0) return null
        val samples = listOf(1600, 2600, 1000, 4000).map { side ->
            var s = 1
            while (big / (s * 2) >= side) s *= 2
            s
        }.distinct()
        for (s in samples) {
            val bmp = ctx.contentResolver.openInputStream(uri)?.use {
                BitmapFactory.decodeStream(it, null, BitmapFactory.Options().apply { inSampleSize = s })
            } ?: continue
            try { decode(bmp)?.let { return it } } finally { bmp.recycle() }
        }
        return null
    }

    /** @brief The text of the first QR code in bmp, or null: the whole picture, then the
     *  CROPS, each as is and inverted (a dark-mode screen), with both binarizers. */
    fun decode(bmp: Bitmap): String? {
        val w = bmp.width; val h = bmp.height
        val px = IntArray(w * h)
        bmp.getPixels(px, 0, w, 0, 0, w, h)
        val full: LuminanceSource = RGBLuminanceSource(w, h, px)
        for (c in CROPS) {
            val cw = (w * c[2]).toInt(); val ch = (h * c[3]).toInt()
            if (cw < 64 || ch < 64) continue
            val src = if (c[2] >= 1f && c[3] >= 1f) full
                      else full.crop((w * c[0]).toInt(), (h * c[1]).toInt(), cw, ch)
            for (s in listOf(src, src.invert())) {
                for (bin in listOf(HybridBinarizer(s), GlobalHistogramBinarizer(s))) {
                    try { return QRCodeReader().decode(BinaryBitmap(bin), HINTS).text } catch (e: Exception) { }
                }
            }
        }
        return null
    }
}