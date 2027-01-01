"""Drawing primitives shared by the Windows dashboard."""

from datetime import datetime

from PySide6.QtCore import QPointF, QRectF, QSize, Qt
from PySide6.QtGui import (
    QColor,
    QFont,
    QIcon,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
)
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QToolTip,
    QVBoxLayout,
    QWidget,
)

BG = "#17131f"
SURFACE = "#211b2a"
LINE = "#50445b"
TEXT = "#f1e8f7"
SUB = "#cbbbd5"
DIM = "#a99ab6"
MINT = "#dfbaff"
BLUE = "#aebfff"
GOLD = "#edbd80"
RED = "#ffb4ab"
VIOLET = "#dfbaff"

# Paths use a common 24-unit view box so icons stay crisp at any display scale.
LINES = {
    "activity": [[(2, 13), (6, 13), (9, 5), (14, 20), (17, 11), (22, 11)]],
    "grid": [],
    "server": [
        [(7, 7), (8, 7)],
        [(7, 17), (8, 17)],
        [(14, 7), (17, 7)],
        [(14, 17), (17, 17)],
    ],
    "events": [
        [(8, 5), (20, 5)],
        [(8, 12), (20, 12)],
        [(8, 19), (20, 19)],
        [(3, 5), (4, 5)],
        [(3, 12), (4, 12)],
        [(3, 19), (4, 19)],
    ],
    "files": [[(3, 18), (3, 6), (9, 6), (11, 9), (21, 9), (21, 18), (3, 18)]],
    "plus": [[(12, 5), (12, 19)], [(5, 12), (19, 12)]],
    "cpu": [
        [(8, 2), (8, 5)],
        [(16, 2), (16, 5)],
        [(8, 19), (8, 22)],
        [(16, 19), (16, 22)],
        [(2, 8), (5, 8)],
        [(2, 16), (5, 16)],
        [(19, 8), (22, 8)],
        [(19, 16), (22, 16)],
    ],
    "ram": [
        [(3, 7), (21, 7), (21, 16), (3, 16), (3, 7)],
        [(6, 17), (6, 19)],
        [(10, 17), (10, 19)],
        [(14, 17), (14, 19)],
        [(18, 17), (18, 19)],
        [(7, 10), (7, 13)],
        [(12, 10), (12, 13)],
        [(17, 10), (17, 13)],
    ],
    "disk": [
        [(3, 13), (6, 5), (18, 5), (21, 13)],
        [(6, 16), (8, 16)],
        [(16, 16), (17, 16)],
    ],
    "time": [[(12, 6), (12, 12), (16, 14)]],
    "refresh": [[(20, 4), (20, 9), (15, 9)], [(4, 20), (4, 15), (9, 15)]],
    "settings": [
        [(3, 6), (8, 6)],
        [(12, 6), (21, 6)],
        [(3, 12), (14, 12)],
        [(18, 12), (21, 12)],
        [(3, 18), (6, 18)],
        [(10, 18), (21, 18)],
    ],
    "net": [
        [(4, 16), (4, 19)],
        [(9, 12), (9, 19)],
        [(14, 8), (14, 19)],
        [(19, 4), (19, 19)],
    ],
    "more": [],
    "check": [[(5, 12), (10, 17), (19, 7)]],
    "arrow": [[(9, 5), (16, 12), (9, 19)]],
    "down": [[(5, 9), (12, 16), (19, 9)]],
    "pause": [[(8, 5), (8, 19)], [(16, 5), (16, 19)]],
    "info": [[(12, 11), (12, 17)], [(12, 7), (12, 7.3)]],
    "shield": [
        [
            (12, 2),
            (20, 5),
            (20, 12),
            (18, 17),
            (12, 21),
            (6, 17),
            (4, 12),
            (4, 5),
            (12, 2),
        ]
    ],
    "search": [[(15, 15), (21, 21)]],
}


