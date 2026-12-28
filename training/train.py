"""Train the YOLO model on the pictures of make_dataset.py, and write amazing_race/vision/detector.onnx.

    pip install -r requirements-train.txt
    python training/make_dataset.py
    python training/train.py --epochs 10
"""

import argparse
import shutil
from pathlib import Path

import torch
from ultralytics import YOLO

HERE = Path(__file__).parent
MODEL = HERE.parent / "amazing_race" / "vision" / "detector.onnx"
SIZE = (160, 416)                # height, width of the picture inside the model; also in vision/detector.py


def main():
    """The command line."""
    p = argparse.ArgumentParser()
    p.add_argument("--data", type=Path, default=HERE / "data" / "data.yaml")
    p.add_argument("--epochs", type=int, default=10)
    p.add_argument("--batch", type=int, default=16)
    p.add_argument("--start", default="yolo11n.pt", help="the model to start from")
    a = p.parse_args()
    model = YOLO(a.start)
    model.train(data=str(a.data), imgsz=SIZE[1], rect=True, epochs=a.epochs, batch=a.batch, workers=0, amp=torch.cuda.is_available(),
                device=0 if torch.cuda.is_available() else "cpu", project=str((HERE / "runs").resolve()), name="detector",
                exist_ok=True, optimizer="AdamW", lr0=0.001, warmup_epochs=0.5, hsv_h=0.05, plots=False, seed=1)
    best = YOLO(HERE / "runs" / "detector" / "weights" / "best.pt")
    exported = best.export(format="onnx", imgsz=SIZE, opset=17, simplify=False)
    MODEL.parent.mkdir(exist_ok=True)
    shutil.copyfile(exported, MODEL)
    print(f"Saved {MODEL}")


if __name__ == "__main__":
    main()
