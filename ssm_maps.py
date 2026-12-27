"""Screenshot maps. Draft and last published layouts share immutable tiles."""
import json
import re

import ssm_auth as auth
import ssm_properties
from ssm_showcase import Showcase

MAX_TILES = 48
DEFAULT_UPLOAD_MIB = 16
MAX_UPLOAD_MIB = 256
PIN_ICONS = {"pin","resource","business","home","public","hazard","power","health","water","tree","star","flag"}


def initialize(db):
    db.executescript("""
        CREATE TABLE IF NOT EXISTS world_maps(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            draft TEXT NOT NULL, published TEXT, revision INTEGER NOT NULL DEFAULT 1);
        CREATE TABLE IF NOT EXISTS map_tiles(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            map_id INTEGER NOT NULL REFERENCES world_maps(id) ON DELETE CASCADE,
            picture BLOB NOT NULL);
        CREATE INDEX IF NOT EXISTS tiles_by_map ON map_tiles(map_id);
        CREATE TABLE IF NOT EXISTS map_settings(
            id INTEGER PRIMARY KEY CHECK(id=1), upload_mib INTEGER NOT NULL);
    """)


def upload_settings(db):
    row = db.execute("SELECT upload_mib FROM map_settings WHERE id=1").fetchone()
    return dict(uploadMiB=row[0] if row else DEFAULT_UPLOAD_MIB, maximumMiB=MAX_UPLOAD_MIB)


def set_upload_limit(db,user,data):
    auth.host_only(user)
    size = data.get("uploadMiB")
    if type(size) is not int or not 1 <= size <= MAX_UPLOAD_MIB:
        raise ValueError(f"Choose a whole number from 1 to {MAX_UPLOAD_MIB} MiB.")
    db.execute("INSERT INTO map_settings VALUES(1,?) "
               "ON CONFLICT(id) DO UPDATE SET upload_mib=excluded.upload_mib", (size,))
    return upload_settings(db)


def label(text):
    if not isinstance(text,str) or not 1<=len(text.strip())<=80:
        raise ValueError("Use names and labels of 1 to 80 characters.")
    return text.strip()


def number(value,low=-100000,high=100000):
    if type(value) not in (float,int) or not low<=value<=high:
        raise ValueError("Invalid map position, size or opacity.")
    return value


def tiles(layout):
    return {t["id"]:t for layer in layout["layers"] for t in layer["tiles"]}


def pin_targets(db,user):
    # Use the same directories as the profile pages. Never copy profile
    # names or URLs into the saved pin for a private lot or building.
    choices = {"business:"+name:dict(kind="business",name=name) for name, in db.execute(
        f"SELECT entity FROM ({Showcase.DIRECTORY}) WHERE kind='business' ORDER BY entity COLLATE NOCASE")}
    for p in ssm_properties.records(db,user):
        choices[f'{p["kind"]}:{p["id"]}'] = dict(kind=p["kind"],id=p["id"],name=p["name"])
    return choices


def clean_pin(pin,targets):
    if not isinstance(pin,dict):
        raise ValueError("Invalid map pin.")
    clean = dict(label=label(pin["label"]),x=number(pin["x"]),y=number(pin["y"]))
    for key,limit in (("category",40),("description",400),("grid",48)):
        text = pin.get(key,"")
        if not isinstance(text,str) or len(text)>limit:
            raise ValueError(f"Use up to {limit} characters for the pin {key}.")
        if text.strip():
            clean[key] = text.strip()
    if "icon" in pin:
        if not isinstance(pin["icon"],str) or pin["icon"] not in PIN_ICONS:
            raise ValueError("Choose a pin icon.")
        clean["icon"] = pin["icon"]
    if "color" in pin:
        if not isinstance(pin["color"],str) or not re.fullmatch(r"#[a-fA-F0-9]{6}",pin["color"]):
            raise ValueError("Choose a pin color.")
        clean["color"] = pin["color"]
    if "target" in pin:
        if not isinstance(pin["target"],str) or pin["target"] not in targets:
            raise ValueError("Choose an available profile or unlink this pin.")
        clean["target"] = pin["target"]
    return clean


def validate(layout,previous,targets):
    known = tiles(previous)
    layers = layout["layers"]
    if not isinstance(layers,list) or not 1<=len(layers)<=16:
        raise ValueError("Use 1 to 16 layers.")
    result = dict(name=label(layout["name"]),layers=[])
    remaining = 300
    for layer in layers:
        if not isinstance(layer["pins"],list) or not isinstance(layer["tiles"],list):
            raise ValueError("Invalid layer.")
        remaining -= len(layer["pins"])
        if remaining<0:
            raise ValueError("Use up to 300 pins per map.")
        clean = dict(name=label(layer["name"]),opacity=number(layer["opacity"],0,1),
                     visible=layer["visible"] is True,tiles=[],pins=[])
        for item in layer["tiles"]:
            key = item["id"]
            if type(key) is not int or key not in known:
                raise ValueError("Unknown or repeated tile.")
            tile = known.pop(key)
            clean["tiles"].append(dict(id=key,w=tile["w"],h=tile["h"],x=number(item["x"]),
                                       y=number(item["y"]),scale=number(item["scale"],0.1,5)))
        for pin in layer["pins"]:
            clean["pins"].append(clean_pin(pin,targets))
        result["layers"].append(clean)
    return result


