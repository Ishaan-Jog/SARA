"""Extension 04: field verification and anti-spoofing (deterministic part).

Everything here is explainable arithmetic on the photos themselves:

* sha256 of the uploaded bytes        -> exact reuse of the same file
* 64-bit perceptual hash (DCT pHash)  -> the same picture re-saved, resized or lightly edited
* hashes of sub-regions ("crops")     -> a cropped copy of an earlier photo, or the reverse
* EXIF capture time and GPS           -> taken before the complaint? taken somewhere else?
* sharpness / brightness / size       -> too unclear to judge

None of these prove fraud or a repair. They sort evidence into what matched,
what looks suspicious and what remains uncertain, and anything doubtful goes to
a person. Missing metadata or an unclear image only asks for more evidence.
"""
from __future__ import annotations

import hashlib
import io
import math
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

import numpy as np
from PIL import Image, ImageOps, UnidentifiedImageError
from PIL.ExifTags import IFD

MAX_UPLOAD_BYTES = 8 * 1024 * 1024
# A small file can still decode into a gigantic image (a "decompression bomb").
MAX_PIXELS = 50_000_000      # largest normal phone photo
MAX_SIDE = 12_000            # pixels on the longest side
STORED_MAX_SIDE = 1600
ACCEPTED_FORMATS = {"JPEG", "PNG", "WEBP", "MPO"}
PIL_FORMATS = ("JPEG", "PNG", "WEBP")  # the only decoders Pillow may try (MPO opens via JPEG)
IST = timezone(timedelta(hours=5, minutes=30))  # EXIF times rarely carry a zone; the district is in IST

# Thresholds (bits differing out of 64). Calibrated on the bundled samples; see tests.
SAME_PICTURE_BITS = 8        # at or below: the same photograph (re-saved / resized / cropped)
NO_CHANGE_BITS = 5           # before vs after this close: nothing visible changed
DIFFERENT_SCENE_BITS = 26    # before vs after this far: may not be the same spot
NEAR_METRES = 150
FAR_METRES = 500
MIN_SIDE = 480
MIN_SHARPNESS = 12.0
DARK, BRIGHT = 35.0, 225.0


class EvidenceRejected(ValueError):
    """Not a usable image file."""


@dataclass
class Facts:
    sha256: str
    phash: int
    crop_hashes: list[int]
    width: int
    height: int
    taken_at: datetime | None
    gps_lat: float | None
    gps_lon: float | None
    camera: str | None
    sharpness: float
    brightness: float
    sanitized_jpeg: bytes = field(repr=False)


# ------------------------------------------------------------------ hashing

def _dct_matrix(n: int) -> np.ndarray:
    k = np.arange(n)
    m = np.cos(np.pi * (2 * k[None, :] + 1) * k[:, None] / (2 * n)) * math.sqrt(2 / n)
    m[0] /= math.sqrt(2)
    return m


_DCT32 = _dct_matrix(32)


def phash(image: Image.Image) -> int:
    """Classic pHash: 32x32 greyscale -> 2-D DCT -> 8x8 low frequencies vs their median."""
    grey = np.asarray(image.convert("L").resize((32, 32), Image.Resampling.LANCZOS), dtype=np.float64)
    coeffs = _DCT32 @ grey @ _DCT32.T
    low = coeffs[:8, :8].flatten()
    bits = low > np.median(low[1:])
    value = 0
    for b in bits:
        value = (value << 1) | int(b)
    return value


def to_signed(value: int) -> int:
    """Store an unsigned 64-bit hash in a signed BIGINT column."""
    return value - (1 << 64) if value >= (1 << 63) else value


def to_unsigned(value: int) -> int:
    return value + (1 << 64) if value < 0 else value


def hamming(a: int, b: int) -> int:
    return bin(to_unsigned(a) ^ to_unsigned(b)).count("1")


