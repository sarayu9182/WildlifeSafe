"""Isolated API tests. Test records never enter the live database."""
import asyncio, json, os, sys, tempfile, unittest, base64
from urllib.parse import urlsplit
from io import BytesIO
from pathlib import Path
from http.cookies import SimpleCookie

temp=tempfile.TemporaryDirectory()
os.environ["WS_DISABLE_BUNDLED_MODEL"]="1"
os.environ["WS_SERVER_SIREN"]="0"
os.environ["WS_REFERENCE_ASYNC"]="0"
os.environ["WS_DATABASE"]=str(Path(temp.name)/"test.db")
os.environ.pop("WS_PREDICTION_DATABASE_URL",None)
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from live_app import app, db, monitor
monitor.recorder=None

async def call(path,body=None,cookie=""):
    url=urlsplit(path);path=url.path
    payload=json.dumps(body).encode() if body is not None else b""
    headers=[(b"host",b"127.0.0.1")]
    if body is not None: headers.append((b"content-type",b"application/json"))
    if cookie: headers.append((b"cookie",cookie.encode()))
    scope={"type":"http","asgi":{"version":"3.0"},"http_version":"1.1",
           "method":"POST" if body is not None else "GET","scheme":"http",
           "path":path,"raw_path":path.encode(),"query_string":url.query.encode(),"headers":headers,
           "client":("127.0.0.1",12345),"server":("127.0.0.1",8000)}
    sent=False;messages=[]
    async def receive():
        nonlocal sent
        if not sent:
            sent=True
            return {"type":"http.request","body":payload,"more_body":False}
        return {"type":"http.disconnect"}
    async def send(m): messages.append(m)
    await app(scope,receive,send)
    start=next(m for m in messages if m["type"]=="http.response.start")
    raw=b"".join(m.get("body",b"") for m in messages if m["type"]=="http.response.body")
    cookies=SimpleCookie()
    for k,v in start["headers"]:
        if k.lower()==b"set-cookie": cookies.load(v.decode())
    token="ws_session="+cookies["ws_session"].value if "ws_session" in cookies else ""
    try: body=json.loads(raw) if raw else {}
    except (ValueError,UnicodeDecodeError): body=raw
    return start["status"],body,token

