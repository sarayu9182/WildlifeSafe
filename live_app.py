from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.responses import FileResponse, Response as Raw, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pathlib import Path
from datetime import datetime, timezone
from urllib.parse import urlparse
from contextlib import contextmanager
from io import BytesIO
import sqlite3, hashlib, hmac, secrets, time, os, json, uuid, math, base64, asyncio, threading, queue, logging
from monitor import CameraMonitor
from siren import LocalSiren

ROOT=Path(__file__).resolve().parent
DATA=ROOT/"data"
EVIDENCE=DATA/"evidence"
EVIDENCE.mkdir(parents=True,exist_ok=True)
siren=LocalSiren(DATA/"sounds")
comparison_queue=queue.Queue(maxsize=12)
comparison_lock=threading.Lock()
comparison_worker=None

def compare_captures():
    while True:
        did,frame,box=comparison_queue.get()
        try:
            score=monitor.reference.score(frame,box)
            if score is not None:
                with db() as c: c.execute("UPDATE detections SET reference_similarity=? WHERE id=?",(score,did))
        except Exception:
            logging.getLogger(__name__).exception("Reference comparison failed")
        finally: comparison_queue.task_done()

def queue_comparison(did,frame,box):
    global comparison_worker
    if os.getenv("WS_REFERENCE_ASYNC","1")=="0" or not (DATA/"reference"/"tiger.png").is_file(): return
    with comparison_lock:
        if comparison_worker is None:
            comparison_worker=threading.Thread(target=compare_captures,daemon=True)
            comparison_worker.start()
    try: comparison_queue.put_nowait((did,frame,box))
    except queue.Full: pass
# The old prototype database is left untouched and is never opened by the live app.
DB=Path(os.getenv("WS_DATABASE",str(DATA/"wildlifesafe_live.db")))
app=FastAPI(title="WildlifeSafe Live")
app.mount("/static",StaticFiles(directory=ROOT/"static"),name="static")
ROLES=("administrator","zoo staff","forest authority","field responder","citizen")
OPS=ROLES[:3]
AUTH=("administrator","forest authority")

def now(): return datetime.now(timezone.utc).isoformat(timespec="seconds")
@contextmanager
def db():
    c=sqlite3.connect(DB,timeout=20)
    c.row_factory=sqlite3.Row
    try:
        with c: yield c
    finally: c.close()
def query(c,sql,args=()): return [dict(r) for r in c.execute(sql,args)]
def audit(c,user,action):
    c.execute("INSERT INTO audit(actor,action,at) VALUES(?,?,?)",(user,action,now()))
def hash_password(p,salt=None):
    salt=salt or secrets.token_hex(16)
    return salt+":"+hashlib.pbkdf2_hmac("sha256",p.encode(),bytes.fromhex(salt),310000).hex()
def valid_password(p,h): return hmac.compare_digest(hash_password(p,h.split(":")[0]),h)
def init():
    with db() as c:
        c.execute("PRAGMA journal_mode=WAL")
        c.executescript("""
        CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY,name TEXT NOT NULL,email TEXT UNIQUE NOT NULL,role TEXT NOT NULL,hash TEXT NOT NULL,lat REAL,lon REAL,failures INTEGER DEFAULT 0,locked REAL DEFAULT 0);
        CREATE TABLE IF NOT EXISTS sessions(token TEXT PRIMARY KEY,uid INTEGER,expires REAL);
        CREATE TABLE IF NOT EXISTS recordings(id TEXT PRIMARY KEY,camera_id INTEGER NOT NULL,started REAL NOT NULL,duration REAL NOT NULL);
        CREATE INDEX IF NOT EXISTS idx_recordings_camera_time ON recordings(camera_id,started);
        CREATE TABLE IF NOT EXISTS cameras(id INTEGER PRIMARY KEY,name TEXT,location TEXT,source_type TEXT,source TEXT,lat REAL,lon REAL,line REAL DEFAULT .55,enabled INTEGER DEFAULT 0);
        CREATE TABLE IF NOT EXISTS detections(id INTEGER PRIMARY KEY,camera_id INTEGER,level TEXT,confidence REAL,at TEXT,track TEXT,box TEXT,frame_w INTEGER,frame_h INTEGER,image TEXT,status TEXT DEFAULT 'Pending',incident_id INTEGER);
        CREATE TABLE IF NOT EXISTS incidents(id INTEGER PRIMARY KEY,title TEXT,camera_id INTEGER,status TEXT,opened TEXT,closed TEXT);
        CREATE TABLE IF NOT EXISTS sightings(id INTEGER PRIMARY KEY,reporter INTEGER,description TEXT,lat REAL,lon REAL,at TEXT,status TEXT,photo TEXT);
        CREATE TABLE IF NOT EXISTS tasks(id INTEGER PRIMARY KEY,incident_id INTEGER,uid INTEGER,status TEXT,at TEXT);
        CREATE TABLE IF NOT EXISTS alerts(id INTEGER PRIMARY KEY,incident_id INTEGER,level TEXT,message TEXT,area TEXT,language TEXT,at TEXT);
        CREATE TABLE IF NOT EXISTS audit(id INTEGER PRIMARY KEY,actor TEXT,action TEXT,at TEXT);
        CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY,value TEXT);
        CREATE TABLE IF NOT EXISTS invites(token TEXT PRIMARY KEY,email TEXT,name TEXT,role TEXT,expires REAL);
        CREATE TABLE IF NOT EXISTS registrations(token TEXT PRIMARY KEY,email TEXT UNIQUE,name TEXT,hash TEXT,lat REAL,lon REAL,expires REAL);
        CREATE TABLE IF NOT EXISTS emergency_ack(detection_id INTEGER PRIMARY KEY,uid INTEGER,at TEXT);
        CREATE TABLE IF NOT EXISTS zone_observations(
          detection_id INTEGER PRIMARY KEY,camera_id INTEGER,zone INTEGER,corridor TEXT,
          lat REAL,lon REAL,observed_at REAL,previous_id INTEGER);
        CREATE INDEX IF NOT EXISTS idx_zone_route ON zone_observations(corridor,observed_at,zone);
        CREATE TABLE IF NOT EXISTS notification_meta(uid INTEGER,detection_id INTEGER,note TEXT DEFAULT '',hidden INTEGER DEFAULT 0,PRIMARY KEY(uid,detection_id));
        CREATE TABLE IF NOT EXISTS notification_reads(uid INTEGER,detection_id INTEGER,PRIMARY KEY(uid,detection_id));
        CREATE TABLE IF NOT EXISTS track_samples(id INTEGER PRIMARY KEY,camera_id INTEGER,track TEXT,at TEXT,x REAL,y REAL,box TEXT,frame_w INTEGER,frame_h INTEGER);
        CREATE INDEX IF NOT EXISTS idx_track_samples ON track_samples(camera_id,track,id);
        CREATE INDEX IF NOT EXISTS idx_detection_track ON detections(camera_id,track);
        """)
        for table, additions in {
            "users":{"disabled":"INTEGER DEFAULT 0"},
            "cameras":{"camera_type":"TEXT DEFAULT ''","gate_state":"TEXT DEFAULT 'Unknown'","member_shared":"INTEGER DEFAULT 0","archived":"INTEGER DEFAULT 0","zone":"INTEGER DEFAULT 1","corridor":"TEXT DEFAULT ''","owner_id":"INTEGER","approved":"INTEGER DEFAULT 1","shared":"INTEGER DEFAULT 1"},
            "sightings":{"archived":"INTEGER DEFAULT 0"},
            "detections":{"camera_type":"TEXT DEFAULT ''","gate_state":"TEXT DEFAULT 'Unknown'","reference_similarity":"REAL","archived":"INTEGER DEFAULT 0","notes":"TEXT DEFAULT ''"},
        }.items():
            existing={r["name"] for r in c.execute("PRAGMA table_info("+table+")")}
            for name,definition in additions.items():
                if name not in existing: c.execute("ALTER TABLE "+table+" ADD COLUMN "+name+" "+definition)
        columns={r["name"] for r in c.execute("PRAGMA table_info(alerts)")}
        for name in ("center_lat","center_lon","radius_km"):
            if name not in columns: c.execute("ALTER TABLE alerts ADD COLUMN "+name+" REAL")
