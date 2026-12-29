"""Train on a user-provided, labeled YOLO dataset using local base weights."""
import argparse
from pathlib import Path

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--base",required=True,help="Existing trusted local YOLO .pt weights")
    p.add_argument("--data",required=True,help="Local YOLO dataset YAML with a tiger class")
    p.add_argument("--epochs",type=int,default=50)
    p.add_argument("--imgsz",type=int,default=640)
    a=p.parse_args()
    base=Path(a.base).resolve();data=Path(a.data).resolve()
    if not base.is_file() or base.suffix.lower()!=".pt": p.error("--base must be an existing local .pt file")
    if not data.is_file(): p.error("--data must be an existing local YAML file")
    import yaml
    cfg=yaml.safe_load(data.read_text(encoding="utf-8"))
    names=cfg.get("names",{})
    values=names.values() if isinstance(names,dict) else names
    if "tiger" not in [str(n).strip().lower() for n in values]:
        p.error("Dataset must contain a class named tiger")
    if not cfg.get("train") or not cfg.get("val"): p.error("Dataset requires train and val splits")
    from ultralytics import YOLO
    model=YOLO(str(base))
    model.train(data=str(data),epochs=a.epochs,imgsz=a.imgsz,project=str(Path(__file__).parent/"training_runs"),name="tiger")
    model.val(data=str(data))

if __name__=="__main__": main()
