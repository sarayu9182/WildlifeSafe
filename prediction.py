"""Reviewed tiger reports and an explainable, relative location model."""
import base64
import hashlib
import io
import json
import math
import os
import threading
import time
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from urllib.request import Request as UrlRequest, urlopen

from fastapi import HTTPException, Request
from fastapi.responses import FileResponse, Response

DEFAULTS = dict(distance=1.0, direction=0.7, forest=1.5, water=1.2,
                built=-1.5, road=-0.5, speed_kmh=2.0)
DIRS = ("Unknown", "N", "NE", "E", "SE", "S", "SW", "W", "NW")
MANAGERS = ("administrator", "forest authority")
STAFF = MANAGERS + ("zoo staff",)
LOCK = threading.Lock()
LIMITS = {}

def stamp():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")

def uid():
    return uuid.uuid4().hex

def reject(msg, code=400):
    raise HTTPException(code, msg)

def text(b, key, length=1000, required=True):
    value = str(b.get(key) or "").strip()
    if len(value) > length or (required and not value):
        reject("Enter a valid " + key.replace("_", " "))
    return value

def point(b):
    try:
        lat, lon = float(b["lat"]), float(b["lon"])
        if not (-80 <= lat <= 80 and -180 <= lon <= 180):
            raise ValueError()
        return lat, lon
    except (KeyError, ValueError, TypeError):
        reject("Enter valid map coordinates")

def moment(v):
    try:
        dt = datetime.fromisoformat(str(v).replace("Z", "+00:00"))
        if dt.tzinfo is None or dt.timestamp() > time.time() + 300:
            raise ValueError()
        return dt.astimezone(timezone.utc).isoformat(timespec="seconds")
    except (ValueError, TypeError, OverflowError):
        reject("Enter a valid past time with a time zone")

def image_bytes(value):
    if not isinstance(value, str) or len(value) > 7_000_000 or not value.startswith(("data:image/jpeg;base64,", "data:image/png;base64,")):
        reject("Upload a JPEG or PNG under 5 MB")
    try:
        from PIL import Image
        raw = base64.b64decode(value.split(",", 1)[1], validate=True)
        if len(raw) > 5_000_000:
            raise ValueError()
        with Image.open(io.BytesIO(raw)) as im:
            if im.format not in ("JPEG", "PNG") or im.width * im.height > 16_000_000:
                raise ValueError()
            out = io.BytesIO()
            im.convert("RGB").save(out, "JPEG", quality=88)
        return out.getvalue()
    except Exception:
        reject("Invalid photograph")

class Connection:
    def __init__(self, conn, pg):
        self.conn, self.pg = conn, pg

    def execute(self, sql, args=()):
        return self.conn.execute(sql.replace("?", "%s") if self.pg else sql, args)

def rows(c, sql, args=()):
    return [dict(r) for r in c.execute(sql, args).fetchall()]

def distance(a, b):
    p, q = math.radians(a[0]), math.radians(b[0])
    d, l = q-p, math.radians(b[1]-a[1])
    h = math.sin(d/2)**2 + math.cos(p)*math.cos(q)*math.sin(l/2)**2
    return 12742 * math.asin(min(1, math.sqrt(h)))

def bearing(a, b):
    p, q, l = math.radians(a[0]), math.radians(b[0]), math.radians(b[1]-a[1])
    return (math.degrees(math.atan2(math.sin(l)*math.cos(q),
            math.cos(p)*math.sin(q)-math.sin(p)*math.cos(q)*math.cos(l)))+360) % 360

def offset(lat, lon, east, north):
    return (lat + north/111.32, ((lon + east/(111.32*math.cos(math.radians(lat))) + 180) % 360)-180)

def inside_ring(lon, lat, ring):
    inside = False
    for i, p in enumerate(ring):
        q = ring[i-1]
        if (p[1] > lat) != (q[1] > lat) and lon < (q[0]-p[0])*(lat-p[1])/(q[1]-p[1])+p[0]:
            inside = not inside
    return inside

