"""! @file
@brief Image bytes -> RGBA float pixel buffers sized for a GPU texture. No GUI imports.

Decoding happens on worker threads; the GUI thread only uploads the finished
buffer. The server already turns formats a browser cannot show (JXL, HEIC, RAW)
into JPEG, so Pillow covers what arrives.
"""

import io

import numpy as np
from PIL import Image, ImageOps


def decode(data, max_side=2048):
    """! @brief Encoded image bytes -> an RGBA PIL image no larger than max_side.
    @return the image, or None when the bytes are not an image Pillow reads.
    """
    try:
        im = Image.open(io.BytesIO(data))
        im.seek(0)
        im = ImageOps.exif_transpose(im)
        im = im.convert("RGBA")
    except Exception:
        return None
    if max(im.size) > max_side:
        im.thumbnail((max_side, max_side), Image.LANCZOS)
    return im


def to_texture(im, box=None):
    """! @brief An RGBA image -> (width, height, flat float32 0..1 buffer).
    @param box  (w, h): letterbox the image centred into a transparent box of that
                size, so every gallery tile has the same texture size.
    """
    if box:
        bw, bh = box
        fit = im.copy()
        fit.thumbnail((bw, bh), Image.LANCZOS)
        canvas = Image.new("RGBA", (bw, bh), (0, 0, 0, 0))
        canvas.paste(fit, ((bw - fit.width) // 2, (bh - fit.height) // 2))
        im = canvas
    buf = np.asarray(im, dtype=np.float32).reshape(-1) / 255.0
    return im.width, im.height, buf


def placeholder(w, h, rgba=(0.2, 0.2, 0.24, 1.0)):
    """! @brief A flat tile buffer for an entry without a thumbnail."""
    return w, h, np.tile(np.asarray(rgba, dtype=np.float32), w * h)


def fit_size(w, h, max_w, max_h):
    """! @brief (w, h) scaled to fit inside (max_w, max_h), aspect kept, never enlarged."""
    if w <= 0 or h <= 0:
        return max(1, int(max_w)), max(1, int(max_h))
    s = min(max_w / w, max_h / h, 1.0)
    return max(1, int(w * s)), max(1, int(h * s))