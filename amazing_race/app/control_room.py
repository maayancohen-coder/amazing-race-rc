"""The parts of the host's screen: a map like a radar, the pictures of the cameras, the start lights and the winner."""

import math
import random
import time

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen, QPixmap, QRadialGradient
from PySide6.QtWidgets import QSizePolicy, QWidget

from amazing_race.sim.world import COLOR_NAMES, COLORS

GREEN, AMBER, QUIET, DARK = QColor("#7dffa0"), QColor("#ffb000"), QColor("#7f93a3"), QColor("#0a0f14")
PAINT = [QColor(r, g, b).lighter(125) for b, g, r in COLORS]
NUMBERS = ["Consolas", "Menlo", "DejaVu Sans Mono", "monospace"]


def font(size: float, bold: bool = True, numbers: bool = False) -> QFont:
    """A font with a size in pixels."""
    f = QFont()
    if numbers:
        f.setFamilies(NUMBERS)
    f.setPixelSize(max(6, round(size)))
    f.setBold(bold)
    return f


def corners(p: QPainter, r: QRectF, color: QColor, size: float = 18):
    """The corners of a frame, like in the display of a plane."""
    p.setPen(QPen(color, 2))
    for x, sx in ((r.left(), 1), (r.right(), -1)):
        for y, sy in ((r.top(), 1), (r.bottom(), -1)):
            p.drawLine(QPointF(x, y), QPointF(x + sx * size, y))
            p.drawLine(QPointF(x, y), QPointF(x, y + sy * size))


class Screen(QWidget):
    """The picture of a camera, as large as there is place, or a text."""

    def __init__(self, color: QColor):
        super().__init__()
        self.color, self._picture, self._text = color, None, ""
        self.setMinimumSize(288, 162)
        policy = QSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        policy.setHeightForWidth(True)
        self.setSizePolicy(policy)

    def heightForWidth(self, width):
        """Always 16:9."""
        return width * 9 // 16

    def setPixmap(self, picture: QPixmap):
        """Show a picture."""
        self._picture, self._text = picture, ""
        self.update()

    def setText(self, text: str):
        """Show a text and no picture."""
        if text != self._text or self._picture is not None:
            self._picture, self._text = None, text
            self.update()

    def text(self) -> str:
        """The text, "" while there is a picture."""
        return self._text

    def paintEvent(self, event):
        """Draw it."""
        p = QPainter(self)
        r = QRectF(self.rect())
        p.fillRect(r, DARK)
        if self._picture is not None:
            p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
            p.drawPixmap(r, self._picture, QRectF(self._picture.rect()))
        else:
            p.setPen(QUIET)
            p.setFont(font(15, bold=False))
            p.drawText(r, Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap, self._text)
        corners(p, r.adjusted(5, 5, -6, -6), self.color)


