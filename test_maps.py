"""Map publication boundaries tested through the HTTP server."""
import io
import sqlite3
import unittest
from contextlib import closing
from PIL import Image

import test_access


class MapTests(unittest.TestCase):
    setUp = test_access.AccessTests.setUp
    request = test_access.AccessTests.request
    login = test_access.AccessTests.login
    create = test_access.AccessTests.create
    rule = test_access.AccessTests.rule
    endpoint = "/api/maps"

    def new(self):
        return self.request(self.endpoint,self.host,dict(action="create",name="Vale"))

    def update(self,m,action="save",status=200):
        return self.request(self.endpoint,self.host,dict(action=action,id=m["id"],
                            revision=m["revision"],data=m["data"]),status)

    def upload(self,m,index=0,status=200):
        f = io.BytesIO()
        Image.new("RGB",(3200,800),"grey").save(f,"PNG")
        return self.request(self.endpoint+f'/tile?id={m["id"]}&revision={m["revision"]}&layer={index}&x=1&y=10',
                            self.host,f.getvalue(),status)

    def test_daylight_swaps_only_a_matching_draft_tile(self):
        self.create()
        m = self.upload(self.new())
        base = m["data"]["layers"][0]
        base["pins"].append(dict(label="Port",x=13,y=-2))
        base["tiles"][0].update(scale=1.4,x=-151,y=323)
        m = self.update(m,"publish")
        old = m["data"]["layers"][0]["tiles"][0]["id"]
        url = self.endpoint+f'/tile?id={m["id"]}&revision={m["revision"]}&replace={old}&layer='
        def png(size):
            f = io.BytesIO()
            Image.new("RGB",size,"yellow").save(f,"PNG")
            return f.getvalue()
        data = png((3072,768))
        self.request(url+"0",self.user,data,403)
        self.request(url+"0",self.host,png((128,128)),400)
        self.request(url+"1",self.host,data,400)
        draft = self.request(url+"0",self.host,data)
        self.request(url+"0",self.host,data,409)
        path = self.endpoint+f'?id={m["id"]}'
        self.assertEqual(self.request(path,self.user)["data"],m["data"])
        new = draft["data"]["layers"][0]["tiles"][0]["id"]
        self.assertNotEqual(old,new)
        m["data"]["layers"][0]["tiles"][0]["id"] = new
        self.assertEqual(draft["data"],m["data"])
        self.request(self.endpoint+f'/tile?id={m["id"]}&tile={new}',self.user,status=404)
        self.update(draft,"publish")
        self.assertEqual(self.request(path,self.user)["data"],draft["data"])

    def test_map_upload_settings(self):
        self.create()
        url = "/api/admin/map-settings"
        self.request(url,status=401)
        self.request("/demo"+url,status=403)
        self.request(url,self.user,status=403)
        self.request(url,self.user,{"uploadMiB":64},403)
        for value in (0, -1, True, 1.5, "64", 257, None):
            self.request(url,self.host,{"uploadMiB":value},400)
        self.assertEqual(self.request(url,self.host),{"uploadMiB":16,"maximumMiB":256})
        for value in (256,64,1):
            self.request(url,self.host,{"uploadMiB":value})
            self.assertEqual(self.request(url,self.host)["uploadMiB"],value)
        m = self.new()
        tile = self.endpoint+f'/tile?id={m["id"]}&revision=1&layer=0&x=0&y=0'
        # Exercise the request limit without sending an oversized body over TCP.
        self.request(tile,self.host,b"x",400,**{"Content-Length":str(1024*1024+1)})
        self.upload(m)

    def test_large_combined_map_preserves_more_detail(self):
        self.create()
        f = io.BytesIO()
        Image.new("RGBA",(4200,3000),(0,128,0,255)).save(f,"PNG",compress_level=0)
        self.assertGreater(f.tell(),16*1024*1024)
        self.request("/api/admin/map-settings",self.host,{"uploadMiB":64})
        m = self.new()
        draft = self.request(self.endpoint+f'/tile?id={m["id"]}&revision=1&layer=0&x=0&y=0',
                             self.host,f.getvalue())
        tile = draft["data"]["layers"][0]["tiles"][0]
        self.assertEqual((tile["w"],tile["h"]),(4200,3000))

    def test_publish_and_edit(self):
        self.create()
        m = self.new()
        url = self.endpoint+"?id="+str(m["id"])
        self.request(self.endpoint,status=401)
        self.request("/demo"+url,self.user,status=403)
        self.request(self.endpoint,self.user,dict(action="create",name="Hill"),403)
        self.request(self.endpoint+"/tile",self.user,b"png",403)
        self.request(url,self.user,status=404)
        self.assertEqual(self.request(self.endpoint,self.user),[])
        self.update(m,"publish",400)
        self.request(self.endpoint+"/tile",self.host,b"junk",400)
        self.upload(m,-1,400)
        draft = self.upload(m)
        self.update(m,status=409)
        def tile_url(tile):
            return self.endpoint+f'/tile?id={m["id"]}&tile={tile["id"]}'
        base = draft["data"]["layers"][0]
        path = tile_url(base["tiles"][0])
        self.request(path,self.user,status=404)
        blob = self.request(path,self.host)
        with Image.open(io.BytesIO(blob)) as im:
            self.assertEqual(im.format,"WEBP")
            self.assertEqual(im.size,(3072,768))
        base["pins"].append(dict(label="Market",x=10,y=20))
        pub = self.update(draft,"publish")
        self.assertEqual(self.request(path,self.user),blob)
        view = self.request(url,self.user)
        self.assertEqual(view["data"],draft["data"])
        changed = self.upload(pub,1)
        layers = changed["data"]["layers"]
        scan = tile_url(layers[1]["tiles"][0])
        layers[0]["tiles"].clear()
        changed["data"]["name"] = "Private edit"
        changed = self.update(changed)
        self.request(scan,self.user,status=404)
        self.assertEqual(self.request(path,self.user),blob)
        self.assertEqual(self.request(self.endpoint,self.user)[0]["name"],"Vale")
        self.assertEqual(self.request(url,self.user),view)
        changed = self.update(changed,"publish")
        self.request(path,self.user,status=404)
        self.request(scan,self.user)
        changed = self.update(changed,"unpublish")
        self.request(scan,self.user,status=404)
        self.request(url,self.user,status=404)
        self.update(changed,"delete")
        with closing(sqlite3.connect(self.path)) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM map_tiles").fetchone()[0],0)

    def test_layout_integrity(self):
        self.create()
        a = self.upload(self.new())
        b = self.new()
        layer = a["data"]["layers"][0]
        b["data"]["layers"][0] = layer
        self.update(b,status=400)
        layer["tiles"] *= 2
        self.update(a,status=400)
        layer["tiles"].pop()
        layer["tiles"][0]["scale"] = -1
        self.update(a,status=400)
        layer["tiles"][0]["scale"] = 1
        layer["opacity"] = float("nan")
        self.update(a,status=400)
        layer["opacity"] = 0.5
        layer["pins"].append(dict(label=" ",x=5,y=10))
        self.update(a,status=400)

    def test_pin_styles_profiles_and_validation(self):
        self.create()
        m = self.upload(self.new())
        url = self.endpoint+"?id="+str(m["id"])
        pin = dict(label="Oak Works",x=12.25,y=-14.5,category="Foundries",icon="business",
                   color="#12aB34",description="Open every tau",grid="82, 160",target="business:Oak")
        m["data"]["layers"][0]["pins"].append(pin)
        for key,value in (("category","x"*41),("description","x"*401),("grid","x"*49),
                          ("color","red"),("icon","<img>"),("target","https://invalid.test"),
                          ("target","business:Missing"),("target","lot:99"),("x",100001)):
            original = pin[key]
            pin[key] = value
            self.update(m,status=400)
            pin[key] = original
        m = self.update(m,"publish")
        view = self.request(url,self.user)
        self.assertEqual(view["data"],m["data"])
        self.assertEqual(view["pinTargets"],{"business:Oak":{"kind":"business","name":"Oak"}})
        m["data"]["layers"][0]["pins"][0].update(x=-25,description="Draft only")
        self.update(m)
        self.assertEqual(self.request(url,self.user),view)

    def test_property_pin_visibility_tracks_access(self):
        self.create()
        branch = self.request("/api/stockpiles",self.host,dict(entity="Oak",kind="business",
                              action="createBranch",name="South"))["branch"]
        def place(name,kind="lot",**options):
            return self.request("/api/properties",self.host,
                                dict(action="save",kind=kind,name=name,**options))["id"]
        home = place("Private residence")
        lot = place("Yard",usage="Business",branches=[branch])
        building = place("Workshop","building",lot=lot)
        m = self.upload(self.new())
        url = self.endpoint+"?id="+str(m["id"])
        pins = m["data"]["layers"][0]["pins"]
        for key in (f"lot:{lot}",f"building:{building}",f"lot:{home}"):
            pins.append(dict(label="Restricted",x=0,y=1,target=key))
        self.update(m,"publish")
        def check(expected):
            view = self.request(url,self.user)
            self.assertEqual(view["data"]["layers"][0]["pins"],pins[:expected])
            self.assertEqual(set(view["pinTargets"]),{p["target"] for p in pins[:expected]})
        check(0)
        self.rule("role:citizen","business",{"reports.view":"allow"})
        check(2)
        self.rule("role:citizen","business",{"reports.view":"deny"})
        check(0)

    def test_missing_map_coverage_stays_transparent(self):
        self.create()
        m = self.new()
        f = io.BytesIO()
        image = Image.new("RGBA",(200,100),"green")
        image.paste((0,0,0,0),(10,10,50,50))
        image.save(f,"WEBP",lossless=True)
        draft = self.request(self.endpoint+f'/tile?id={m["id"]}&revision=1&layer=0&x=0&y=0',
                             self.host,f.getvalue())
        self.update(draft,"publish")
        key = draft["data"]["layers"][0]["tiles"][0]["id"]
        data = self.request(self.endpoint+f'/tile?id={m["id"]}&tile={key}',self.user)
        with Image.open(io.BytesIO(data)) as out:
            self.assertEqual(out.getpixel((20,20))[3],0)
            self.assertEqual(out.getpixel((100,60))[3],255)

    def test_extension_placed_behind_saved_coverage_without_moving_pins(self):
        self.create()
        m = self.upload(self.new())
        layer = m["data"]["layers"][0]
        layer["tiles"][0].update(x=75,y=130,scale=0.7)
        layer["pins"].append(dict(x=92,y=144,label="Mill"))
        live = self.update(m,"publish")
        key = m["id"]
        url = f'/api/maps/tile?id={key}&revision={live["revision"]}&extend=1&x=-190&y=20&layer='
        f = io.BytesIO()
        Image.new("RGB",(3300,825),"blue").save(f,"PNG")
        blob = f.getvalue()
        self.request(url+"0&width=2400",self.user,blob,403)
        self.request(url+"1&width=2400",self.host,blob,400)
        self.request(url+"0&width=nan",self.host,blob,400)
        draft = self.request(url+"0&width=2400",self.host,blob)
        self.request(url+"0&width=2400",self.host,blob,409)
        updated = draft["data"]["layers"][0]
        self.assertEqual(updated["pins"],layer["pins"])
        self.assertEqual(updated["tiles"][1:],layer["tiles"])
        tile = updated["tiles"][0]
        self.assertEqual((tile["x"],tile["y"]),(-190,20))
        self.assertEqual(tile["w"]*tile["scale"],2400)
        self.assertEqual(self.request(f"/api/maps?id={key}",self.user)["data"],live["data"])
        self.request(f'/api/maps/tile?id={key}&tile={tile["id"]}',self.user,status=404)
        self.update(draft,"publish")
        self.assertEqual(self.request(f"/api/maps?id={key}",self.user)["data"],draft["data"])