def segment_km(lat, lon, coords):
    best = float("inf")
    scale = 111.32*math.cos(math.radians(lat))
    for a, b in zip(coords, coords[1:]):
        ax, ay, bx, by = (a[0]-lon)*scale, (a[1]-lat)*111.32, (b[0]-lon)*scale, (b[1]-lat)*111.32
        dx, dy = bx-ax, by-ay
        t = max(0, min(1, -(ax*dx+ay*dy)/(dx*dx+dy*dy))) if dx*dx+dy*dy else 0
        best = min(best, math.hypot(ax+t*dx, ay+t*dy))
    return best

def terrain_at(lat, lon, features):
    found = set()
    for f in features:
        bounds=f.get("_bounds")
        if bounds and not (bounds[0]-.012<=lon<=bounds[2]+.012 and bounds[1]-.002<=lat<=bounds[3]+.002):
            continue
        geom = f["geometry"]
        typ, coords = geom["type"], geom["coordinates"]
        polygons = [coords] if typ == "Polygon" else coords if typ == "MultiPolygon" else []
        for poly in polygons:
            if poly and inside_ring(lon, lat, poly[0]) and not any(inside_ring(lon, lat, hole) for hole in poly[1:]):
                found.add(f["kind"])
        if typ == "LineString" and segment_km(lat, lon, coords) < .2:
            found.add(f["kind"])
        if typ == "Point" and distance((lat, lon), (coords[1], coords[0])) < .2:
            found.add(f["kind"])
    return found

def prepare_terrain(features):
    def pairs(coords):
        if isinstance(coords[0],(int,float)):
            yield coords
        else:
            for part in coords: yield from pairs(part)
    result=[]
    for f in features:
        pts=list(pairs(f["geometry"]["coordinates"]))
        if pts:
            result.append({**f,"_bounds":(min(p[0] for p in pts),min(p[1] for p in pts),
                                          max(p[0] for p in pts),max(p[1] for p in pts))})
    return result

def risk_villages(features, prediction):
    """Named villages near medium/high cells, for official review before publication."""
    cells=[c for c in prediction.get("cells",[]) if c["band"] in ("High","Medium")]
    margin=prediction.get("cell_km",.25)*.85
    names=set()
    for f in features:
        if f["kind"]!="village" or not f.get("name"): continue
        g=f["geometry"]; coords=g["coordinates"]
        if g["type"]=="Point": pts=[coords]
        elif g["type"]=="LineString": pts=coords
        elif g["type"]=="Polygon": pts=coords[0]
        else: pts=coords[0][0]
        if any(distance((p[1],p[0]),(c["lat"],c["lon"]))<=margin for p in pts for c in cells):
            names.add(f["name"])
    return sorted(names)

def predict(reports, features, weights, now=None):
    """Relative scores only. A score of 1 is the highest cell, not a probability."""
    if not reports:
        return dict(cells=[], areas=[], last=None, confidence="Unavailable", elapsed_hours=None)
    last = reports[-1]
    origin = last["lat"], last["lon"]
    current = now or datetime.now(timezone.utc)
    elapsed = max(0, (current-datetime.fromisoformat(last["at"])).total_seconds()/3600)
    radius = min(12, max(.75, weights["speed_kmh"] * max(elapsed, .25) * 1.5))
    size = max(.25, radius/20)
    direction = last.get("direction", "Unknown")
    heading = DIRS.index(direction)-1 if direction in DIRS[1:] else None
    if heading is not None:
        heading *= 45
    elif len(reports) > 1:
        prev = reports[-2]
        if distance((prev["lat"], prev["lon"]), origin) > .05:
            heading = bearing((prev["lat"], prev["lon"]), origin)
    cells = []
    features=prepare_terrain(features)
    n = math.ceil(radius/size)
    for y in range(-n, n+1):
        for x in range(-n, n+1):
            east, north = x*size, y*size
            d = math.hypot(east, north)
            if d > radius:
                continue
            lat, lon = offset(*origin, east, north)
            if abs(lat) > 80:
                continue
            kinds = terrain_at(lat, lon, features)
            align = 0 if heading is None or d < .01 else math.cos(math.radians(bearing(origin, (lat, lon))-heading))
            score = -weights["distance"] * d/max(radius*.65, .1) + weights["direction"]*align
            score += sum(weights[k] for k in ("forest", "water", "road") if k in kinds)
            if kinds.intersection(("building", "village")):
                score += weights["built"]
            cells.append(dict(lat=lat, lon=lon, raw=score, terrain=sorted(kinds)))
    high = max(c["raw"] for c in cells)
    for c in cells:
        c["score"] = round(math.exp(c.pop("raw")-high), 4)
        c["band"] = "High" if c["score"] >= .7 else "Medium" if c["score"] >= .35 else "Low"
    areas = []
    for c in sorted(cells, key=lambda c: -c["score"]):
        if all(distance((c["lat"], c["lon"]), (a["lat"], a["lon"])) >= max(.3, radius/3) for a in areas):
            areas.append({**{k:c[k] for k in ("lat", "lon", "score", "band")},"radius_km":round(size*1.5,2)})
        if len(areas) == 3:
            break
    covered=any(c["terrain"] for c in cells)
    confidence = "Low" if elapsed > 3 or len(reports) < 2 or heading is None or not covered else "Moderate"
    return dict(cells=cells, areas=areas, last=last, confidence=confidence,
                elapsed_hours=round(elapsed, 2), cell_km=round(size, 3), radius_km=round(radius, 2),
                direction_used=heading is not None, terrain_available=covered, stale=elapsed>24)

