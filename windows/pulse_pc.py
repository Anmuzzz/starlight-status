"""Starlight Status — настольный монитор Linux-серверов."""

import logging
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QSettings, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QActionGroup, QColor, QIcon
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMenu,
    QMessageBox,
    QScrollArea,
    QSizePolicy,
    QSystemTrayIcon,
    QVBoxLayout,
    QWidget,
)
from pulse_demo import example
from pulse_dialogs import FileDialog, edit_connection
from pulse_engine import Engine
from pulse_visual import (
    BG,
    BLUE,
    DIM,
    GOLD,
    MINT,
    RED,
    SUB,
    SURFACE,
    TEXT,
    VIOLET,
    Chart,
    Gauge,
    PollStrip,
    button,
    card,
    icon,
    row,
    text,
    used_pct,
)

STYLE = """
QMainWindow,QWidget#workspace {background:#17131f;}
QWidget {font-family:'Segoe UI';font-size:13px;color:#f1e8f7;}
QFrame#rail {background:#211b2a;border-right:1px solid #50445b;}
QWidget#hosts {background:#211b2a;}
QFrame#top {background:#211b2a;border-bottom:1px solid #50445b;}
QFrame#card {background:#211b2a;border:1px solid #50445b;border-radius:24px;}
QFrame#divider {background:#50445b;}
QPushButton, QToolButton {background:#30263b;border:1px solid #50445b;border-radius:18px;
padding:5px 12px;color:#f1e8f7;font-weight:550;}
QPushButton:hover,QToolButton:hover {background:#40334d;border-color:#516177;}
QPushButton:focus,QToolButton:focus {border:1px solid #dfbaff;}
QPushButton[kind="primary"] {background:#dfbaff;color:#382050;border:1px solid #dfbaff;}
QPushButton[kind="primary"]:hover {background:#efcaff;}
QPushButton[kind="nav"],QPushButton[kind="active"],QPushButton[kind="host"] {
text-align:left;background:transparent;border:1px solid transparent;padding:8px 11px;font-size:13px;}
QPushButton[kind="nav"]:hover,QPushButton[kind="host"]:hover {background:#1c2938;}
QPushButton[kind="active"] {background:#432d56;border-color:#604574;color:#efcaff;}
QPushButton[kind="currentHost"] {text-align:left;background:#1f2938;border:1px solid #304052;padding:8px 11px;}
QPushButton[kind="small"],QPushButton[kind="selected"] {font-size:12px;padding:3px 9px;border-radius:12px;background:transparent;border:0;color:#9daec2;}
QPushButton[kind="selected"] {background:#314054;color:#eef4fc;}
QPushButton:disabled {color:#718096;}
QDialog,QMessageBox,QInputDialog {background:#211b2a;}
QLineEdit,QComboBox,QSpinBox,QTreeWidget,QTableWidget,QPlainTextEdit {background:#1b1623;color:#f1e8f7;border:1px solid #50445b;border-radius:12px;padding:5px;selection-background-color:#604574;}
QMenu {background:#1b2533;border:1px solid #3a485a;padding:5px;}
QMenu::item {padding:7px 21px 7px 11px;border-radius:4px;}
QMenu::item:selected {background:#2b3c4d;}
QMenu::separator {height:1px;background:#364353;margin:4px 6px;}
QScrollArea {border:0;background:transparent;}
QScrollBar:vertical {background:transparent;width:7px;margin:0;}
QScrollBar::handle:vertical {background:#344356;min-height:26px;border-radius:3px;}
QScrollBar::add-line:vertical,QScrollBar::sub-line:vertical {height:0;}
QScrollBar::add-page:vertical,QScrollBar::sub-page:vertical {background:transparent;}
QToolTip {color:#f3f5f8;background:#233143;border:1px solid #49586b;padding:4px;}
"""

STATE = {
    "ok": ("В сети", MINT),
    "error": ("Ошибка SSH", GOLD),
    "down": ("Нет связи", RED),
    "pending": ("Ожидание", DIM),
}


