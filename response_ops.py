"""Persistent sighting and incident workflows."""
import base64
import json
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from fastapi import HTTPException, Request
from fastapi.responses import FileResponse

SIGHT = ("New","Under Review","Verified","False Detection","Escalated to Incident")
STAGES = ("Open","Under Investigation","In Progress","Resolved","Closed")
SEVERITY = ("Low","Medium","High","Critical")
MANAGERS = ("administrator","forest authority")
REVIEWERS = MANAGERS

def stamp(): return datetime.now(timezone.utc).isoformat(timespec="seconds")
def fail(message,code=400): raise HTTPException(code,message)
def string(b,key,limit=1500,required=True):
    value=str(b.get(key,"") or "").strip()
    if (required and not value) or len(value)>limit: fail("Enter a valid "+key.replace("_"," "))
    return value
def choice(b,key,values):
    v=b.get(key)
    if v not in values: fail("Invalid "+key.replace("_"," "))
    return v
def coordinates(b,optional=False):
    if optional and b.get("lat") in (None,"") and b.get("lon") in (None,""): return None,None
    try:
        lat,lon=float(b["lat"]),float(b["lon"])
        if not -85<=lat<=85 or not -180<=lon<=180: raise ValueError()
        return lat,lon
    except (ValueError,TypeError,KeyError): fail("Enter valid GPS coordinates")
def date_value(b,key):
    try:
        d=datetime.fromisoformat(str(b[key]).replace("Z","+00:00"))
        if d.tzinfo is None: fail("Date must include a time zone")
        return d.astimezone(timezone.utc).isoformat(timespec="seconds")
    except (ValueError,KeyError,TypeError): fail("Enter a valid date and time")

def init(db):
    with db() as c:
        additions={
          "sightings":{"animal_type":"TEXT DEFAULT 'Tiger'","camera_id":"INTEGER","camera_owner":"INTEGER",
            "detection_id":"INTEGER","confidence":"REAL","location":"TEXT DEFAULT ''","created":"TEXT","updated":"TEXT","photo_file":"TEXT"},
          "incidents":{"sighting_id":"INTEGER","animal_type":"TEXT DEFAULT 'Tiger'","location":"TEXT DEFAULT ''",
            "lat":"REAL","lon":"REAL","at":"TEXT","severity":"TEXT DEFAULT 'Medium'","description":"TEXT DEFAULT ''",
            "reporter":"INTEGER","photo_file":"TEXT","created":"TEXT","updated":"TEXT","resolution":"TEXT DEFAULT ''"},
        }
        for table,cols in additions.items():
            existing={r["name"] for r in c.execute("PRAGMA table_info("+table+")")}
            for name,definition in cols.items():
                if name not in existing: c.execute("ALTER TABLE "+table+" ADD COLUMN "+name+" "+definition)
        c.executescript("""
          CREATE UNIQUE INDEX IF NOT EXISTS idx_sighting_detection ON sightings(detection_id) WHERE detection_id IS NOT NULL;
          CREATE UNIQUE INDEX IF NOT EXISTS idx_incident_sighting ON incidents(sighting_id) WHERE sighting_id IS NOT NULL;
          CREATE TABLE IF NOT EXISTS incident_updates(id INTEGER PRIMARY KEY,incident_id INTEGER NOT NULL,actor INTEGER,
            kind TEXT,message TEXT,at TEXT);
          CREATE TABLE IF NOT EXISTS operation_notifications(id INTEGER PRIMARY KEY,event_key TEXT NOT NULL UNIQUE,
            kind TEXT,message TEXT,sighting_id INTEGER,incident_id INTEGER,team_id INTEGER,audience TEXT,at TEXT);
          CREATE TABLE IF NOT EXISTS operation_reads(uid INTEGER,notification_id INTEGER,PRIMARY KEY(uid,notification_id));
          CREATE TABLE IF NOT EXISTS operation_hides(uid INTEGER,notification_id INTEGER,PRIMARY KEY(uid,notification_id));
        """)
        c.execute("UPDATE sightings SET status='New' WHERE status='Pending'")
        c.execute("UPDATE sightings SET status='False Detection' WHERE status='Rejected'")
        c.execute("UPDATE sightings SET created=COALESCE(created,at),updated=COALESCE(updated,at)")
        c.execute("UPDATE incidents SET created=COALESCE(created,opened),updated=COALESCE(updated,opened),at=COALESCE(at,opened)")

