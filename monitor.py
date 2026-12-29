"""Continuous, local tiger-only camera inference. No synthetic detections."""
import threading, time, uuid, math, json
import os, logging
from pathlib import Path
from io import BytesIO

class CameraMonitor:
    def __init__(self, root, get_config, record, track_record=None):
        self.root=Path(root)
        self.get_config=get_config
        self.record=record
        self.track_record=track_record
        self.lock=threading.RLock()
        self.model_lock=threading.Lock()
        self.workers={}
        self.frames={}
        self.status={}
        self.model=None
        self.model_path=None
        self.browser_sessions={}
        self.browser_lock=threading.Lock()
        self.failed_path=None
        self.failed_at=0
        self.model_error=""
        self.active_tracks={}
        self.telemetry={}
        self.recorder=None
        from reference_matcher import ReferenceMatcher
        self.reference=ReferenceMatcher(self.root)

    def optional_model(self):
        path=self.get_config().get("model_path","")
        if self.model is not None and self.model_path==path: return self.model
        if self.failed_path==path and time.monotonic()-self.failed_at<10: return None
        try:
            result=self.load_model(path)
            self.model_error=""
            return result
        except Exception as exc:
            self.failed_path=path
            self.failed_at=time.monotonic()
            self.model_error=str(exc)[:160]
            return None

    def inference_failed(self):
        self.model=None
        self.failed_path=self.get_config().get("model_path","")
        self.failed_at=time.monotonic()
        self.model_error="Detection failed. Check the tiger model and AI dependencies."

    def load_model(self, path):
        if not path or not Path(path).is_file() or Path(path).suffix.lower()!=".pt":
            raise ValueError("Configure an existing local .pt tiger model in Settings")
        with self.model_lock:
            if self.model_path==path and self.model is not None: return self.model
            config_dir=self.root/"models"/"config"
            config_dir.mkdir(parents=True,exist_ok=True)
            os.environ.setdefault("YOLO_CONFIG_DIR",str(config_dir))
            os.environ.setdefault("MPLCONFIGDIR",str(config_dir/"matplotlib"))
            os.environ.setdefault("YOLO_AUTOINSTALL","false")
            import torch
            torch.set_num_threads(max(1,min(int(os.getenv("WS_TORCH_THREADS","4")),torch.get_num_threads())))
            from ultralytics import YOLO, YOLOWorld
            model=YOLOWorld(path) if "world" in Path(path).stem.lower() else YOLO(path)
            names=model.names
            ids=[int(i) for i,n in names.items() if str(n).strip().lower()=="tiger"]
            if not ids: raise ValueError("Model must contain a class named tiger")
            self.model=model
            self.model_path=path
            self.tiger_ids=ids
            return model

    def model_status(self):
        cfg=self.get_config()
        path=cfg.get("model_path","")
        if not path: return "Not configured"
        if self.model_path==path and self.model is not None: return "Ready"
        if self.failed_path==path: return "Check model"
        return "Configured" if Path(path).is_file() else "File missing"

    def start(self, camera):
        cid=camera["id"]
        if camera["source_type"]=="browser":
            with self.lock: self.status[cid]="Waiting for browser camera"
            return
        with self.lock:
            if cid in self.workers and self.workers[cid][0].is_alive():
                old,signal=self.workers[cid]
                if not signal.is_set(): return
        if cid in self.workers and self.workers[cid][0].is_alive():
            self.workers[cid][0].join(timeout=3)
        with self.lock:
            if cid in self.workers and self.workers[cid][0].is_alive():
                self.status[cid]="Stopping · retry start shortly"
                return
            stop=threading.Event()
            thread=threading.Thread(target=self.run,args=(camera,stop),daemon=True)
            self.workers[cid]=(thread,stop)
            self.status[cid]="Connecting"
            thread.start()

    def stop(self,cid):
        if self.recorder: self.recorder.stop(cid,wait=False)
        with self.lock:
            worker=self.workers.get(cid)
            if worker: worker[1].set()
            self.status[cid]="Stopped"
            self.frames.pop(cid,None)
            self.active_tracks.pop(cid,None)
            self.telemetry.pop(cid,None)
        with self.browser_lock: self.browser_sessions.pop(cid,None)

    def stop_all(self):
        for cid in list(self.workers): self.stop(cid)

    @staticmethod
    def open_capture(cv2,source,source_type):
        if source_type=="webcam" and os.name=="nt":
            for backend in (getattr(cv2,"CAP_DSHOW",None),getattr(cv2,"CAP_MSMF",None),getattr(cv2,"CAP_ANY",0)):
                if backend is None: continue
                cap=cv2.VideoCapture(source,backend)
                if cap.isOpened(): return cap
                cap.release()
        if source_type=="rtsp":
            try:
                params=[cv2.CAP_PROP_OPEN_TIMEOUT_MSEC,5000,cv2.CAP_PROP_READ_TIMEOUT_MSEC,5000]
                return cv2.VideoCapture(source,cv2.CAP_FFMPEG,params)
            except (AttributeError,TypeError):
                return cv2.VideoCapture(source,cv2.CAP_FFMPEG)
        return cv2.VideoCapture(source)

    def latest(self,cid):
        with self.browser_lock:
            session=self.browser_sessions.get(cid)
            if session and time.monotonic()-session["time"]>10:
                self.browser_sessions.pop(cid,None)
                with self.lock:
                    self.frames.pop(cid,None)
                    self.active_tracks.pop(cid,None)
                    self.status[cid]="Waiting for browser camera"
        with self.lock: return self.frames.get(cid),self.status.get(cid,"Stopped")

    def tracking(self,cid):
        with self.lock: return list(self.active_tracks.get(cid,[]))

    def browser_frame(self,cam,jpeg,client):
        from PIL import Image
        import numpy as np
        cid=cam["id"]
        with self.browser_lock:
            t=time.monotonic()
            session=self.browser_sessions.get(cid)
            if session and session["client"]!=client and t-session["time"]<10:
                raise ValueError("This camera is connected from another browser")
            if not session or session["client"]!=client or t-session["time"]>10:
                session={"client":client,"time":t,"tracks":{},"number":0}
                self.browser_sessions[cid]=session
            session["time"]=t
            session["number"]+=1
            home=int(cam.get("zone",1))==1
            model=None if home else self.optional_model()
            output=jpeg
            if model is not None:
                try:
                    with Image.open(BytesIO(jpeg)) as im:
                        frame=np.asarray(im.convert("RGB"))[:,:,::-1].copy()
                    session["tracks"],output=self.process_frame(cam,frame,model,session["tracks"],session["number"])
                except Exception:
                    logging.getLogger(__name__).exception("Browser tiger processing failed for camera %s",cid)
                    model=None
                    self.inference_failed()
                    output=jpeg
            session["time"]=time.monotonic()
            with self.lock:
                if output: self.publish_frame(cid,output)
                if model is None: self.active_tracks.pop(cid,None)
                self.status[cid]="Live · viewing only" if home else ("Live" if model is not None else "Live - detection unavailable")
            return {"detection_active":model is not None,"view_only":home,"detail":self.model_error if model is None and not home else ""}

    def run(self,cam,stop):
        cid=cam["id"]
        home=int(cam.get("zone",1))==1
        try:
            import cv2
            model=None if home else self.optional_model()
        except Exception as e:
            with self.lock: self.status[cid]="Setup required: "+str(e)[:160]
            return
        source=cam["source"]
        if cam["source_type"]=="webcam": source=int(source)
        tracks={}
        frame_no=0
        cap=None
        cfg={}
        last_config=0
        try:
            while not stop.is_set():
                if model is None and not home: model=self.optional_model()
                if cap is None or not cap.isOpened():
                    if cap is not None: cap.release()
                    cap=self.open_capture(cv2,source,cam["source_type"])
                    if not cap.isOpened():
                        with self.lock: self.status[cid]=("Webcam unavailable - check Windows camera permissions" if cam["source_type"]=="webcam" else "Connection failed - retrying")
                        stop.wait(5)
                        continue
                    tracks={}
                ok,frame=cap.read()
                if not ok:
                    cap.release()
                    cap=None
                    with self.lock:
                        self.frames.pop(cid,None)
                        self.status[cid]="Source ended" if cam["source_type"]=="file" else "Disconnected · retrying"
                    if cam["source_type"]=="file": break
                    stop.wait(3)
                    continue
                frame_no+=1
                try:
                    tracks,jpeg=self.process_frame(cam,frame,model,tracks,frame_no)
                except Exception:
                    logging.getLogger(__name__).exception("Tiger processing failed for camera %s",cid)
                    self.inference_failed()
                    model=None
                    tracks,jpeg=self.process_frame(cam,frame,None,{},frame_no)
                if jpeg and not stop.is_set():
                    with self.lock:
                        self.publish_frame(cid,jpeg)
                        self.status[cid]="Live · viewing only" if home else ("Live" if model else "Live · detection unavailable")
                # Limit CPU usage and preserve file playback timing.
                stop.wait(.08 if cam["source_type"]!="file" else max(.01,1/max(1,cap.get(cv2.CAP_PROP_FPS) or 25)))
        except Exception:
            with self.lock:
                self.status[cid]="Monitor error · check source and model"
                self.frames.pop(cid,None)
        finally:
            if cap is not None: cap.release()

    def publish_frame(self,cid,jpeg):
        if self.recorder: self.recorder.submit(cid,jpeg)
        with self.lock:
            t=time.monotonic()
            stats=self.telemetry.setdefault(cid,{})
            previous=stats.get("last_frame")
            if previous is not None and 0<t-previous<10:
                rate=1/(t-previous)
                stats["fps"]=round(.8*stats.get("fps",rate)+.2*rate,1)
            stats["last_frame"]=t
            self.frames[cid]=jpeg

    def health(self,cid):
        with self.lock:
            stats=self.telemetry.get(cid,{})
            age=round(time.monotonic()-stats["last_frame"],1) if "last_frame" in stats else None
            return {"frame_age":age,"fps":stats.get("fps"),"inference_ms":stats.get("inference_ms")}

    def process_frame(self,cam,frame,model,tracks,frame_no):
        import cv2
        if int(cam.get("zone",1))==1:
            model=None
            tracks={}
        if model is None:
            with self.lock: self.active_tracks.pop(cam["id"],None)
            ok,jpeg=cv2.imencode(".jpg",frame)
            return tracks, jpeg.tobytes() if ok else None
        h,w=frame.shape[:2]
        cfg=self.get_config()
        started=time.monotonic()
        with self.model_lock:
            result=model.predict(frame,classes=self.tiger_ids,conf=float(cfg.get("confidence","0.55")),verbose=False)[0]
        with self.lock:
            self.telemetry.setdefault(cam["id"],{})["inference_ms"]=round((time.monotonic()-started)*1000)
        boxes=[]
        source_frame=frame.copy()
        for box in result.boxes:
            x1,y1,x2,y2=map(float,box.xyxy[0].tolist())
            conf=float(box.conf.item())
            boxes.append(([x1,y1,x2,y2],conf))
        # Associate by nearest normalized center, with a short expiry.
        tracks={k:v for k,v in tracks.items() if frame_no-v["seen"]<=8}
        used=set()
        active=[]
        zone=max(1,min(4,int(cam.get("zone",1))))
        entrance=cam.get("camera_type")=="Forest Entrance Camera"
        emergency=zone!=1 and not entrance
        label="Entrance observation" if entrance else ("Emergency zone" if emergency else "Home observation")
        for box,conf in sorted(boxes,key=lambda b:-b[1]):
            x1,y1,x2,y2=box
            x,y=(x1+x2)/(2*w),(y1+y2)/(2*h)
            candidates=[(math.hypot(x-v["x"],y-v["y"]),k) for k,v in tracks.items() if k not in used]
            distance,key=min(candidates,default=(999,None))
            if distance>.22:
                key=uuid.uuid4().hex
                tracks[key]={"x":x,"y":y,"seen":frame_no,"count":0,"side":0,"side_count":0,"rank":0}
            tr=tracks[key];used.add(key)
            if frame_no-tr["seen"]!=1:
                tr["side"]=0;tr["side_count"]=0
                tr.pop("cross_candidate",None)
            consecutive=tr["count"]+1 if frame_no-tr["seen"]==1 else 1
            tr.update(x=x,y=y,seen=frame_no,count=consecutive)
            trail=tr.setdefault("trail",[])
            trail.append([x,y])
            if len(trail)>40: del trail[:-40]
            required=max(1,min(5,int(cfg.get("confirmation_frames",1)))) if emergency else 3
            minimum=0 if emergency or entrance else float(cfg.get("reference_min","0"))
            if tr["count"]<required: continue
            if minimum>0:
                stamp=time.monotonic()
                if stamp-tr.get("reference_at",-100)>=3:
                    tr["similarity"]=self.reference.score(source_frame,box)
                    tr["reference_at"]=stamp
                if tr.get("similarity") is None or tr["similarity"]<minimum:
                    continue
            if not tr.get("recorded"):
                # Emergency events must be persisted without waiting for visual comparison.
                similarity=tr.get("similarity") if minimum>0 else None
                self.record(cam,label,conf,box,(w,h),source_frame.copy(),key,similarity)
                tr["recorded"]=True
            stamp=time.monotonic()
            if self.track_record and stamp-tr.get("last_sample",-100)>=1:
                self.track_record(cam,key,x,y,box,w,h)
                tr["last_sample"]=stamp
            dx=x-trail[max(0,len(trail)-6)][0]
            dy=y-trail[max(0,len(trail)-6)][1]
            direction="Stationary"
            if math.hypot(dx,dy)>.015:
                direction=("Right" if dx>0 else "Left") if abs(dx)>=abs(dy) else ("Down" if dy>0 else "Up")
            active.append({"id":key,"x":x,"y":y,"confidence":conf,"level":label,"direction":direction})
            for a,b in zip(trail,trail[1:]):
                cv2.line(frame,(int(a[0]*w),int(a[1]*h)),(int(b[0]*w),int(b[1]*h)),(150,220,170),2)
            color=(55,65,220) if emergency else (103,192,110)
            cv2.rectangle(frame,(int(x1),int(y1)),(int(x2),int(y2)),color,2)
            cv2.putText(frame,f"Tiger {key[:6]} {label} {conf:.0%}",(int(x1),max(22,int(y1)-8)),cv2.FONT_HERSHEY_SIMPLEX,.65,color,2)
        with self.lock: self.active_tracks[cam["id"]]=active
        ok,jpeg=cv2.imencode(".jpg",frame,[cv2.IMWRITE_JPEG_QUALITY,82])
        return tracks, jpeg.tobytes() if ok else None
