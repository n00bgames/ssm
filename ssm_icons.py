"""Local SEED catalog icons supplied by TacoSeed (https://seed.tacobuild.com/).
All SEED artwork and game data are the property of Klang.
"""
import base64
from collections import defaultdict
import hashlib
import io
import os
from pathlib import Path
import re
import tempfile
from xml.etree import ElementTree

from PIL import Image

FOLDER = "crafting-icons"
NAME = re.compile(r"[0-9a-f]{64}\.(?:png|svg)")
SVG = "{http://www.w3.org/2000/svg}"
ELEMENTS = {SVG + tag for tag in "svg path circle g metadata polygon defs clipPath rect ellipse".split()}
ELEMENTS.add("{http://c2pa.org/manifest}manifest")
ATTRIBUTES = set(("fill d transform fill-rule width height version cx cy r viewBox opacity id stroke "
                  "stroke-width stroke-linejoin points clip-rule image-rendering shape-rendering "
                  "text-rendering clip-path rx ry stroke-linecap").split())


def validate(data, extension):
    """Accept static geometry and PNGs only. Never inline external XML into the page."""
    if len(data) > 1024 * 1024:
        raise ValueError("Oversized icon")
    if extension == ".png":
        with Image.open(io.BytesIO(data), formats=["PNG"]) as image:
            if max(image.size) > 4096:
                raise ValueError("Oversized PNG")
            image.verify()
        return
    text = data.decode("utf-8-sig")
    if extension != ".svg" or re.search(r"<!DOCTYPE|<!ENTITY|<\?(?!xml\s)", text, re.I):
        raise ValueError("Unsupported icon format")
    svg = ElementTree.fromstring(text)
    if svg.tag != SVG + "svg":
        raise ValueError("Invalid SVG")
    for node in svg.iter():
        if node.tag not in ELEMENTS or not ATTRIBUTES.issuperset(node.attrib):
            raise ValueError("Unsupported SVG content")
        for key in ("fill", "stroke"):
            if key in node.attrib and not re.fullmatch(r"#[0-9a-fA-F]{3,8}|none|white|black|currentColor", node.get(key)):
                raise ValueError("Unsupported SVG paint")
        if "clip-path" in node.attrib and not re.fullmatch(r"url\(#[\w-]+\)", node.get("clip-path")):
            raise ValueError("Invalid SVG clip path")


def filename(data, suffix):
    return hashlib.sha256(data).hexdigest() + suffix


class Artwork:
    def __init__(self, root, removed):
        self.files = defaultdict(list)
        self.keys = {}
        self.payload = {}
        for path in (root / "subprojects").rglob("*"):
            if path.suffix.lower() in {".png", ".svg"} and path.relative_to(root).as_posix() not in removed:
                self.files[path.stem.casefold()].append(path)

    def lookup(self, name):
        if not name:
            return None
        candidates = self.files.get(Path(name).stem.casefold(), [])
        if len(candidates) != 1:
            return None
        path = candidates[0]
        if path not in self.keys:
            data = path.read_bytes()
            suffix = path.suffix.lower()
            validate(data, suffix)
            key = filename(data, suffix)
            self.payload[key] = base64.b64encode(data).decode("ascii")
            self.keys[path] = key
        return self.keys[path]


def install(directory, payload):
    folder = directory / FOLDER
    folder.mkdir(exist_ok=True)
    for key, encoded in payload.items():
        data = base64.b64decode(encoded, validate=True)
        if not NAME.fullmatch(key) or filename(data, Path(key).suffix) != key:
            raise ValueError("Invalid icon key")
        validate(data, Path(key).suffix)
        target = folder / key
        if target.exists() and target.read_bytes() == data:
            continue
        with tempfile.NamedTemporaryFile(dir=folder, delete=False) as tmp:
            tmp.write(data)
        os.replace(tmp.name, target)


def read(directory, key):
    if not NAME.fullmatch(key):
        return None
    try:
        return (directory / FOLDER / key).read_bytes()
    except FileNotFoundError:
        return None
