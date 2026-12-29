"""Isolated API tests. Test records never enter the live database."""
import asyncio, json, os, sys, tempfile, unittest, base64
from io import BytesIO
from pathlib import Path
from http.cookies import SimpleCookie

temp=tempfile.TemporaryDirectory()
os.environ["WS_DISABLE_BUNDLED_MODEL"]="1"
os.environ["WS_SERVER_SIREN"]="0"
os.environ["WS_REFERENCE_ASYNC"]="0"
os.environ["WS_DATABASE"]=str(Path(temp.name)/"test.db")
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from live_app import app, db

async def call(path,body=None,cookie=""):
    payload=json.dumps(body).encode() if body is not None else b""
    headers=[(b"host",b"127.0.0.1")]
    if body is not None: headers.append((b"content-type",b"application/json"))
    if cookie: headers.append((b"cookie",cookie.encode()))
    scope={"type":"http","asgi":{"version":"3.0"},"http_version":"1.1",
           "method":"POST" if body is not None else "GET","scheme":"http",
           "path":path,"raw_path":path.encode(),"query_string":b"","headers":headers,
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
            data={"name":"Citizen "+str(n),"email":f"person{n}@example.org","password":"Another-test-password",
                  "lat":12,"lon":80,"consent":True}
            status,result,_=self.run_api("/api/register",data)
            self.assertEqual(status,200)
            self.assertFalse(result["verification_required"])
            status,_,token=self.run_api("/api/login",{"email":data["email"],"password":data["password"]})
            self.assertEqual(status,200)
            _,person,_=self.run_api("/api/state",None,token)
            self.assertEqual(person["user"]["email"],data["email"])
        self.assertEqual(self.run_api("/api/register",data)[0],409)
        self.assertEqual(self.run_api("/api/users",{"name":"Test Citizen","email":"citizen@example.org","password":"Another-test-password","role":"citizen"},admin)[0],200)
        _,_,citizen=self.run_api("/api/login",{"email":"citizen@example.org","password":"Another-test-password"})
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
        self.assertEqual(self.run_api(f"/api/detections/{did}/archive",{},admin)[0],200)
        _,updated,_=self.run_api("/api/state",None,admin)
        self.assertEqual(updated["detections"],[])
        _,s,_=self.run_api("/api/state",None,admin)
        iid=s["incidents"][0]["id"]
        self.assertEqual(self.run_api(f"/api/incidents/{iid}/warning",{"message":"Stay indoors","area":"All areas","approved":True},admin)[0],200)
        self.assertEqual(self.run_api(f"/api/incidents/{iid}/close",{"approved":True},admin)[0],200)
        _,s,_=self.run_api("/api/state",None,citizen)
        self.assertEqual(s["alerts"][0]["level"],"All clear")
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


if __name__=="__main__": unittest.main()

