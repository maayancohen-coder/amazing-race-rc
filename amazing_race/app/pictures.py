"""Pictures from OpenCV on the screen."""

import cv2
from PySide6.QtGui import QImage, QPixmap


def to_pixmap(picture) -> QPixmap:
    """An OpenCV picture (BGR) for Qt."""
    height, width = picture.shape[:2]
    rgb = cv2.cvtColor(picture, cv2.COLOR_BGR2RGB)
    return QPixmap.fromImage(QImage(rgb.data, width, height, 3 * width, QImage.Format.Format_RGB888).copy())
