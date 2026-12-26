"""Exercise registration through the same cookie and API boundary as the web client."""
from contextlib import closing
import sqlite3
import unittest

import ssm_auth
import test_access


class RegistrationTests(unittest.TestCase):
    setUp = test_access.AccessTests.setUp
    request = test_access.AccessTests.request
    login = test_access.AccessTests.login
    create = test_access.AccessTests.create
    approve_one = test_access.AccessTests.approve_one
    signup = "/api/register"
    own = "/api/application"
    queue = "/api/registrations"

    def fields(self, name="Apple"):
        return dict(username=name,password=self.password,cultivator="Orchard",society="Oak",name="Pip")

    def apply(self, name="Apple", **extra):
        self.request(self.signup,body=self.fields(name)|extra)
        return self.cookie_header.split(";")[0]

    def decision(self, role, reviewer=None):
        row = self.request(self.queue,reviewer or self.host)["applications"][0]
        return dict(id=row["id"],revision=row["revision"],role=role,decision="approve")

    def test_password_length_limits(self):
        for password in ("x"*8, " "*9, "x"*257):
            with self.assertRaisesRegex(ValueError, "9–256"):
                ssm_auth.encode(password)
        longest = self.password.ljust(256, "x")
        self.assertTrue(ssm_auth.matches(longest, ssm_auth.encode(longest)))
        self.password = self.password[:9]
        self.create()
        self.request(self.signup,body=self.fields()|{"password":self.password[:8]},status=400)
        self.apply()
        self.request(self.queue,self.host,self.decision("citizen"))
        self.login("Apple")
        new = self.password[::-1]
        self.request("/api/password",self.user,{"current":self.password,"password":new[:8]},400)
        self.request("/api/password",self.user,{"current":self.password,"password":new})
        self.login("Bee",new)

    def test_hold_reject_release_and_isolation(self):
        self.request(self.signup,body={},status=503)
        self.create()
        form = self.fields()
        for field in form:
            self.request(self.signup,body=form|{field:" "},status=400)
        self.request(self.signup,body=form|{"role":"host"},status=400)
        self.request(self.signup,body=form,status=403,Origin="https://other.example")
        self.request(self.signup,body=form|{"username":"owner"},status=409)
        token = self.apply(email="apple@example.org")
        for diff in ({"username":"aPpLe"},{"username":"Pie","email":"APPLE@example.org"}):
            self.request(self.signup,body=form|diff,status=409)
        self.request("/api/admin/accounts",self.host,dict(self.member,username="Apple",email=""),400)
        self.assertIn(b"Awaiting approval",self.request("/",token))
        self.assertTrue(self.request("/api/session",token)["pending"])
        for path in ("profiles","entities","analytics","admin","discord","crafting","showcase","issues",
                     "admin/backups","registrations","picture","stockpiles","entity-profile","admin/images"):
            self.request("/api/"+path,token,status=403)
        for path in ("seedlings","picture","login","password","register","registrations","admin/accounts","scan"):
            self.request("/api/"+path,token,{},403)
        self.request("/demo/",token,status=403)
        self.request("/sections.js",token,status=403)
        self.request(self.own,status=401)
        self.request(self.own,self.host,status=404)
        self.request(self.queue,self.user,status=403)
        self.request(self.queue,self.user,{},403)
        self.request("/api/logout",token,{})
        self.request(self.own,token,status=401)
        token = self.login("apple@example.org")
        review = self.decision("guest")|{"decision":"reject"}
        self.request(self.queue,self.host,review)
        self.request(self.own,token,status=401)
        self.request(self.queue,self.host,review,409)
        self.apply(email="apple@example.org")
        self.request(self.queue,self.host,review,409)

    def test_main_profile_migrates_and_portrait_requires_review(self):
        self.create()
        token = self.apply()
        other = self.apply("Pear")
        old = self.decision("citizen")
        profile = self.request(self.own,token)["profile"]
        profile.update(notes="Private notes",age=32,perks=[{"perk":"Curious"}])
        png = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="
        edit = dict(profile=profile,level=12,revision=1,portrait=png)
        self.request(self.own,token,edit|{"id":2},400)
        self.request(self.own,token,edit|{"profile":profile|{"businesses":[{"business":"Oak"}]}},400)
        self.request(self.own,token,edit|{"portrait":"invalid"},400)
        self.request(self.own,token,edit)
        self.request(self.own,token,edit,409)
        self.request(self.queue,self.host,old,409)
        self.assertNotIn("Private notes",str(self.request(self.queue,self.host)))
        self.assertEqual(self.request("/api/admin/images",self.host),[])
        self.request(self.own+"/portrait",other,status=404)
        self.assertFalse(self.request(self.own+"?id=1",other)["portrait"])
        self.assertTrue(self.request(self.own+"/portrait",token).startswith(b"\x89PNG"))
        self.request(self.queue,self.host,self.decision("citizen"))
        self.request(self.own,token,status=401)
        self.request(self.own,token,edit,401)
        account = self.login("Apple")
        self.assertEqual(self.request("/api/entities",account),[])
        saved = self.request("/api/profiles",account)
        self.assertEqual(saved["cultivatorLevels"],{"Orchard":12})
        self.assertEqual(saved["seedlings"][0]["profile"]["notes"],"Private notes")
        self.assertFalse(saved["seedlings"][0]["portrait"])
        self.approve_one("seedling")
        self.assertTrue(self.request("/api/profiles",account)["seedlings"][0]["portrait"])

    def test_rank_limits_and_fresh_review(self):
        self.create()
        self.apply()
        for role,allowed in (("parliament",["guest","citizen"]),("leader",["guest","citizen","parliament"])):
            reviewer = self.request("/api/admin/accounts",self.host,dict(username=role,password=self.password,role=role))
            cookie = self.login(role)
            self.assertEqual(self.request(self.queue,cookie)["roles"],allowed)
            for rank in set(["host","leader","parliament","citizen","guest"])-set(allowed):
                self.request(self.queue,cookie,self.decision(rank,cookie)|{"confirmHost":"Apple"},403)
            decision = self.decision(allowed[-1],cookie)
            self.request(self.queue,cookie,decision)
            self.request(self.queue,self.host,decision,409)
            self.request("/api/admin/accounts",self.host,dict(id=reviewer["id"],username=role,role="guest"))
            self.request(self.queue,cookie,status=401)
            self.request(self.queue,self.login(role),status=403)
            self.apply(role+"Artist")
        for username,rank in (("Apple","citizen"),("parliamentArtist","parliament")):
            self.assertEqual(self.request("/api/session",self.login(username))["user"]["role"],rank)

    def test_extra_host_is_explicit_and_uses_own_password(self):
        self.create()
        with closing(sqlite3.connect(self.path)) as db:
            db.execute("CREATE UNIQUE INDEX single_host ON accounts(role) WHERE role='host'")
            ssm_auth.initialize(db)
        secret = self.password+"-separate"
        self.apply(password=secret)
        decision = self.decision("host")
        self.request(self.queue,self.host,decision,400)
        self.request(self.queue,self.host,decision|{"confirmHost":"Other"},400)
        self.request(self.queue,self.host,decision|{"confirmHost":"Apple"})
        second = self.login("Apple",secret)
        for session in (self.host,second):
            self.assertEqual(self.request("/api/session",session)["user"]["role"],"host")
        self.apply("Pear")
        url = "/api/admin/backups"
        info = self.request(url,second,{})
        payload = dict(name=info["name"],password=self.password)
        self.request(url+"/download",second,payload,403)
        copy = self.request(url+"/download",second,payload|{"password":secret})
        with closing(sqlite3.connect(":memory:")) as db:
            db.deserialize(copy)
            self.assertEqual(db.execute("SELECT count(*) FROM applicant_sessions").fetchone()[0],0)
            ssm_auth.initialize(db)
            self.assertEqual(db.execute("SELECT count(*) FROM accounts WHERE role='host'").fetchone()[0],2)