class LiveTests(unittest.TestCase):
    def run_api(self,*a): return asyncio.run(call(*a))
    def test_live_workflow(self):
        status,b,_=self.run_api("/api/bootstrap")
        self.assertEqual(status,200);self.assertTrue(b["setup_required"])
        self.assertEqual(self.run_api("/api/state")[0],401)
        status,_,admin=self.run_api("/api/setup",{"name":"Test Admin","email":"admin@example.org","password":"A-strong-test-password"})
        self.assertEqual(status,200);self.assertTrue(admin)
        _,s,_=self.run_api("/api/state",None,admin)
        self.assertEqual(s["cameras"],[]);self.assertEqual(s["detections"],[])
        self.assertEqual(self.run_api("/api/setup",{"name":"Other","email":"other@example.org","password":"Another-test-password"})[0],409)
        self.assertEqual(self.run_api("/api/cameras",{"name":"Gate","location":"Test site","source_type":"browser","source":"0","lat":12,"lon":80,"line":.55},admin)[0],200)
        from PIL import Image
        buf=BytesIO();Image.new("RGB",(320,240),"green").save(buf,format="JPEG")
        frame="data:image/jpeg;base64,"+base64.b64encode(buf.getvalue()).decode()
        status,result,_=self.run_api("/api/cameras/1/browser-frame",{"client":"test-browser-client-1234","frame":frame},admin)
        self.assertEqual(status,200)
        self.assertFalse(result["detection_active"])
        _,s,_=self.run_api("/api/state",None,admin)
        self.assertNotIn("source",s["cameras"][0])
        self.assertTrue(s["cameras"][0]["has_frame"])
        self.assertEqual(self.run_api("/api/cameras/1/browser-frame",{"client":"different-browser-5678","frame":frame},admin)[0],409)
        self.assertEqual(self.run_api("/api/cameras",{"name":"Second","location":"Test site","source_type":"browser","source":"0","lat":12,"lon":80,"line":.55},admin)[0],200)
        self.assertEqual(self.run_api("/api/cameras/2/browser-frame",{"client":"second-camera-123456","frame":frame},admin)[0],200)
        self.assertEqual(self.run_api("/api/cameras/2/control",{"enabled":False},admin)[0],200)
        self.assertEqual(self.run_api("/api/cameras/2/browser-frame",{"client":"second-camera-123456","frame":frame},admin)[0],409)
        self.assertEqual(self.run_api("/api/cameras/2/edit",{"name":"Updated","location":"Site","source_type":"browser","source":"","lat":13,"lon":81},admin)[0],200)
        self.assertEqual(self.run_api("/api/cameras/2/archive",{},admin)[0],200)
        self.assertEqual(self.run_api("/api/cameras/2/control",{"enabled":True},admin)[0],404)
        for n in (1,2):
            data={"name":"Responder "+str(n),"email":f"person{n}@example.org","password":"Another-test-password"}
            self.assertEqual(self.run_api("/api/register",data)[0],410)
            self.assertEqual(self.run_api("/api/users",{**data,"role":"field responder"},admin)[0],200)
            status,_,token=self.run_api("/api/login",{"email":data["email"],"password":data["password"]})
            self.assertEqual(status,200)
            _,person,_=self.run_api("/api/state",None,token)
            self.assertEqual(person["user"]["email"],data["email"])
        data={"name":"Test Responder","email":"citizen@example.org","password":"Another-test-password","role":"citizen"}
        self.assertEqual(self.run_api("/api/users",data,admin)[0],400)
        self.assertEqual(self.run_api("/api/users",{**data,"role":"field responder"},admin)[0],200)
        _,_,citizen=self.run_api("/api/login",{"email":data["email"],"password":data["password"]})
        with db() as c:
            uid=c.execute("SELECT id FROM users WHERE email=?",("citizen@example.org",)).fetchone()[0]
        reset=f"/api/users/{uid}/reset-password"
        self.assertEqual(self.run_api(reset,{"password":"A-new-test-password","confirm_password":"A-new-test-password"},citizen)[0],403)
        self.assertEqual(self.run_api(reset,{"password":"A-new-test-password","confirm_password":"Mismatch"},admin)[0],400)
        self.assertEqual(self.run_api(reset,{"password":"A-new-test-password","confirm_password":"A-new-test-password"},admin)[0],200)
        self.assertEqual(self.run_api("/api/state",None,citizen)[0],401)
        self.assertEqual(self.run_api("/api/login",{"email":"citizen@example.org","password":"Another-test-password"})[0],401)
        status,_,citizen=self.run_api("/api/login",{"email":" CITIZEN@example.org ","password":"A-new-test-password"})
        self.assertEqual(status,200)
        self.assertEqual(self.run_api("/api/cameras",{},citizen)[0],400)
        self.assertEqual(self.run_api("/api/sightings",{"lat":12,"lon":80,"description":"Test observation"},citizen)[0],200)
        self.assertEqual(self.run_api("/api/sightings/1/edit",{"lat":13,"lon":81,"description":"Updated observation"},citizen)[0],200)
        self.assertEqual(self.run_api("/api/sightings/1/archive",{},citizen)[0],200)
        # Insert a test-only detection to exercise review without requiring hardware.
        with db() as c:
            did=c.execute("INSERT INTO detections(camera_id,level,confidence,at,track,box,frame_w,frame_h,image) VALUES(1,'Emergency zone',.9,'2026-01-01T00:00:00+00:00','test','[1,2,3,4]',100,100,'test.jpg')").lastrowid
        self.assertEqual(self.run_api(f"/api/detections/{did}/review",{"decision":"Confirmed"},admin)[0],200)
        self.assertEqual(self.run_api("/api/notifications/read",{"detection_id":did},admin)[0],200)
        _,notifications,_=self.run_api("/api/state",None,admin)
        self.assertIn(did,notifications["read_notifications"])
        self.assertEqual(self.run_api("/api/notifications/read",{"all":True},citizen)[0],200)
        self.assertEqual(self.run_api(f"/api/detections/{did}/edit",{"level":"Emergency zone","notes":"Reviewed in field"},admin)[0],200)
        self.assertEqual(self.run_api(f"/api/notifications/{did}/edit",{"note":"Follow up"},admin)[0],200)
        self.assertEqual(self.run_api(f"/api/notifications/{did}/archive",{},admin)[0],200)
        self.assertEqual(self.run_api("/api/map/location",{"kind":"camera","id":1,"lat":13,"lon":81},citizen)[0],403)
        self.assertEqual(self.run_api("/api/map/location",{"kind":"camera","id":1,"lat":13,"lon":81},admin)[0],200)
        _,updated,_=self.run_api("/api/state",None,admin)
        self.assertEqual(updated["cameras"][0]["lat"],13)
        self.assertEqual(updated["notification_meta"][str(did)]["hidden"],1)
        self.assertEqual(updated["detections"][0]["notes"],"Reviewed in field")
        self.assertEqual(self.run_api(f"/api/detections/{did}/archive",{},admin)[0],409)
        with db() as c:
            c.execute("INSERT INTO emergency_ack VALUES(?,1,?)",(did,"2026-01-01T00:00:00+00:00"))
        self.assertEqual(self.run_api(f"/api/detections/{did}/archive",{},admin)[0],200)
        _,updated,_=self.run_api("/api/state",None,admin)
        self.assertEqual(updated["detections"],[])
        status,created,_=self.run_api("/api/operations/incidents",{"title":"Field report","severity":"Medium",
            "description":"Investigate the reported sighting","animal_type":"Tiger","location":"Forest",
            "lat":12,"lon":80,"at":"2026-01-01T12:00:00+00:00"},admin)
        self.assertEqual(status,200,created)
        iid=created["id"]
        self.assertEqual(self.run_api(f"/api/incidents/{iid}/warning",{"message":"Stay indoors","camera_id":1,"approved":True},admin)[0],200)
        self.assertEqual(self.run_api(f"/api/operations/incidents/{iid}/update",
            {"status":"Resolved","severity":"Medium","resolution":"Area checked"},admin)[0],200)
        self.assertEqual(self.run_api(f"/api/incidents/{iid}/close",{"approved":True},admin)[0],200)
        _,s,_=self.run_api("/api/state",None,citizen)
        self.assertEqual(s["user"]["role"],"field responder")
        self.assertEqual(s["cameras"],[])
        # Test route association with isolated evidence storage.
        import live_app
        import numpy as np
        from unittest.mock import patch
        evidence=Path(temp.name)/"route-evidence";evidence.mkdir()
        with db() as c:
            for zone in (1,2,3,4):
                c.execute("INSERT INTO cameras(id,name,location,source_type,source,lat,lon,zone,corridor,owner_id) VALUES(?,?,'Test','browser','0',?,80,?,'Route A',1)",
                          (10+zone,"Camera "+str(zone),12+zone/10,zone))
        with patch.object(live_app,"EVIDENCE",evidence):
            for zone in (1,2,3,4):
                cam={"id":10+zone,"name":"Camera "+str(zone),"zone":zone,"corridor":"Route A","lat":12+zone/10,"lon":80}
                live_app.record(cam,"Home observation" if zone==1 else "Emergency zone",.9,[1,1,8,8],(10,10),np.zeros((10,10,3),dtype=np.uint8),str(zone))
        _,route,_=self.run_api("/api/state",None,admin)
        self.assertEqual(len(route["emergency_events"]),3)
        self.assertEqual(len(route["zone_links"]),3)
        emergency=route["emergency_events"][0]
        self.assertIsNotNone(emergency["previous_id"])
        self.assertEqual(emergency["corridor"],"Route A")
        self.assertEqual(self.run_api(f'/api/emergencies/{emergency["id"]}/acknowledge',{},citizen)[0],403)
        self.assertEqual(self.run_api(f'/api/emergencies/{emergency["id"]}/acknowledge',{},admin)[0],200)
        _,ack,_=self.run_api("/api/state",None,admin)
        self.assertIsNotNone(ack["emergency_events"][0]["acknowledged_at"])
        _,areas,_=self.run_api("/api/public-warnings")
        self.assertEqual(areas["warnings"],[])
        from urllib.parse import quote
        area=quote(areas["areas"][0])
        _,public,_=self.run_api("/api/public-warnings?area="+area)
        self.assertEqual(len(public["warnings"]),1)
        self.assertEqual(public["warnings"][0]["level"],"Public warning")
        self.assertNotIn("camera_id",public["warnings"][0])
        self.assertNotIn("lat",public["warnings"][0])
        self.assertEqual(self.run_api(f'/api/emergencies/{emergency["id"]}/acknowledge',{},admin)[0],200)
        _,public,_=self.run_api("/api/public-warnings?area="+area)
        self.assertEqual(len(public["warnings"]),1)
        _,_,member=self.run_api("/api/login",{"email":"person1@example.org","password":"Another-test-password"})
        _,_,other=self.run_api("/api/login",{"email":"person2@example.org","password":"Another-test-password"})
        body={"name":"Member webcam","location":"Forest","source_type":"browser","source":"0",
              "lat":14,"lon":81,"zone":1,"corridor":"Member route"}
        self.assertEqual(self.run_api("/api/cameras",body,member)[0],400)
        status,created,_=self.run_api("/api/cameras",{**body,"share_consent":True},member)
        self.assertEqual(status,200);cid=created["id"]
        _,mine,_=self.run_api("/api/state",None,member)
        _,theirs,_=self.run_api("/api/state",None,other)
        _,operations,_=self.run_api("/api/state",None,admin)
        self.assertEqual([c["id"] for c in mine["cameras"]],[cid])
        self.assertEqual(theirs["cameras"],[])
        self.assertIn(cid,[c["id"] for c in operations["cameras"]])
        self.assertGreaterEqual(operations["network_summary"]["registered_accounts"],3)
        payload={"client":"member-browser-123456","frame":frame}
        self.assertEqual(self.run_api(f"/api/cameras/{cid}/browser-frame",payload,member)[0],200)
        status,jpeg,_=self.run_api(f"/api/cameras/{cid}/frame",None,admin)
        self.assertEqual(status,200);self.assertIsInstance(jpeg,bytes)
        self.assertEqual(self.run_api(f"/api/cameras/{cid}/frame",None,other)[0],403)
        with patch.object(live_app,"EVIDENCE",evidence):
            live_app.record({"id":cid,"name":"Member webcam","zone":1,"corridor":"Member route"},
                "Emergency zone",.9,[1,1,8,8],(10,10),np.zeros((10,10,3),dtype=np.uint8),"member-track")
        _,mine,_=self.run_api("/api/state",None,member)
        _,theirs,_=self.run_api("/api/state",None,other)
        member_event=mine["emergency_events"][0]["id"]
        self.assertEqual(theirs["emergency_events"],[])
        self.assertEqual(self.run_api("/api/notifications/read",{"detection_id":member_event},other)[0],403)
        self.assertEqual(self.run_api("/api/notifications/read",{"detection_id":member_event},member)[0],200)
        self.assertEqual(self.run_api(f"/api/cameras/{cid}/browser-frame",payload,other)[0],403)
        self.assertEqual(self.run_api(f"/api/cameras/{cid}/browser-frame",payload,admin)[0],403)
        self.assertEqual(self.run_api(f"/api/cameras/{cid}/control",{"enabled":False},other)[0],403)
        self.assertEqual(self.run_api(f"/api/cameras/{cid}/control",{"enabled":False},member)[0],200)
        with patch.object(live_app.monitor,"start") as start:
            status,rtsp,_=self.run_api("/api/cameras",{**body,"name":"Network","source_type":"rtsp",
                "source":"rtsp://user:password@camera.example/stream","zone":2,"share_consent":True},member)
            self.assertEqual(status,200);self.assertFalse(rtsp["approved"]);start.assert_not_called()
            self.assertEqual(self.run_api(f'/api/cameras/{rtsp["id"]}/control',{"enabled":True},member)[0],409)
            self.assertEqual(self.run_api(f'/api/cameras/{rtsp["id"]}/approve',{},member)[0],403)
            self.assertEqual(self.run_api(f'/api/cameras/{rtsp["id"]}/approve',{},admin)[0],200)
            start.assert_called_once()

        # Sharing is explicit and grants read-only access across member accounts.
        share=f"/api/cameras/{cid}/member-sharing"
        self.assertEqual(self.run_api(share,{"enabled":True},other)[0],403)
        self.assertEqual(self.run_api(share,{"enabled":True},member)[0],200)
        _,shared,_=self.run_api("/api/state",None,other)
        self.assertIn(cid,[c["id"] for c in shared["cameras"]])
        self.assertIn(member_event,[d["id"] for d in shared["emergency_events"]])
        self.assertEqual(self.run_api(f"/api/cameras/{cid}/control",{"enabled":True},other)[0],403)
        self.assertEqual(self.run_api(f"/api/cameras/{cid}/control",{"enabled":True},member)[0],200)
        self.assertEqual(self.run_api(f"/api/cameras/{cid}/browser-frame",payload,member)[0],200)
        self.assertEqual(self.run_api(f"/api/cameras/{cid}/frame",None,other)[0],200)
        self.assertEqual(self.run_api(share,{"enabled":False},member)[0],200)
        self.assertEqual(self.run_api(f"/api/cameras/{cid}/frame",None,other)[0],403)
        with db() as c:
            member_id=c.execute("SELECT id FROM users WHERE email=?",("person1@example.org",)).fetchone()[0]
            admin_id=c.execute("SELECT id FROM users WHERE email=?",("admin@example.org",)).fetchone()[0]
        self.assertEqual(self.run_api(f"/api/users/{member_id}/remove",{"confirmed":True},other)[0],403)
        self.assertEqual(self.run_api(f"/api/users/{admin_id}/remove",{"confirmed":True},admin)[0],400)
        self.assertEqual(self.run_api(f"/api/users/{member_id}/remove",{"confirmed":True},admin)[0],200)
        self.assertEqual(self.run_api("/api/state",None,member)[0],401)
        _,after,_=self.run_api("/api/state",None,admin)
        self.assertNotIn(member_id,[u["id"] for u in after["users"]])
        self.assertNotIn(cid,[c["id"] for c in after["cameras"]])