def bytes_text(value):
    if value is None:
        return "—"
    for unit in ("Б", "КиБ", "МиБ", "ГиБ", "ТиБ", "ПиБ"):
        if abs(value) < 1024:
            return f"{value:.1f}".removesuffix(".0").replace(".", ",") + " " + unit
        value /= 1024
    return f"{value:.0f} ЭиБ"


def age_text(seconds):
    if seconds is None:
        return "—"
    days, hours = int(seconds) // 86400, int(seconds) // 3600 % 24
    return f"{days} д {hours} ч" if days else f"{hours} ч {int(seconds) // 60 % 60} мин"


def stamp(ts, fmt="%H:%M:%S"):
    return datetime.fromtimestamp(ts).strftime(fmt) if ts else "—"


def hline():
    line = QFrame()
    line.setObjectName("divider")
    line.setFixedHeight(1)
    return line


def tag(value, color, background):
    label = text(value, 11, color, 600)
    label.setStyleSheet(
        label.styleSheet()
        + f"background:{background};border-radius:12px;padding:3px 7px;"
    )
    label.setSizePolicy(QSizePolicy.Maximum, QSizePolicy.Fixed)
    return label


def symbol_widget(kind, color, size, tile=None):
    label = QLabel()
    label.setFixedSize(size, size)
    label.setPixmap(icon(kind, color, size, tile).pixmap(QSize(size, size)))
    return label


def shrink_label(value, px=13, color=TEXT):
    label = text(value, px, color)
    label.setToolTip(str(value))
    label.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
    return label


def clear(layout):
    while layout.count():
        item = layout.takeAt(0)
        if item.widget():
            item.widget().hide()
            item.widget().deleteLater()
        elif item.layout():
            clear(item.layout())


