"""! @file
@brief Pictures for songs: a waveform for a song with no cover art, and a song picture
(cover or waveform) scaled to the thumbnail settings. The music module draws them once,
when it indexes a song, and keeps them (books do the same with their covers); this only
runs ffmpeg and the encoder. Reached through the `encoding` service.
"""
from __future__ import annotations

import subprocess

import numpy as np

import media_types as mt
from optional_deps import optional_import

from .settings import thumb_params

cv2, _ = optional_import("cv2")

## @brief A waveform is this many times wider than tall: a run of songs takes little room.
WAVE_RATIO = 4
## @brief Size of the waveform written into a song as its cover art (WAVE_RATIO:1).
WAVE_SIZE = (800, 200)
## @brief Waveform colours (RGB): the accent blue on the tiles' dark grey.
WAVE_FG, WAVE_BG = (0x60, 0xa5, 0xfa), (0x1f, 0x29, 0x37)


def _encode(rgb: np.ndarray, quality: int, fmt: str = "jpeg") -> bytes | None:
    """! @brief An RGB array as JPEG / WebP bytes."""
    bgr = cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR)
    if fmt == "webp":
        ok, buf = cv2.imencode(".webp", bgr, [cv2.IMWRITE_WEBP_QUALITY, int(quality)])
    else:
        ok, buf = cv2.imencode(".jpg", bgr, [cv2.IMWRITE_JPEG_PROGRESSIVE, 1,
                                             cv2.IMWRITE_JPEG_QUALITY, int(quality)])
    return buf.tobytes() if ok else None


def waveform(path: str, size: tuple = WAVE_SIZE) -> bytes | None:
    """! @brief The whole track's waveform as a JPEG (mono peaks, sqrt-scaled so quiet
    passages still show, the accent colour on dark grey), or None (no ffmpeg, no audio)."""
    if cv2 is None or not mt._have("ffmpeg"):
        return None
    w, h = max(16, int(size[0])), max(4, int(size[1]))
    fg = "0x%02x%02x%02x" % WAVE_FG
    cmd = ["ffmpeg", "-loglevel", "error", "-i", path, "-filter_complex",
           f"aformat=channel_layouts=mono,showwavespic=s={w}x{h}:colors={fg}:scale=sqrt",
           "-frames:v", "1", "-f", "image2pipe", "-vcodec", "png", "-"]
    try:
        out = subprocess.run(cmd, capture_output=True, timeout=300).stdout
    except Exception:
        return None
    if not out:
        return None
    bgra = cv2.imdecode(np.frombuffer(out, np.uint8), cv2.IMREAD_UNCHANGED)
    if bgra is None or bgra.ndim != 3:
        return None
    rgb = cv2.cvtColor(bgra[..., :3], cv2.COLOR_BGR2RGB).astype(np.float32)
    a = bgra[..., 3:4].astype(np.float32) / 255.0 if bgra.shape[2] == 4 else 1.0
    rgb = (rgb * a + np.array(WAVE_BG, np.float32) * (1.0 - a)).round().astype(np.uint8)
    return _encode(rgb, 90)


def thumbnail(data: bytes) -> tuple | None:
    """! @brief A song picture (cover art or waveform, any image format) at the
    thumbnail settings (Settings > Media > Thumbnails: long side, quality, format).
    @return (bytes, mimetype, width, height) or None when it does not decode."""
    if cv2 is None or not data:
        return None
    bgr = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)
    if bgr is None:
        return None
    size, quality, fmt = thumb_params()
    h, w = bgr.shape[:2]
    if max(h, w) > size:
        s = size / max(h, w)
        bgr = cv2.resize(bgr, (max(1, round(w * s)), max(1, round(h * s))), interpolation=cv2.INTER_AREA)
    h, w = bgr.shape[:2]
    out = _encode(cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB), quality, fmt)
    if out is None:
        return None
    return out, ("image/webp" if fmt == "webp" else "image/jpeg"), w, h