class HistoryCleanupTests(unittest.TestCase):
    def test_camera_links_and_location_warning_cleanup(self):
        from unittest.mock import patch
        import live_app as live
        import response_ops, prediction
        from fastapi import FastAPI
        from datetime import datetime, timezone, timedelta
        with tempfile.TemporaryDirectory() as folder:
            with patch.object(live,"DB",Path(folder)/"locations.db"):
                live.init();response_ops.init(live.db)
                prediction.install(FastAPI(),live.db,live.identity,live.allow,live.monitor,live.ROOT)
                def req(*args): return asyncio.run(call(*args))
                admin=req("/api/setup",{"name":"Admin","email":"admin@example.org","password":"A-strong-test-password"})[2]
                req("/api/users",{"name":"Member","email":"member@example.org","password":"A-strong-test-password","role":"field responder"},admin)
                member=req("/api/login",{"email":"member@example.org","password":"A-strong-test-password"})[2]
                base={"source_type":"browser","source":"0","zone":2}
                status,cam,_=req("/api/cameras",{**base,"name":"North","location":"North","public_area":"North village","lat":12,"lon":80},admin)
                self.assertEqual(status,200)
                status,second,_=req("/api/cameras",{**base,"name":"Gate","location":"Gate","lat":12.01,"lon":80,"linked_camera_id":cam["id"]},admin)
                self.assertEqual(status,200)
                with live.db() as c:
                    groups=[r[0] for r in c.execute("SELECT corridor FROM cameras WHERE id IN (?,?) ORDER BY id",(cam["id"],second["id"]))]
                    self.assertEqual(groups[0],groups[1])
                    did=c.execute("INSERT INTO detections(camera_id,level,at) VALUES(?,'Emergency zone',?)",(cam["id"],live.now())).lastrowid
                    c.execute("INSERT INTO alerts(level,message,area,at,public_visible,expires_at) VALUES('Public warning','Old','Old area',?,1,?)",
                        ((datetime.now(timezone.utc)-timedelta(hours=2)).isoformat(),live.time.time()+3600))
                self.assertEqual(req(f"/api/emergencies/{did}/acknowledge",{},admin)[0],200)
                _,public,_=req("/api/public-warnings?area=North%20village")
                self.assertEqual(len(public["warnings"]),1)
                self.assertEqual(req("/api/public-warnings?area=Unrelated")[1]["warnings"],[])
                self.assertEqual(req("/api/state",None,member)[1]["alerts"],[])
                self.assertEqual(req("/api/public-warnings/cleanup",{"hours":1,"confirmed":True},member)[0],403)
                self.assertEqual(req("/api/public-warnings/cleanup",{"hours":1,"confirmed":True},admin)[1]["changed"],1)
                self.assertEqual(len(req("/api/public-warnings?area=Old%20area")[1]["warnings"]),1)
                self.assertEqual(req("/api/public-warnings/cleanup",{"hours":24,"confirmed":True},admin)[1]["changed"],1)
                self.assertEqual(req("/api/public-warnings?area=Old%20area")[1]["warnings"],[])

    def test_scoped_cleanup_and_emergency_protection(self):
        from unittest.mock import patch
        import live_app as live
        import response_ops
        import prediction
        from fastapi import FastAPI
        from datetime import datetime, timezone, timedelta
        with tempfile.TemporaryDirectory() as folder:
            with patch.object(live,"DB",Path(folder)/"history.db"):
                live.init();response_ops.init(live.db)
                prediction.install(FastAPI(),live.db,live.identity,live.allow,live.monitor,live.ROOT)
                def req(*args): return asyncio.run(call(*args))
                admin=req("/api/setup",{"name":"Admin","email":"admin@example.org","password":"A-strong-test-password"})[2]
                req("/api/users",{"name":"Member","email":"member@example.org","password":"A-strong-test-password","role":"field responder"},admin)
                member=req("/api/login",{"email":"member@example.org","password":"A-strong-test-password"})[2]
                _,cam,_=req("/api/cameras",{"name":"Gate","location":"North","source_type":"browser","source":"0","lat":12,"lon":80},admin)
                with live.db() as c:
                    for level,age in (("Entrance observation",60),("Emergency zone",60),("Emergency zone",0)):
                        at=(datetime.now(timezone.utc)-timedelta(minutes=age)).isoformat()
                        c.execute("INSERT INTO detections(camera_id,level,at,image) VALUES(?,?,?,?)",(cam["id"],level,at,"evidence.jpg"))
                    c.execute("INSERT INTO emergency_ack VALUES(1+1,1,?)",(live.now(),))
                    response_ops.notify(c,"test-notice","New sighting","Test")
                endpoint="/api/history/cleanup"
                self.assertEqual(req(endpoint,{"kind":"notifications","period":"selected","ids":[1,2],"confirmed":True},admin)[1]["changed"],2)
                _,s,_=req("/api/state",None,admin)
                self.assertEqual(len(s["detections"]),3)
                self.assertTrue(s["notification_meta"]["1"]["hidden"])
                self.assertEqual(req(endpoint,{"kind":"detections","period":"older_30_minutes","confirmed":True},member)[0],403)
                status,r,_=req(endpoint,{"kind":"detections","period":"older_30_minutes","confirmed":True},admin)
                self.assertEqual(status,200);self.assertEqual(r["changed"],2)
                status,r,_=req(endpoint,{"kind":"detections","period":"selected","ids":[3],"confirmed":True},admin)
                self.assertEqual(r["skipped"],1)
                self.assertEqual(req("/api/detections/3/archive",{},admin)[0],409)
                self.assertEqual(req(endpoint,{"kind":"activity","period":"selected","ids":[1],"confirmed":True},admin)[1]["changed"],1)
                _,s,_=req("/api/state",None,admin)
                self.assertEqual(s["operations"]["notifications"],[])
                self.assertEqual(len(s["emergency_events"]),1)