class Radar(QWidget):
    """The track from above with both cars and where they came from, and over it the start lights or the winner."""

    TRAIL = 45                   # points behind a car

    def __init__(self):
        super().__init__()
        self.setMinimumSize(380, 420)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.picture = self._scaled = None
        self.cars = [None, None]              # (x, y, heading), x and y as parts of the picture
        self.names = list(COLOR_NAMES)
        self.leader = None
        self.trails = [[], []]
        self.lights, self.go_until = None, 0.0
        self.winner = None                    # (number or None, title, lines)
        self._confetti = []
        self._clock = QTimer(self, interval=33)
        self._clock.timeout.connect(self._fall)

    def set_map(self, picture: QPixmap):
        """The track without cars."""
        self.picture, self._scaled, self.trails = picture, None, [[], []]

    def set_cars(self, cars, leader):
        """The places of the cars now; None = not on the track."""
        for trail, car in zip(self.trails, cars):
            if car is None or (trail and math.hypot(trail[-1][0] - car[0], trail[-1][1] - car[1]) > 0.08):
                trail.clear()                 # gone, or put back
            if car is not None:
                trail.append(car[:2])
                del trail[:-self.TRAIL]
        self.cars, self.leader = cars, leader
        self.update()

    def set_lights(self, left: int):
        """left: seconds until the start; 0 = go."""
        if left == 0 and self.lights:
            self.go_until = time.monotonic() + 1.2
        self.lights = left or None
        self.update()

    def show_winner(self, number, title: str, lines):
        """The end of a race. Stays until clear_winner() or a click."""
        self.winner = number, title, lines
        paint = [PAINT[number], QColor("white"), AMBER] if number is not None else []
        self._confetti = [[random.random(), random.uniform(-1.0, 0.0), random.uniform(0.004, 0.010), random.uniform(5, 11),
                           random.choice(paint)] for _ in range(130)] if paint else []
        if paint:
            self._clock.start()
        self.update()

    def clear_winner(self):
        """Show the map again."""
        self.winner, self._confetti = None, []
        self._clock.stop()
        self.update()

    def mousePressEvent(self, event):
        """A click closes the result."""
        self.clear_winner()

    def _fall(self):
        for c in self._confetti:
            c[0] += 0.0015 * math.sin(c[1] * 25 + c[3])
            c[1] += c[2]
        self._confetti = [c for c in self._confetti if c[1] < 1.05]
        if not self._confetti:
            self._clock.stop()
        self.update()

    # --------------------------------------------------------------------------------------------------- drawing
    def paintEvent(self, event):
        """Draw everything."""
        p = QPainter(self)
        p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
        r = QRectF(self.rect())
        p.fillRect(r, DARK)
        self._draw_grid(p, r)
        if self.picture is not None:
            scale = min((r.width() - 36) / self.picture.width(), (r.height() - 36) / self.picture.height())
            w, h = self.picture.width() * scale, self.picture.height() * scale
            where = QRectF(r.center().x() - w / 2, r.center().y() - h / 2, w, h)
            p.setOpacity(0.86)
            if self._scaled is None or abs(self._scaled.width() - w) > 1:           # only when the size changes
                self._scaled = self.picture.scaled(round(w), round(h), mode=Qt.TransformationMode.SmoothTransformation)
            p.drawPixmap(where.topLeft(), self._scaled)
            p.setOpacity(1)
            for i in (0, 1):
                self._draw_car(p, i, where)
        corners(p, r.adjusted(4, 4, -5, -5), GREEN, 26)
        if self.lights or time.monotonic() < self.go_until:
            self._draw_lights(p, r)
        if self.winner:
            self._draw_winner(p, r)

    @staticmethod
    def _draw_grid(p, r):
        p.setPen(QPen(QColor(125, 255, 160, 26), 1))
        for k in range(1, 6):
            radius = k * max(r.width(), r.height()) / 9
            p.drawEllipse(r.center(), radius, radius)
        p.drawLine(QPointF(r.center().x(), r.top()), QPointF(r.center().x(), r.bottom()))
        p.drawLine(QPointF(r.left(), r.center().y()), QPointF(r.right(), r.center().y()))

    def _draw_car(self, p, i, where):
        if self.cars[i] is None:
            return
        color = PAINT[i]

        def at(x, y):
            return QPointF(where.left() + x * where.width(), where.top() + y * where.height())
        trail = [at(*point) for point in self.trails[i]]
        for n, (a, b) in enumerate(zip(trail, trail[1:]), 1):
            c = QColor(color)
            c.setAlpha(int(230 * n / len(trail)))
            p.setPen(QPen(c, 1 + 5 * n / len(trail), Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            p.drawLine(a, b)
        x, y, heading = self.cars[i]
        center = at(x, y)
        glow = QRadialGradient(center, 30)
        c = QColor(color)
        c.setAlpha(150)
        glow.setColorAt(0, c)
        c.setAlpha(0)
        glow.setColorAt(1, c)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(glow)
        p.drawEllipse(center, 30, 30)
        p.save()
        p.translate(center)
        p.rotate(-math.degrees(heading))
        arrow = QPainterPath(QPointF(15, 0))
        for point in ((-10, 9), (-5, 0), (-10, -9)):
            arrow.lineTo(*point)
        arrow.closeSubpath()
        p.setPen(QPen(QColor("white"), 1.6))
        p.setBrush(color)
        p.drawPath(arrow)
        p.restore()
        p.setBrush(Qt.BrushStyle.NoBrush)
        label = self.names[i] + ("  P1" if self.leader == i else "")
        p.setFont(font(13))
        width = p.fontMetrics().horizontalAdvance(label) + 14
        left = center.x() + 20 if center.x() + 24 + width < self.width() else center.x() - 20 - width
        box = QRectF(left, center.y() - 32, width, 21)
        p.fillRect(box, QColor(10, 15, 20, 205))
        p.setPen(color.lighter(125))
        p.drawText(box, Qt.AlignmentFlag.AlignCenter, label)

    def _draw_lights(self, p, r):
        p.fillRect(r, QColor(5, 8, 12, 150))
        size = min(r.width(), r.height()) / 6
        for k in range(3):
            on = self.lights is None or 3 - k >= self.lights
            color = GREEN if self.lights is None else QColor("#ff3b30")
            center = QPointF(r.center().x() + (k - 1) * size * 1.45, r.center().y() - size * 0.9)
            p.setPen(QPen(QColor("#39444f"), 4))
            p.setBrush(color if on else QColor("#161c22"))
            p.drawEllipse(center, size / 2, size / 2)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(GREEN if self.lights is None else QColor("white"))
        p.setFont(font(size * 1.5, numbers=True))
        p.drawText(QRectF(r.left(), r.center().y() - size * 0.2, r.width(), size * 2), Qt.AlignmentFlag.AlignCenter,
                   "GO!" if self.lights is None else str(self.lights))

    def _draw_winner(self, p, r):
        number, title, lines = self.winner
        color = PAINT[number] if number is not None else AMBER
        p.fillRect(r, QColor(5, 8, 12, 205))
        for x, y, _, size, paint in self._confetti:
            p.fillRect(QRectF(r.left() + x * r.width(), r.top() + y * r.height(), size, size * (0.4 + abs(math.sin(y * 30)))), paint)
        width = r.width() - 40
        size = min(r.height() / 9, 72.0)
        p.setFont(font(size))
        while p.fontMetrics().horizontalAdvance(title) > width and size > 18:
            size *= 0.92
            p.setFont(font(size))
        top = r.top() + r.height() * 0.20
        p.setPen(color.lighter(120))
        p.drawText(QRectF(r.left() + 20, top, width, size * 1.4), Qt.AlignmentFlag.AlignCenter, title)
        p.fillRect(QRectF(r.center().x() - 60, top + size * 1.5, 120, 4), color)
        y = top + size * 1.5 + 26
        for text, paint in lines:
            line = 17.0
            p.setFont(font(line, numbers=True))
            while p.fontMetrics().horizontalAdvance(text) > width and line > 9:
                line -= 0.5
                p.setFont(font(line, numbers=True))
            p.setPen(PAINT[paint].lighter(125) if paint is not None else QColor("#d7e0e8"))
            p.drawText(QRectF(r.left() + 20, y, width, 26), Qt.AlignmentFlag.AlignCenter, text)
            y += 27
        p.setFont(font(12, bold=False))
        p.setPen(QUIET)
        p.drawText(QRectF(r.left(), r.bottom() - 40, r.width(), 24), Qt.AlignmentFlag.AlignCenter, "Click to see the track again")