def draw_symbol(painter, kind, color):
    pen = QPen(QColor(color), 1.65, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
    painter.setPen(pen)
    painter.setBrush(Qt.NoBrush)

    def rect(x, y, w, h, r=2):
        painter.drawRoundedRect(QRectF(x, y, w, h), r, r)

    if kind == "grid":
        for x, y in [(3, 3), (13, 3), (3, 13), (13, 13)]:
            rect(x, y, 7, 7, 1.4)
    elif kind == "cpu":
        rect(5, 5, 14, 14)
        rect(9, 9, 6, 6, 1)
    elif kind == "server":
        rect(3, 3, 18, 8)
        rect(3, 13, 18, 8)
    elif kind == "disk":
        rect(3, 13, 18, 6)
    elif kind in ("time", "info"):
        painter.drawEllipse(QRectF(3, 3, 18, 18))
    elif kind == "refresh":
        painter.drawArc(QRectF(4, 4, 16, 16), 24 * 16, 144 * 16)
        painter.drawArc(QRectF(4, 4, 16, 16), 204 * 16, 144 * 16)
    elif kind == "settings":
        for x, y in [(10, 6), (16, 12), (8, 18)]:
            painter.drawEllipse(QPointF(x, y), 2, 2)
    elif kind == "more":
        for x in (4, 12, 20):
            painter.drawEllipse(QPointF(x, 12), 1.2, 1.2)
    elif kind == "search":
        painter.drawEllipse(QRectF(3, 3, 13, 13))
    for line in LINES.get(kind, []):
        path = QPainterPath(QPointF(*line[0]))
        for point in line[1:]:
            path.lineTo(QPointF(*point))
        painter.drawPath(path)


def icon(kind, color=SUB, size=20, tile=None):
    pix = QPixmap(size * 2, size * 2)
    pix.fill(Qt.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.Antialiasing)
    p.scale(size * 2 / 24, size * 2 / 24)
    if tile:
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(tile))
        p.drawRoundedRect(QRectF(0, 0, 24, 24), 6.5, 6.5)
        p.translate(3.2, 3.2)
        p.scale(0.73, 0.73)
    draw_symbol(p, kind, color)
    p.end()
    pix.setDevicePixelRatio(2)
    return QIcon(pix)


def text(value, px=13, color=TEXT, weight=400, mono=False):
    label = QLabel(str(value))
    label.setTextFormat(Qt.PlainText)
    family = "Consolas" if mono else "Segoe UI"
    label.setStyleSheet(
        f"background: transparent; color:{color};font-family:'{family}';font-size:{px}px;font-weight:{weight};border:0;"
    )
    label.setMinimumWidth(0)
    return label


def button(title, kind=None, mode="normal"):
    b = QPushButton(title)
    b.setProperty("kind", mode)
    b.setCursor(Qt.PointingHandCursor)
    if kind:
        b.setIcon(icon(kind, "#382050" if mode == "primary" else SUB, 16))
        b.setIconSize(QSize(16, 16))
    b.setMinimumHeight(34)
    return b


def card():
    widget = QFrame()
    widget.setObjectName("card")
    box = QVBoxLayout(widget)
    box.setContentsMargins(18, 15, 18, 15)
    box.setSpacing(6)
    return widget, box


def row(spacing=8):
    layout = QHBoxLayout()
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(spacing)
    return layout


class Gauge(QWidget):
    def __init__(self, value, color):
        super().__init__()
        self.value = value
        self.color = color
        self.setFixedHeight(6)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("#2b3544"))
        w = self.width()
        p.drawRoundedRect(QRectF(0, 1, w, 4), 2, 2)
        if self.value is not None and self.value > 0:
            p.setBrush(QColor(self.color))
            p.drawRoundedRect(
                QRectF(0, 1, max(2, w * min(100, self.value) / 100), 4), 2, 2
            )


def percent(n, total):
    if n is None or not total:
        return None
    return max(0.0, min(100.0, 100 * n / total))