class OperationsWorkflowTests(unittest.TestCase):
    def test_connected_workflow(self):
        from unittest.mock import patch
        import live_app as live
        import response_ops
        import numpy as np
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            evidence=root/"evidence";evidence.mkdir()
            with patch.object(live,"DB",root/"workflow.db"),patch.object(live,"EVIDENCE",evidence):
                live.init();response_ops.init(live.db)
                import prediction
                from fastapi import FastAPI
                prediction.install(FastAPI(),live.db,live.identity,live.allow,live.monitor,live.ROOT)
                def req(*args): return asyncio.run(call(*args))
                _,_,admin=req("/api/setup",{"name":"Admin","email":"admin@example.org","password":"A-strong-test-password"})
                tokens=[]
                for name in ("responder","other"):
                    self.assertEqual(req("/api/users",{"name":name,"email":name+"@example.org",
                        "password":"A-strong-test-password","role":"field responder"},admin)[0],200)
                    tokens.append(req("/api/login",{"email":name+"@example.org","password":"A-strong-test-password"})[2])
                responder,other=tokens
                status,cam,_=req("/api/cameras",{"name":"Border","location":"North","source_type":"browser",
                    "source":"0","lat":12,"lon":80,"zone":2,"corridor":"North"},admin)
                self.assertEqual(status,200)
                camera={"id":cam["id"],"name":"Border","location":"North","lat":12,"lon":80,"zone":2,"corridor":"North","owner_id":1}
                live.record(camera,"Emergency zone",.92,[1,1,8,8],(10,10),np.zeros((10,10,3),dtype=np.uint8),"track-test")
                with live.db() as c:
                    sid=c.execute("SELECT id FROM sightings").fetchone()[0]
                    did=c.execute("SELECT detection_id FROM sightings").fetchone()[0]
                    response_ops.auto_sighting(c,did,camera,.92,live.now())
                    self.assertEqual(c.execute("SELECT COUNT(*) FROM sightings").fetchone()[0],1)
                _,state,_=req("/api/state",None,admin)
                self.assertEqual(state["sightings"][0]["id"],sid)
                self.assertEqual(state["incidents"],[])
                self.assertEqual(req(f"/api/operations/sightings/{sid}/status",{"status":"Verified"},responder)[0],403)
                incident={"title":"Border investigation","severity":"High","description":"Review crossing","sighting_id":sid}
                self.assertEqual(req("/api/operations/incidents",incident,admin)[0],409)
                self.assertEqual(req(f"/api/operations/sightings/{sid}/status",{"status":"Verified"},admin)[0],200)
                status,case,_=req("/api/operations/incidents",incident,admin)
                self.assertEqual(status,200,case);iid=case["id"]
                _,state,_=req("/api/state",None,admin)
                self.assertNotIn("teams",state["operations"])
                self.assertEqual(req("/api/operations/teams",{},admin)[0],404)
                self.assertEqual(req(f"/api/operations/incidents/{iid}/assign",{},admin)[0],404)
                self.assertEqual(req(f"/api/operations/incidents/{iid}/update",
                    {"status":"In Progress","severity":"High"},responder)[0],403)
                self.assertEqual(req(f"/api/operations/incidents/{iid}/update",
                    {"status":"Closed","severity":"High","resolution":"Area checked"},admin)[0],409)
                self.assertEqual(req(f"/api/operations/incidents/{iid}/update",
                    {"status":"In Progress","severity":"High","note":"Review underway"},admin)[0],200)
                self.assertEqual(req(f"/api/operations/incidents/{iid}/update",
                    {"status":"Resolved","severity":"High","resolution":"Area checked"},admin)[0],200)
                self.assertEqual(req(f"/api/operations/incidents/{iid}/update",
                    {"status":"Closed","severity":"High"},admin)[0],200)
                _,final,_=req("/api/state",None,admin)
                self.assertEqual(final["incidents"][0]["status"],"Closed")
                self.assertEqual(final["sightings"][0]["status"],"Escalated to Incident")
                self.assertTrue(final["operations"]["updates"])
                self.assertEqual(req(f"/api/operations/sightings/{sid}/image",None,admin)[0],200)
                self.assertEqual(req(f"/api/operations/incidents/{iid}/image",None,responder)[0],403)
                self.assertEqual(req(f"/api/operations/incidents/{iid}/image",None,other)[0],403)
                self.assertEqual(req(f"/api/sightings/{sid}/edit",{"lat":13,"lon":81,"description":"Edit"},admin)[0],409)
                from PIL import Image
                image=BytesIO();Image.new("RGB",(16,16),"green").save(image,format="PNG")
                photo="data:image/png;base64,"+base64.b64encode(image.getvalue()).decode()
                manual={"animal_type":"Tiger","location":"Field station","lat":12.2,"lon":80.2,
                        "at":"2026-01-01T12:00:00+00:00","description":"Field report","photo":photo}
                status,result,_=req("/api/operations/sightings",manual,responder)
                self.assertEqual(status,200,result);manual_id=result["id"]
                self.assertEqual(req(f"/api/operations/sightings/{manual_id}/image",None,responder)[0],200)
                self.assertEqual(req(f"/api/operations/sightings/{manual_id}/image",None,other)[0],403)
                self.assertEqual(req("/api/operations/sightings",{**manual,"lat":999},admin)[0],400)
                self.assertEqual(req("/api/operations/sightings",{**manual,"photo":"data:image/png;base64,AAAA"},admin)[0],400)

if __name__=="__main__": unittest.main()

