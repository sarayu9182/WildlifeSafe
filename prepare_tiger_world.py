"""Prepare an offline tiger-only vocabulary from official YOLO-World weights."""
from pathlib import Path
import os, sys

ROOT=Path(__file__).resolve().parent
MODELS=ROOT/"models"
CONFIG=MODELS/"config"
CONFIG.mkdir(parents=True,exist_ok=True)
os.environ["YOLO_CONFIG_DIR"]=str(CONFIG)
os.environ["MPLCONFIGDIR"]=str(CONFIG/"matplotlib")
os.environ["YOLO_AUTOINSTALL"]="false"
sys.path.insert(0,str(ROOT/"vendor"))

def main():
    source=MODELS/"yolov8s-worldv2.pt"
    if not source.is_file():
        raise SystemExit("Download the official yolov8s-worldv2.pt into models first.")
    from ultralytics import YOLOWorld, settings
    settings.update({"weights_dir":str(MODELS/"cache")})
    model=YOLOWorld(str(source))
    # The text encoder is only needed during preparation.
    model.set_classes(["tiger"])
    target=MODELS/"tiger-world.pt"
    model.save(str(target))
    check=YOLOWorld(str(target))
    print("Prepared",target,"classes:",check.names)

if __name__=="__main__": main()