class Dashboard(QMainWindow):
    data_changed = Signal(str, str)

    def __init__(self, engine=None):
        super().__init__()
        self.engine = engine or Engine()
        self.preferences = QSettings("PulseMonitor", "PulsePC")
        self.interval = int(self.preferences.value("interval", 60))
        if self.interval not in (15, 30, 60, 300):
            self.interval = 60
        self.workers = ThreadPoolExecutor(max_workers=5, thread_name_prefix="monitor")
        self.inflight = set()
        self.hosts = []
        self.host_id = None
        self.demo, self.demo_history, self.demo_events = example(int(time.time()))
        self.page = "overview"
        self.hours = 1
        self.event_filter = "events"
        self.last_state = {}
        self.exiting = False
        self.ui_ready = False
        self.setWindowTitle("Starlight Status · Мониторинг серверов")
        self.setWindowIcon(QIcon(str(Path(__file__).with_name("pulse.ico"))))
        self.resize(1340, 880)
        self.setMinimumSize(900, 620)
        self.central = QWidget()
        self.central.setObjectName("workspace")
        self.setCentralWidget(self.central)
        shell = QHBoxLayout(self.central)
        shell.setContentsMargins(0, 0, 0, 0)
        shell.setSpacing(0)
        rail = QFrame()
        rail.setObjectName("rail")
        rail.setFixedWidth(217)
        shell.addWidget(rail)
        self.side = QVBoxLayout(rail)
        self.side.setContentsMargins(16, 23, 16, 16)
        self.side.setSpacing(6)
        main = QVBoxLayout()
        main.setContentsMargins(0, 0, 0, 0)
        main.setSpacing(0)
        shell.addLayout(main, 1)
        top = QFrame()
        top.setObjectName("top")
        top.setFixedHeight(59)
        main.addWidget(top)
        self.toolbar = QHBoxLayout(top)
        self.toolbar.setContentsMargins(27, 0, 26, 0)
        self.toolbar.setSpacing(12)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        main.addWidget(self.scroll, 1)
        self.tray = QSystemTrayIcon(self.windowIcon(), self)
        tray_menu = QMenu(self)
        tray_menu.addAction("Открыть Starlight Status", self.restore_window)
        tray_menu.addAction("Проверить серверы", self.poll_all)
        tray_menu.addSeparator()
        tray_menu.addAction("Выход", self.close)
        self.tray.setContextMenu(tray_menu)
        self.tray.setToolTip("Starlight Status · Мониторинг серверов")
        self.tray.activated.connect(
            lambda reason: (
                self.restore_window()
                if reason in (QSystemTrayIcon.Trigger, QSystemTrayIcon.DoubleClick)
                else None
            )
        )
        if QSystemTrayIcon.isSystemTrayAvailable():
            self.tray.show()
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.poll_all)
        self.timer.start(self.interval * 1000)
        self.clock = QTimer(self)
        self.clock.timeout.connect(self.update_clock)
        self.clock.start(1000)
        self.data_changed.connect(self.after_probe)
        self.reload()
        self.ui_ready = True
        QTimer.singleShot(500, self.poll_all)

    def restore_window(self):
        self.showNormal()
        self.raise_()
        self.activateWindow()

    def reload(self):
        self.hosts = self.engine.hosts()
        if self.host_id not in {h["id"] for h in self.hosts}:
            self.host_id = self.hosts[0]["id"] if self.hosts else None
        self.current = next(
            (h for h in self.hosts if h["id"] == self.host_id), self.demo
        )
        self.preview = self.host_id is None
        self.history = (
            self.demo_history if self.preview else self.engine.history(self.host_id)
        )
        self.events = (
            self.demo_events if self.preview else self.engine.events(self.host_id, 100)
        )
        self.render()

    def update_clock(self):
        self.clock_label.setText(datetime.now().strftime("%H:%M:%S"))

    def select(self, host_id):
        self.host_id = host_id
        self.page = "overview"
        self.reload()

    def switch(self, page):
        self.page = page
        self.scroll.verticalScrollBar().setValue(0)
        self.render()

    def nav(self, title, key, glyph):
        active = self.page == key
        action = button(title, mode="active" if active else "nav")
        action.setIcon(icon(glyph, MINT if active else DIM, 18))
        action.setIconSize(QSize(18, 18))
        action.setMinimumHeight(38)
        action.clicked.connect(
            lambda: self.switch(key) if key != "files" else self.open_files()
        )
        self.side.addWidget(action)

    def render(self):
        clear(self.side)
        clear(self.toolbar)
        brand = row(10)
        brand.addWidget(symbol_widget("activity", "#103229", 38, MINT))
        brand.addWidget(text("Starlight Status", 25, TEXT, 700))
        brand.addStretch()
        self.side.addLayout(brand)
        self.side.addSpacing(25)
        self.side.addWidget(text("МОНИТОРИНГ", 10, DIM, 650))
        self.nav("Обзор сервера", "overview", "grid")
        self.nav("Журнал событий", "events", "events")
        self.nav("Файловая система", "files", "files")
        self.side.addSpacing(18)
        self.side.addWidget(hline())
        self.side.addSpacing(13)
        heading = row()
        heading.addWidget(text("ПОДКЛЮЧЕНИЯ", 10, DIM, 650))
        heading.addStretch()
        heading.addWidget(text(str(len(self.hosts)), 11, DIM, 600, True))
        self.side.addLayout(heading)
        host_scroll = QScrollArea()
        host_scroll.setWidgetResizable(True)
        host_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        holder = QWidget()
        holder.setObjectName("hosts")
        host_list = QVBoxLayout(holder)
        host_list.setContentsMargins(0, 4, 0, 0)
        host_list.setSpacing(4)
        for h in self.hosts or [self.demo]:
            label = h["name"]
            b = button(
                label, mode="currentHost" if self.current["id"] == h["id"] else "host"
            )
            b.setText(b.fontMetrics().elidedText(label, Qt.ElideRight, 130))
            b.setToolTip(label + "  ·  " + h["host"])
            b.setIcon(
                icon(
                    "server",
                    MINT if (h.get("latest") or {}).get("state") == "ok" else DIM,
                    16,
                )
            )
            b.clicked.connect(
                lambda checked=False, k=h["id"]: self.select(None if k == "demo" else k)
            )
            host_list.addWidget(b)
        host_list.addStretch()
        host_scroll.setWidget(holder)
        self.side.addWidget(host_scroll, 1)
        self.side.addWidget(hline())
        self.side.addSpacing(6)
        settings = button(f"Опрос каждые {self.interval} с", "settings", "nav")
        settings.clicked.connect(lambda: self.poll_settings(settings))
        self.side.addWidget(settings)
        page_title = {
            "overview": "Обзор",
            "events": "Журнал событий",
            "files": "Файловая система",
        }[self.page]
        self.toolbar.addWidget(symbol_widget("server", DIM, 16))
        self.toolbar.addWidget(text("Серверы", 12, SUB))
        self.toolbar.addWidget(text("/", 13, DIM))
        self.toolbar.addWidget(text(page_title, 12, TEXT))
        self.toolbar.addStretch()
        self.clock_label = text("", 12, DIM, 500, True)
        self.toolbar.addWidget(self.clock_label)
        self.update_clock()
        add = button("Добавить сервер", "plus", "primary")
        add.clicked.connect(self.add)
        self.toolbar.addWidget(add)
        previous = self.scroll.verticalScrollBar().value()
        container = QWidget()
        container.setObjectName("workspace")
        self.content = QVBoxLayout(container)
        self.content.setContentsMargins(26, 24, 26, 22)
        self.content.setSpacing(16)
        self.header()
        if self.page == "overview":
            self.overview()
        elif self.page == "events":
            self.journal()
        else:
            self.files_preview()
        self.content.addStretch()
        self.scroll.setWidget(container)
        QTimer.singleShot(0, lambda: self.scroll.verticalScrollBar().setValue(previous))

    def header(self):
        h = self.current
        last = h.get("latest") or {}
        state = last.get("state", "pending")
        top = row(11)
        top.addWidget(symbol_widget("server", MINT, 49, "#213a3c"))
        titles = QVBoxLayout()
        titles.setSpacing(3)
        titles.addWidget(shrink_label(h["name"], 29, TEXT))
        title = titles.itemAt(0).widget()
        title.setStyleSheet(title.styleSheet() + "font-weight:680;")
        address = h["host"] if ":" not in h["host"] else "[" + h["host"] + "]"
        titles.addWidget(shrink_label(f"{h['user']}@{address}:{h['port']}", 13, DIM))
        top.addLayout(titles, 1)
        if self.preview:
            top.addWidget(tag("Демо-данные", GOLD, "#342e24"))
        else:
            chk = button(
                "Проверяется…" if self.host_id in self.inflight else "Проверить",
                "refresh",
            )
            chk.setEnabled(self.host_id not in self.inflight)
            chk.clicked.connect(lambda: self.enqueue(self.host_id, True))
            top.addWidget(chk)
            more = button("", "more")
            more.setAccessibleName("Действия с сервером")
            more.clicked.connect(lambda: self.host_menu(more))
            top.addWidget(more)
        self.content.addLayout(top)
        if state not in STATE:
            state = "pending"
        marks = row(12)
        marks.addWidget(
            tag(
                "●  " + STATE[state][0],
                STATE[state][1],
                {
                    "ok": "#1c3732",
                    "down": "#3f292e",
                    "error": "#3b3124",
                    "pending": "#293444",
                }[state],
            )
        )
        latency = last.get("ms")
        marks.addWidget(
            text("TCP  " + ("—" if latency is None else f"{latency} мс"), 12, SUB)
        )
        marks.addWidget(text("·", 12, DIM))
        marks.addWidget(text("Проверка  " + stamp(last.get("time")), 12, SUB))
        marks.addStretch()
        self.content.addLayout(marks)
        if last.get("error"):
            err = text(last["error"], 12, GOLD)
            err.setWordWrap(True)
            self.content.addWidget(err)
        if state != "ok" and (h.get("last_good") or {}).get("time"):
            self.content.addWidget(
                text(
                    "Последние доступные метрики за "
                    + stamp(h["last_good"]["time"], "%d.%m %H:%M:%S"),
                    12,
                    GOLD,
                )
            )

    def overview(self):
        h = self.current
        m = (h.get("last_good") or h.get("latest") or {}).get("metrics") or {}
        kpis = row(12)
        cards = [
            ("Процессор", "cpu", MINT, "#233c38", m.get("cpu"), "Нагрузка CPU"),
            (
                "Память",
                "ram",
                BLUE,
                "#27364d",
                used_pct(m, "ram"),
                "из " + bytes_text(m.get("ram")),
            ),
            (
                "Диск",
                "disk",
                VIOLET,
                "#322d45",
                used_pct(m, "disk"),
                "из " + bytes_text(m.get("disk")),
            ),
            ("Аптайм", "time", GOLD, "#3a3229", None, "С момента загрузки"),
        ]
        for label, glyph, color, tile, val, description in cards:
            w, box = card()
            box.setContentsMargins(14, 13, 14, 13)
            head = row(7)
            head.addWidget(symbol_widget(glyph, color, 25, tile))
            head.addWidget(text(label, 13, SUB, 550))
            head.addStretch()
            box.addLayout(head)
            display = (
                age_text(m.get("up"))
                if glyph == "time"
                else ("—" if val is None else f"{val:.0f}%")
            )
            box.addWidget(text(display, 25 if glyph == "time" else 30, TEXT, 650))
            if glyph == "time":
                detail = row(4)
                detail.addWidget(symbol_widget("time", GOLD, 12))
                detail.addWidget(text("С момента загрузки", 11, DIM))
                detail.addStretch()
                box.addLayout(detail)
            else:
                box.addWidget(Gauge(val, color))
                if glyph == "cpu":
                    description = f"{m.get('cores', '—')} логических CPU"
                elif glyph == "ram" and m.get("ram") and m.get("free") is not None:
                    description = bytes_text(m["ram"] - m["free"]) + " " + description
                elif glyph == "disk" and m.get("used") is not None:
                    description = bytes_text(m["used"]) + " " + description
                box.addWidget(text(description, 11, DIM))
            kpis.addWidget(w, 1)
        self.content.addLayout(kpis)
        w, box = card()
        box.setSpacing(8)
        head = row()
        head.addWidget(text("Загрузка ресурсов", 17, TEXT, 650))
        head.addStretch()
        for hours in (1, 6, 24):
            b = button(
                f"{hours} ч", mode="selected" if hours == self.hours else "small"
            )
            b.setMinimumHeight(25)
            b.clicked.connect(lambda checked=False, v=hours: self.set_range(v))
            head.addWidget(b)
        box.addLayout(head)
        legend = row(7)
        legend.addWidget(text("●", 11, MINT))
        legend.addWidget(text("CPU", 12, SUB))
        legend.addSpacing(8)
        legend.addWidget(text("●", 11, BLUE))
        legend.addWidget(text("RAM", 12, SUB))
        legend.addStretch()
        box.addLayout(legend)
        end = self.demo_history[-1]["time"] if self.preview else int(time.time())
        graph = Chart(self.history, self.hours, end, self.interval)
        graph.setFixedHeight(150)
        box.addWidget(graph)
        self.content.addWidget(w)
        w, box = card()
        box.setSpacing(4)
        hdr = row()
        hdr.addWidget(text("История доступности", 16, TEXT, 650))
        hdr.addStretch()
        hdr.addWidget(text("24 часа", 12, DIM))
        box.addLayout(hdr)
        box.addWidget(PollStrip(self.history, end))
        markers = row(7)
        markers.addWidget(text("Сутки назад", 11, DIM))
        markers.addStretch()
        for title, color in [
            ("Доступен", MINT),
            ("Ошибка SSH", GOLD),
            ("Нет связи", RED),
            ("Нет данных", "#62738a"),
        ]:
            markers.addWidget(text("●", 9, color))
            markers.addWidget(text(title, 11, SUB))
            markers.addSpacing(3)
        markers.addStretch()
        markers.addWidget(text("Сейчас", 11, DIM))
        box.addLayout(markers)
        self.content.addWidget(w)
        lower = row(12)
        syscard, box = card()
        box.addWidget(text("Характеристики", 17, TEXT, 650))
        box.addSpacing(1)
        for label, value in [
            ("Система", m.get("os")),
            ("Ядро", m.get("kernel")),
            ("Процессор", m.get("model")),
            ("Load average", m.get("load")),
            (
                "Сеть  ↓ / ↑",
                bytes_text(m.get("rx")) + "  /  " + bytes_text(m.get("tx")),
            ),
            (
                "Swap",
                (bytes_text(m["swap"] - m["sf"]) + " из " + bytes_text(m["swap"]))
                if m.get("swap") is not None and m.get("sf") is not None
                else "—",
            ),
        ]:
            line = row()
            line.addWidget(text(label, 12, DIM))
            line.addStretch()
            v = shrink_label(value or "—", 12, TEXT)
            v.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
            line.addWidget(v, 3)
            box.addLayout(line)
        box.addStretch()
        lower.addWidget(syscard, 1)
        activity, box = card()
        hdr = row()
        hdr.addWidget(text("События", 17, TEXT, 650))
        hdr.addStretch()
        all_events = button("Журнал  ›", mode="small")
        all_events.setMinimumHeight(23)
        all_events.clicked.connect(lambda: self.switch("events"))
        hdr.addWidget(all_events)
        box.addLayout(hdr)
        for event in self.events[:3]:
            line = row(8)
            code = event.get("state", "pending")
            line.addWidget(text("●", 10, STATE.get(code, STATE["pending"])[1]))
            line.addWidget(shrink_label(event["event"], 12), 1)
            line.addWidget(text(stamp(event["time"], "%H:%M"), 11, DIM, 400, True))
            box.addLayout(line)
        if not self.events:
            box.addWidget(text("Событий пока нет", 12, DIM))
        box.addStretch()
        box.addWidget(hline())
        uptime = h.get("availability")
        line = row()
        line.addWidget(text("Доступность TCP", 12, DIM))
        line.addStretch()
        line.addWidget(
            text(
                "—" if uptime is None else f"{uptime:.2f} %".replace(".", ","),
                13,
                MINT,
                600,
            )
        )
        box.addLayout(line)
        lower.addWidget(activity, 1)
        self.content.addLayout(lower)

    def set_range(self, hours):
        self.hours = hours
        self.render()

    def journal(self):
        w, box = card()
        hdr = row()
        hdr.addWidget(text("Журнал сервера", 18, TEXT, 650))
        hdr.addStretch()
        for key, title in [("events", "События"), ("all", "Все опросы")]:
            b = button(title, mode="selected" if self.event_filter == key else "small")
            b.clicked.connect(lambda checked=False, k=key: self.set_filter(k))
            hdr.addWidget(b)
        box.addLayout(hdr)
        records = (
            self.events if self.event_filter == "events" else self.history[::-1][:200]
        )
        box.addWidget(
            text(
                "Последние 100 событий"
                if self.event_filter == "events"
                else "Последние 200 проверок",
                12,
                DIM,
            )
        )
        box.addWidget(hline())
        if not records:
            box.addWidget(text("Записи появятся после опроса", 13, SUB))
        for s in records:
            line = row(10)
            line.addWidget(
                text(stamp(s["time"], "%d.%m  %H:%M:%S"), 12, DIM, 400, True)
            )
            state, color = STATE.get(s.get("state"), STATE["pending"])
            line.addWidget(text("●", 11, color))
            label = s.get("event") or state
            if s.get("error"):
                label += " · " + s["error"]
            v = text(label, 13)
            v.setWordWrap(True)
            line.addWidget(v, 1)
            line.addWidget(
                text("—" if s.get("ms") is None else str(s["ms"]) + " мс", 12, DIM)
            )
            box.addLayout(line)
        self.content.addWidget(w)

    def set_filter(self, key):
        self.event_filter = key
        self.render()

    def files_preview(self):
        w, box = card()
        box.addWidget(text("Файловая система", 20, TEXT, 650))
        box.addWidget(
            text("Добавьте сервер, чтобы открыть его каталоги через SFTP.", 14, SUB)
        )
        box.addSpacing(8)
        b = button("Подключить сервер", "plus")
        b.clicked.connect(self.add)
        box.addWidget(b, 0, Qt.AlignLeft)
        self.content.addWidget(w)

    def open_files(self):
        if self.preview:
            self.switch("files")
        else:
            FileDialog(self, self.engine, self.current).exec()

    def add(self):
        k = edit_connection(self, self.engine)
        if k:
            self.select(k)
            self.enqueue(k, True)

    def host_menu(self, anchor):
        menu = QMenu(self)
        menu.addAction("Переименовать…", self.rename)
        menu.addAction("Изменить подключение…", self.edit)
        menu.addSeparator()
        menu.addAction("Удалить сервер…", self.remove)
        menu.exec(anchor.mapToGlobal(anchor.rect().bottomLeft()))

    def rename(self):
        from PySide6.QtWidgets import QInputDialog

        value, ok = QInputDialog.getText(
            self, "Переименовать сервер", "Название", text=self.current["name"]
        )
        if ok and value.strip():
            self.engine.rename(self.host_id, value.strip())
            self.reload()

    def edit(self):
        k = edit_connection(self, self.engine, self.current)
        if k:
            self.select(k)
            self.enqueue(k, True)

    def remove(self):
        if (
            QMessageBox.question(
                self,
                "Удалить сервер",
                "Удалить подключение и локальную историю «"
                + self.current["name"]
                + "»?",
                QMessageBox.Yes | QMessageBox.Cancel,
                QMessageBox.Cancel,
            )
            == QMessageBox.Yes
        ):
            self.engine.delete(self.host_id)
            self.host_id = None
            self.page = "overview"
            self.reload()

    def poll_settings(self, anchor):
        menu = QMenu(self)
        group = QActionGroup(menu)
        for value in (15, 30, 60, 300):
            a = menu.addAction(f"Каждые {value} с")
            a.setCheckable(True)
            a.setChecked(self.interval == value)
            group.addAction(a)
            a.triggered.connect(lambda checked, v=value: self.set_interval(v))
        if self.tray.isVisible():
            menu.addSeparator()
            menu.addAction("Свернуть в область уведомлений", self.hide)
        menu.exec(anchor.mapToGlobal(anchor.rect().bottomLeft()))

    def set_interval(self, value):
        self.interval = value
        self.preferences.setValue("interval", value)
        self.timer.start(value * 1000)
        self.render()

    def poll_all(self):
        for h in self.hosts:
            self.enqueue(h["id"])

    def enqueue(self, k, immediate=False):
        if not k or k in self.inflight or self.exiting:
            return
        self.inflight.add(k)

        def run():
            msg = ""
            try:
                self.engine.probe(k)
            except Exception as exc:
                msg = str(exc)
                logging.exception("Probe failed")
            if not self.exiting:
                self.data_changed.emit(k, msg)

        self.workers.submit(run)
        if immediate:
            self.render()

    def after_probe(self, k, error):
        self.inflight.discard(k)
        if self.exiting:
            return
        self.reload()
        h = next((h for h in self.hosts if h["id"] == k), None)
        if not h:
            return
        latest = h.get("latest") or {}
        event = latest.get("event")
        if (
            self.tray.isVisible()
            and event
            and (latest.get("state") != "ok" or k in self.last_state)
        ):
            self.tray.showMessage(h["name"], event, QSystemTrayIcon.Information, 5000)
        self.last_state[k] = latest.get("state")
        if error:
            self.statusBar().showMessage(error, 12000)

    def closeEvent(self, event):
        self.exiting = True
        self.timer.stop()
        self.clock.stop()
        self.tray.hide()
        self.workers.shutdown(wait=False, cancel_futures=True)
        event.accept()


def main():
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    app.setApplicationName("Starlight Status")
    app.setStyleSheet(STYLE)
    from PySide6.QtGui import QPalette

    palette = app.palette()
    for role, color in [
        (QPalette.Window, BG),
        (QPalette.Base, "#211b2a"),
        (QPalette.WindowText, TEXT),
        (QPalette.Text, TEXT),
        (QPalette.ButtonText, TEXT),
        (QPalette.Button, SURFACE),
        (QPalette.Highlight, "#28574d"),
        (QPalette.HighlightedText, TEXT),
        (QPalette.AlternateBase, "#1b2432"),
    ]:
        palette.setColor(role, QColor(color))
    app.setPalette(palette)
    win = Dashboard()
    win.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