def notify(c,key,kind,message,sid=None,iid=None,tid=None,audience="reviewers"):
    c.execute("INSERT OR IGNORE INTO operation_notifications(event_key,kind,message,sighting_id,incident_id,team_id,audience,at) VALUES(?,?,?,?,?,?,?,?)",
              (key,kind,message,sid,iid,tid,audience,stamp()))
def timeline(c,iid,uid,kind,message):
    return c.execute("INSERT INTO incident_updates(incident_id,actor,kind,message,at) VALUES(?,?,?,?,?)",
                     (iid,uid,kind,message,stamp())).lastrowid
def auto_sighting(c,did,cam,conf,at,send_notification=True):
    existing=c.execute("SELECT id FROM sightings WHERE detection_id=?",(did,)).fetchone()
    if existing: return existing[0]
    sid=c.execute("""INSERT INTO sightings(reporter,description,lat,lon,at,status,animal_type,camera_id,camera_owner,
       detection_id,confidence,location,created,updated) VALUES(0,?,?,?,?, 'New','Tiger',?,?,?,?,?,?,?)""",
       ("Camera tiger detection",cam.get("lat"),cam.get("lon"),at,cam["id"],cam.get("owner_id"),did,conf,
        cam.get("location",""),at,at)).lastrowid
    if send_notification:
        notify(c,"sighting:"+str(sid),"New sighting","Tiger sighting awaiting verification.",sid=sid)
    return sid

