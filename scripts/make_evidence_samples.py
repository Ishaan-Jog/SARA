"""Make sample field-verification photos for the Extension 04 demo and tests.

    python scripts/make_evidence_samples.py [output_dir]

Capture times are written relative to *now*, so run this shortly before a demo
(after creating the demo complaint). Real phone photos work just as well; these
exist so the checks can be shown and tested without going outside.

  before.jpg            pothole on a road, with GPS and time
  after_repaired.jpg    same spot, pothole patched, 20 m away, minutes later  -> plausible
  after_cropped.jpg     a cropped copy of after_repaired.jpg, metadata gone   -> reuse / crop
  after_far.jpg         a patched road photographed 6 km away                -> different location
  after_old.jpg         the patched spot, but captured last month             -> taken before the complaint
"""
import random
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter
from PIL.ExifTags import IFD

IST = timezone(timedelta(hours=5, minutes=30))
BHOKAR = (19.21302, 77.66511)


def road(seed: int, patched: bool, pothole: bool = True, shift: int = 0, light: float = 1.0) -> Image.Image:
    rnd = random.Random(seed)
    w, h = 1280, 960
    img = Image.new("RGB", (w, h), (150, 170, 190))
    d = ImageDraw.Draw(img)
    # sky, verge, road
    d.rectangle([0, 0, w, 300], fill=(178, 200, 222))
    d.polygon([(0, 300), (w, 300), (w, h), (0, h)], fill=(118, 138, 84))
    d.polygon([(380 + shift, 300), (900 + shift, 300), (w + 200, h), (-200, h)], fill=(92, 92, 96))
    # asphalt grain
    for _ in range(26000):
        x, y = rnd.randrange(w), rnd.randrange(300, h)
        g = rnd.randrange(60, 130)
        d.point((x, y), fill=(g, g, g + 4))
    # lane markings and a kerb post + sign as landmarks
    for i in range(6):
        y0 = 320 + i * 110
        d.polygon([(632 + shift - i * 3, y0), (648 + shift + i * 3, y0), (654 + shift + i * 6, y0 + 60), (626 + shift - i * 6, y0 + 60)], fill=(235, 235, 225))
    d.rectangle([180 + shift, 200, 196 + shift, 520], fill=(70, 60, 50))
    d.rectangle([140 + shift, 170, 240 + shift, 240], fill=(30, 90, 170))
    d.text((152 + shift, 190), "BHOKAR 2", fill=(255, 255, 255))
    if pothole:
        box = [480 + shift, 610, 820 + shift, 760]
        if patched:
            d.ellipse([box[0] - 20, box[1] - 15, box[2] + 20, box[3] + 15], fill=(48, 48, 52))
            for _ in range(2500):
                x, y = rnd.randrange(box[0] - 10, box[2] + 10), rnd.randrange(box[1] - 8, box[3] + 8)
                g = rnd.randrange(35, 65)
                d.point((x, y), fill=(g, g, g))
        else:
            d.ellipse(box, fill=(40, 32, 26))
            d.ellipse([box[0] + 30, box[1] + 20, box[2] - 40, box[3] - 25], fill=(70, 88, 96))  # water
            for _ in range(60):
                x, y = rnd.randrange(box[0], box[2]), rnd.randrange(box[1], box[3])
                d.line([(x, y), (x + rnd.randrange(-40, 40), y + rnd.randrange(-20, 20))], fill=(30, 26, 22), width=3)
    img = img.filter(ImageFilter.GaussianBlur(0.6))
    if light != 1.0:
        img = img.point(lambda v: max(0, min(255, int(v * light))))
    return img


def save(img: Image.Image, path: Path, *, taken: datetime | None, gps: tuple[float, float] | None) -> None:
    exif = Image.Exif()
    exif[0x010F] = "SampleCam"
    exif[0x0110] = "Field Phone"
    if taken:
        stamp = taken.astimezone(IST).strftime("%Y:%m:%d %H:%M:%S")
        exif[0x0132] = stamp
        sub = exif.get_ifd(IFD.Exif)
        sub[0x9003] = stamp
        sub[0x9011] = "+05:30"
    if gps:
        def dms(v):
            v = abs(v)
            d = int(v)
            m = int((v - d) * 60)
            return (float(d), float(m), round(((v - d) * 60 - m) * 60, 2))
        g = exif.get_ifd(IFD.GPSInfo)
        g[1] = "N" if gps[0] >= 0 else "S"; g[2] = dms(gps[0])
        g[3] = "E" if gps[1] >= 0 else "W"; g[4] = dms(gps[1])
    img.save(path, format="JPEG", quality=90, exif=exif)


def main(out: Path, now: datetime | None = None) -> dict[str, Path]:
    out.mkdir(parents=True, exist_ok=True)
    now = now or datetime.now(timezone.utc)
    files = {name: out / f"{name}.jpg" for name in ("before", "after_repaired", "after_cropped", "after_far", "after_old")}
    save(road(1, patched=False), files["before"], taken=now - timedelta(minutes=30), gps=BHOKAR)
    repaired = road(2, patched=True, shift=12, light=1.04)
    save(repaired, files["after_repaired"], taken=now - timedelta(minutes=2), gps=(BHOKAR[0] + 0.00012, BHOKAR[1] + 0.00008))
    w, h = repaired.size
    repaired.crop((int(w * 0.15), int(h * 0.15), int(w * 0.85), int(h * 0.85))).save(files["after_cropped"], format="JPEG", quality=80)
    save(road(3, patched=True, shift=-30, light=0.97), files["after_far"], taken=now - timedelta(minutes=3), gps=(BHOKAR[0] + 0.055, BHOKAR[1] - 0.012))
    save(road(4, patched=True, shift=10, light=1.02), files["after_old"], taken=now - timedelta(days=32), gps=(BHOKAR[0] + 0.0001, BHOKAR[1]))
    return files


if __name__ == "__main__":
    target = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("evidence_samples")
    for name, path in main(target).items():
        print(f"{name:16s} {path}")
