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
        DecodeHintType.POSSIBLE_FORMATS to listOf(BarcodeFormat.QR_CODE))

    /** @brief The text of the first QR code in the image at uri, or null. Tries a few
     *  sizes: a 12 MP photo of a monitor reads best scaled down (moire, speed), a small
     *  QR in a wide shot needs more pixels. */
    fun decode(ctx: Context, uri: Uri): String? {
        val b = BitmapFactory.Options().apply { inJustDecodeBounds = true }
        ctx.contentResolver.openInputStream(uri)?.use { BitmapFactory.decodeStream(it, null, b) } ?: return null
        val big = maxOf(b.outWidth, b.outHeight)
        if (big <= 0) return null
        val samples = listOf(1600, 2600, 1000).map { side ->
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

    /** @brief The text of the first QR code in bmp, or null. */
    fun decode(bmp: Bitmap): String? {
        val w = bmp.width; val h = bmp.height
        val px = IntArray(w * h)
        bmp.getPixels(px, 0, w, 0, 0, w, h)
        val src: LuminanceSource = RGBLuminanceSource(w, h, px)
        for (s in listOf(src, src.invert())) {          // dark-mode screens: light code on dark
            for (bin in listOf(HybridBinarizer(s), GlobalHistogramBinarizer(s))) {
                try { return QRCodeReader().decode(BinaryBitmap(bin), HINTS).text } catch (e: Exception) { }
            }
        }
        return null
    }
}