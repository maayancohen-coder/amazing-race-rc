"""YOLO: where are the other car and the obstacles in the picture (FR-25, FR-46).

The model is trained in training/ and runs here with ONNX Runtime, so the app does not need PyTorch.
"""

from pathlib import Path

import cv2
import numpy as np
import onnxruntime

from amazing_race.api import Detection

MODEL = Path(__file__).parent / "detector.onnx"
TOP = 120                        # the model gets the picture from this row down: above it there is only the room [px]
SIZE = (160, 416)                # height, width of the picture inside the model
CAR, OBSTACLE = 0, 1             # the classes, in the order of training/make_dataset.py
CONFIDENCE = 0.4                 # less sure than this is not reported
SAME = 0.5                       # two boxes that overlap more than this are the same thing


class Detector:
    """The YOLO model. One Detector can work for several threads at the same time."""

    def __init__(self, model: Path = MODEL):
        """Load the model."""
        options = onnxruntime.SessionOptions()
        options.intra_op_num_threads = 1        # there is a thread for every car already
        options.inter_op_num_threads = 1
        self._session = onnxruntime.InferenceSession(str(model), options, providers=["CPUExecutionProvider"])
        self._input = self._session.get_inputs()[0].name

    def detect(self, picture) -> tuple:
        """(opponents, obstacles) in this camera picture: lists of Detection, the surest first."""
        road = picture[TOP:]
        h, w = road.shape[:2]
        scale = min(SIZE[1] / w, SIZE[0] / h)
        new_w, new_h = round(w * scale), round(h * scale)
        left, top = (SIZE[1] - new_w) // 2, (SIZE[0] - new_h) // 2
        inside = np.full((*SIZE, 3), 114, np.uint8)
        inside[top:top + new_h, left:left + new_w] = cv2.resize(road, (new_w, new_h), interpolation=cv2.INTER_LINEAR)
        blob = cv2.dnn.blobFromImage(inside, 1 / 255, swapRB=True)
        out = self._session.run(None, {self._input: blob})[0][0]          # (4 + classes, boxes)
        scores = out[4:]
        found = [], []
        for kind in (CAR, OBSTACLE):
            sure = np.flatnonzero((scores[kind] > CONFIDENCE) & (scores.argmax(axis=0) == kind))
            for k in _keep_best(out[:4, sure].T, scores[kind, sure]):
                cx, cy, bw, bh = out[:4, sure[k]]
                x1, x2 = np.clip([(cx - bw / 2 - left) / scale, (cx + bw / 2 - left) / scale], 0, w)
                y1, y2 = np.clip([(cy - bh / 2 - top) / scale, (cy + bh / 2 - top) / scale], 0, h)
                found[kind].append(Detection(float(x1), float(y1) + TOP, float(x2), float(y2) + TOP,
                                             float(scores[kind, sure[k]])))
        return found


def _keep_best(boxes, scores) -> list:
    """YOLO finds everything several times: the numbers of the best box of every thing. boxes: center x, y, width, height."""
    low, high = boxes[:, :2] - boxes[:, 2:] / 2, boxes[:, :2] + boxes[:, 2:] / 2
    area = boxes[:, 2] * boxes[:, 3]
    order, best = list(np.argsort(-scores)), []
    while order:
        first = order.pop(0)
        best.append(first)
        if order:
            rest = np.array(order)
            size = np.clip(np.minimum(high[first], high[rest]) - np.maximum(low[first], low[rest]), 0, None)
            common = size[:, 0] * size[:, 1]
            order = list(rest[common / (area[first] + area[rest] - common) < SAME])
    return best