def crop_boxes(width: int, height: int) -> list[tuple[int, int, int, int]]:
    """Centre crops and corner crops at a few scales: where a copied photo is usually cut."""
    boxes = []
    for scale in (0.85, 0.7, 0.55):
        w, h = int(width * scale), int(height * scale)
        positions = [((width - w) // 2, (height - h) // 2)]
        if scale <= 0.7:
            positions += [(0, 0), (width - w, 0), (0, height - h), (width - w, height - h)]
        boxes += [(x, y, x + w, y + h) for x, y in positions]
    return boxes


def crop_hashes(image: Image.Image) -> list[int]:
    return [phash(image.crop(box)) for box in crop_boxes(*image.size)]


# ------------------------------------------------------------------ metadata

def _ratio(v) -> float:
    try:
        return float(v)
    except (TypeError, ValueError, ZeroDivisionError):
        num, den = v
        return float(num) / float(den)


def _gps(exif) -> tuple[float | None, float | None]:
    gps = exif.get_ifd(IFD.GPSInfo)
    try:
        lat = sum(_ratio(x) / 60 ** i for i, x in enumerate(gps[2]))
        lon = sum(_ratio(x) / 60 ** i for i, x in enumerate(gps[4]))
    except (KeyError, TypeError, ValueError, IndexError):
        return None, None
    if str(gps.get(1, "N")).upper().startswith("S"):
        lat = -lat
    if str(gps.get(3, "E")).upper().startswith("W"):
        lon = -lon
    if not (-90 <= lat <= 90 and -180 <= lon <= 180) or (lat == 0 and lon == 0):
        return None, None
    return round(lat, 6), round(lon, 6)


def _taken_at(exif) -> datetime | None:
    sub = exif.get_ifd(IFD.Exif)
    raw = sub.get(0x9003) or sub.get(0x9004) or exif.get(0x0132)  # DateTimeOriginal, Digitized, DateTime
    if not raw:
        return None
    try:
        moment = datetime.strptime(str(raw).strip()[:19], "%Y:%m:%d %H:%M:%S")
    except ValueError:
        return None
    offset = sub.get(0x9011) or sub.get(0x9010)  # OffsetTimeOriginal / OffsetTime, e.g. "+05:30"
    if offset:
        try:
            sign = -1 if str(offset).startswith("-") else 1
            hh, mm = str(offset).lstrip("+-").split(":")
            return moment.replace(tzinfo=timezone(sign * timedelta(hours=int(hh), minutes=int(mm))))
        except ValueError:
            pass
    return moment.replace(tzinfo=IST)


def _quality(image: Image.Image) -> tuple[float, float]:
    grey = image.convert("L")
    grey.thumbnail((512, 512))
    a = np.asarray(grey, dtype=np.float64)
    lap = a[1:-1, 1:-1] * -4 + a[:-2, 1:-1] + a[2:, 1:-1] + a[1:-1, :-2] + a[1:-1, 2:]
    return float(lap.var()), float(a.mean())


# ------------------------------------------------------------------ intake of one photo

def analyse(data: bytes) -> Facts:
    if not data:
        raise EvidenceRejected("The photo is empty.")
    if len(data) > MAX_UPLOAD_BYTES:
        raise EvidenceRejected("The photo is larger than 8 MB.")
    try:
        # Only the photo decoders SARA accepts ever run (no TIFF, PSD, ...), and the
        # size is checked from the header before any pixel is decoded.
        image = Image.open(io.BytesIO(data), formats=PIL_FORMATS)
        if image.format not in ACCEPTED_FORMATS:
            raise EvidenceRejected("Use a JPEG, PNG or WebP photo.")
        width, height = image.size
        if width * height > MAX_PIXELS or max(width, height) > MAX_SIDE:
            raise EvidenceRejected("The photo is too large. Use a normal phone photo (up to 50 megapixels).")
        image.load()
    except EvidenceRejected:
        raise
    except Image.DecompressionBombError as exc:
        raise EvidenceRejected("The photo is too large. Use a normal phone photo (up to 50 megapixels).") from exc
    except (UnidentifiedImageError, OSError, ValueError, SyntaxError, KeyError) as exc:
        raise EvidenceRejected("This file is not a readable photo. Use JPEG, PNG or WebP.") from exc

    exif = image.getexif()
    taken = _taken_at(exif)
    lat, lon = _gps(exif)
    camera = " ".join(str(exif.get(t, "")).strip() for t in (0x010F, 0x0110)).strip() or None

    upright = ImageOps.exif_transpose(image).convert("RGB")
    sharp, bright = _quality(upright)

    stored = upright.copy()
    stored.thumbnail((STORED_MAX_SIDE, STORED_MAX_SIDE))
    buffer = io.BytesIO()
    stored.save(buffer, format="JPEG", quality=85)  # no exif= argument: metadata is dropped

    return Facts(
        sha256=hashlib.sha256(data).hexdigest(),
        phash=phash(upright),
        crop_hashes=crop_hashes(upright),
        width=upright.width,
        height=upright.height,
        taken_at=taken,
        gps_lat=lat,
        gps_lon=lon,
        camera=camera[:80] if camera else None,
        sharpness=round(sharp, 2),
        brightness=round(bright, 2),
        sanitized_jpeg=buffer.getvalue(),
    )


# ------------------------------------------------------------------ assessment

def metres_between(lat1, lon1, lat2, lon2) -> float:
    r = 6_371_000
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def _finding(kind: str, code: str, text: str, **evidence) -> dict:
    return {"kind": kind, "code": code, "text": text, "evidence": evidence}


def best_match(row: dict, others: list[dict]) -> tuple[dict | None, int, str]:
    """Closest earlier photo by full or crop hash. Returns (photo, bits, how)."""
    best, best_bits, how = None, 65, ""
    for other in others:
        candidates = [(hamming(row["phash"], other["phash"]), "same picture")]
        candidates += [(hamming(row["phash"], h), "cropped from it") for h in other["crop_hashes"]]
        candidates += [(hamming(h, other["phash"]), "it is a crop of this one") for h in row["crop_hashes"]]
        bits, label = min(candidates, key=lambda c: c[0])
        if bits < best_bits:
            best, best_bits, how = other, bits, label
    return best, best_bits, how


def assess(*, after: dict, before: dict | None, complaint_created_at: datetime,
           others: list[dict], now: datetime | None = None) -> dict:
    """Compare the after photo with the before photo, the complaint and every other stored photo.

    `after`/`before`/`others` are field_evidence rows as dicts (no image bytes needed).
    Returns {"verdict", "findings": {"matched": [...], "suspicious": [...], "uncertain": [...]}}.
    """
    now = now or datetime.now(timezone.utc)
    findings: list[dict] = []

    # 1. Reuse of an existing photo (other complaints, or this complaint's own before photo)
    exact = [o for o in others if o["sha256"] == after["sha256"]]
    if before and before["sha256"] == after["sha256"]:
        exact.append(before)
    if exact:
        o = exact[0]
        findings.append(_finding("suspicious", "REUSED_FILE",
            f"The after photo is the identical file already uploaded as photo #{o['id']} "
            f"({o['kind']}, complaint #{o['complaint_id']}).", photo_id=o["id"], complaint_id=o["complaint_id"]))
    else:
        elsewhere = [o for o in others if o["complaint_id"] != after["complaint_id"]]
        match, bits, how = best_match(after, elsewhere)
        if match and bits <= SAME_PICTURE_BITS:
            code = "CROPPED_COPY" if how != "same picture" else "REUSED_PICTURE"
            findings.append(_finding("suspicious", code,
                f"The after photo looks like photo #{match['id']} from complaint #{match['complaint_id']} "
                f"({how}; {bits} of 64 fingerprint bits differ).", photo_id=match["id"],
                complaint_id=match["complaint_id"], bits=bits))
        else:
            findings.append(_finding("matched", "NOT_SEEN_BEFORE",
                "The after photo does not match any photo stored for other complaints."))

    # 2. What changed between before and after
    if before is None:
        findings.append(_finding("uncertain", "NO_BEFORE_PHOTO",
            "There is no before photo, so the repair cannot be compared with the original problem. "
            "Ask for a before photo or a wider shot of the same spot."))
    elif not exact:
        match, bits, how = best_match(after, [before])
        whole = hamming(after["phash"], before["phash"])
        if whole <= NO_CHANGE_BITS or (bits <= NO_CHANGE_BITS and how != "same picture"):
            findings.append(_finding("suspicious", "NO_VISIBLE_CHANGE",
                f"Before and after look like the same picture ({min(whole, bits)} of 64 bits differ"
                f"{'; the after photo is ' + how if how != 'same picture' else ''}). No repair is visible.",
                bits=min(whole, bits)))
        elif whole >= DIFFERENT_SCENE_BITS:
            findings.append(_finding("uncertain", "SCENE_DIFFERENT",
                f"Before and after show quite different scenes ({whole} of 64 bits differ). "
                "It may be a different spot or a very different angle.", bits=whole))
        else:
            findings.append(_finding("matched", "SAME_SCENE_CHANGED",
                f"Before and after look like the same scene with a visible change ({whole} of 64 bits differ).",
                bits=whole))

    # 3. Location (photo GPS; the complaint itself has no coordinates)
    a_gps = after.get("gps_lat") is not None
    b_gps = before is not None and before.get("gps_lat") is not None
    if a_gps and b_gps:
        d = metres_between(after["gps_lat"], after["gps_lon"], before["gps_lat"], before["gps_lon"])
        if d <= NEAR_METRES:
            findings.append(_finding("matched", "SAME_LOCATION", f"Both photos were taken within {d:.0f} m of each other.", metres=round(d)))
        elif d > FAR_METRES:
            findings.append(_finding("suspicious", "DIFFERENT_LOCATION",
                f"The after photo was taken {d / 1000:.1f} km from the before photo.", metres=round(d)))
        else:
            findings.append(_finding("uncertain", "LOCATION_UNCLEAR",
                f"The photos were taken {d:.0f} m apart: close, but not clearly the same spot.", metres=round(d)))
    else:
        missing = "after photo" if not a_gps else "before photo"
        findings.append(_finding("uncertain", "NO_LOCATION",
            f"The {missing} has no location data (common when phones strip it), so the place cannot be confirmed."))

    # 4. Time
    taken = after.get("taken_at")
    if taken is None:
        findings.append(_finding("uncertain", "NO_TIMESTAMP",
            "The after photo has no capture time. This does not mean anything is wrong; ask for a photo taken with the phone camera."))
    else:
        if taken < complaint_created_at - timedelta(minutes=10):
            findings.append(_finding("suspicious", "TAKEN_BEFORE_COMPLAINT",
                f"The after photo was taken on {taken:%d %b %Y %H:%M}, before the complaint was made "
                f"({complaint_created_at.astimezone(IST):%d %b %Y %H:%M}).", taken_at=taken.isoformat()))
        elif taken > now + timedelta(hours=12):
            findings.append(_finding("suspicious", "TIME_IN_FUTURE",
                f"The after photo's capture time ({taken:%d %b %Y %H:%M}) is in the future; the camera clock may be wrong.",
                taken_at=taken.isoformat()))
        elif before is not None and before.get("taken_at") and taken <= before["taken_at"]:
            findings.append(_finding("suspicious", "AFTER_OLDER_THAN_BEFORE",
                "The after photo was taken earlier than the before photo.", taken_at=taken.isoformat()))
        else:
            findings.append(_finding("matched", "TIME_CONSISTENT",
                f"The after photo was taken on {taken:%d %b %Y %H:%M}, after the complaint was made.",
                taken_at=taken.isoformat()))

    # 5. Clarity
    problems = []
    if min(after["width"], after["height"]) < MIN_SIDE:
        problems.append(f"small ({after['width']}×{after['height']} px)")
    if after["sharpness"] < MIN_SHARPNESS:
        problems.append("blurry")
    if after["brightness"] < DARK:
        problems.append("too dark")
    elif after["brightness"] > BRIGHT:
        problems.append("overexposed")
    if problems:
        findings.append(_finding("uncertain", "UNCLEAR_IMAGE",
            f"The after photo is {', '.join(problems)}. Ask for a clearer photo; this is not a sign of cheating."))
    else:
        findings.append(_finding("matched", "IMAGE_CLEAR", "The after photo is clear enough to inspect."))

    grouped = {k: [f for f in findings if f["kind"] == k] for k in ("matched", "suspicious", "uncertain")}
    verdict = "needs_review" if grouped["suspicious"] else "more_evidence" if grouped["uncertain"] else "plausible"
    return {"verdict": verdict, "findings": grouped}
