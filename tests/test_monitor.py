"""Exercise tracking and alert escalation with a simulated model in isolation."""
import sys, unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from io import BytesIO
from PIL import Image
import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from monitor import CameraMonitor

class MonitorTests(unittest.TestCase):
    def test_browser_preview_and_detection(self):
        class Model:
            def predict(self,*args,**kwargs):
                box=SimpleNamespace(xyxy=[np.array([10,10,30,30])],conf=np.array([.9]))
                return [SimpleNamespace(boxes=[box])]
        cv=SimpleNamespace(FONT_HERSHEY_SIMPLEX=0,IMWRITE_JPEG_QUALITY=1,
            rectangle=lambda *a:None,putText=lambda *a:None,line=lambda *a:None,
            imencode=lambda *a:(True,np.array([1,2,3],dtype=np.uint8)))
        events=[]
        mon=CameraMonitor(".",lambda:{},lambda cam,level,*rest:events.append(level))
        clock=[0.0]
        loaded=[False]
        def load():
            if not loaded[0]:
                clock[0]+=15  # First model load can exceed the browser session timeout.
                loaded[0]=True
            return Model()
        mon.optional_model=load
        mon.reference.score=lambda *args:None
        mon.tiger_ids=[0]
        buf=BytesIO();Image.new("RGB",(100,100)).save(buf,format="JPEG")
        cam={"id":1,"source_type":"browser","line":.55}
        with patch.dict(sys.modules,{"cv2":cv}), patch("monitor.time.monotonic",side_effect=lambda:clock[0]):
            mon.start(cam)
            for _ in range(3):
                result=mon.browser_frame(cam,buf.getvalue(),"browser-client-123456")
        self.assertTrue(result["detection_active"])
        self.assertEqual(events,["Home observation"])
        self.assertEqual(mon.status[1],"Live")
        mon.stop(1)
        self.assertIsNone(mon.latest(1)[0])

    def test_reference_filter(self):
        class Model:
            def predict(self,*args,**kwargs):
                box=SimpleNamespace(xyxy=[np.array([10,10,30,30])],conf=np.array([.9]))
                return [SimpleNamespace(boxes=[box])]
        events=[]
        mon=CameraMonitor(".",lambda:{"reference_min":".8"},lambda *a:events.append(a))
        mon.tiger_ids=[0]
        mon.reference.score=lambda *a:.4
        tracks={}
        for n in range(1,4):
            tracks,_=mon.process_frame({"id":1,"line":.55},np.zeros((100,100,3),dtype=np.uint8),Model(),tracks,n)
        self.assertEqual(events,[])
        mon.reference.score=lambda *a:.9
        for tr in tracks.values(): tr.pop("reference_at",None)
        tracks,_=mon.process_frame({"id":1,"line":.55},np.zeros((100,100,3),dtype=np.uint8),Model(),tracks,4)
        self.assertEqual(len(events),1)
        self.assertEqual(events[0][-1],.9)

    def test_home_is_quiet_and_other_cameras_alert_immediately(self):
        class Model:
            def predict(self,*args,**kwargs):
                box=SimpleNamespace(xyxy=[np.array([10,10,30,30])],conf=np.array([.9]))
                return [SimpleNamespace(boxes=[box])]
        events=[]
        mon=CameraMonitor(".",lambda:{"reference_min":"0"},lambda cam,level,*a:events.append((cam["id"],level)))
        mon.tiger_ids=[0]
        frame=np.zeros((100,100,3),dtype=np.uint8)
        tracks={}
        for n in range(1,4):
            tracks,_=mon.process_frame({"id":1,"zone":1},frame.copy(),Model(),tracks,n)
        self.assertEqual(events,[(1,"Home observation")])
        for camera,zone in ((2,2),(3,3),(4,4)):
            outside,_=mon.process_frame({"id":camera,"zone":zone},frame.copy(),Model(),{},1)
            mon.process_frame({"id":camera,"zone":zone},frame.copy(),Model(),outside,2)
        self.assertEqual(events[1:],[(2,"Emergency zone"),(3,"Emergency zone"),(4,"Emergency zone")])

if __name__=="__main__": unittest.main()