def install(app, db, identity, allow, monitor, root):
    pg_url = os.getenv("WS_PREDICTION_DATABASE_URL", "")
    @contextmanager
    def store():
        if pg_url:
            import psycopg
            from psycopg.rows import dict_row
            with psycopg.connect(pg_url, row_factory=dict_row) as c:
                yield Connection(c, True)
        else:
            with db() as c:
                yield Connection(c, False)

    with store() as c:
        for sql in (
            """CREATE TABLE IF NOT EXISTS prediction_reports (
              id TEXT PRIMARY KEY, lat DOUBLE PRECISION NOT NULL, lon DOUBLE PRECISION NOT NULL,
              at TEXT NOT NULL, direction TEXT NOT NULL, description TEXT NOT NULL,
              reporter TEXT NOT NULL, status TEXT NOT NULL, photo TEXT, ai TEXT,
              created TEXT NOT NULL, reviewed TEXT, reviewer TEXT)""",
            "CREATE TABLE IF NOT EXISTS prediction_config (key TEXT PRIMARY KEY, value TEXT NOT NULL)",
            "CREATE TABLE IF NOT EXISTS prediction_cases (id TEXT PRIMARY KEY, name TEXT NOT NULL, created TEXT NOT NULL)",
            "CREATE TABLE IF NOT EXISTS prediction_warnings (id TEXT PRIMARY KEY, area TEXT NOT NULL, message TEXT NOT NULL, geometry TEXT NOT NULL, issued TEXT NOT NULL, expires DOUBLE PRECISION NOT NULL, approver TEXT NOT NULL)",
        ):
            c.execute(sql)
        c.execute("""CREATE TABLE IF NOT EXISTS prediction_report_cases (
                  report_id TEXT PRIMARY KEY, case_id TEXT NOT NULL)""")
        c.execute("""CREATE TABLE IF NOT EXISTS prediction_case_incidents (
                  case_id TEXT PRIMARY KEY, incident_id INTEGER NOT NULL)""")
        c.execute("CREATE TABLE IF NOT EXISTS prediction_warning_clears (id TEXT PRIMARY KEY)")

    def config(c, key, default):
        r = c.execute("SELECT value FROM prediction_config WHERE key=?", (key,)).fetchone()
        return json.loads(r["value"]) if r else default

    def save(c, key, value):
        c.execute("INSERT INTO prediction_config(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                  (key, json.dumps(value, allow_nan=False)))

    def report_list(c):
        return rows(c, """SELECT r.id,r.lat,r.lon,r.at,r.direction,r.description,r.reporter,r.status,r.ai,
                    r.created,r.reviewed,r.reviewer,rc.case_id,CASE WHEN r.photo IS NULL THEN 0 ELSE 1 END AS has_photo
                    FROM prediction_reports r LEFT JOIN prediction_report_cases rc ON rc.report_id=r.id ORDER BY r.at,r.created""")

    def live_inputs(c):
        reports = report_list(c)
        case_id = config(c, "active_case", None)
        verified = [r for r in reports if r["status"] == "Verified" and case_id and r["case_id"]==case_id]
        linked = set(config(c, "links:"+str(case_id), [])) if case_id else set()
        # Only explicitly linked verified sightings belong to this search.
        with db() as core:
            old = core.execute("""SELECT id,lat,lon,at,description FROM sightings WHERE archived=0
              AND status IN ('Verified','Escalated to Incident') AND lower(COALESCE(animal_type,'Tiger'))='tiger'
              AND lat IS NOT NULL AND lon IS NOT NULL AND at IS NOT NULL""").fetchall()
        for s in old:
            if s["id"] not in linked:
                continue
            try:
                at = moment(s["at"])
                lat, lon = point(dict(s))
            except HTTPException:
                continue
            verified.append(dict(id="sighting:"+str(s["id"]), lat=lat, lon=lon, at=at, direction="Unknown",
                                 description=s["description"], status="Verified", has_photo=False))
        verified.sort(key=lambda r:r["at"])
        return reports, verified

    def ai_check(raw):
        if not raw:
            return {"status":"No photo"}
        model = monitor.optional_model()
        if model is None:
            return {"status":"Unavailable", "reason":"Tiger model is not ready"}
        try:
            import numpy as np
            from PIL import Image
            with Image.open(io.BytesIO(raw)) as im:
                frame = np.asarray(im.convert("RGB"))[:, :, ::-1].copy()
            with monitor.model_lock:
                threshold=max(.1,min(.95,float(monitor.get_config().get("confidence",.15))))
                result = model.predict(frame, classes=monitor.tiger_ids, conf=threshold, verbose=False)[0]
            scores = [float(box.conf.item()) for box in result.boxes]
            return {"status":"Likely tiger" if scores else "No tiger flagged", "score":max(scores) if scores else None}
        except Exception:
            return {"status":"Unavailable", "reason":"Photo check failed"}

    @app.get("/api/prediction/workspace")
    def workspace(request: Request):
        u = identity(request)
        with store() as c:
            reports, verified = live_inputs(c)
            case_id=config(c,"active_case",None)
            if u["role"] not in STAFF:
                reports = [r for r in reports if r["reporter"] == "account:"+str(u["id"])]
                # Precise search areas are restricted to authorized staff.
                return dict(reports=reports, restricted=True, database="PostgreSQL" if pg_url else "SQLite")
            weights = config(c, "weights", DEFAULTS)
            features = config(c, "terrain", [])
            case_id=config(c,"active_case",None)
            case=c.execute("SELECT * FROM prediction_cases WHERE id=?",(case_id,)).fetchone() if case_id else None
            candidates=[]
            incidents=[]
            if u["role"] in MANAGERS:
                with db() as core:
                    candidates=rows(core, """SELECT id,lat,lon,at,description FROM sightings WHERE archived=0
                       AND status IN ('Verified','Escalated to Incident') AND lower(COALESCE(animal_type,'Tiger'))='tiger'
                       AND lat IS NOT NULL AND lon IS NOT NULL ORDER BY at DESC LIMIT 100""")
                    incidents=rows(core,"SELECT id,title FROM incidents WHERE status NOT IN ('Resolved','Closed') ORDER BY id DESC LIMIT 100")
            return dict(reports=[r for r in reports if r["case_id"]==case_id or (not r["case_id"] and r["status"]=="Pending")],
                        verified=verified, weights=weights, features=features, case=dict(case) if case else None,
                        candidates=candidates, linked=config(c,"links:"+str(case_id),[]) if case_id else [],
                        cases=rows(c,"SELECT * FROM prediction_cases ORDER BY created DESC") if u["role"] in MANAGERS else [],
                        incidents=incidents,
                        permissions=dict(review=u["role"] in STAFF,manage=u["role"] in MANAGERS),
                        prediction=(prediction:=predict(verified, features, weights)),
                        villages=risk_villages(features,prediction), database="PostgreSQL" if pg_url else "SQLite")

    @app.post("/api/prediction/cases")
    def create_case(request: Request, b: dict):
        u=identity(request); allow(u, MANAGERS)
        name=text(b,"name",100); cid=uid()
        iid=b.get("incident_id")
        if iid not in (None,""):
            try: iid=int(iid)
            except (TypeError,ValueError): reject("Select a valid incident")
            with db() as core:
                if not core.execute("SELECT 1 FROM incidents WHERE id=? AND status NOT IN ('Resolved','Closed')",(iid,)).fetchone():
                    reject("Select an active incident")
        with store() as c:
            c.execute("INSERT INTO prediction_cases VALUES(?,?,?)",(cid,name,stamp()))
            if iid not in (None,""):
                c.execute("INSERT INTO prediction_case_incidents VALUES(?,?)",(cid,iid))
            save(c,"active_case",cid)
        return {"id":cid}

    @app.post("/api/prediction/cases/{cid}/activate")
    def activate_case(cid: str, request: Request):
        u=identity(request); allow(u, MANAGERS)
        with store() as c:
            if not c.execute("SELECT id FROM prediction_cases WHERE id=?",(cid,)).fetchone():
                reject("Search case not found",404)
            save(c,"active_case",cid)
        return {"ok":True}

    @app.post("/api/prediction/cases/{cid}/link")
    def link_sighting(cid: str, request: Request, b: dict):
        u=identity(request); allow(u, MANAGERS)
        try: sid=int(b.get("sighting_id"))
        except (ValueError,TypeError): reject("Select a verified tiger sighting")
        with db() as core:
            s=core.execute("""SELECT id FROM sightings WHERE id=? AND archived=0
                AND status IN ('Verified','Escalated to Incident') AND lower(COALESCE(animal_type,'Tiger'))='tiger'
                AND lat IS NOT NULL AND lon IS NOT NULL""",(sid,)).fetchone()
        if not s: reject("Select a verified tiger sighting")
        with store() as c:
            if config(c,"active_case",None)!=cid: reject("Search case is not active",409)
            links=config(c,"links:"+cid,[])
            if sid not in links: links.append(sid)
            save(c,"links:"+cid,links)
        return {"ok":True}

    @app.post("/api/prediction/cases/{cid}/unlink")
    def unlink_sighting(cid: str, request: Request, b: dict):
        u=identity(request); allow(u, MANAGERS)
        try: sid=int(b.get("sighting_id"))
        except (TypeError,ValueError): reject("Select a valid sighting")
        with store() as c:
            if config(c,"active_case",None)!=cid: reject("Search case is not active",409)
            save(c,"links:"+cid,[x for x in config(c,"links:"+cid,[]) if x!=sid])
        return {"ok":True}

    @app.post("/api/prediction/reports")
    def report(request: Request, b: dict):
        # Public submissions are rate limited and always await staff review.
        try:
            u = identity(request)
        except HTTPException as e:
            if e.status_code != 401:
                raise
            u = None
        if not u:
            addr = request.client.host if request.client else "unknown"
            key = hashlib.sha256(addr.encode()).hexdigest()
            with LOCK:
                now = time.time()
                for k in list(LIMITS):
                    if now-LIMITS[k][0] > 3600:
                        del LIMITS[k]
                start, count = LIMITS.get(key, (now, 0))
                if count >= 10:
                    reject("Too many reports. Try again later.", 429)
                LIMITS[key] = start, count+1
        lat, lon = point(b)
        at = moment(b.get("at"))
        direction = b.get("direction", "Unknown")
        if direction not in DIRS:
            reject("Invalid movement direction")
        description = text(b, "description", 1500)
        raw = image_bytes(b["photo"]) if b.get("photo") else None
        rid = uid()
        result = ai_check(raw)
        reporter = "account:"+str(u["id"]) if u else "Public"
        with store() as c:
            case_id=config(c,"active_case",None)
            c.execute("""INSERT INTO prediction_reports(id,lat,lon,at,direction,description,reporter,status,photo,ai,created)
                      VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
                      (rid, lat, lon, at, direction, description, reporter, "Pending",
                       base64.b64encode(raw).decode() if raw else None, json.dumps(result), stamp()))
            if case_id:
                c.execute("INSERT INTO prediction_report_cases VALUES(?,?)",(rid,case_id))
        return {"id":rid, "status":"Pending", "ai":result}

    @app.post("/api/prediction/reports/{rid}/review")
    def review(rid: str, request: Request, b: dict):
        u = identity(request); allow(u, STAFF)
        status = b.get("status")
        if status not in ("Verified", "Rejected"):
            reject("Select a review decision")
        with store() as c:
            case_id=config(c,"active_case",None)
            if status=="Verified" and not case_id:
                reject("Create an active search case before verifying reports",409)
            if status=="Verified" and not c.execute("SELECT 1 FROM prediction_report_cases WHERE report_id=?",(rid,)).fetchone():
                c.execute("INSERT INTO prediction_report_cases VALUES(?,?)",(rid,case_id))
            elif status=="Verified":
                assigned=c.execute("SELECT case_id FROM prediction_report_cases WHERE report_id=?",(rid,)).fetchone()
                if assigned["case_id"]!=case_id: reject("Report belongs to a different search case",409)
            updated = c.execute("""UPDATE prediction_reports SET status=?,reviewed=?,reviewer=?
                       WHERE id=? AND status<>?""", (status, stamp(), str(u["id"]), rid,status))
            if not updated.rowcount:
                reject("Report is missing or already reviewed", 409)
        return {"ok":True}

    @app.get("/api/prediction/reports/{rid}/photo")
    def photo(rid: str, request: Request):
        u = identity(request)
        with store() as c:
            r = c.execute("SELECT photo,reporter FROM prediction_reports WHERE id=?", (rid,)).fetchone()
        if not r or not r["photo"]:
            reject("Photograph unavailable", 404)
        if u["role"] not in STAFF and r["reporter"] != "account:"+str(u["id"]):
            reject("Access denied", 403)
        return Response(base64.b64decode(r["photo"]), media_type="image/jpeg", headers={"Cache-Control":"private, no-store"})

    @app.post("/api/prediction/weights")
    def weights(request: Request, b: dict):
        u = identity(request); allow(u, MANAGERS)
        try:
            values = {k:float(b[k]) for k in DEFAULTS}
            if any(not math.isfinite(v) or abs(v)>5 for v in values.values()) or not .1 <= values["speed_kmh"] <= 5:
                raise ValueError()
            if values["distance"] < 0 or values["direction"] < 0:
                raise ValueError()
        except (KeyError, TypeError, ValueError):
            reject("Use weights between -5 and 5 and speed between 0.1 and 5 km/h")
        with store() as c:
            save(c, "weights", values)
        return {"ok":True}

    @app.post("/api/prediction/terrain")
    def terrain(request: Request, b: dict):
        u = identity(request); allow(u, MANAGERS)
        features = validate_features(b.get("features"))
        with store() as c:
            save(c, "terrain", features)
        return {"count":len(features)}

    @app.post("/api/prediction/terrain/osm")
    def osm(request: Request, b: dict):
        u = identity(request); allow(u, MANAGERS)
        if b.get("consent") is not True:
            reject("Confirm sharing the map area with OpenStreetMap's Overpass service")
        lat, lon = point(b)
        if abs(lat)>75 or abs(lon)>179.9:
            reject("This import supports mid-latitude areas away from the date line")
        dy, dx = 3/111.32, 3/(111.32*math.cos(math.radians(lat)))
        box = f"{lat-dy},{lon-dx},{lat+dy},{lon+dx}"
        query = '[out:json][timeout:25];(way["landuse"="forest"]('+box+');way["natural"="wood"]('+box+');way["natural"="water"]('+box+');way["waterway"]('+box+');way["highway"]('+box+');way["building"]('+box+');nwr["place"~"village|town|suburb"]('+box+');way["boundary"="administrative"]('+box+'););out geom 2000;'
        req = UrlRequest("https://overpass-api.de/api/interpreter", data=query.encode(),
                         headers={"Content-Type":"text/plain", "User-Agent":"WildlifeSafeLive/1.0"})
        try:
            with urlopen(req, timeout=35) as response:
                data = json.loads(response.read(12_000_000))
            features = osm_features(data.get("elements", []))
            features = validate_features(features)
        except Exception:
            reject("OpenStreetMap import failed. Try again later or upload GeoJSON.", 502)
        with store() as c:
            save(c, "terrain", features)
        return {"count":len(features)}

    @app.post("/api/prediction/warnings")
    def approve_warning(request: Request, b: dict):
        u = identity(request); allow(u, MANAGERS)
        if b.get("approved") is not True:
            reject("Official approval is required")
        area = text(b, "area", 100)
        with store() as c:
            _, verified = live_inputs(c)
            features=config(c, "terrain", [])
            p = predict(verified, features, config(c, "weights", DEFAULTS))
            if not p["areas"]:
                reject("A verified sighting is required")
            # Quantize the public center and enlarge the radius to cover the private search area.
            lat = round(p["last"]["lat"] / .05) * .05
            lon = round(p["last"]["lon"] / .05) * .05
            extent = max(distance((lat,lon), (v["lat"],v["lon"])) for v in p["cells"])
            radius = max(5, math.ceil((extent + 1)/5)*5)
            geometry = dict(lat=round(lat, 2), lon=round(lon, 2), radius_km=radius)
            message = "Possible tiger activity in the broad area of "+area+". Avoid entering wooded areas, keep a safe distance and follow local authority guidance."
            villages=risk_villages(features,p)
            if villages:
                message+=" Nearby villages to take precautions include "+", ".join(villages)+"."
            wid = uid()
            existing=c.execute("""SELECT id FROM prediction_warnings w WHERE area=? AND message=?
                               AND geometry=? AND expires>? AND NOT EXISTS
                               (SELECT 1 FROM prediction_warning_clears x WHERE x.id=w.id)""",
                               (area,message,json.dumps(geometry),time.time())).fetchone()
            if existing: return {"id":existing["id"]}
            c.execute("INSERT INTO prediction_warnings VALUES(?,?,?,?,?,?,?)",
                      (wid, area, message, json.dumps(geometry), stamp(), time.time()+3600, str(u["id"])))
        return {"id":wid}

    @app.get("/api/public/prediction-warnings")
    def public_warnings(area: str = ""):
        with store() as c:
            data = rows(c, """SELECT area,message,geometry,issued,expires FROM prediction_warnings w
                WHERE expires>? AND NOT EXISTS (SELECT 1 FROM prediction_warning_clears x WHERE x.id=w.id)
                ORDER BY issued DESC""", (time.time(),))
        areas=sorted({r["area"] for r in data})
        data=[r for r in data if area and r["area"]==area]
        for r in data:
            r["geometry"] = json.loads(r["geometry"])
        return {"areas":areas,"warnings":data}

    def clear_warnings(cutoff):
        with store() as c:
            data=rows(c,"SELECT id,issued FROM prediction_warnings w WHERE NOT EXISTS (SELECT 1 FROM prediction_warning_clears x WHERE x.id=w.id)")
            count=0
            for w in data:
                try:
                    issued=datetime.fromisoformat(w["issued"].replace("Z","+00:00"))
                    if issued.tzinfo is None: issued=issued.replace(tzinfo=timezone.utc)
                    if cutoff<=issued<=datetime.now(timezone.utc):
                        c.execute("INSERT INTO prediction_warning_clears(id) VALUES(?) ON CONFLICT(id) DO NOTHING",(w["id"],))
                        count+=1
                except (ValueError,TypeError): continue
            return count
    app.state.clear_prediction_warnings=clear_warnings

    def alerts_for(u, all_areas=False):
        with store() as c:
            data=rows(c,"""SELECT id,area,message,geometry,issued,expires FROM prediction_warnings w
                WHERE expires>? AND NOT EXISTS (SELECT 1 FROM prediction_warning_clears x WHERE x.id=w.id)
                ORDER BY issued DESC""",(time.time(),))
        result=[]
        with db() as core:
            positions=[(r["lat"],r["lon"]) for r in core.execute(
                "SELECT lat,lon FROM cameras WHERE owner_id=? AND archived=0 AND lat IS NOT NULL AND lon IS NOT NULL",(u["id"],))]
        if u.get("lat") is not None and u.get("lon") is not None: positions.append((u["lat"],u["lon"]))
        for w in data:
            g=json.loads(w["geometry"])
            if not all_areas and not any(distance(p,(g["lat"],g["lon"]))<=g["radius_km"] for p in positions): continue
            result.append(dict(id="prediction:"+w["id"],level="Public warning",area=w["area"],message=w["message"],
                               at=w["issued"],expires_at=w["expires"]))
        return result
    app.state.prediction_alerts=alerts_for

    @app.get("/prediction-public")
    def public_page():
        return FileResponse(Path(root)/"static"/"prediction-public.html")

    @app.get("/api/prediction/demo/{step}")
    def demo(step: int, request: Request):
        u=identity(request); allow(u, STAFF)
        if not 1 <= step <= 3:
            reject("Choose demo step 1, 2 or 3")
        return demo_data(step)

def validate_features(features):
    if not isinstance(features, list) or len(features) > 2000:
        reject("Provide at most 2000 GeoJSON features")
    result = []
    for f in features:
        if not isinstance(f, dict):
            reject("Invalid terrain feature")
        kind = f.get("kind") or (f.get("properties") or {}).get("kind")
        g = f.get("geometry") or {}
        typ = g.get("type")
        if kind not in ("forest","water","road","building","village","boundary") or typ not in ("Point","LineString","Polygon","MultiPolygon"):
            reject("Unsupported terrain feature")
        def check(v, depth=0):
            if depth > 5 or not isinstance(v, list) or not v:
                raise ValueError()
            if isinstance(v[0], (int,float)):
                if len(v)<2 or not (-180<=v[0]<=180 and -90<=v[1]<=90):
                    raise ValueError()
            else:
                for x in v:
                    check(x, depth+1)
        try:
            check(g.get("coordinates"))
            coords=g["coordinates"]
            def pair(p):
                return isinstance(p,list) and len(p)>=2 and all(isinstance(n,(int,float)) for n in p[:2])
            def ring(r):
                return isinstance(r,list) and len(r)>=4 and all(pair(p) for p in r) and r[0][:2]==r[-1][:2]
            def polygon(p):
                return isinstance(p,list) and bool(p) and all(ring(r) for r in p)
            if typ=="Point": valid=pair(coords)
            elif typ=="LineString": valid=len(coords)>=2 and all(pair(p) for p in coords)
            elif typ=="Polygon": valid=polygon(coords)
            else: valid=isinstance(coords,list) and bool(coords) and all(polygon(p) for p in coords)
            if not valid: raise ValueError()
        except (ValueError, TypeError, IndexError):
            reject("Invalid GeoJSON coordinates")
        name=f.get("name") or (f.get("properties") or {}).get("name") or ""
        result.append(dict(kind=kind, name=str(name)[:100], geometry=dict(type=typ, coordinates=g["coordinates"])))
    return result

def osm_features(elements):
    features = []
    for e in elements:
        t = e.get("tags", {})
        kind = ("forest" if t.get("landuse")=="forest" or t.get("natural")=="wood" else
                "water" if t.get("natural")=="water" or "waterway" in t else
                "building" if "building" in t else "road" if "highway" in t else
                "village" if "place" in t else "boundary" if "boundary" in t else None)
        if not kind:
            continue
        coords = [[p["lon"],p["lat"]] for p in e.get("geometry", []) if "lon" in p and "lat" in p]
        if e.get("type")=="node" and "lat" in e:
            geom = dict(type="Point", coordinates=[e["lon"],e["lat"]])
        elif len(coords)>=4 and coords[0]==coords[-1] and kind not in ("road","boundary"):
            geom = dict(type="Polygon", coordinates=[coords])
        elif len(coords)>=2:
            geom = dict(type="LineString", coordinates=coords)
        else:
            continue
        features.append(dict(kind=kind, name=t.get("name",""), geometry=geom))
    return features

def demo_data(step):
    # Illustrative geography and reports only. Never persisted or published.
    base = datetime(2026, 1, 15, 8, tzinfo=timezone.utc)
    origin = (12.95, 77.55)
    reports = []
    for i in range(step):
        lat, lon = offset(*origin, i*.75, i*.45)
        reports.append(dict(id="demo-"+str(i+1), lat=lat, lon=lon,
                            at=base.replace(minute=i*20).isoformat(), direction="NE",
                            description=("Tiger leaves the zoo gate", "Forest edge report", "Riverside report")[i],
                            status="Verified", has_photo=False))
    def square(x,y,w,h,kind):
        ring = []
        for a,b in ((x,y),(x+w,y),(x+w,y+h),(x,y+h),(x,y)):
            lat,lon = offset(*origin,a,b); ring.append([lon,lat])
        return dict(kind=kind, geometry=dict(type="Polygon", coordinates=[ring]))
    features = [square(.1,.1,3,2,"forest"), square(1.6,.6,.4,1.5,"water"),
                square(-1,-1,1,1,"building")]
    now = base.replace(minute=(step-1)*20)
    return dict(reports=reports, verified=reports, features=features, weights=DEFAULTS,
                prediction=predict(reports, features, DEFAULTS, now), demo=True, database="Isolated demo")