def install(app,db,identity,allow,audit,photo_dir,camera_permission,get_camera,query,evidence_dir):
    init(db)
    # Import prior detections once without sending a burst of historical alerts.
    with db() as c:
        old=c.execute("""SELECT d.id AS detection_id,d.confidence,d.at,c.id,c.owner_id,c.location,
            COALESCE(z.lat,c.lat) AS lat,COALESCE(z.lon,c.lon) AS lon FROM detections d
            JOIN cameras c ON c.id=d.camera_id LEFT JOIN zone_observations z ON z.detection_id=d.id
            LEFT JOIN sightings s ON s.detection_id=d.id WHERE s.id IS NULL""").fetchall()
        for d in old:
            auto_sighting(c,d["detection_id"],dict(d),d["confidence"],d["at"],False)
    photo_dir=Path(photo_dir);photo_dir.mkdir(parents=True,exist_ok=True)
    def row(c,table,ident):
        r=c.execute("SELECT * FROM "+table+" WHERE id=?",(ident,)).fetchone()
        if not r: fail("Record not found",404)
        return r
    def camera_access(c,u,cid):
        if cid is not None: camera_permission(u,get_camera(c,cid))
    def camera_id(c,u,b):
        value=b.get("camera_id")
        if value in (None,""): return None,None
        try: cid=int(value)
        except (ValueError,TypeError): fail("Invalid camera")
        cam=get_camera(c,cid)
        camera_permission(u,cam)
        return cid,cam
    def photo(b):
        data=b.get("photo")
        if not data: return None
        if not isinstance(data,str) or len(data)>7_000_000 or not data.startswith(("data:image/jpeg;base64,","data:image/png;base64,")):
            fail("Upload a JPEG or PNG under 5 MB")
        try:
            from PIL import Image
            from io import BytesIO
            raw=base64.b64decode(data.split(",",1)[1],validate=True)
            with Image.open(BytesIO(raw)) as im:
                if im.width*im.height>25_000_000: raise ValueError()
                im.verify()
        except Exception: fail("Invalid photograph")
        name=uuid.uuid4().hex+".jpg"
        with Image.open(BytesIO(raw)) as im: im.convert("RGB").save(photo_dir/name,"JPEG",quality=90)
        return name
    def can_incident(c,u,iid):
        if u["role"] not in REVIEWERS: fail("Incident access denied",403)
    def sight_access(c,u,s):
        if u["role"] in REVIEWERS or s["reporter"]==u["id"]: return
        if s["camera_id"] is not None:
            camera_access(c,u,s["camera_id"]);return
        fail("Sighting access denied",403)
    def snapshot(c,u):
        if u["role"] in REVIEWERS:
            sights=query(c,"SELECT * FROM sightings WHERE archived=0 ORDER BY id DESC")
            incidents=query(c,"SELECT * FROM incidents ORDER BY id DESC")
        else:
            sights=query(c,"""SELECT s.* FROM sightings s LEFT JOIN cameras c ON c.id=s.camera_id
                WHERE s.archived=0 AND (s.reporter=? OR c.owner_id=? OR (c.member_shared=1 AND c.approved=1 AND c.archived=0))
                ORDER BY s.id DESC""",(u["id"],u["id"]))
            incidents=[]
        ids={i["id"] for i in incidents}
        for item in sights:
            item["has_image"]=bool(item["photo_file"] or item["detection_id"])
            reporter=c.execute("SELECT name FROM users WHERE id=?",(item["reporter"],)).fetchone()
            item["reporter_name"]=reporter[0] if reporter else "Camera"
        for item in incidents:
            linked=c.execute("SELECT detection_id FROM sightings WHERE id=?",(item["sighting_id"],)).fetchone()
            item["has_image"]=bool(item["photo_file"] or (linked and linked[0]))
            reporter=c.execute("SELECT name FROM users WHERE id=?",(item["reporter"],)).fetchone()
            item["reporter_name"]=reporter[0] if reporter else "Not recorded"
            if item["lat"] is None and item["camera_id"]:
                cam=get_camera(c,item["camera_id"])
                if cam: item["lat"],item["lon"],item["location"]=cam["lat"],cam["lon"],cam["location"]
        updates=[r for r in query(c,"SELECT * FROM incident_updates ORDER BY id DESC") if r["incident_id"] in ids]
        notices=query(c,"SELECT * FROM operation_notifications ORDER BY id DESC")
        hidden={r[0] for r in c.execute("SELECT notification_id FROM operation_hides WHERE uid=?",(u["id"],))}
        notices=[n for n in notices if u["role"] in REVIEWERS and n["audience"]=="reviewers" and n["id"] not in hidden]
        reads=[r[0] for r in c.execute("SELECT notification_id FROM operation_reads WHERE uid=?",(u["id"],))]
        return dict(sightings=sights,incidents=incidents,updates=updates,notifications=notices,read_notifications=reads)
    app.state.response_snapshot=snapshot

    @app.post("/api/operations/sightings")
    def add_sighting(request:Request,b:dict):
        u=identity(request);lat,lon=coordinates(b);at=date_value(b,"at")
        animal=string(b,"animal_type",60);loc=string(b,"location",150);desc=string(b,"description")
        with db() as c:
            cid,cam=camera_id(c,u,b)
            image=photo(b)
            sid=c.execute("""INSERT INTO sightings(reporter,description,lat,lon,at,status,animal_type,camera_id,camera_owner,
                location,photo_file,created,updated) VALUES(?,?,?,?,?,'New',?,?,?,?,?,?,?)""",
                (u["id"],desc,lat,lon,at,animal,cid,cam["owner_id"] if cam else None,loc,image,stamp(),stamp())).lastrowid
            notify(c,"sighting:"+str(sid),"New sighting",animal+" sighting awaiting verification.",sid=sid)
            audit(c,u["name"],"Created sighting "+str(sid))
        return {"id":sid}

    @app.post("/api/operations/sightings/{sid}/status")
    def sight_status(sid:int,request:Request,b:dict):
        u=identity(request);allow(u,REVIEWERS)
        status=choice(b,"status",SIGHT[:-1])
        with db() as c:
            s=row(c,"sightings",sid)
            if s["status"]=="Escalated to Incident": fail("Sighting already linked to an incident",409)
            c.execute("UPDATE sightings SET status=?,updated=? WHERE id=?",(status,stamp(),sid))
            if s["status"]!=status:
                notify(c,"sighting-status:"+str(uuid.uuid4()),"Sighting updated","Sighting "+str(sid)+" is "+status,sid=sid)
        return {"ok":True}

    @app.post("/api/operations/incidents")
    def add_incident(request:Request,b:dict):
        u=identity(request);allow(u,MANAGERS)
        title=string(b,"title",150);severity=choice(b,"severity",SEVERITY);desc=string(b,"description")
        with db() as c:
            c.execute("BEGIN IMMEDIATE")
            sid=b.get("sighting_id") or None
            if sid:
                s=row(c,"sightings",sid)
                if s["status"]!="Verified": fail("Only verified sightings can be escalated",409)
                if c.execute("SELECT 1 FROM incidents WHERE sighting_id=?",(sid,)).fetchone(): fail("Sighting already escalated",409)
                cid,lat,lon,loc,animal,at=s["camera_id"],s["lat"],s["lon"],s["location"],s["animal_type"],s["at"]
                image=s["photo_file"]
            else:
                cid,_=camera_id(c,u,b);lat,lon=coordinates(b);loc=string(b,"location",150)
                animal=string(b,"animal_type",60);at=date_value(b,"at");image=photo(b)
            iid=c.execute("""INSERT INTO incidents(title,camera_id,status,opened,sighting_id,animal_type,location,lat,lon,
                at,severity,description,reporter,photo_file,created,updated) VALUES(?,?,'Open',?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (title,cid,stamp(),sid,animal,loc,lat,lon,at,severity,desc,u["id"],image,stamp(),stamp())).lastrowid
            if sid: c.execute("UPDATE sightings SET status='Escalated to Incident',updated=? WHERE id=?",(stamp(),sid))
            timeline(c,iid,u["id"],"Opened",desc)
            notify(c,"incident:"+str(iid),"Incident created",severity+" incident: "+title,sid,iid)
            audit(c,u["name"],"Created incident "+str(iid))
        return {"id":iid}

    @app.post("/api/operations/incidents/{iid}/update")
    def incident_update(iid:int,request:Request,b:dict):
        u=identity(request);allow(u,MANAGERS)
        with db() as c:
            i=row(c,"incidents",iid)
            if i["status"]=="Closed": fail("Incident is closed",409)
            status=choice(b,"status",STAGES)
            severity=choice(b,"severity",SEVERITY)
            note=string(b,"note",1500,False);resolution=string(b,"resolution",1500,False) or i["resolution"] or ""
            if status in ("Resolved","Closed") and not resolution: fail("Record a resolution before closing or resolving")
            if status=="Closed" and i["status"]!="Resolved": fail("Resolve the incident before closing",409)
            if status==i["status"] and severity==i["severity"] and resolution==(i["resolution"] or "") and not note:
                return {"ok":True}
            c.execute("UPDATE incidents SET status=?,severity=?,resolution=?,updated=?,closed=? WHERE id=?",
                      (status,severity,resolution,stamp(),stamp() if status=="Closed" else None,iid))
            event=timeline(c,iid,u["id"],status,note or resolution or "Incident details updated")
            if status!=i["status"] or severity!=i["severity"]:
                notify(c,"incident-update:"+str(event),"Incident "+status,"Incident "+str(iid)+" is "+status+" · "+severity,iid=iid)
        return {"ok":True}

    @app.post("/api/operations/notifications/{nid}/read")
    def read_notice(nid:int,request:Request):
        u=identity(request)
        with db() as c:
            if nid not in {n["id"] for n in snapshot(c,u)["notifications"]}: fail("Notification access denied",403)
            c.execute("INSERT OR IGNORE INTO operation_reads VALUES(?,?)",(u["id"],nid))
        return {"ok":True}

    @app.get("/api/operations/sightings/{sid}/image")
    def sight_image(sid:int,request:Request):
        u=identity(request)
        with db() as c:
            s=row(c,"sightings",sid);sight_access(c,u,s)
            if s["photo_file"]: path=photo_dir/s["photo_file"]
            elif s["detection_id"]:
                d=row(c,"detections",s["detection_id"]);path=evidence_dir()/d["image"]
            else: fail("No photograph available",404)
        if not path.is_file(): fail("Photograph unavailable",404)
        return FileResponse(path,media_type="image/jpeg",headers={"Cache-Control":"private, no-store"})

    @app.get("/api/operations/incidents/{iid}/image")
    def incident_image(iid:int,request:Request):
        u=identity(request)
        with db() as c:
            can_incident(c,u,iid)
            i=row(c,"incidents",iid)
            if i["photo_file"]: path=photo_dir/i["photo_file"]
            elif i["sighting_id"]:
                s=row(c,"sightings",i["sighting_id"])
                if s["photo_file"]: path=photo_dir/s["photo_file"]
                elif s["detection_id"]:
                    d=row(c,"detections",s["detection_id"]);path=evidence_dir()/d["image"]
                else: fail("No photograph available",404)
            else: fail("No photograph available",404)
        if not path.is_file(): fail("Photograph unavailable",404)
        return FileResponse(path,media_type="image/jpeg",headers={"Cache-Control":"private, no-store"})
