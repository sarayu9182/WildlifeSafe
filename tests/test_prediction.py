import asyncio
import io
import json
import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import patch
import test_live
import prediction

class PredictionTests(unittest.TestCase):
    def test_grid_direction_terrain_and_demo(self):
        now=datetime(2026,1,15,8,tzinfo=timezone.utc)
        report=dict(id="one",lat=12.95,lon=77.55,at=now.isoformat(),direction="E")
        p=prediction.predict([report],[],prediction.DEFAULTS,now+timedelta(hours=1))
        self.assertEqual(p["last"]["id"],"one")
        self.assertEqual(p["confidence"],"Low")
        self.assertTrue(p["direction_used"])
        self.assertLessEqual(len(p["areas"]),3)
        self.assertEqual(max(c["score"] for c in p["cells"]),1)
        self.assertTrue(all(0<=c["score"]<=1 for c in p["cells"]))
        feature=dict(kind="forest",geometry=dict(type="Polygon",coordinates=[
            [[77.54,12.94],[77.56,12.94],[77.56,12.96],[77.54,12.96],[77.54,12.94]]]))
        self.assertIn("forest",prediction.terrain_at(12.95,77.55,[feature]))
        self.assertEqual(len(prediction.demo_data(3)["verified"]),3)
        self.assertNotEqual(prediction.demo_data(1)["prediction"]["last"]["id"],
                            prediction.demo_data(3)["prediction"]["last"]["id"])

    def test_review_scope_warning_and_demo(self):
        def req(*args): return asyncio.run(test_live.call(*args))
        status,_,admin=req("/api/setup",{"name":"Admin","email":"prediction-admin@example.org","password":"A-strong-test-password"})
        # Other tests may already have initialized the shared test database.
        if status!=200:
            status,_,admin=req("/api/login",{"email":"admin@example.org","password":"A-strong-test-password"})
        self.assertEqual(status,200)
        self.assertEqual(req("/api/users",{"name":"Responder","email":"pred-responder@example.org",
            "password":"A-strong-test-password","role":"field responder"},admin)[0],200)
        _,_,user=req("/api/login",{"email":"pred-responder@example.org","password":"A-strong-test-password"})
        self.assertEqual(req("/api/prediction/cases",{"name":"Denied"},user)[0],403)
        status,case,_=req("/api/prediction/cases",{"name":"Zoo escape"},admin)
        self.assertEqual(status,200);cid=case["id"]
        report=dict(lat=12.95,lon=77.55,at="2026-01-15T08:00:00+00:00",direction="NE",description="Zoo gate")
        status,r,_=req("/api/prediction/reports",report)
        self.assertEqual(status,200);rid=r["id"]
        _,w,_=req("/api/prediction/workspace",None,admin)
        self.assertEqual(w["prediction"]["cells"],[])
        self.assertEqual(req(f"/api/prediction/reports/{rid}/review",{"status":"Verified"},user)[0],403)
        self.assertEqual(req(f"/api/prediction/reports/{rid}/review",{"status":"Verified"},admin)[0],200)
        _,w,_=req("/api/prediction/workspace",None,admin)
        self.assertEqual(w["prediction"]["last"]["id"],rid)
        self.assertEqual(req("/api/prediction/warnings",{"area":"North village","approved":False},admin)[0],400)
        self.assertEqual(req("/api/prediction/warnings",{"area":"North village","approved":True},admin)[0],200)
        _,public,_=req("/api/public/prediction-warnings?area=North%20village")
        self.assertGreaterEqual(public["warnings"][0]["geometry"]["radius_km"],5)
        self.assertNotIn("last",public["warnings"][0])
        _,demo,_=req("/api/prediction/demo/3",None,admin)
        self.assertTrue(demo["demo"])
        _,w,_=req("/api/prediction/workspace",None,admin)
        self.assertEqual(len(w["verified"]),1)
        self.assertEqual(req("/api/prediction/cases",{"name":"Second search"},admin)[0],200)
        _,w,_=req("/api/prediction/workspace",None,admin)
        self.assertEqual(w["verified"],[])
        self.assertEqual(req(f"/api/prediction/cases/{cid}/activate",{},admin)[0],200)
        _,w,_=req("/api/prediction/workspace",None,admin)
        self.assertEqual(w["prediction"]["last"]["id"],rid)
        self.assertEqual(req("/api/prediction/weights",{"distance":-1},admin)[0],400)
        self.assertEqual(req("/api/prediction/weights",{**prediction.DEFAULTS,"built":0},admin)[0],200)
        top=w["prediction"]["areas"][0]
        osm={"elements":[{"type":"node","lat":top["lat"],"lon":top["lon"],"tags":{"place":"village","name":"Test Village"}}]}
        with patch.object(prediction,"urlopen",return_value=io.BytesIO(json.dumps(osm).encode())):
            self.assertEqual(req("/api/prediction/terrain/osm",{"lat":12.95,"lon":77.55,"consent":True},admin)[0],200)
        _,w,_=req("/api/prediction/workspace",None,admin)
        self.assertIn("Test Village",w["villages"])
        self.assertEqual(req("/api/prediction/terrain",{"features":[{"kind":"forest",
            "geometry":{"type":"Polygon","coordinates":[1,2]}}]},admin)[0],400)
        status,s,_=req("/api/operations/sightings",dict(animal_type="Tiger",location="Forest",
            lat=12.96,lon=77.56,at="2026-01-16T08:00:00+00:00",description="Verified field report"),admin)
        self.assertEqual(status,200)
        self.assertEqual(req(f"/api/operations/sightings/{s['id']}/status",{"status":"Verified"},admin)[0],200)
        self.assertEqual(req(f"/api/prediction/cases/{cid}/link",{"sighting_id":s["id"]},admin)[0],200)
        _,w,_=req("/api/prediction/workspace",None,admin)
        self.assertEqual(w["prediction"]["last"]["id"],"sighting:"+str(s["id"]))
        self.assertEqual(req(f"/api/prediction/cases/{cid}/unlink",{"sighting_id":s["id"]},admin)[0],200)

if __name__=="__main__": unittest.main()
