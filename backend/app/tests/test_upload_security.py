"""Image upload hardening (CLAUDE.md §3.4).

"The upload endpoint is our largest external attack surface. Assume every
uploaded file is hostile."

The EXIF test is the one that matters most for privacy: phone photos carry GPS
coordinates of someone's home or the pharmacy they use, and storing that is a
DPDP liability (§3.9).
"""

import io

import pytest
from httpx import AsyncClient
from PIL import Image

from app.core.upload import UploadRejectedError, sanitise_image


def _png(width: int = 64, height: int = 64) -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", (width, height), (200, 30, 30)).save(buffer, format="PNG")
    return buffer.getvalue()


# EXIF tag numbers, so the test needs no extra dependency.
_TAG_MAKE = 0x010F
_TAG_MODEL = 0x0110
_TAG_GPS_IFD = 0x8825
_GPS_LAT_REF, _GPS_LAT = 1, 2
_GPS_LON_REF, _GPS_LON = 3, 4


def _jpeg_with_gps() -> bytes:
    """A JPEG carrying GPS EXIF, the way a phone photo does."""
    exif = Image.Exif()
    exif[_TAG_MAKE] = "TestPhone"
    exif[_TAG_MODEL] = "Model X"
    gps = exif.get_ifd(_TAG_GPS_IFD)
    # Pune, roughly — a real coordinate, which is the point.
    gps[_GPS_LAT_REF] = "N"
    gps[_GPS_LAT] = (18.0, 31.0, 0.0)
    gps[_GPS_LON_REF] = "E"
    gps[_GPS_LON] = (73.0, 52.0, 0.0)

    buffer = io.BytesIO()
    Image.new("RGB", (64, 64), (10, 120, 90)).save(buffer, format="JPEG", exif=exif)
    return buffer.getvalue()


# --------------------------------------------------------------------------
# Sanitisation
# --------------------------------------------------------------------------


def test_gps_and_all_other_exif_is_stripped():
    """A phone photo's location must not survive upload (§3.4, §3.9)."""
    original = _jpeg_with_gps()

    # Precondition: the fixture really does carry GPS. Without this the test
    # could pass against an image that never had any.
    with Image.open(io.BytesIO(original)) as before_img:
        before = before_img.getexif()
        assert before.get(_TAG_MAKE) == "TestPhone", "fixture lost its EXIF"
        assert before.get_ifd(_TAG_GPS_IFD), "fixture carries no GPS — proves nothing"

    clean = sanitise_image(original)

    with Image.open(io.BytesIO(clean.content)) as after_img:
        after = after_img.getexif()
        assert not after.get_ifd(_TAG_GPS_IFD), "GPS coordinates survived the upload"
        assert after.get(_TAG_MAKE) is None, "camera make survived the upload"
        assert after.get(_TAG_MODEL) is None, "camera model survived the upload"


def test_rejects_by_magic_bytes_not_extension():
    """Content-Type and filename are attacker-controlled; the bytes are not."""
    html = b"<!doctype html><script>alert(1)</script>" + b"x" * 200
    with pytest.raises(UploadRejectedError):
        sanitise_image(html)

    # A PDF is a file we do not want, whatever it is called.
    with pytest.raises(UploadRejectedError):
        sanitise_image(b"%PDF-1.7\n" + b"0" * 500)


def test_rejects_oversized_payload_before_decoding():
    """Size is checked first so a huge file is never decoded."""
    from app.config import settings

    too_big = b"\xff\xd8\xff\xe0" + b"0" * (settings.UPLOAD_MAX_BYTES + 1)
    with pytest.raises(UploadRejectedError, match="larger than"):
        sanitise_image(too_big)


def test_rejects_absurd_dimensions():
    """Decompression-bomb guard: a small file can decode to enormous pixels."""
    from app.config import settings

    oversized = settings.UPLOAD_MAX_DIMENSION + 10
    # A flat image compresses tiny but decodes huge.
    buffer = io.BytesIO()
    Image.new("RGB", (oversized, 10), (0, 0, 0)).save(buffer, format="PNG")

    with pytest.raises(UploadRejectedError):
        sanitise_image(buffer.getvalue())


def test_rejects_empty_file():
    with pytest.raises(UploadRejectedError):
        sanitise_image(b"")


def test_output_is_reencoded_jpeg_with_a_server_generated_name():
    """The bytes we keep are ours, and the filename never comes from the client."""
    clean = sanitise_image(_png())

    assert clean.content_type == "image/jpeg"
    assert clean.content[:2] == b"\xff\xd8", "output is not JPEG"
    assert clean.filename.endswith(".jpg")
    # A UUID hex stem — no path separators, no client-supplied text.
    stem = clean.filename.removesuffix(".jpg")
    assert len(stem) == 32 and all(c in "0123456789abcdef" for c in stem)
    assert "/" not in clean.filename and "\\" not in clean.filename


def test_large_photos_are_downscaled():
    """We never trust the client's downscale (§3.4)."""
    clean = sanitise_image(_png(3000, 2000), max_edge=1600)
    assert max(clean.width, clean.height) <= 1600


# --------------------------------------------------------------------------
# Endpoint
# --------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_endpoint_rejects_a_non_image(client: AsyncClient):
    """A disguised file is refused with a usable message, not a 500."""
    response = await client.post(
        "/scan/image",
        files={"images": ("strip.jpg", b"<html>not an image</html>", "image/jpeg")},
    )
    assert response.status_code == 422
    assert "supported" in response.json()["detail"].lower()


@pytest.mark.asyncio
async def test_endpoint_rejects_more_than_two_photos(client: AsyncClient):
    """Front and back — no more (contract §5)."""
    files = [("images", (f"s{i}.png", _png(), "image/png")) for i in range(3)]
    response = await client.post("/scan/image", files=files)
    assert response.status_code == 422


@pytest.mark.asyncio
async def test_endpoint_reports_503_when_the_reader_is_down(client: AsyncClient):
    """A valid image with no ML service is 503, not 500.

    The request was fine; the reader is not available. The UI can then offer
    manual entry rather than showing a generic failure.
    """
    response = await client.post(
        "/scan/image", files={"images": ("strip.png", _png(), "image/png")}
    )
    # 503 when ml-service is absent, 200 when it happens to be running.
    assert response.status_code in {200, 503}
    if response.status_code == 503:
        assert "unavailable" in response.json()["detail"].lower()


@pytest.mark.asyncio
async def test_endpoint_never_verifies(client: AsyncClient):
    """Invariant I4: this endpoint must not return a verdict.

    Verification happens only against user-confirmed text, so a `verdict` key
    here would mean we had checked machine-read output against the registry.
    """
    response = await client.post(
        "/scan/image", files={"images": ("strip.png", _png(), "image/png")}
    )
    body = response.text.lower()
    for banned in (
        '"verdict"',
        '"recalled"',
        '"no_alert_on_record"',
        '"not_in_registry"',
    ):
        assert (
            banned not in body
        ), f"{banned} must never appear in a /scan/image response"
