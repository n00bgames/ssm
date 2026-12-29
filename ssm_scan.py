"""Ephemeral, local OCR of cropped SEED panels. Never writes profile data."""
import io
import re
import statistics
import subprocess
import threading

from PIL import Image, ImageOps

_slot = threading.BoundedSemaphore(1)
_week = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")


def words(image, digits=False):
    command = ["tesseract", "stdin", "stdout", "--psm", "6"]
    if digits:
        command.extend(["-c", "tessedit_char_whitelist=0123456789"])
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    try:
        result = subprocess.run(command + ["tsv"], input=buffer.getvalue(), capture_output=True,
                                check=True, timeout=18)
    except (OSError, subprocess.SubprocessError) as exc:
        raise ValueError("OCR unavailable or timed out. Try a smaller crop or check Tesseract on the server.") from exc
    for line in result.stdout.decode("utf8", "replace").splitlines()[1:]:
        parts = line.split("\t", 11)
        if len(parts) == 12 and parts[0] == "5" and parts[11].strip():
            x, y, w, h = map(int, parts[6:10])
            yield x, y + h / 2, w, h, parts[11].strip()


def badges(gray):
    # Earned levels have solid white rounded badges. Locked skills instead
    # show red text and a padlock, with no white rectangle.
    mask = gray.point(lambda n: 255 if n > 205 else 0)
    width = mask.width
    raw = mask.tobytes()
    pending = {}
    bottom = -1
    for y in range(mask.height):
        if y <= bottom:
            continue
        for run in re.finditer(b"\xff{15,}", raw[y*width:(y+1)*width]):
            x, right = run.span()
            size = right - x
            if not 20 <= size <= 300 or x < size:
                continue
            center = (x + right)//2
            # Pair the upper and lower edges, allowing for rounded corners.
            top = pending.get(center)
            if top is None or y-top > size*.66:
                pending[center] = y
                continue
            height = y-top+1
            if height < max(12, size*.34):
                continue
            mid = (top+y)//2
            if not (mask.getpixel((x+1, mid)) and mask.getpixel((right-2, mid))):
                continue
            if gray.crop((x, top, right, y)).getextrema()[0] > 110:
                continue
            end = y+1
            while end < mask.height and mask.getpixel((center,end)) and end-top < size*.72:
                end += 1
            yield x, top, right, end
            pending.clear()
            bottom = y+height//2
            break


