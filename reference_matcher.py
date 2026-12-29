"""Local image similarity to an operator-supplied reference. Scores are not identities."""
from pathlib import Path
import logging, sys, threading

class ReferenceMatcher:
    def __init__(self, root):
        self.root=Path(root)
        self.lock=threading.Lock()
        self.model=None
        self.transform=None
        self.embedding=None
        self.stamp=None
        self.error=""

    def score(self, frame, box):
        path=self.root/"data"/"reference"/"tiger.png"
        weights=self.root/"models"/"cache"/"clip"/"ViT-B-32.pt"
        if not path.is_file() or not weights.is_file():
            self.error="Reference image or local CLIP weights missing"
            return None
        try:
            with self.lock:
                import torch
                from PIL import Image
                if self.model is None:
                    vendor=str(self.root/"vendor")
                    if vendor not in sys.path: sys.path.insert(0,vendor)
                    import clip
                    self.model,self.transform=clip.load(str(weights),device="cpu",jit=False)
                    self.model.eval()
                stamp=path.stat().st_mtime_ns
                with torch.inference_mode():
                    if self.embedding is None or stamp!=self.stamp:
                        with Image.open(path) as ref:
                            v=self.model.encode_image(self.transform(ref.convert("RGB")).unsqueeze(0)).float()
                        self.embedding=v/v.norm(dim=-1,keepdim=True)
                        self.stamp=stamp
                    h,w=frame.shape[:2]
                    x1,y1,x2,y2=map(int,box)
                    x1,y1=max(0,x1),max(0,y1);x2,y2=min(w,x2),min(h,y2)
                    if x2<=x1 or y2<=y1: return None
                    crop=Image.fromarray(frame[y1:y2,x1:x2,::-1].copy())
                    v=self.model.encode_image(self.transform(crop).unsqueeze(0)).float()
                    v=v/v.norm(dim=-1,keepdim=True)
                    self.error=""
                    return float((v*self.embedding).sum().item())
        except Exception as exc:
            self.error=str(exc)[:160]
            logging.getLogger(__name__).exception("Reference comparison unavailable")
            return None
