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
    return start["status"],json.loads(raw) if raw else {},token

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
        self.assertEqual(self.run_api("/api/cameras",{},citizen)[0],403)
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
        self.assertEqual(self.run_api("/api/notifications/read",{"all":True},citizen)[0],403)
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
        self.assertNotIn("cameras",s)
        # Test route association with isolated evidence storage.
        import live_app
        import numpy as np
        from unittest.mock import patch
        evidence=Path(temp.name)/"route-evidence";evidence.mkdir()
        with patch.object(live_app,"EVIDENCE",evidence):
            for zone in (1,2,3,4):
                cam={"id":zone,"name":"Camera "+str(zone),"zone":zone,"corridor":"Route A","lat":12+zone/10,"lon":80}
                live_app.record(cam,"Emergency zone" if zone==4 else "Zone "+str(zone),.9,[1,1,8,8],(10,10),np.zeros((10,10,3),dtype=np.uint8),str(zone))
        _,route,_=self.run_api("/api/state",None,admin)
        self.assertEqual(len(route["emergency_events"]),1)
        self.assertEqual(len(route["zone_links"]),3)
        emergency=route["emergency_events"][0]
        self.assertIsNotNone(emergency["previous_id"])
        self.assertEqual(emergency["corridor"],"Route A")
        self.assertEqual(self.run_api(f'/api/emergencies/{emergency["id"]}/acknowledge',{},citizen)[0],403)
        self.assertEqual(self.run_api(f'/api/emergencies/{emergency["id"]}/acknowledge',{},admin)[0],200)
        _,ack,_=self.run_api("/api/state",None,admin)
        self.assertIsNotNone(ack["emergency_events"][0]["acknowledged_at"])

if __name__=="__main__": unittest.main()
