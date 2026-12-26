"""Local inventory badge OCR and best-effort matching to installed catalog icons."""
from functools import lru_cache
import base64
import io
import json
import re
from statistics import median
import subprocess
import threading

from PIL import Image, ImageChops, ImageOps
import ssm_crafting
import ssm_icons
import ssm_overview

_slot = threading.BoundedSemaphore(1)
SIZE = 20


def boxes(gray):
    """Pair dark horizontal edges around white stack quantities at different UI scales."""
    mask = gray.point(lambda p: 255 if p < 16 else 0)
    raw = mask.tobytes()
    edges = []
    found = []
    for y in range(gray.height):
        edges = [e for e in edges if y-e[0] <= 60]
        for run in re.finditer(b"\xff{12,}", raw[y*gray.width:(y+1)*gray.width]):
            x, right = run.span()
            if right-x > 200:
                continue
            cx = (x+right)//2
            for top, a, b in edges:
                h = y-top+1
                if h < 13 or abs(a+b-x-right) > 4 or abs(a-x) > 5 or not .46*h <= right-x <= 4*h:
                    continue
                if any(abs(cx-u)<5 and abs(y-v)<h for u,v in found):
                    continue
                # Rounded corners narrow the top edge. Measure full width near the top.
                row = raw[(top+max(1,h//7))*gray.width:(top+max(1,h//7)+1)*gray.width]
                left, end = x, right
                while left > 0 and row[left-1]:
                    left -= 1
                while end < gray.width and row[end]:
                    end += 1
                if not .76*h <= end-left <= 4*h:
                    continue
                core = gray.crop((left,top,end,y+1))
                if (core.getextrema()[1] < 200 or sum(core.histogram()[:16]) < core.width*h*.5
                        or any(mask.getpixel((u,v)) == 0 for u in (left+2,end-3)
                               for v in range(top+h//4, y-h//4))):
                    continue
                bottom = y+1
                while bottom < gray.height and raw[bottom*gray.width+cx] and bottom-top < 60:
                    bottom += 1
                found.append((cx,bottom))
                yield left, top, end, bottom
                break
            edges.append((y,x,right))


def digits(gray, badges):
    # One OCR process per screenshot. Separate rows and map by coordinate
    # so an unreadable number cannot shift the following quantities.
    sheet = Image.new("L", (320, 96*len(badges)), 255)
    for i, box in enumerate(badges):
        crop = ImageOps.invert(gray.crop(box))
        crop = crop.resize((round(crop.width*60/crop.height),60),Image.Resampling.LANCZOS)
        sheet.paste(crop.point(lambda p: 255 if p >= 150 else 0), (24, i*96+18))
    buf = io.BytesIO()
    sheet.save(buf, format="PNG")
    try:
        output = subprocess.run(["tesseract", "stdin", "stdout", "--psm", "6",
                                 "-c", "tessedit_char_whitelist=0123456789", "tsv"],
                                input=buf.getvalue(), capture_output=True, timeout=15, check=True)
    except (OSError, subprocess.SubprocessError):
        raise ValueError("OCR unavailable. Enter the item counts manually.") from None
    results = {}
    for line in output.stdout.decode("utf8", "replace").splitlines():
        fields = line.split("\t")
        if len(fields) == 12 and fields[0] == "5" and re.fullmatch("[0-9]{1,9}", fields[11]):
            row = (int(fields[7])+int(fields[9])//2)//96
            results[row] = int(fields[11]) if row not in results else None
    return results


@lru_cache(maxsize=1)
def templates(directory, modified):
    import resvg_py
    catalog = json.loads((directory / ssm_crafting.FILENAME).read_bytes())
    result = []
    for item in catalog["items"].values():
        key = item.get("icon")
        if not key:
            continue
        try:
            data = ssm_icons.read(directory, key)
            if not data:
                continue
            if key.endswith(".svg"):
                data = resvg_py.svg_to_bytes(svg_string=data.decode("utf8"), width=64, height=64,
                                             skip_system_fonts=True)
            with Image.open(io.BytesIO(data)) as icon:
                rgba = icon.convert("RGBA").resize((SIZE,SIZE),Image.Resampling.LANCZOS)
                rgb = Image.new("RGB", rgba.size, (58,58,62))
                rgb.paste(rgba, mask=rgba.getchannel("A"))
            result.append((item["name"], key, rgb))
        except (UnicodeError, ValueError, OSError, RuntimeError):
            continue
    return result


def candidates(image, box, icons, size=None):
    _, top, right, bottom = box
    h = size or bottom-top
    cx, cy = (right-1.78*h, top-.77*h) if size else (right-1.74*h, top-.73*h)
    choices = []
    radius = .975*h
    sample = image.crop(tuple(round(v) for v in (cx-radius,cy-radius,cx+radius,cy+radius)))
    sample = sample.resize((SIZE,SIZE),Image.Resampling.LANCZOS)
    for name, key, template in icons:
        diff = ImageChops.difference(sample,template)
        choices.append((sum(diff.tobytes()), name, key))
    return sorted(choices)[:4]


def capacity(gray, badges):
    # The load is above the first row of slots. A cropped section may omit it.
    if badges:
        _, top, right, bottom = min(badges, key=lambda b: (b[1]//8,b[0]))
        h = bottom-top
        if top < 3*h:
            return None, None
        gray = gray.crop((max(0,right-2*h), max(0,int(top-5.5*h)),
                          min(gray.width,right+5*h), top-h))
    else:
        gray.thumbnail((650,400))
    buf = io.BytesIO()
    gray.resize((gray.width*4,gray.height*4)).point(lambda p: 0 if p>135 else 255).save(buf,"PNG")
    try:
        text = subprocess.run(["tesseract","stdin","stdout","--psm","6","-c",
                               "tessedit_char_whitelist=0123456789/"],input=buf.getvalue(),
                              capture_output=True,timeout=8,check=True).stdout
    except (OSError, subprocess.SubprocessError):
        return None, None
    match = re.search(rb"(?m)^([0-9]{1,9})/([0-9]{1,9})$", text)
    if match:
        load, limit = map(int,match.groups())
        if limit and load <= limit:
            return load,limit
    return None,None


def preview(image):
    # Store a reduced, metadata-free copy only while a count awaits review.
    image = image.copy()
    image.info.clear()
    for size in (1000,700,450,300):
        image.thumbnail((size,size))
        buf = io.BytesIO()
        image.save(buf, "JPEG", quality=85)
        if buf.tell() <= 96*1024:
            return base64.b64encode(buf.getvalue()).decode("ascii")
    raise ValueError("Crop the screenshot to the container.")


def scan(data, directory, mode="container"):
    if mode not in ("production", "inventory", "container"):
        raise ValueError("Unknown scan type.")
    if not _slot.acquire(blocking=False):
        raise ValueError("Another screenshot is being scanned. Please retry.")
    try:
        with Image.open(io.BytesIO(data), formats=("JPEG","PNG","WEBP")) as source:
            if source.width*source.height > 12_000_000 or max(source.size)>6000 or getattr(source,"is_animated",False):
                raise ValueError("Use a still screenshot up to 12 megapixels and 6,000 pixels per side.")
            image = ImageOps.exif_transpose(source).convert("RGB")
        if mode == "production":
            return dict(**ssm_overview.production(ssm_overview.words(image)),preview=preview(image))
        gray = image.convert("L")
        from itertools import islice
        badges = sorted(islice(boxes(gray),49),key=lambda b:(b[1]//8,b[0]))
        if len(badges) > 48:
            raise ValueError("Crop to a section with at most 48 stacks.")
        counts = digits(gray,badges) if badges else {}
        catalog = directory / ssm_crafting.FILENAME
        icons = templates(directory,catalog.stat().st_mtime_ns) if catalog.is_file() else []
        size = median(b[3]-b[1] for b in badges) if badges and mode=="inventory" else None
        stacks = [dict(box=box, quantity=counts.get(i),
                     matches=[dict(name=name,icon=key) for score,name,key in candidates(image,box,icons,size)])
                for i,box in enumerate(badges)]
        if mode == "inventory":
            return ssm_overview.inventory(image,ssm_overview.words(image),stacks,preview)
        load,limit = capacity(gray,badges)
        return dict(items=stacks,load=load,capacity=limit,preview=preview(image))
    except (OSError, Image.DecompressionBombError, SyntaxError, OverflowError):
        raise ValueError("Use a PNG, JPEG or WebP screenshot.") from None
    finally:
        _slot.release()
