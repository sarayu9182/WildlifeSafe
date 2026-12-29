"""Local Windows emergency siren. Playback is bounded and can be acknowledged."""
from pathlib import Path
import math, os, struct, threading, wave

class LocalSiren:
    def __init__(self, folder):
        self.folder=Path(folder)
        self.lock=threading.Lock()
        self.current=None
        self.timer=None

    def start(self, detection_id):
        if os.name!="nt" or os.getenv("WS_SERVER_SIREN","1")=="0": return
        try:
            import winsound
            with self.lock:
                self.folder.mkdir(parents=True,exist_ok=True)
                path=self.folder/"emergency.wav"
                if not path.exists():
                    rate=22050
                    samples=bytearray()
                    phase=0.0
                    for i in range(int(rate*1.6)):
                        t=i/rate
                        frequency=650+400*(1-math.cos(2*math.pi*2.5*t))/2
                        phase+=2*math.pi*frequency/rate
                        fade=min(1,t/.03,(1.6-t)/.03)
                        samples.extend(struct.pack("<h",int(21000*fade*math.sin(phase))))
                    with wave.open(str(path),"wb") as out:
                        out.setnchannels(1);out.setsampwidth(2);out.setframerate(rate)
                        out.writeframes(samples)
                winsound.PlaySound(str(path),winsound.SND_FILENAME|winsound.SND_ASYNC|winsound.SND_LOOP)
                self.current=detection_id
                if self.timer: self.timer.cancel()
                self.timer=threading.Timer(30,lambda:self.stop(detection_id))
                self.timer.daemon=True;self.timer.start()
        except (OSError,ImportError,RuntimeError):
            return

    def stop(self, detection_id=None):
        if os.name!="nt": return
        with self.lock:
            if detection_id is not None and detection_id!=self.current: return
            if self.timer: self.timer.cancel();self.timer=None
            if self.current is not None:
                import winsound
                winsound.PlaySound(None,0)
            self.current=None