class PollStrip(QWidget):
    """Rolling 24 hours, summarized in 15-minute intervals."""

    colors = {"empty": "#2a3444", "ok": "#50c7a6", "down": RED, "error": GOLD}

    def __init__(self, history, end):
        super().__init__()
        self.setMouseTracking(True)
        self.setFixedHeight(19)
        self.start = end - 86400
        self.bins = [[] for _ in range(96)]
        for sample in history:
            i = int((sample["time"] - self.start) // 900)
            if self.start <= sample["time"] <= end:
                self.bins[min(i, 95)].append(sample)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setPen(Qt.NoPen)
        step = self.width() / 96
        for i, bucket in enumerate(self.bins):
            states = {s["state"] for s in bucket}
            status = next((k for k in ("down", "error", "ok") if k in states), "empty")
            painter.setBrush(QColor(self.colors[status]))
            painter.drawRoundedRect(
                QRectF(i * step, 1, max(1, step - 2.2), 16), 1.6, 1.6
            )

    def mouseMoveEvent(self, event):
        i = min(95, max(0, int(event.position().x() * 96 / self.width())))
        bucket = self.bins[i]
        start = datetime.fromtimestamp(self.start + i * 900).strftime("%d.%m %H:%M")
        if bucket:
            failures = sum(s["state"] != "ok" for s in bucket)
            label = f"Проверок: {len(bucket)}   ·   С ошибкой: {failures}"
        else:
            label = "Проверок нет"
        QToolTip.showText(
            event.globalPosition().toPoint(), f"{start}   ·   {label}", self
        )


def used_pct(metrics, kind):
    if kind == "cpu":
        return metrics.get("cpu")
    if kind == "disk":
        return percent(metrics.get("used"), metrics.get("disk"))
    if metrics.get("free") is None or not metrics.get("ram"):
        return None
    return percent(metrics["ram"] - metrics["free"], metrics["ram"])


class Chart(QWidget):
    """Timestamp-positioned observations. A failed poll breaks both series."""

    def __init__(self, history, hours, end, cadence):
        super().__init__()
        self.setMouseTracking(True)
        self.setMinimumHeight(126)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.end = end
        self.start = end - hours * 3600
        self.cadence = cadence
        self.samples = [s for s in history if self.start <= s["time"] <= self.end]
        self.hover = None

    def mouseMoveEvent(self, e):
        self.hover = e.position().x()
        self.update()

    def leaveEvent(self, e):
        self.hover = None
        self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        x0 = 38
        x1 = self.width() - 9
        y0 = 11
        y1 = self.height() - 23
        if x1 <= x0 or y1 <= y0:
            return

        def x(t):
            return x0 + (x1 - x0) * (t - self.start) / (self.end - self.start)

        def y(v):
            return y1 - max(0, min(100, v)) * (y1 - y0) / 100

        f = QFont("Consolas")
        f.setPixelSize(10)
        p.setFont(f)
        for v in (0, 25, 50, 75, 100):
            yy = y(v)
            p.setPen(QPen(QColor("#303c4d"), 0.7, Qt.DashLine))
            p.drawLine(QPointF(x0, yy), QPointF(x1, yy))
            p.setPen(QColor(DIM))
            p.drawText(
                QRectF(0, yy - 8, 32, 16), Qt.AlignRight | Qt.AlignVCenter, f"{v}%"
            )
        for i in range(5):
            xx = x0 + i * (x1 - x0) / 4
            caption = datetime.fromtimestamp(
                self.start + i * (self.end - self.start) / 4
            ).strftime("%H:%M")
            p.setPen(QColor(DIM))
            p.drawText(
                QRectF(max(0, min(self.width() - 42, xx - 21)), y1 + 5, 42, 16),
                Qt.AlignCenter,
                caption,
            )
        for key, color in (("ram", BLUE), ("cpu", MINT)):
            groups = []
            current = []
            for sample in self.samples:
                value = used_pct(sample.get("metrics") or {}, key)
                if value is None or sample["state"] != "ok":
                    if current:
                        groups.append(current)
                    current = []
                    continue
                if current and sample["time"] - current[-1][0] > max(
                    self.cadence * 2.7, 180
                ):
                    groups.append(current)
                    current = []
                current.append((sample["time"], value))
            if current:
                groups.append(current)
            for group in groups:
                path = QPainterPath(QPointF(x(group[0][0]), y(group[0][1])))
                for ts, value in group[1:]:
                    path.lineTo(x(ts), y(value))
                fill = QPainterPath(path)
                fill.lineTo(x(group[-1][0]), y1)
                fill.lineTo(x(group[0][0]), y1)
                fill.closeSubpath()
                grad = QLinearGradient(0, y0, 0, y1)
                c = QColor(color)
                c.setAlpha(43)
                grad.setColorAt(0, c)
                c.setAlpha(1)
                grad.setColorAt(1, c)
                p.fillPath(fill, grad)
                p.setPen(
                    QPen(QColor(color), 2, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
                )
                p.setBrush(Qt.NoBrush)
                p.drawPath(path)
                if len(group) == 1:
                    p.drawEllipse(QPointF(x(group[0][0]), y(group[0][1])), 2, 2)
        if not any(s.get("state") == "ok" for s in self.samples):
            p.setPen(QColor(SUB))
            p.drawText(
                QRectF(x0, y0, x1 - x0, y1 - y0),
                Qt.AlignCenter,
                "За этот период данных нет",
            )
        if self.hover is not None and self.samples:
            s = min(self.samples, key=lambda a: abs(self.hover - x(a["time"])))
            xx = x(s["time"])
            p.setPen(QPen(QColor(SUB), 1, Qt.DotLine))
            p.drawLine(QPointF(xx, y0), QPointF(xx, y1))
            msg = datetime.fromtimestamp(s["time"]).strftime("%H:%M:%S")
            for k, label in [("cpu", "CPU"), ("ram", "RAM")]:
                val = used_pct(s.get("metrics") or {}, k)
                if val is not None:
                    msg += f"    {label} {val:.0f}%"
            width = p.fontMetrics().horizontalAdvance(msg) + 20
            tooltip = QRectF(max(x0, min(x1 - width, xx + 9)), y0 + 2, width, 25)
            p.setPen(QColor(LINE))
            p.setBrush(QColor("#222e40"))
            p.drawRoundedRect(tooltip, 5, 5)
            p.setPen(QColor(TEXT))
            p.drawText(tooltip, Qt.AlignCenter, msg)