def skills(image):
    gray = image.convert("L")
    rows = list(badges(gray))
    if not rows or len(rows) > 60:
        return []
    # Give Tesseract uniformly spaced lines, separating light-on-dark names
    # from dark-on-light numbers so the two polarities don't interfere.
    pitch = 84
    labels = Image.new("L", (1024, pitch*len(rows)), 255)
    levels = Image.new("L", (110, pitch*len(rows)), 255)
    progress = Image.new("L", (155, pitch*len(rows)), 255)
    for i, (x, y, right, end) in enumerate(rows):
        h = end-y
        left = max(0, x-int(h*24))
        label = ImageOps.invert(gray.crop((left, y-h//4, x-h//2, end+h//4)))
        label = label.point(lambda n: min(255, max(0, (n-35)*2)))
        label = label.resize((min(1000, round(label.width*64/label.height)), 64))
        labels.paste(label, (8, pitch*i+10))
        margin = max(1, round(h*.12))
        number = gray.crop((min(x+round(1.30*h), right-margin), y+margin, right-margin, end-margin))
        if number.width and number.height:
            levels.paste(number.resize((min(96, round(number.width*52/number.height)), 52)), (6, pitch*i+16))
        left, stop = right+round(h*.27), min(image.width, right+round(h*2.2))
        if stop > left:
            pct = ImageOps.invert(gray.crop((left, y+1, stop, end-1)))
            progress.paste(pct.resize((max(1, round(pct.width*56/pct.height)), 56)), (8, pitch*i+14))
    names = [[] for _ in rows]
    values = [[] for _ in rows]
    percentages = [[] for _ in rows]
    for sheet, lines in ((labels, names), (levels, values), (progress, percentages)):
        for x, y, w, h, text in words(sheet, sheet is levels):
            lines[int(y//pitch)].append(text)
    found = []
    for parts, digits, percent in zip(names, values, percentages):
        label = re.sub(r"^[^A-Za-z]+", "", " ".join(parts)).strip()
        value = "".join(digits)
        if label:
            row = {"skill": label[:100], "level": int(value) if re.fullmatch(r"\d{1,2}", value) else None}
            match = re.fullmatch(r"(\d{1,2}|100)%", "".join(percent))
            if match and row["level"] is not None:
                row["progress"] = int(match[1])
            found.append(row)
    return found


def schedule(image):
    gray = ImageOps.invert(image.convert("L"))
    scale = min(2, 2200/max(gray.size))
    text = [(x/scale, y/scale, w/scale, h/scale, word)
            for x, y, w, h, word in words(gray.resize(tuple(round(s*scale) for s in gray.size)))]
    day = next((d for d in _week if any(t.lower() == d.lower() for *_, t in text)), "")
    # Fit a shared time axis from several hour labels, tolerating missed ticks.
    ticks = [(int(t[:2]), y, x+w) for x, y, w, _, t in text if re.fullmatch(r"(?:[01]\d|2[0-4]):00", t)]
    if len(ticks) < 3:
        return []
    edge = statistics.median(t[2] for t in ticks)
    ticks = [(n, y) for n, y, x in ticks if abs(x-edge) < 8]
    steps = [(b-a)/(m-n) for (n, a), (m, b) in zip(ticks, ticks[1:]) if m > n and b > a]
    if len(steps) < 2:
        return []
    step = statistics.median(steps)
    if step < 15:
        return []
    origin = statistics.median(y-n*step for n, y in ticks)
    if sum(abs(origin+n*step-y)<step*.16 for n, y in ticks) < 3:
        return []

    def boundary(hour):
        # A visible card border spans most of the column at a whole hour.
        center = round(origin + hour*step)
        pad = round(step*.15)
        if center-pad < 0 or center+pad >= image.height:
            return False
        for y in range(center-pad, center+pad):
            changes = 0
            for i in range(9):
                x = round(edge+(2+i*.63)*step)
                if x >= image.width:
                    continue
                a, b = image.getpixel((x, y)), image.getpixel((x, y+1))
                if max(abs(v-u) for v, u in zip(a,b)) >= 4:
                    changes += 1
            if changes >= 6:
                return True
        return False

    edges = [n for n in range(25) if boundary(n)]
    found = []
    for i, start in enumerate(edges):
        if start == 24:
            break
        line = [(x, t) for x, y, w, h, t in text if 1.24 < (x-edge)/step < 9.85
                and .24 < (y-origin)/step-start < 1.03 and h > .24*step and t not in ("©", "®")]
        title = " ".join(t for x, t in sorted(line)).strip()
        if title:
            found.append({"activity": title[:256], "day": day, "start": start,
                          "end": edges[i+1] if i+1 < len(edges) else None})
    return found


def scan(kind, data):
    if kind not in ("skills", "schedules"):
        raise ValueError("Choose skills or schedules.")
    return read_panel(data, skills if kind == "skills" else schedule)


def read_panel(data, reader):
    if not _slot.acquire(blocking=False):
        raise ValueError("Another screenshot is being scanned. Try again shortly.")
    try:
        with Image.open(io.BytesIO(data), formats=("JPEG", "PNG", "WEBP")) as source:
            if source.width*source.height > 12_000_000 or max(source.size)>6000 or getattr(source, "is_animated", False):
                raise ValueError("Use a still screenshot up to 12 megapixels and 6,000 pixels per side.")
            image = ImageOps.exif_transpose(source).convert("RGB")
        return reader(image)
    except (Image.DecompressionBombError, OSError, SyntaxError, OverflowError) as exc:
        raise ValueError("Choose a PNG, JPEG or WebP screenshot.") from exc
    finally:
        _slot.release()
