"""Write camera frames to short, browser playable video segments."""
import logging
import os
import queue
import shutil
import subprocess
import sys
import threading
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path


class VideoRecorder:
    def __init__(self, directory, on_segment):
        self.directory=Path(directory)
        self.on_segment=on_segment
        self.lock=threading.Lock()
        self.workers={}
        self.errors={}
        self.failed_at={}
        self.encoder=None

    def encoder_path(self):
        if self.encoder: return self.encoder
        local=Path(__file__).resolve().parent/".recording-deps"
        if local.is_dir() and str(local) not in sys.path: sys.path.insert(0,str(local))
        try:
            import imageio_ffmpeg
            self.encoder=imageio_ffmpeg.get_ffmpeg_exe()
        except (ImportError,RuntimeError):
            self.encoder=shutil.which("ffmpeg")
        if not self.encoder: raise RuntimeError("Video encoder unavailable. Install the requirements.")
        return self.encoder

    def submit(self,cid,jpeg):
        with self.lock:
            if time.time()-self.failed_at.get(cid,0)<10: return
            entry=self.workers.get(cid)
            if entry and entry[2].is_set() and entry[0].is_alive(): return
            if not entry or not entry[0].is_alive():
                q=queue.Queue(maxsize=16)
                stop=threading.Event()
                thread=threading.Thread(target=self.run,args=(cid,q,stop),daemon=True)
                self.workers[cid]=(thread,q,stop)
                thread.start()
            else: _,q,_=entry
            try: q.put_nowait((time.time(),jpeg))
            except queue.Full:
                # Keep the newest frame if encoding falls behind.
                try: q.get_nowait()
                except queue.Empty: pass
                try: q.put_nowait((time.time(),jpeg))
                except queue.Full: pass

    def status(self,cid):
        with self.lock:
            if cid in self.errors: return self.errors[cid]
            entry=self.workers.get(cid)
            return "Recording" if entry and entry[0].is_alive() and not entry[2].is_set() else "Idle"

    def stop(self,cid,wait=True):
        with self.lock:
            entry=self.workers.get(cid)
            if entry: entry[2].set()
        if wait and entry and entry[0] is not threading.current_thread(): entry[0].join(timeout=8)

    def stop_all(self):
        with self.lock: ids=list(self.workers)
        for cid in ids: self.stop(cid)

    def run(self,cid,q,stop):
        proc=None
        temp=None
        start=last=None
        frames=0
        fps=5
        def finish():
            nonlocal proc,temp,start,last,frames
            if proc is None: return
            try:
                proc.stdin.close()
                code=proc.wait(timeout=10)
                if code or not temp.exists() or temp.stat().st_size==0:
                    raise RuntimeError("Video encoding failed")
                final=temp.with_name(temp.name.replace(".part.mp4",".mp4"))
                os.replace(temp,final)
                self.on_segment(cid,final.name,start,frames/fps)
            except Exception:
                proc.kill()
                if temp: temp.unlink(missing_ok=True)
                raise
            finally: proc=None;temp=None;start=last=None;frames=0
        try:
            self.directory.mkdir(parents=True,exist_ok=True)
            while not stop.is_set():
                try: stamp,jpeg=q.get(timeout=1)
                except queue.Empty:
                    if last and time.time()-last>3: break
                    continue
                if proc and (stamp-start>=60 or stamp-last>3): finish()
                if proc is None:
                    name=uuid.uuid4().hex
                    temp=self.directory/(name+".part.mp4")
                    proc=subprocess.Popen([self.encoder_path(),"-hide_banner","-loglevel","error","-y",
                        "-f","image2pipe","-framerate",str(fps),"-vcodec","mjpeg","-i","pipe:0",
                        "-an","-vf","scale=trunc(iw/2)*2:trunc(ih/2)*2","-c:v","libx264",
                        "-preset","ultrafast","-pix_fmt","yuv420p","-movflags","+faststart",str(temp)],
                        stdin=subprocess.PIPE,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
                    start=stamp
                # Resample incoming frames to the recording rate using timestamps.
                target=int((stamp-start)*fps)+1
                if frames<target:
                    for _ in range(min(target-frames,15)):
                        proc.stdin.write(jpeg);frames+=1
                last=stamp
                with self.lock: self.errors.pop(cid,None)
            finish()
        except Exception:
            logging.getLogger(__name__).exception("Recording failed for camera %s",cid)
            if proc:
                proc.kill()
                proc.wait()
            if temp: temp.unlink(missing_ok=True)
            with self.lock:
                self.errors[cid]="Recording failed. Check encoder and storage."
                self.failed_at[cid]=time.time()