def config():
    with db() as c: cfg=dict(c.execute("SELECT key,value FROM settings").fetchall())
    bundled=ROOT/"models"/"tiger-world.pt"
    if not os.getenv("WS_DISABLE_BUNDLED_MODEL") and not cfg.get("model_path") and bundled.is_file():
        cfg["model_path"]=str(bundled)
    if cfg.get("model_path")==str(bundled):
        cfg.setdefault("confidence","0.15")
    return cfg
def record(cam,level,conf,box,size,frame,track,similarity=None):
    import cv2
    key=uuid.uuid4().hex
    ok,encoded=cv2.imencode(".jpg",frame,[cv2.IMWRITE_JPEG_QUALITY,90])
    if not ok: raise RuntimeError("Could not encode evidence")
    filename=key+".jpg"
    (EVIDENCE/filename).write_bytes(encoded.tobytes())
    with db() as c:
        did=c.execute("INSERT INTO detections(camera_id,level,confidence,at,track,box,frame_w,frame_h,image,reference_similarity,camera_type,gate_state) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                  (cam["id"],level,conf,now(),track,json.dumps(box),size[0],size[1],filename,similarity,cam.get("camera_type",""),cam.get("gate_state","Unknown"))).lastrowid
        zone=int(cam.get("zone",1));corridor=str(cam.get("corridor","") or "").strip()
        stamp=time.time();previous=None
        if corridor:
            setting=c.execute("SELECT value FROM settings WHERE key='zone_window_minutes'").fetchone()
            window=float(setting[0]) if setting else 30
            prior=c.execute("""SELECT detection_id FROM zone_observations
                WHERE corridor=? AND camera_id<>? AND observed_at>=?
                ORDER BY observed_at DESC LIMIT 1""",(corridor,cam["id"],stamp-window*60)).fetchone()
            if prior: previous=prior[0]
        position=c.execute("SELECT lat,lon FROM cameras WHERE id=?",(cam["id"],)).fetchone()
        lat,lon=(position["lat"],position["lon"]) if position else (cam.get("lat"),cam.get("lon"))
        c.execute("INSERT INTO zone_observations VALUES(?,?,?,?,?,?,?,?)",
                  (did,cam["id"],zone,corridor,lat,lon,stamp,previous))
        audit(c,"Camera "+cam["name"],level+" · tiger detected")
    if level=="Emergency zone": siren.start(did)
    elif level!="Entrance observation" and similarity is None: queue_comparison(did,frame,box)

def record_track(cam,track,x,y,box,w,h):
    with db() as c:
        c.execute("INSERT INTO track_samples(camera_id,track,at,x,y,box,frame_w,frame_h) VALUES(?,?,?,?,?,?,?,?)",
                  (cam["id"],track,now(),x,y,json.dumps(box),w,h))

init()
monitor=CameraMonitor(ROOT,config,record,record_track)
from recording import VideoRecorder
RECORDINGS=Path(os.getenv("WS_RECORDINGS_DIR",str(DB.parent/"recordings")))
def save_segment(cid,name,started,duration):
    with db() as c:
        c.execute("INSERT OR REPLACE INTO recordings VALUES(?,?,?,?)",(name,cid,started,duration))
recorder=VideoRecorder(RECORDINGS,save_segment)
monitor.recorder=recorder

@app.on_event("startup")
def start_cameras():
    with db() as c: cams=query(c,"SELECT * FROM cameras WHERE enabled=1 AND archived=0 AND approved=1")
    for cam in cams: monitor.start(cam)
@app.on_event("shutdown")
def stop_cameras():
    monitor.stop_all()
    recorder.stop_all()
    siren.stop()

def identity(request):
    token=request.cookies.get("ws_session","")
    with db() as c:
        u=c.execute("SELECT u.id,u.name,u.email,u.role,u.lat,u.lon FROM users u JOIN sessions s ON s.uid=u.id WHERE s.token=? AND s.expires>? AND u.disabled=0",(token,time.time())).fetchone()
    if not u: raise HTTPException(401,"Sign in to continue")
    return dict(u)
def allow(u,roles):
    if u["role"] not in roles: raise HTTPException(403,"Permission denied")
def sign_in(c,response,uid):
    token=secrets.token_urlsafe(32)
    c.execute("INSERT INTO sessions VALUES(?,?,?)",(token,uid,time.time()+28800))
    response.set_cookie("ws_session",token,httponly=True,samesite="strict",secure=os.getenv("WS_HTTPS")=="1",max_age=28800)
def coords(b):
    try:
        lat,lon=float(b["lat"]),float(b["lon"])
        if not (-85<=lat<=85 and -180<=lon<=180): raise ValueError()
        return lat,lon
    except (KeyError,TypeError,ValueError): raise HTTPException(400,"Enter valid latitude and longitude")
def text_field(b,key,limit=200):
    s=str(b.get(key,"")).strip()
    if not s or len(s)>limit: raise HTTPException(400,"Enter a valid "+key)
    return s
def email_field(b):
    s=text_field(b,"email",254).lower()
    if "@" not in s or "." not in s.split("@")[-1]: raise HTTPException(400,"Enter a valid email")
    return s
def new_password(b):
    p=str(b.get("password",""))
    if len(p)<12 or len(p)>256: raise HTTPException(400,"Use a password of 12 to 256 characters")
    return hash_password(p)

@app.get("/")
def home(): return FileResponse(ROOT/"static"/"index.html")
@app.get("/api/bootstrap")
def bootstrap():
    with db() as c:
        ready=bool(c.execute("SELECT 1 FROM users LIMIT 1").fetchone())
        return {"setup_required":not ready,"registration_available":ready,
                "email_verification":bool(os.getenv("WS_SMTP_HOST") and os.getenv("WS_PUBLIC_URL")) or os.getenv("WS_REQUIRE_EMAIL_VERIFICATION")=="1"}
@app.post("/api/setup")
def setup(request:Request,response:Response,b:dict):
    if not request.client or request.client.host not in ("127.0.0.1","::1","testclient"):
        raise HTTPException(403,"Initial setup must be completed on the local computer")
    name=text_field(b,"name");email=email_field(b);pw=new_password(b)
    with db() as c:
        c.execute("BEGIN IMMEDIATE")
        if c.execute("SELECT 1 FROM users LIMIT 1").fetchone(): raise HTTPException(409,"Setup already completed")
        uid=c.execute("INSERT INTO users(name,email,role,hash) VALUES(?,?,'administrator',?)",(name,email,pw)).lastrowid
        audit(c,name,"Created initial administrator")
        sign_in(c,response,uid)
    return {"ok":True}
@app.post("/api/login")
def login(response:Response,b:dict):
    email=email_field(b)
    with db() as c:
        u=c.execute("SELECT * FROM users WHERE email=? AND disabled=0",(email,)).fetchone()
        if u and u["locked"]>time.time(): raise HTTPException(429,"Account temporarily locked")
        if not u or not valid_password(str(b.get("password","")),u["hash"]):
            if u:
                n=u["failures"]+1
                c.execute("UPDATE users SET failures=?,locked=? WHERE id=?",(0 if n>=5 else n,time.time()+60 if n>=5 else 0,u["id"]))
                c.commit()
            raise HTTPException(401,"Invalid email or password")
        c.execute("UPDATE users SET failures=0,locked=0 WHERE id=?",(u["id"],))
        sign_in(c,response,u["id"]);audit(c,u["name"],"Signed in")
    return {"ok":True}
@app.post("/api/logout")
def logout(request:Request,response:Response):
    with db() as c: c.execute("DELETE FROM sessions WHERE token=?",(request.cookies.get("ws_session",""),))
    response.delete_cookie("ws_session")
    return {"ok":True}

@app.post("/api/register")
def register(b:dict):
    import smtplib
    from email.message import EmailMessage
    host=os.getenv("WS_SMTP_HOST");url=os.getenv("WS_PUBLIC_URL","").rstrip("/")
    if b.get("consent") is not True: raise HTTPException(400,"Location consent is required")
    name=text_field(b,"name");email=email_field(b);lat,lon=coords(b);pw=new_password(b)
    if not host or not url:
        if os.getenv("WS_REQUIRE_EMAIL_VERIFICATION")=="1":
            raise HTTPException(503,"Email verification is not configured")
        try:
            with db() as c:
                if not c.execute("SELECT 1 FROM users LIMIT 1").fetchone(): raise HTTPException(409,"Complete administrator setup first")
                c.execute("INSERT INTO users(name,email,role,hash,lat,lon) VALUES(?,?,'citizen',?,?,?)",(name,email,pw,lat,lon))
                audit(c,name,"Registered local citizen account")
        except sqlite3.IntegrityError: raise HTTPException(409,"Email already registered")
        return {"ok":True,"verification_required":False}
    token=secrets.token_urlsafe(32);digest=hashlib.sha256(token.encode()).hexdigest()
    with db() as c:
        if not c.execute("SELECT 1 FROM users LIMIT 1").fetchone(): raise HTTPException(409,"Complete administrator setup first")
        if c.execute("SELECT 1 FROM users WHERE email=?",(email,)).fetchone(): raise HTTPException(409,"Email already registered")
        c.execute("INSERT OR REPLACE INTO registrations VALUES(?,?,?,?,?,?,?)",(digest,email,name,pw,lat,lon,time.time()+1800))
    msg=EmailMessage()
    msg["From"]=os.getenv("WS_MAIL_FROM","wildlifesafe@localhost");msg["To"]=email
    msg["Subject"]="Verify your WildlifeSafe account"
    msg.set_content("Verify your account within 30 minutes: "+url+"/?verify="+token)
    try:
        with smtplib.SMTP(host,int(os.getenv("WS_SMTP_PORT","587")),timeout=15) as smtp:
            smtp.starttls()
            if os.getenv("WS_SMTP_USER"): smtp.login(os.environ["WS_SMTP_USER"],os.environ["WS_SMTP_PASSWORD"])
            smtp.send_message(msg)
    except Exception: raise HTTPException(503,"Verification email could not be sent")
    return {"ok":True,"verification_required":True}

@app.post("/api/verify")
def verify(b:dict):
    digest=hashlib.sha256(str(b.get("token","")).encode()).hexdigest()
    with db() as c:
        c.execute("BEGIN IMMEDIATE")
        r=c.execute("SELECT * FROM registrations WHERE token=? AND expires>?",(digest,time.time())).fetchone()
        if not r: raise HTTPException(400,"Verification link is invalid or expired")
        try:
            c.execute("INSERT INTO users(name,email,role,hash,lat,lon) VALUES(?,?,'citizen',?,?,?)",
                      (r["name"],r["email"],r["hash"],r["lat"],r["lon"]))
        except sqlite3.IntegrityError: raise HTTPException(409,"Account already exists")
        c.execute("DELETE FROM registrations WHERE token=?",(digest,))
        audit(c,r["name"],"Verified citizen registration")
    return {"ok":True}

def camera_permission(u,cam,write=False):
    if not cam or (cam["archived"] and write): raise HTTPException(404,"Camera not found")
    if u["role"]=="administrator": return
    if not write and u["role"] in OPS and cam["shared"]: return
    if cam["owner_id"]==u["id"]: return
    if not write and u["role"]=="citizen" and cam["member_shared"] and cam["approved"] and cam["shared"] and not cam["archived"]: return
    raise HTTPException(403,"Camera access denied")

def get_camera(c,cid):
    return c.execute("SELECT * FROM cameras WHERE id=?",(cid,)).fetchone()

def camera_scope(u,alias="c"):
    if u["role"] in OPS: return f"({alias}.shared=1 OR {alias}.owner_id=?)",(u["id"],)
    if u["role"]=="citizen": return f"({alias}.owner_id=? OR ({alias}.member_shared=1 AND {alias}.approved=1 AND {alias}.shared=1 AND {alias}.archived=0))",(u["id"],)
    raise HTTPException(403,"Camera access denied")

def detection_permission(c,u,did):
    d=c.execute("SELECT * FROM detections WHERE id=?",(did,)).fetchone()
    if not d: raise HTTPException(404,"Detection not found")
    camera_permission(u,get_camera(c,d["camera_id"]))
    return d

def network_state(c,u,result):
    scope,args=camera_scope(u)
    cams=query(c,"SELECT c.*,u.name AS owner_name FROM cameras c LEFT JOIN users u ON u.id=c.owner_id WHERE c.archived=0 AND "+scope+" ORDER BY c.id",args)
    for cam in cams:
        frame,status=monitor.latest(cam["id"])
        health=monitor.health(cam["id"])
        cam["health"]=health
        cam["recording_status"]=recorder.status(cam["id"])
        if health["frame_age"] is not None and health["frame_age"]>10:
            status="Stream stalled"
            frame=None
        cam["status"]=status if cam["approved"] else "Awaiting administrator approval"
        cam["has_frame"]=bool(frame) and bool(cam["approved"])
        cam["active_tracks"]=[{"id":t["id"],"level":t["level"],"confidence":t.get("confidence"),"direction":t.get("direction")} for t in monitor.tracking(cam["id"])] if cam["approved"] and frame else []
        cam.pop("source",None)
    result["cameras"]=cams
    accounts=c.execute("SELECT COUNT(*) FROM users WHERE disabled=0").fetchone()[0] if u["role"] in OPS else 1
    result["network_summary"]={"cameras":len(cams),"members":len({x["owner_id"] for x in cams if x["owner_id"] is not None}),
                               "registered_accounts":accounts,"live":sum(x["has_frame"] for x in cams)}
    ds=""" FROM detections d JOIN cameras c ON c.id=d.camera_id
            LEFT JOIN zone_observations z ON z.detection_id=d.id
            LEFT JOIN emergency_ack a ON a.detection_id=d.id WHERE d.archived=0 AND """+scope
    cols="SELECT d.*,c.name AS camera_name,c.location AS camera_location,z.corridor,z.zone,z.previous_id,a.at AS acknowledged_at"
    result["detections"]=query(c,cols+ds+" AND d.level NOT IN ('Home observation','Zone 1') ORDER BY d.id DESC LIMIT 150",args)
    result["emergency_events"]=query(c,cols+ds+" AND d.level='Emergency zone' ORDER BY d.id DESC LIMIT 150",args)
    links="""SELECT a.lat AS from_lat,a.lon AS from_lon,b.lat AS to_lat,b.lon AS to_lon,
         a.camera_id AS from_camera,b.camera_id AS to_camera,b.zone,b.corridor,b.observed_at
         FROM zone_observations b JOIN zone_observations a ON a.detection_id=b.previous_id
         JOIN cameras ca ON ca.id=a.camera_id JOIN cameras cb ON cb.id=b.camera_id
         WHERE b.observed_at>=? """
    if u["role"] not in OPS:
        links+=" AND (ca.owner_id=? OR (ca.member_shared=1 AND ca.approved=1 AND ca.shared=1)) AND (cb.owner_id=? OR (cb.member_shared=1 AND cb.approved=1 AND cb.shared=1))"
        linkargs=(time.time()-86400,u["id"],u["id"])
    else: links+=" AND ca.shared=1 AND cb.shared=1";linkargs=(time.time()-86400,)
    result["zone_links"]=query(c,links+" ORDER BY b.observed_at DESC LIMIT 150",linkargs)
    result["notification_meta"]={str(r["detection_id"]):dict(r) for r in c.execute("SELECT detection_id,note,hidden FROM notification_meta WHERE uid=?",(u["id"],))}
    result["read_notifications"]=[r[0] for r in c.execute("SELECT detection_id FROM notification_reads WHERE uid=? ORDER BY detection_id DESC LIMIT 1000",(u["id"],))]

@app.get("/api/state")
def state(request:Request):
    u=identity(request)
    with db() as c:
        result={"user":u,"time":now(),"model_status":monitor.model_status()}
        if u["role"] in OPS or u["role"]=="citizen": network_state(c,u,result)
        if u["role"] in OPS:
            result["incidents"]=query(c,"SELECT * FROM incidents ORDER BY id DESC LIMIT 100")
            result["sightings"]=query(c,"SELECT * FROM sightings WHERE archived=0 ORDER BY id DESC LIMIT 100")
            result["alerts"]=query(c,"SELECT * FROM alerts ORDER BY id DESC LIMIT 100")
            result["tasks"]=query(c,"SELECT t.*,u.name FROM tasks t JOIN users u ON u.id=t.uid ORDER BY t.id DESC")
            result["responders"]=query(c,"SELECT id,name FROM users WHERE role='field responder' AND disabled=0")
        elif u["role"]=="field responder":
            result["tasks"]=query(c,"SELECT * FROM tasks WHERE uid=? ORDER BY id DESC",(u["id"],))
            result["incidents"]=query(c,"SELECT * FROM incidents WHERE id IN (SELECT incident_id FROM tasks WHERE uid=?)",(u["id"],))
        else:
            result["sightings"]=query(c,"SELECT * FROM sightings WHERE reporter=? AND archived=0 ORDER BY id DESC LIMIT 100",(u["id"],))
            messages=query(c,"SELECT * FROM alerts ORDER BY id DESC LIMIT 100")
            result["alerts"]=[]
            for a in messages:
                if a["area"]=="All areas" or (u["lat"] is not None and u["lon"] is not None and
                    a["center_lat"] is not None and distance_km(u["lat"],u["lon"],a["center_lat"],a["center_lon"])<=a["radius_km"]):
                    result["alerts"].append({k:a[k] for k in ("id","level","message","area","language","at")})
        if u["role"]=="administrator":
            result["reference_error"]=monitor.reference.error
            result["settings"]={k:v for k,v in config().items() if k in ("model_path","confidence","reference_min","zone_window_minutes","confirmation_frames")}
            result["users"]=query(c,"SELECT id,name,email,role FROM users WHERE disabled=0")
            result["audit"]=query(c,"SELECT * FROM audit ORDER BY id DESC LIMIT 100")
    return result

def distance_km(lat1,lon1,lat2,lon2):
    a,b=math.radians(lat1),math.radians(lat2)
    dlat=b-a;dlon=math.radians(lon2-lon1)
    h=math.sin(dlat/2)**2+math.cos(a)*math.cos(b)*math.sin(dlon/2)**2
    return 6371*2*math.asin(min(1,math.sqrt(h)))

@app.post("/api/home-area")
def home_area(request:Request,b:dict):
    u=identity(request);lat,lon=coords(b)
    if b.get("consent") is not True: raise HTTPException(400,"Location consent required")
    with db() as c:
        c.execute("UPDATE users SET lat=?,lon=? WHERE id=?",(lat,lon,u["id"]))
        audit(c,u["name"],"Updated home area")
    return {"ok":True}

@app.get("/api/cameras/{cid}/frame")
def frame(cid:int,request:Request):
    u=identity(request)
    with db() as c:
        cam=get_camera(c,cid);camera_permission(u,cam)
        if not cam["approved"]: raise HTTPException(403,"Camera is awaiting approval")
    jpeg,status=monitor.latest(cid)
    if not jpeg: raise HTTPException(404,"No live frame")
    return Raw(jpeg,media_type="image/jpeg",headers={"Cache-Control":"no-store"})

@app.get("/api/recordings")
def list_recordings(request:Request,camera_id:int=None,before:float=None):
    u=identity(request)
    scope,args=camera_scope(u)
    sql="""SELECT r.id,r.camera_id,r.started,r.duration,c.name AS camera_name,c.location
           FROM recordings r JOIN cameras c ON c.id=r.camera_id WHERE """+scope
    params=list(args)
    if camera_id is not None: sql+=" AND r.camera_id=?";params.append(camera_id)
    if before is not None: sql+=" AND r.started<?";params.append(before)
    with db() as c:
        return {"recordings":query(c,sql+" ORDER BY r.started DESC LIMIT 200",params)}

@app.get("/api/recordings/{name}")
def play_recording(name:str,request:Request):
    u=identity(request)
    if len(name)!=36 or not name.endswith(".mp4") or any(ch not in "0123456789abcdef" for ch in name[:-4]):
        raise HTTPException(404,"Recording not found")
    with db() as c:
        row=c.execute("SELECT camera_id FROM recordings WHERE id=?",(name,)).fetchone()
        if not row: raise HTTPException(404,"Recording not found")
        camera_permission(u,get_camera(c,row["camera_id"]))
    path=RECORDINGS/name
    if not path.is_file(): raise HTTPException(404,"Recording file not found")
    return FileResponse(path,media_type="video/mp4",headers={"Cache-Control":"private, no-store"})
@app.get("/api/evidence/{filename}")
def evidence(filename:str,request:Request):
    u=identity(request)
    if len(filename)!=36 or not filename.endswith(".jpg") or not all(x in "0123456789abcdef" for x in filename[:-4]):
        raise HTTPException(404,"Evidence not found")
    with db() as c:
        row=c.execute("SELECT id FROM detections WHERE image=?",(filename,)).fetchone()
        if not row: raise HTTPException(404,"Evidence not found")
        detection_permission(c,u,row["id"])
    path=EVIDENCE/filename
    if not path.is_file(): raise HTTPException(404,"Evidence not found")
    return FileResponse(path,media_type="image/jpeg",headers={"Cache-Control":"private, no-store"})

@app.get("/api/detections/{did}/capture")
def capture(did:int,request:Request):
    u=identity(request)
    from PIL import Image, ImageDraw
    with db() as c: d=detection_permission(c,u,did)
    if not d: raise HTTPException(404,"Detection not found")
    path=EVIDENCE/d["image"]
    if not path.is_file(): raise HTTPException(404,"Evidence not found")
    with Image.open(path) as original:
        im=original.convert("RGB")
    draw=ImageDraw.Draw(im)
    box=json.loads(d["box"])
    color={"Zone 1":"#9bdf86","Zone 2":"#9bdf86","Zone 3":"#ffbd53","Emergency zone":"#ff6553","Low alert":"#9bdf86","High alert":"#ffbd53","Red alert":"#ff6553"}.get(d["level"],"#ffffff")
    draw.rectangle(box,outline=color,width=max(2,im.width//350))
    label=f"Tiger {d['track'][:6]}  {d['confidence']:.0%}  |  {d['level']}  |  {d['at']}"
    bounds=draw.textbbox((0,0),label)
    draw.rectangle((0,0,min(im.width,bounds[2]+16),bounds[3]+12),fill="#173d31")
    draw.text((8,5),label,fill="white")
    out=BytesIO();im.save(out,format="JPEG",quality=92)
    return Raw(out.getvalue(),media_type="image/jpeg",headers={
        "Content-Disposition":f'attachment; filename="tiger-capture-{did}.jpg"',"Cache-Control":"private, no-store"})

@app.get("/api/cameras/{cid}/tracks")
def camera_tracks(cid:int,request:Request):
    u=identity(request)
    with db() as c:
        camera_permission(u,get_camera(c,cid))
        tracks=query(c,"""SELECT track,MIN(at) AS first_seen,MAX(at) AS last_seen,COUNT(*) AS samples
            FROM track_samples WHERE camera_id=? GROUP BY track ORDER BY MAX(id) DESC LIMIT 100""",(cid,))
    active={t["id"] for t in monitor.tracking(cid)}
    for t in tracks: t["active"]=t["track"] in active
    return {"tracks":tracks}

@app.get("/api/cameras/{cid}/tracks/{track}")
def track_history(cid:int,track:str,request:Request):
    u=identity(request)
    with db() as c: camera_permission(u,get_camera(c,cid))
    if len(track)!=32 or any(ch not in "0123456789abcdef" for ch in track): raise HTTPException(400,"Invalid track ID")
    with db() as c:
        samples=query(c,"SELECT at,x,y,box,frame_w,frame_h FROM track_samples WHERE camera_id=? AND track=? ORDER BY id DESC LIMIT 2000",(cid,track))
        event=c.execute("SELECT image FROM detections WHERE camera_id=? AND track=? ORDER BY id DESC LIMIT 1",(cid,track)).fetchone()
    return {"track":track,"samples":list(reversed(samples)),"image":event["image"] if event else None}

@app.post("/api/settings")
def settings(request:Request,b:dict):
    u=identity(request);allow(u,("administrator",))
    path=str(b.get("model_path","")).strip()
    if path and (not Path(path).is_file() or Path(path).suffix.lower()!=".pt"):
        raise HTTPException(400,"Select an existing local .pt file on the server")
    try: conf=float(b.get("confidence",.55))
    except (ValueError,TypeError): raise HTTPException(400,"Invalid confidence")
    if not .1<=conf<=.99: raise HTTPException(400,"Confidence must be 0.10–0.99")
    try: reference_min=float(b.get("reference_min",0))
    except (ValueError,TypeError): raise HTTPException(400,"Invalid reference similarity")
    if not 0<=reference_min<=1: raise HTTPException(400,"Reference similarity must be between 0 and 1")
    try: zone_window=int(b.get("zone_window_minutes",30))
    except (ValueError,TypeError): raise HTTPException(400,"Invalid route time window")
    if not 1<=zone_window<=1440: raise HTTPException(400,"Route window must be 1 to 1440 minutes")
    try: confirmation=int(b.get("confirmation_frames",1))
    except (ValueError,TypeError): raise HTTPException(400,"Invalid confirmation frame count")
    if not 1<=confirmation<=5: raise HTTPException(400,"Confirmation frames must be 1 to 5")
    if reference_min>0 and not (DATA/"reference"/"tiger.png").is_file():
        raise HTTPException(400,"A reference image is required")
    with db() as c:
        old=dict(c.execute("SELECT key,value FROM settings").fetchall())
        c.execute("INSERT OR REPLACE INTO settings VALUES('model_path',?)",(path,))
        c.execute("INSERT OR REPLACE INTO settings VALUES('confidence',?)",(str(conf),))
        c.execute("INSERT OR REPLACE INTO settings VALUES('reference_min',?)",(str(reference_min),))
        c.execute("INSERT OR REPLACE INTO settings VALUES('zone_window_minutes',?)",(str(zone_window),))
        c.execute("INSERT OR REPLACE INTO settings VALUES('confirmation_frames',?)",(str(confirmation),))
        audit(c,u["name"],"Updated tiger model settings")
        cams=query(c,"SELECT * FROM cameras WHERE enabled=1 AND archived=0 AND approved=1")
    if old.get("model_path","")!=path:
        for cam in cams: monitor.stop(cam["id"])
        for cam in cams: monitor.start(cam)
    return {"ok":True}
@app.post("/api/model-test")
def model_test(request:Request):
    allow(identity(request),("administrator",))
    try: monitor.load_model(config().get("model_path",""))
    except Exception as e: raise HTTPException(400,str(e)[:200])
    return {"ok":True}

def zone_fields(b):
    try: zone=int(b.get("zone",1))
    except (ValueError,TypeError): raise HTTPException(400,"Invalid zone")
    if zone not in (1,2,3,4): raise HTTPException(400,"Zone must be 1 to 4")
    corridor=str(b.get("corridor","") or "").strip()
    if len(corridor)>100: raise HTTPException(400,"Route name is too long")
    if zone!=1 and not corridor: raise HTTPException(400,"Enter a route name for an outside camera")
    return zone,corridor

CAMERA_TYPES=("Forest Entrance Camera","Village Border Camera","Forest Checkpost Camera",
              "Residential Area Camera","Highway Crossing Camera")

def camera_profile(b):
    kind=str(b.get("camera_type","") or "")
    gate=str(b.get("gate_state","Unknown") or "Unknown")
    if kind and kind not in CAMERA_TYPES: raise HTTPException(400,"Invalid camera location type")
    if gate not in ("Open","Closed","Unknown"): raise HTTPException(400,"Invalid gate status")
    return kind,gate if kind=="Forest Entrance Camera" else "Unknown"

def check_home_camera(c,zone,corridor,exclude=None):
    if zone==1 and corridor:
        other=c.execute("SELECT id FROM cameras WHERE archived=0 AND zone=1 AND corridor=? AND id<>? LIMIT 1",
                        (corridor,exclude or -1)).fetchone()
        if other: raise HTTPException(409,"This route already has a home camera")

@app.post("/api/cameras")
def add_camera(request:Request,b:dict):
    u=identity(request);allow(u,("administrator","citizen"))
    member=u["role"]=="citizen"
    if member and b.get("share_consent") is not True: raise HTTPException(400,"Consent to share the live feed with operators is required")
    name=text_field(b,"name");loc=text_field(b,"location");lat,lon=coords(b)
    zone,corridor=zone_fields(b)
    kind,gate=camera_profile(b)
    if kind: zone=2
    typ=b.get("source_type");src=text_field(b,"source",1000)
    if member and typ not in ("browser","rtsp"): raise HTTPException(400,"Members can add browser webcams or RTSP cameras")
    approved=0 if member and typ=="rtsp" else 1
    if typ=="browser":
        src="0"
    elif typ=="webcam":
        if not src.isdigit() or int(src)>32: raise HTTPException(400,"Webcam index must be 0–32")
    elif typ=="rtsp":
        if urlparse(src).scheme not in ("rtsp","rtsps") or not urlparse(src).hostname: raise HTTPException(400,"Enter an RTSP URL")
    elif typ=="file":
        if not Path(src).is_file(): raise HTTPException(400,"Video file not found on server")
    else: raise HTTPException(400,"Invalid source type")
    try: line=float(b.get("line",.55))
    except (TypeError,ValueError): raise HTTPException(400,"Invalid boundary")
    if not .05<=line<=.95: raise HTTPException(400,"Boundary must be between 0.05 and 0.95")
    with db() as c:
        check_home_camera(c,zone,corridor)
        cid=c.execute("""INSERT INTO cameras(name,location,source_type,source,lat,lon,line,zone,corridor,enabled,owner_id,approved,shared)
            VALUES(?,?,?,?,?,?,?,?,?,?,?,?,1)""",(name,loc,typ,src,lat,lon,line,zone,corridor,approved,u["id"],approved)).lastrowid
        c.execute("UPDATE cameras SET camera_type=?,gate_state=? WHERE id=?",(kind,gate,cid))
        if b.get("member_share_consent") is True:
            c.execute("UPDATE cameras SET member_shared=1 WHERE id=?",(cid,))
        audit(c,u["name"],"Added camera "+name)
        cam=dict(c.execute("SELECT * FROM cameras WHERE id=?",(cid,)).fetchone())
    if approved: monitor.start(cam)
    return {"id":cid,"approved":bool(approved)}

@app.post("/api/cameras/{cid}/edit")
def edit_camera(cid:int,request:Request,b:dict):
    u=identity(request)
    name=text_field(b,"name");loc=text_field(b,"location");lat,lon=coords(b)
    zone,corridor=zone_fields(b)
    kind,gate=camera_profile(b)
    if kind: zone=2
    typ=b.get("source_type")
    src=str(b.get("source","")).strip()
    with db() as c:
        cam=c.execute("SELECT * FROM cameras WHERE id=?",(cid,)).fetchone()
        camera_permission(u,cam,write=True)
        if u["role"]=="citizen" and typ not in ("browser","rtsp"): raise HTTPException(400,"Invalid member camera source")
        check_home_camera(c,zone,corridor,cid)
        if not src: src=cam["source"]
        if typ=="browser":
            src="0"
        elif typ=="webcam":
            if not src.isdigit() or int(src)>32: raise HTTPException(400,"Invalid webcam index")
        elif typ=="rtsp":
            if urlparse(src).scheme not in ("rtsp","rtsps") or not urlparse(src).hostname: raise HTTPException(400,"Invalid RTSP URL")
        elif typ=="file":
            if not Path(src).is_file(): raise HTTPException(400,"Video file not found")
        else: raise HTTPException(400,"Invalid source type")
        if cam["enabled"]: monitor.stop(cid)
        approved=cam["approved"]
        if u["role"]=="citizen" and typ=="rtsp" and (typ!=cam["source_type"] or src!=cam["source"]): approved=0
        if typ=="browser": approved=1
        c.execute("UPDATE cameras SET name=?,location=?,lat=?,lon=?,source_type=?,source=?,zone=?,corridor=?,approved=?,enabled=? WHERE id=?",
                  (name,loc,lat,lon,typ,src,zone,corridor,approved,int(bool(cam["enabled"]) and bool(approved)),cid))
        if "camera_type" in b:
            c.execute("UPDATE cameras SET camera_type=?,gate_state=? WHERE id=?",(kind,gate,cid))
        audit(c,u["name"],"Updated camera "+name)
        updated=dict(c.execute("SELECT * FROM cameras WHERE id=?",(cid,)).fetchone())
    if updated["enabled"]: monitor.start(updated)
    return {"ok":True}
@app.post("/api/cameras/{cid}/control")
def control(cid:int,request:Request,b:dict):
    u=identity(request)
    with db() as c:
        cam=c.execute("SELECT * FROM cameras WHERE id=?",(cid,)).fetchone()
        camera_permission(u,cam,write=True)
        enabled=bool(b.get("enabled"))
        if enabled and not cam["approved"]: raise HTTPException(409,"Camera requires administrator approval")
        c.execute("UPDATE cameras SET enabled=? WHERE id=?",(int(enabled),cid))
        audit(c,u["name"],("Started " if enabled else "Stopped ")+cam["name"])
    if enabled: monitor.start(dict(cam))
    else: monitor.stop(cid)
    return {"ok":True}

@app.post("/api/cameras/{cid}/browser-frame")
def browser_frame(cid:int,request:Request,b:dict):
    u=identity(request)
    with db() as c:
        cam=get_camera(c,cid);camera_permission(u,cam,write=True)
        if cam["owner_id"] is not None and cam["owner_id"]!=u["id"]:
            raise HTTPException(403,"Only the camera owner can stream this webcam")
    client=str(b.get("client",""))
    frame_data=b.get("frame","")
    if len(client)<16 or len(client)>100 or not isinstance(frame_data,str) or len(frame_data)>2000000 or not frame_data.startswith("data:image/jpeg;base64,"):
        raise HTTPException(400,"Invalid browser frame")
    try:
        from PIL import Image
        jpeg=base64.b64decode(frame_data.split(",",1)[1],validate=True)
        with Image.open(BytesIO(jpeg)) as im:
            if im.format!="JPEG" or im.width>1920 or im.height>1080: raise ValueError()
            im.verify()
    except Exception: raise HTTPException(400,"Invalid JPEG frame")
    with db() as c: cam=c.execute("SELECT * FROM cameras WHERE id=?",(cid,)).fetchone()
    if not cam or cam["archived"] or cam["source_type"]!="browser" or not cam["enabled"]: raise HTTPException(409,"Browser camera is not enabled")
    try: return monitor.browser_frame(dict(cam),jpeg,client)
    except ValueError as exc: raise HTTPException(409,str(exc))

@app.post("/api/cameras/{cid}/use-browser")
def use_browser(cid:int,request:Request):
    u=identity(request)
    with db() as c:
        cam=c.execute("SELECT * FROM cameras WHERE id=?",(cid,)).fetchone()
        camera_permission(u,cam,write=True)
        if cam["owner_id"] is not None and cam["owner_id"]!=u["id"]: raise HTTPException(403,"Only the owner can connect this webcam")
        if cam["source_type"] not in ("webcam","browser"): raise HTTPException(400,"Only local webcams can be switched to browser capture")
        c.execute("UPDATE cameras SET source_type='browser',source='0',enabled=1 WHERE id=?",(cid,))
        audit(c,u["name"],"Switched camera to browser capture")
    monitor.stop(cid)
    with db() as c: cam=dict(c.execute("SELECT * FROM cameras WHERE id=?",(cid,)).fetchone())
    monitor.start(cam)
    return {"ok":True}

@app.post("/api/cameras/{cid}/boundary")
def boundary(cid:int,request:Request,b:dict):
    u=identity(request);allow(u,("administrator",))
    try: line=float(b.get("line"))
    except (TypeError,ValueError): raise HTTPException(400,"Invalid boundary")
    if not .05<=line<=.95: raise HTTPException(400,"Boundary must be between 0.05 and 0.95")
    with db() as c:
        cam=c.execute("SELECT * FROM cameras WHERE id=?",(cid,)).fetchone()
        if not cam or cam["archived"]: raise HTTPException(404,"Camera not found")
        if cam["enabled"]: raise HTTPException(409,"Stop the monitor before editing its boundary")
        c.execute("UPDATE cameras SET line=? WHERE id=?",(line,cid))
        audit(c,u["name"],"Updated boundary for "+cam["name"])
    return {"ok":True}
@app.post("/api/detections/{did}/review")
def review(did:int,request:Request,b:dict):
    u=identity(request);allow(u,OPS)
    decision=b.get("decision")
    if decision not in ("Confirmed","Rejected"): raise HTTPException(400,"Invalid review")
    with db() as c:
        c.execute("BEGIN IMMEDIATE")
        d=c.execute("SELECT * FROM detections WHERE id=?",(did,)).fetchone()
        if not d or d["status"]!="Pending": raise HTTPException(409,"Detection already reviewed")
        incident=None
        if decision=="Confirmed":
            inc=c.execute("SELECT id FROM incidents WHERE camera_id=? AND status='Open' ORDER BY id DESC LIMIT 1",(d["camera_id"],)).fetchone()
            incident=inc[0] if inc else c.execute("INSERT INTO incidents(title,camera_id,status,opened) VALUES(?,?,'Open',?)",
                ("Tiger observation · camera "+str(d["camera_id"]),d["camera_id"],now())).lastrowid
        c.execute("UPDATE detections SET status=?,incident_id=? WHERE id=?",(decision,incident,did))
        audit(c,u["name"],decision+" detection "+str(did))
    return {"ok":True}

@app.post("/api/sightings")
def sighting(request:Request,b:dict):
    u=identity(request);lat,lon=coords(b);desc=text_field(b,"description",1500)
    with db() as c:
        c.execute("INSERT INTO sightings(reporter,description,lat,lon,at,status) VALUES(?,?,?,?,?,'Pending')",(u["id"],desc,lat,lon,now()))
        audit(c,u["name"],"Reported sighting")
    return {"ok":True}
@app.post("/api/sightings/{sid}/review")
def review_sighting(sid:int,request:Request,b:dict):
    u=identity(request);allow(u,OPS)
    if b.get("decision") not in ("Verified","Rejected"): raise HTTPException(400,"Invalid decision")
    with db() as c:
        c.execute("UPDATE sightings SET status=? WHERE id=? AND status='Pending'",(b["decision"],sid))
        audit(c,u["name"],"Reviewed sighting "+str(sid))
    return {"ok":True}
@app.post("/api/incidents/{iid}/warning")
def warning(iid:int,request:Request,b:dict):
    u=identity(request);allow(u,AUTH)
    if b.get("approved") is not True: raise HTTPException(400,"Approval required")
    msg=text_field(b,"message",1200);area=text_field(b,"area",100)
    lat=lon=radius=None
    if area!="All areas":
        lat,lon=coords(b)
        try: radius=float(b.get("radius_km"))
        except (ValueError,TypeError): raise HTTPException(400,"Enter a warning radius")
        if not 0<radius<=100: raise HTTPException(400,"Radius must be at most 100 km")
    # Public messages use broad areas only.
    with db() as c:
        if not c.execute("SELECT 1 FROM incidents WHERE id=? AND status='Open'",(iid,)).fetchone(): raise HTTPException(404,"Open incident not found")
        c.execute("INSERT INTO alerts(incident_id,level,message,area,language,at,center_lat,center_lon,radius_km) VALUES(?,'Red alert',?,?,?,?,?,?,?)",
                  (iid,msg,area,str(b.get("language","English"))[:20],now(),lat,lon,radius))
        audit(c,u["name"],"Approved public warning")
    return {"ok":True}
@app.post("/api/incidents/{iid}/close")
def close(iid:int,request:Request,b:dict):
    u=identity(request);allow(u,AUTH)
    if b.get("approved") is not True: raise HTTPException(400,"Confirm safe return and approve all-clear")
    with db() as c:
        changed=c.execute("UPDATE incidents SET status='Closed',closed=? WHERE id=? AND status='Open'",(now(),iid)).rowcount
        if not changed: raise HTTPException(404,"Open incident not found")
        c.execute("INSERT INTO alerts(incident_id,level,message,area,language,at) VALUES(?,'All clear','The incident has been resolved. Follow local authority guidance.','All areas','English',?)",(iid,now()))
        audit(c,u["name"],"Closed incident "+str(iid))
    return {"ok":True}
@app.post("/api/users")
def create_user(request:Request,b:dict):
    u=identity(request);allow(u,("administrator",))
    role=b.get("role")
    if role not in ROLES: raise HTTPException(400,"Invalid role")
    name=text_field(b,"name");email=email_field(b);pw=new_password(b)
    try:
        with db() as c:
            c.execute("INSERT INTO users(name,email,role,hash) VALUES(?,?,?,?)",(name,email,role,pw))
            audit(c,u["name"],"Created user "+email)
    except sqlite3.IntegrityError: raise HTTPException(409,"Email already exists")
    return {"ok":True}
@app.post("/api/users/{uid}/remove")
def remove_user(uid:int,request:Request,b:dict):
    u=identity(request);allow(u,("administrator",))
    if uid==u["id"]: raise HTTPException(400,"You cannot remove your own account")
    if b.get("confirmed") is not True: raise HTTPException(400,"Confirm account removal")
    with db() as c:
        target=c.execute("SELECT id FROM users WHERE id=? AND disabled=0",(uid,)).fetchone()
        if not target: raise HTTPException(404,"Account not found")
        cameras=[r[0] for r in c.execute("SELECT id FROM cameras WHERE owner_id=? AND archived=0",(uid,))]
        c.execute("UPDATE cameras SET archived=1,enabled=0,member_shared=0 WHERE owner_id=?",(uid,))
        c.execute("DELETE FROM sessions WHERE uid=?",(uid,))
        c.execute("UPDATE users SET disabled=1,name=?,email=?,hash=?,lat=NULL,lon=NULL,locked=0,failures=0 WHERE id=?",
                  ("Removed user "+str(uid),"removed-"+secrets.token_hex(16)+"@invalid.local",hash_password(secrets.token_urlsafe(48)),uid))
        audit(c,u["name"],"Removed account "+str(uid))
    for cid in cameras: monitor.stop(cid)
    return {"ok":True}

@app.post("/api/cameras/{cid}/member-sharing")
def member_sharing(cid:int,request:Request,b:dict):
    u=identity(request)
    if not isinstance(b.get("enabled"),bool): raise HTTPException(400,"Choose a sharing setting")
    with db() as c:
        cam=get_camera(c,cid)
        if not cam or cam["archived"]: raise HTTPException(404,"Camera not found")
        if cam["owner_id"]!=u["id"] and not (u["role"]=="administrator" and not b["enabled"]):
            raise HTTPException(403,"Only the owner can enable member sharing")
        c.execute("UPDATE cameras SET member_shared=? WHERE id=?",(int(b["enabled"]),cid))
        audit(c,u["name"],"Changed member sharing for camera "+str(cid))
    return {"ok":True}

@app.post("/api/users/{uid}/reset-password")
def reset_user_password(uid:int,request:Request,b:dict):
    u=identity(request);allow(u,("administrator",))
    if b.get("password")!=b.get("confirm_password"):
        raise HTTPException(400,"Passwords do not match")
    pw=new_password(b)
    with db() as c:
        target=c.execute("SELECT id,email FROM users WHERE id=? AND disabled=0",(uid,)).fetchone()
        if not target: raise HTTPException(404,"Account not found")
        c.execute("UPDATE users SET hash=?,failures=0,locked=0 WHERE id=?",(pw,uid))
        if uid==u["id"]:
            c.execute("DELETE FROM sessions WHERE uid=? AND token<>?",(uid,request.cookies.get("ws_session","")))
        else:
            c.execute("DELETE FROM sessions WHERE uid=?",(uid,))
        audit(c,u["name"],"Reset password for "+target["email"])
    return {"ok":True}

@app.post("/api/incidents/{iid}/assign")
def assign(iid:int,request:Request,b:dict):
    u=identity(request);allow(u,AUTH)
    with db() as c:
        if not c.execute("SELECT 1 FROM incidents WHERE id=? AND status='Open'",(iid,)).fetchone(): raise HTTPException(404,"Open incident not found")
        if not c.execute("SELECT 1 FROM users WHERE id=? AND role='field responder'",(b.get("uid"),)).fetchone(): raise HTTPException(400,"Select a responder")
        c.execute("INSERT INTO tasks(incident_id,uid,status,at) VALUES(?,?,'Assigned',?)",(iid,b["uid"],now()))
        audit(c,u["name"],"Assigned responder")
    return {"ok":True}
@app.post("/api/tasks/{tid}")
def update_task(tid:int,request:Request,b:dict):
    u=identity(request)
    if b.get("status") not in ("On the way","On site","Animal seen","Area checked","Capture confirmed"): raise HTTPException(400,"Invalid status")
    with db() as c:
        t=c.execute("SELECT * FROM tasks WHERE id=?",(tid,)).fetchone()
        if not t or not (u["role"] in AUTH or (u["role"]=="field responder" and t["uid"]==u["id"])): raise HTTPException(403,"Task unavailable")
        c.execute("UPDATE tasks SET status=?,at=? WHERE id=?",(b["status"],now(),tid))
        audit(c,u["name"],"Updated task "+str(tid))
    return {"ok":True}


@app.post("/api/cameras/{cid}/archive")
def archive_camera(cid:int,request:Request):
    u=identity(request)
    with db() as c:
        cam=get_camera(c,cid)
        camera_permission(u,cam,write=True)
        c.execute("UPDATE cameras SET archived=1,enabled=0 WHERE id=?",(cid,))
        audit(c,u["name"],"Archived camera "+cam["name"])
    monitor.stop(cid)
    return {"ok":True}

def editable_sighting(c,sid,u):
    row=c.execute("SELECT * FROM sightings WHERE id=? AND archived=0",(sid,)).fetchone()
    if not row: raise HTTPException(404,"Sighting not found")
    if u["role"] not in OPS and (row["reporter"]!=u["id"] or row["status"]!="Pending"):
        raise HTTPException(403,"Permission denied")
    return row

@app.post("/api/sightings/{sid}/edit")
def edit_sighting(sid:int,request:Request,b:dict):
    u=identity(request);lat,lon=coords(b);desc=text_field(b,"description",1500)
    with db() as c:
        editable_sighting(c,sid,u)
        c.execute("UPDATE sightings SET description=?,lat=?,lon=?,status='Pending' WHERE id=?",(desc,lat,lon,sid))
        audit(c,u["name"],"Updated sighting "+str(sid))
    return {"ok":True}

@app.post("/api/sightings/{sid}/archive")
def archive_sighting(sid:int,request:Request):
    u=identity(request)
    with db() as c:
        editable_sighting(c,sid,u)
        c.execute("UPDATE sightings SET archived=1 WHERE id=?",(sid,))
        audit(c,u["name"],"Archived sighting "+str(sid))
    return {"ok":True}

@app.get("/api/tiger-reference")
def tiger_reference(request:Request):
    allow(identity(request),OPS)
    path=DATA/"reference"/"tiger.png"
    if not path.is_file(): raise HTTPException(404,"Reference image not found")
    return FileResponse(path,media_type="image/png",headers={"Cache-Control":"private, no-store"})

@app.post("/api/tiger-reference")
def update_reference(request:Request,b:dict):
    u=identity(request);allow(u,("administrator",))
    from PIL import Image
    data=b.get("image","")
    if not isinstance(data,str) or len(data)>8000000 or not data.startswith(("data:image/png;base64,","data:image/jpeg;base64,")):
        raise HTTPException(400,"Choose a PNG or JPEG under 6 MB")
    try:
        raw=base64.b64decode(data.split(",",1)[1],validate=True)
        with Image.open(BytesIO(raw)) as im:
            if im.format not in ("PNG","JPEG") or im.width*im.height>16000000: raise ValueError()
            im.load()
            out=BytesIO();im.convert("RGB").save(out,format="PNG")
    except Exception: raise HTTPException(400,"Invalid reference image")
    folder=DATA/"reference";folder.mkdir(parents=True,exist_ok=True)
    target=folder/"tiger.png";temp=folder/(uuid.uuid4().hex+".tmp")
    temp.write_bytes(out.getvalue());os.replace(temp,target)
    with db() as c: audit(c,u["name"],"Updated tiger reference image")
    return {"ok":True}


@app.post("/api/notifications/read")
def read_notifications(request:Request,b:dict):
    u=identity(request)
    scope,args=camera_scope(u)
    with db() as c:
        if b.get("all") is True:
            c.execute("INSERT OR IGNORE INTO notification_reads SELECT ?,d.id FROM detections d JOIN cameras c ON c.id=d.camera_id WHERE "+scope,(u["id"],*args))
        else:
            did=b.get("detection_id")
            if not isinstance(did,int): raise HTTPException(404,"Notification not found")
            detection_permission(c,u,did)
            c.execute("INSERT OR IGNORE INTO notification_reads VALUES(?,?)",(u["id"],did))
    return {"ok":True}

@app.post("/api/detections/{did}/edit")
def edit_detection(did:int,request:Request,b:dict):
    u=identity(request);allow(u,OPS)
    level=b.get("level")
    if level not in ("Zone 1","Zone 2","Zone 3","Emergency zone","Low alert","High alert","Red alert"): raise HTTPException(400,"Invalid alert level")
    notes=str(b.get("notes","")).strip()
    if len(notes)>2000: raise HTTPException(400,"Notes are too long")
    with db() as c:
        existing=c.execute("SELECT level FROM detections WHERE id=? AND archived=0",(did,)).fetchone()
        if not existing: raise HTTPException(404,"Detection not found")
        if level!=existing["level"]: raise HTTPException(400,"Zone classification is assigned by the camera")
        c.execute("UPDATE detections SET notes=? WHERE id=?",(notes,did))
        audit(c,u["name"],"Edited detection "+str(did))
    return {"ok":True}

@app.post("/api/detections/{did}/archive")
def archive_detection(did:int,request:Request):
    u=identity(request);allow(u,OPS)
    with db() as c:
        changed=c.execute("UPDATE detections SET archived=1 WHERE id=? AND archived=0",(did,)).rowcount
        if not changed: raise HTTPException(404,"Detection not found")
        audit(c,u["name"],"Archived detection "+str(did))
    return {"ok":True}

@app.post("/api/notifications/{did}/edit")
def edit_notification(did:int,request:Request,b:dict):
    u=identity(request)
    note=str(b.get("note","")).strip()
    if len(note)>1000: raise HTTPException(400,"Note is too long")
    with db() as c:
        d=detection_permission(c,u,did)
        if d["archived"] or d["level"] not in ("Emergency zone","Entrance observation"): raise HTTPException(404,"Notification not found")
        c.execute("INSERT INTO notification_meta(uid,detection_id,note,hidden) VALUES(?,?,?,0) ON CONFLICT(uid,detection_id) DO UPDATE SET note=excluded.note",(u["id"],did,note))
    return {"ok":True}

@app.post("/api/notifications/{did}/archive")
def archive_notification(did:int,request:Request):
    u=identity(request)
    with db() as c:
        d=detection_permission(c,u,did)
        if d["archived"] or d["level"] not in ("Emergency zone","Entrance observation"): raise HTTPException(404,"Notification not found")
        c.execute("INSERT INTO notification_meta(uid,detection_id,hidden) VALUES(?,?,1) ON CONFLICT(uid,detection_id) DO UPDATE SET hidden=1",(u["id"],did))
    return {"ok":True}

@app.post("/api/map/location")
def map_location(request:Request,b:dict):
    u=identity(request)
    lat,lon=coords(b)
    kind=b.get("kind"); ident=b.get("id")
    if not isinstance(ident,int) or kind not in ("camera","sighting"): raise HTTPException(400,"Invalid map marker")
    with db() as c:
        if kind=="camera":
            camera_permission(u,get_camera(c,ident),write=True)
            changed=c.execute("UPDATE cameras SET lat=?,lon=? WHERE id=? AND archived=0",(lat,lon,ident)).rowcount
        else:
            editable_sighting(c,ident,u)
            changed=c.execute("UPDATE sightings SET lat=?,lon=?,status='Pending' WHERE id=? AND archived=0",(lat,lon,ident)).rowcount
        if not changed: raise HTTPException(404,"Map marker not found")
        audit(c,u["name"],"Updated map location for "+kind+" "+str(ident))
    return {"ok":True}


@app.get("/api/emergency-stream")
async def emergency_stream(request:Request):
    u=identity(request)
    scope,args=camera_scope(u)
    def latest_id():
        with db() as c:
            return c.execute("SELECT COALESCE(MAX(d.id),0) FROM detections d JOIN cameras c ON c.id=d.camera_id WHERE d.level='Emergency zone' AND d.archived=0 AND "+scope,args).fetchone()[0]
    async def events():
        cursor=await asyncio.to_thread(latest_id)
        yield "event: ready\ndata: {}\n\n"
        ticks=0
        while not await request.is_disconnected():
            await asyncio.sleep(.5)
            current=await asyncio.to_thread(latest_id)
            if current>cursor:
                cursor=current
                yield "event: emergency\ndata: "+json.dumps({"id":current})+"\n\n"
            ticks+=1
            if ticks%30==0:
                try: identity(request)
                except HTTPException: break
                yield ": keepalive\n\n"
    return StreamingResponse(events(),media_type="text/event-stream",headers={"Cache-Control":"no-cache","X-Accel-Buffering":"no"})


@app.post("/api/emergencies/{did}/acknowledge")
def acknowledge_emergency(did:int,request:Request):
    u=identity(request);allow(u,OPS)
    with db() as c:
        d=detection_permission(c,u,did)
        if d["level"]!="Emergency zone" or d["archived"]:
            raise HTTPException(404,"Emergency not found")
        c.execute("INSERT OR IGNORE INTO emergency_ack VALUES(?,?,?)",(did,u["id"],now()))
        c.execute("INSERT OR IGNORE INTO notification_reads VALUES(?,?)",(u["id"],did))
        audit(c,u["name"],"Acknowledged emergency "+str(did))
    siren.stop(did)
    return {"ok":True}


@app.post("/api/cameras/{cid}/approve")
def approve_camera(cid:int,request:Request):
    u=identity(request);allow(u,("administrator",))
    with db() as c:
        cam=get_camera(c,cid)
        if not cam or cam["archived"]: raise HTTPException(404,"Camera not found")
        if cam["approved"]: raise HTTPException(409,"Camera is already approved")
        c.execute("UPDATE cameras SET approved=1,enabled=1 WHERE id=?",(cid,))
        audit(c,u["name"],"Approved camera "+cam["name"])
        updated=dict(get_camera(c,cid))
    monitor.start(updated)
    return {"ok":True}


@app.get("/api/cameras/{cid}/source-review")
def source_review(cid:int,request:Request):
    u=identity(request);allow(u,("administrator",))
    with db() as c:
        cam=get_camera(c,cid)
        if not cam or cam["archived"]: raise HTTPException(404,"Camera not found")
    parsed=urlparse(cam["source"])
    source=parsed._replace(netloc=parsed.netloc.split("@")[-1]).geturl() if cam["source_type"]=="rtsp" else cam["source_type"]
    return {"name":cam["name"],"source":source,"source_type":cam["source_type"]}
