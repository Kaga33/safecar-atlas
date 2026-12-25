"""Isolated killable subprocess worker for Pillow image sanitization & WebP re-encoding (R2-07).

Invoked strictly as: python -I -B -X utf8 workbench_server/_image_worker.py
Binary stdin protocol:  [4-byte big-endian meta_len][UTF-8 JSON meta][raw image bytes]
Binary stdout protocol: [4-byte big-endian resp_len][UTF-8 JSON resp][sanitized webp bytes]
"""
from __future__ import annotations

import io
import json
import struct
import sys
import time

from PIL import Image, ImageOps, UnidentifiedImageError


class _WorkerError(Exception):
    def __init__(self, status: int, code: str, message: str) -> None:
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message


def _write_frame(meta: dict[str, object], payload: bytes = b"") -> None:
    meta_bytes = json.dumps(meta, ensure_ascii=False).encode("utf-8")
    out = sys.stdout.buffer
    out.write(struct.pack(">I", len(meta_bytes)))
    out.write(meta_bytes)
    if payload:
        out.write(payload)
    out.flush()


def _sanitize_core(
    raw_bytes: bytes,
    expected_format: str,
    *,
    max_bytes: int,
    max_pixels: int,
    max_dim: int,
) -> tuple[bytes, int, int]:
    Image.MAX_IMAGE_PIXELS = max_pixels
    try:
        with Image.open(io.BytesIO(raw_bytes)) as probe:
            actual_format = (probe.format or "").upper()
            if actual_format != expected_format:
                raise _WorkerError(400, "INVALID_IMAGE", "Image format mismatch against header")
            n_frames = getattr(probe, "n_frames", 1)
            if n_frames != 1 or getattr(probe, "is_animated", False):
                raise _WorkerError(400, "INVALID_IMAGE", "Animated/multi-frame images are not permitted")
            width, height = probe.size
            if width <= 0 or height <= 0 or width > max_dim or height > max_dim:
                raise _WorkerError(
                    400,
                    "IMAGE_DIMENSIONS_EXCEEDED",
                    f"Image dimensions {width}x{height} exceed {max_dim}x{max_dim} limit",
                )
            if width * height > max_pixels:
                raise _WorkerError(400, "IMAGE_PIXELS_EXCEEDED", "Image pixel count exceeds safety cap")
            probe.verify()
    except _WorkerError:
        raise
    except (Image.DecompressionBombError, Image.DecompressionBombWarning):
        raise _WorkerError(400, "IMAGE_PIXELS_EXCEEDED", "Image decompression bomb rejected") from None
    except (UnidentifiedImageError, OSError, ValueError, SyntaxError):
        raise _WorkerError(400, "INVALID_IMAGE", "Corrupted or invalid image data") from None

    try:
        with Image.open(io.BytesIO(raw_bytes)) as img:
            img.load()
            transposed = ImageOps.exif_transpose(img)
            tw, th = transposed.size
            if tw <= 0 or th <= 0 or tw > max_dim or th > max_dim or tw * th > max_pixels:
                raise _WorkerError(400, "IMAGE_DIMENSIONS_EXCEEDED", "Transposed dimensions exceed limit")
            has_alpha = transposed.mode in ("RGBA", "LA") or (
                transposed.mode == "P" and "transparency" in transposed.info
            )
            target_mode = "RGBA" if has_alpha else "RGB"
            converted = transposed.convert(target_mode)
            clean = Image.frombytes(target_mode, converted.size, converted.tobytes())
            out = io.BytesIO()
            clean.save(out, format="WEBP", quality=85, method=4)
            webp_bytes = out.getvalue()
    except _WorkerError:
        raise
    except (Image.DecompressionBombError, Image.DecompressionBombWarning):
        raise _WorkerError(400, "IMAGE_PIXELS_EXCEEDED", "Image decompression bomb rejected") from None
    except (UnidentifiedImageError, OSError, ValueError):
        raise _WorkerError(400, "INVALID_IMAGE", "Failed to decode and sanitize image") from None

    if len(webp_bytes) > max_bytes:
        raise _WorkerError(400, "IMAGE_TOO_LARGE", "Re-encoded WebP exceeds size limit")

    try:
        with Image.open(io.BytesIO(webp_bytes)) as verify_img:
            verify_img.load()
            if (verify_img.format or "").upper() != "WEBP":
                raise _WorkerError(500, "SANITIZE_VERIFY_FAILED", "Re-encoded output is not WebP")
            if getattr(verify_img, "n_frames", 1) != 1 or getattr(verify_img, "is_animated", False):
                raise _WorkerError(500, "SANITIZE_VERIFY_FAILED", "Re-encoded output is animated")
            vw, vh = verify_img.size
            if vw <= 0 or vh <= 0 or vw > max_dim or vh > max_dim or vw * vh > max_pixels:
                raise _WorkerError(500, "SANITIZE_VERIFY_FAILED", "Re-encoded dimensions out of bounds")
            exif = verify_img.getexif()
            if exif and len(exif) > 0:
                raise _WorkerError(500, "METADATA_STRIP_FAILED", "Residual EXIF metadata detected")
            for forbidden_meta in ("exif", "xmp", "icc_profile", "photoshop", "comment", "dpi"):
                if verify_img.info.get(forbidden_meta):
                    raise _WorkerError(
                        500,
                        "METADATA_STRIP_FAILED",
                        f"Residual metadata field detected: {forbidden_meta}",
                    )
    except _WorkerError:
        raise
    except Exception:
        raise _WorkerError(500, "SANITIZE_VERIFY_FAILED", "Second-pass WebP decode failed") from None

    return webp_bytes, vw, vh


def main() -> int:
    data = sys.stdin.buffer.read()
    if len(data) < 4:
        _write_frame({"ok": False, "status": 400, "code": "INVALID_IMAGE", "message": "Malformed worker input"})
        return 0
    (meta_len,) = struct.unpack(">I", data[:4])
    if meta_len <= 0 or 4 + meta_len > len(data):
        _write_frame({"ok": False, "status": 400, "code": "INVALID_IMAGE", "message": "Malformed worker header"})
        return 0
    try:
        meta = json.loads(data[4 : 4 + meta_len].decode("utf-8"))
        raw_bytes = data[4 + meta_len :]
        delay = float(meta.get("testDelaySeconds") or 0.0)
        if delay > 0:
            time.sleep(delay)
        webp_bytes, width, height = _sanitize_core(
            raw_bytes,
            str(meta["expectedFormat"]),
            max_bytes=int(meta["maxBytes"]),
            max_pixels=int(meta["maxPixels"]),
            max_dim=int(meta["maxDim"]),
        )
        _write_frame({"ok": True, "width": width, "height": height}, webp_bytes)
    except _WorkerError as exc:
        _write_frame({"ok": False, "status": exc.status, "code": exc.code, "message": exc.message})
    except Exception:
        _write_frame({"ok": False, "status": 500, "code": "SANITIZE_VERIFY_FAILED",
                      "message": "Image sanitization failed"})
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
