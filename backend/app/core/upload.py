"""Image upload validation and sanitisation (CLAUDE.md §3.4).

The upload endpoint is our largest external attack surface. Every file arriving
here is treated as hostile, and the order below matters:

  1. **Size first**, before anything reads the bytes into an image. A 2 GB file
     must be refused without decoding it.
  2. **Magic bytes, not the extension or Content-Type** — both are chosen by the
     caller. A `.jpg` that is actually an HTML page is a stored-XSS vector; a
     polyglot file is worse.
  3. **Dimensions before full decode.** A 100x100 PNG can expand to 30 GB of
     pixels; `Image.MAX_IMAGE_PIXELS` and an explicit dimension check stop that
     before memory is committed.
  4. **Re-encode.** Decoding and writing a fresh image discards embedded
     payloads, appended archives and malformed structures in one step. The bytes
     we keep are ours, not the caller's.
  5. **Strip EXIF.** Phone photos carry GPS coordinates — the location of
     someone's home or the pharmacy they use. We have no use for it and holding
     it is a DPDP liability (§3.9). Re-encoding from raw pixel data drops every
     metadata block rather than deleting known keys.

Filenames are generated server-side as UUIDs; a client-supplied name never
touches a path (§3.4 — path traversal).
"""

import io
import logging
import uuid
from dataclasses import dataclass

from PIL import Image, UnidentifiedImageError

from app.config import settings

logger = logging.getLogger("aushadhcheck.upload")

# libmagic is a NATIVE library that python-magic only binds to. It is absent on
# a stock Windows install, where the import fails outright with "failed to find
# libmagic". Pillow's own header sniffing covers the same ground for images —
# it reads the file signature, never the extension or Content-Type — so treat
# libmagic as an optional cross-check rather than a hard requirement.
try:
    import magic as _libmagic
except (ImportError, OSError):  # OSError: installed, but the .so/.dll is missing
    _libmagic = None

# Refuse absurd pixel counts before a full decode. Pillow warns above half this
# and raises above the limit itself.
Image.MAX_IMAGE_PIXELS = settings.UPLOAD_MAX_IMAGE_PIXELS

# MIME types we accept, keyed by what libmagic reports — not by what the client
# claims. HEIC is included because iPhones default to it.
ALLOWED_MIME = {
    "image/jpeg": "JPEG",
    "image/png": "PNG",
    "image/webp": "WEBP",
    "image/heic": "HEIF",
    "image/heif": "HEIF",
}


class UploadRejectedError(Exception):
    """An upload failed validation. The message is safe to show a user."""

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


@dataclass
class SanitisedImage:
    """A re-encoded, metadata-free image ready to leave the process."""

    # Server-generated. A client filename is never used in a path.
    filename: str
    content: bytes
    content_type: str
    width: int
    height: int

    @property
    def size_bytes(self) -> int:
        return len(self.content)


# Pillow's format names for the types we accept, used when libmagic is absent.
_PILLOW_FORMAT_MIME = {
    "JPEG": "image/jpeg",
    "PNG": "image/png",
    "WEBP": "image/webp",
    "HEIF": "image/heic",
    "HEIC": "image/heic",
}


def _detect_mime(raw: bytes) -> str:
    """Identify the file from its leading bytes — never its name or declared type.

    Prefers libmagic where it is installed; otherwise falls back to Pillow,
    which also decides from the file signature. Both are magic-byte checks, so
    §3.4 holds either way: a `.jpg` that is really HTML is rejected because the
    bytes say so.
    """
    if _libmagic is not None:
        try:
            return _libmagic.from_buffer(raw[:2048], mime=True)
        except Exception:
            logger.debug("libmagic sniff failed; falling back to Pillow")

    try:
        with Image.open(io.BytesIO(raw)) as probe:
            return _PILLOW_FORMAT_MIME.get(probe.format or "", "application/octet-stream")
    except Exception:
        # Not an image Pillow can identify — which is the answer we want.
        return "application/octet-stream"


def sanitise_image(raw: bytes, *, max_edge: int = 1600) -> SanitisedImage:
    """Validate and re-encode one uploaded image, or raise `UploadRejected`.

    Returns JPEG bytes with no metadata. `max_edge` downscales oversized photos
    so what we store and forward stays small — the client already downscales,
    but §3.4 is explicit that we never trust that.
    """
    if not raw:
        raise UploadRejectedError("That file is empty.")

    # 1. Size, before any decoding.
    if len(raw) > settings.UPLOAD_MAX_BYTES:
        limit_mb = settings.UPLOAD_MAX_BYTES // (1024 * 1024)
        raise UploadRejectedError(f"That image is larger than {limit_mb} MB.")

    # 2. Magic bytes. The extension and Content-Type are attacker-controlled.
    mime = _detect_mime(raw)
    if mime not in ALLOWED_MIME:
        raise UploadRejectedError("That file type isn't supported. Use JPEG, PNG, WebP or HEIC.")

    # 3. Dimensions before a full decode — decompression-bomb guard.
    try:
        with Image.open(io.BytesIO(raw)) as probe:
            width, height = probe.size
            if width > settings.UPLOAD_MAX_DIMENSION or height > settings.UPLOAD_MAX_DIMENSION:
                raise UploadRejectedError(
                    f"That image is too large ({width}x{height}). "
                    f"Maximum {settings.UPLOAD_MAX_DIMENSION} pixels on a side."
                )
            if width * height > settings.UPLOAD_MAX_IMAGE_PIXELS:
                raise UploadRejectedError("That image has too many pixels to process safely.")
    except UploadRejectedError:
        raise
    except Image.DecompressionBombError as exc:
        # Its own class, derived straight from Exception — not OSError or
        # ValueError — so it used to escape as a 500. Raised by Image.open itself
        # past 2 x MAX_IMAGE_PIXELS, before any pixel is decoded.
        raise UploadRejectedError("That image has too many pixels to process safely.") from exc
    except (UnidentifiedImageError, OSError, ValueError) as exc:
        raise UploadRejectedError("That image could not be read. Try another photo.") from exc

    # 4 & 5. Re-encode from decoded pixels. Nothing from the original file
    # survives: no EXIF, no GPS, no appended payload, no ICC profile.
    try:
        with Image.open(io.BytesIO(raw)) as source:
            source.load()
            # Flatten alpha onto white; JPEG has no alpha channel.
            if source.mode in {"RGBA", "LA", "P"}:
                rgba = source.convert("RGBA")
                canvas = Image.new("RGB", rgba.size, (255, 255, 255))
                canvas.paste(rgba, mask=rgba.split()[-1])
                clean = canvas
            else:
                clean = source.convert("RGB")

            clean.thumbnail((max_edge, max_edge), Image.Resampling.LANCZOS)

            buffer = io.BytesIO()
            # `exif=b""` is belt and braces — constructing from pixels already
            # drops metadata, but this makes the intent explicit.
            clean.save(buffer, format="JPEG", quality=85, optimize=True, exif=b"")
            out_width, out_height = clean.size
    except UploadRejectedError:
        raise
    except (UnidentifiedImageError, OSError, ValueError) as exc:
        raise UploadRejectedError("That image could not be processed. Try another photo.") from exc

    return SanitisedImage(
        # Server-generated name. A client-supplied one never reaches a path.
        filename=f"{uuid.uuid4().hex}.jpg",
        content=buffer.getvalue(),
        content_type="image/jpeg",
        width=out_width,
        height=out_height,
    )