def read(db,user,params,*,include_targets=True):
    host = user["role"]=="host"
    if "id" not in params:
        result = []
        for key,draft,live in db.execute("SELECT id,draft,published FROM world_maps ORDER BY id DESC"):
            if host or live:
                result.append(dict(id=key,name=json.loads(draft if host else live)["name"],published=bool(live)))
        return result
    key = int(params["id"])
    record = db.execute("SELECT draft,published,revision FROM world_maps WHERE id=?",(key,)).fetchone()
    if not record or not (host or record[1]):
        raise auth.AuthError("Map unavailable.",404)
    draft,live,revision = record
    data = json.loads(draft if host else live)
    result = dict(id=key,data=data)
    if host:
        result.update(published=bool(live),revision=revision,changed=draft!=live)
    if include_targets:
        targets = pin_targets(db,user)
        if not host:
            # Restrict the entire marker, including coordinates and notes.
            # Re-evaluate permissions even for a previously published map.
            for layer in data["layers"]:
                layer["pins"] = [p for p in layer["pins"] if "target" not in p or p["target"] in targets]
            used = {p.get("target") for layer in data["layers"] for p in layer["pins"]}
            targets = {k:v for k,v in targets.items() if k in used}
        result["pinTargets"] = targets
    return result


def picture(db,user,params):
    layout = read(db,user,params,include_targets=False)["data"]
    key = int(params["tile"])
    if key not in tiles(layout):
        raise auth.AuthError("Tile unavailable.",404)
    return db.execute("SELECT picture FROM map_tiles WHERE map_id=? AND id=?",
                      (int(params["id"]),key)).fetchone()[0]


def change(db,user,params,image=None):
    auth.host_only(user)
    action = "upload" if image else params["action"]
    if action=="create":
        names = ("Base map","Resource scan","Land plots","Electrical grid")
        layers = [dict(name=n,opacity=1 if i==0 else 0.65,visible=i==0,tiles=[],pins=[])
                  for i,n in enumerate(names)]
        data = dict(name=label(params["name"]),layers=layers)
        key = db.execute("INSERT INTO world_maps(draft) VALUES (?)",(json.dumps(data),)).lastrowid
        return read(db,user,dict(id=key))

    key = int(params["id"])
    record = read(db,user,params,include_targets=False)
    if str(record["revision"])!=str(params["revision"]):
        raise auth.AuthError("The map changed. Reload before editing again.",409)
    data = record["data"]
    live = db.execute("SELECT published FROM world_maps WHERE id=?",(key,)).fetchone()[0]
    if image:
        index = int(params["layer"])
        if not 0<=index<len(data["layers"]) or ("replace" not in params and len(tiles(data))>=MAX_TILES):
            raise ValueError("Select a layer and use up to 48 screenshots per map.")
        blob,w,h = image
        layer = data["layers"][index]
        if "replace" in params:
            original = next((t for t in layer["tiles"] if t["id"]==int(params["replace"])),None)
            if not original or "extend" in params or (original["w"],original["h"])!=(w,h):
                raise ValueError("Cannot replace this tile at the same resolution. Download the PNG instead.")
        tile = db.execute("INSERT INTO map_tiles(map_id,picture) VALUES (?,?)",(key,blob)).lastrowid
        if "replace" in params:
            # Swap only this draft reference. Keep the published image immutable.
            original["id"] = tile
        elif "extend" in params:
            layer["visible"] = True
            if not layer["tiles"] or params["extend"]!="1":
                raise ValueError("Select a layer with existing coverage.")
            # The encoder may downsample the uploaded patch. Keep its extent
            # in map coordinates and paint it behind all prior coverage.
            scale=number(float(params["width"])/w,0.1,5)
            layer["tiles"].insert(0,dict(id=tile,w=w,h=h,scale=scale,
                x=number(float(params["x"])),y=number(float(params["y"]))))
        else:
            layer["visible"] = True
            layer["tiles"].append(dict(id=tile,w=w,h=h,scale=1,
                                      x=number(float(params["x"])-w/2),y=number(float(params["y"])-h/2)))
    elif action in ("save","publish"):
        data = validate(params["data"],data,pin_targets(db,user))
        if action=="publish":
            if not any(layer["tiles"] and layer["visible"] and layer["opacity"] for layer in data["layers"]):
                raise ValueError("Show at least one screenshot before publishing.")
            live = json.dumps(data)
    elif action=="unpublish":
        live = None
    elif action=="delete":
        db.execute("DELETE FROM world_maps WHERE id=?",(key,))
        return {"ok":True}
    else:
        raise ValueError("Unknown map action.")

    db.execute("UPDATE world_maps SET draft=?,published=?,revision=revision+1 WHERE id=?",
               (json.dumps(data),live,key))
    # Retain a removed tile while an older publication still references it.
    keep = set(tiles(data))
    if live:
        keep.update(tiles(json.loads(live)))
    for (tile,) in db.execute("SELECT id FROM map_tiles WHERE map_id=?",(key,)).fetchall():
        if tile not in keep:
            db.execute("DELETE FROM map_tiles WHERE id=?",(tile,))
    return read(db,user,params)
