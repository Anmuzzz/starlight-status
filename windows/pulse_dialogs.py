"""Connection settings and remote file browser for Pulse."""

import os
import posixpath
from datetime import datetime
from pathlib import Path
from stat import filemode

from PySide6.QtCore import QObject, QPointF, QRectF, QRunnable, QSize, Qt, QThreadPool, Signal, Slot
from PySide6.QtGui import QColor, QFont, QIcon, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (
    QAbstractItemView, QCheckBox, QDialog, QFileDialog, QFrame, QGridLayout,
    QHBoxLayout, QHeaderView, QInputDialog, QLabel, QLineEdit, QMessageBox,
    QProgressBar, QPushButton, QSpinBox, QTreeWidget, QTreeWidgetItem,
    QVBoxLayout, QWidget,
)


STYLE = """
QDialog { background: #0c111b; color: #e6edf6; }
QLabel, QCheckBox { color: #dde6f1; background: transparent; font-size: 13px; }
QLabel[role="heading"] { font-size: 25px; font-weight: 650; color: #eef4fa; }
QLabel[role="caption"] { color: #8d9db3; font-size: 12px; }
QLabel[role="field"] { color: #becadb; font-size: 12px; font-weight: 600; }
QLabel[role="status"] { color: #99adbf; font-size: 12px; }
QLabel[role="error"] { color: #ffa8a9; font-size: 12px; }
QLabel[role="fingerprint"] {
    font-family: Consolas, monospace; font-size: 13px; color: #88edcd;
    background: #102b2c; padding: 10px; border-radius: 6px;
}
QFrame[role="panel"] { border: 1px solid #50445b; border-radius: 12px; background: #151d2b; }
QLineEdit, QSpinBox {
    min-height: 36px; border: 1px solid #50445b; background: #101723;
    color: #edf4ff; padding: 0px 10px; border-radius: 7px; selection-background-color: #256d60;
}
QLineEdit:focus, QSpinBox:focus { border: 1px solid #63e3bd; }
QPushButton {
    min-height: 33px; border: 1px solid #50445b; background: #1c2736;
    border-radius: 7px; color: #d8e5f1; padding: 0px 12px; font-size: 13px;
}
QPushButton:hover { background: #28374a; border-color: #4a5b71; }
QPushButton:focus { border-color: #65dec0; }
QPushButton[role="primary"] { background: #63e3bd; color: #0a211d; border-color: #63e3bd; font-weight: bold; }
QPushButton[role="primary"]:hover { background: #82efce; }
QPushButton:disabled { background: #191f29; color: #728094; border-color: #28303b; }
QTreeWidget { background: #211b2a; border: 1px solid #50445b; border-radius: 8px; color: #dce5ef; outline: 0; }
QTreeWidget::item { min-height: 35px; padding: 1px 5px; }
QTreeWidget::item:hover { background: #1a2838; }
QTreeWidget::item:selected { background: #20403e; color: #e4fff5; }
QHeaderView::section { color: #a7b6c8; background: #192332; padding: 10px 6px; border: 0; border-bottom: 1px solid #2b3747; }
QProgressBar { background: #1c2938; border: 0; border-radius: 2px; min-height: 3px; max-height: 3px; }
QProgressBar::chunk { background: #63e3bd; }
QCheckBox { spacing: 8px; }
QMessageBox, QInputDialog { background: #151d2b; }
"""

def icon(name, color="#8fb4c5", size=18):
    """Draw compact line icons at twice the requested resolution."""
    pixmap = QPixmap(size * 2, size * 2)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.scale(size * 2 / 24, size * 2 / 24)
    pen = QPen(QColor(color), 1.65, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
    painter.setPen(pen)
    def line(*points):
        for a, b in zip(points, points[1:]):
            painter.drawLine(QPointF(*a), QPointF(*b))
    if name == "server":
        for y in (4, 13):
            painter.drawRoundedRect(QRectF(3, y, 18, 7), 1.6, 1.6)
            line((6, y + 3.5), (7.5, y + 3.5))
            line((15, y + 3.5), (18, y + 3.5))
    elif name == "dir":
        line((3, 7), (3, 5), (9, 5), (12, 8), (20, 8), (20, 19), (3, 19), (3, 7))
    elif name == "up":
        line((5, 12), (12, 5), (19, 12))
        line((12, 5), (12, 19))
    elif name == "refresh":
        painter.drawArc(QRectF(4, 4, 16, 16), 65*16, 290*16)
        line((15, 2), (19, 6), (14, 8))
    elif name == "link":
        line((8, 8), (6, 8), (3, 12), (7, 16), (11, 12))
        line((16, 16), (18, 16), (21, 12), (17, 8), (13, 12))
    else:
        line((5, 3), (14, 3), (19, 8), (19, 21), (5, 21), (5, 3))
        line((14, 3), (14, 8), (19, 8))
    painter.end()
    pixmap.setDevicePixelRatio(2)
    return QIcon(pixmap)


def label(text="", role="caption"):
    widget = QLabel(text)
    widget.setTextFormat(Qt.TextFormat.PlainText)
    widget.setProperty("role", role)
    return widget


def button(text, action, primary=False):
    widget = QPushButton(text)
    widget.setAutoDefault(False)
    if primary:
        widget.setProperty("role", "primary")
    widget.clicked.connect(action)
    return widget


def prompt(parent, title, message, accept, destructive=False):
    box = QMessageBox(parent)
    box.setWindowTitle(title)
    box.setTextFormat(Qt.TextFormat.PlainText)
    box.setText(message)
    ok = box.addButton(accept, QMessageBox.ButtonRole.AcceptRole)
    cancel = box.addButton("Отмена", QMessageBox.ButtonRole.RejectRole)
    box.setDefaultButton(cancel if destructive else ok)
    box.setEscapeButton(cancel)
    box.exec()
    return box.clickedButton() is ok


class JobSignals(QObject):
    complete = Signal(object)
    failed = Signal(str)


class Job(QRunnable):
    def __init__(self, func):
        super().__init__()
        self.func = func
        self.signals = JobSignals()

    def run(self):
        try:
            result = self.func()
        except Exception as exc:
            self.signals.failed.emit(str(exc) or type(exc).__name__)
        else:
            self.signals.complete.emit(result)


class NetworkDialog(QDialog):
    """Run one network operation at a time; deliver results on the UI thread."""
    def __init__(self, parent):
        super().__init__(parent)
        self.setStyleSheet(STYLE)
        self.job = None
        self.finished_callback = None
        self.writing = False
        self.content = QVBoxLayout(self)
        self.content.setContentsMargins(26, 24, 26, 20)
        self.content.setSpacing(14)
        self.status = label("", "status")
        self.status.setWordWrap(True)
        self.progress = QProgressBar()
        self.progress.setRange(0, 0)
        self.progress.setTextVisible(False)
        self.progress.hide()

    def header(self, title, subtitle, glyph):
        header = QHBoxLayout()
        header.setSpacing(14)
        tile = QLabel()
        tile.setFixedSize(46, 46)
        tile.setAlignment(Qt.AlignmentFlag.AlignCenter)
        tile.setStyleSheet("background: #163831; border: 1px solid #245046; border-radius: 10px;")
        tile.setPixmap(icon(glyph, "#73e8c6", 24).pixmap(QSize(24, 24)))
        header.addWidget(tile)
        text = QVBoxLayout()
        text.setSpacing(1)
        text.addWidget(label(title, "heading"))
        text.addWidget(label(subtitle))
        header.addLayout(text, 1)
        self.content.addLayout(header)

    def message(self, text, error=False):
        self.status.setProperty("role", "error" if error else "status")
        self.status.style().unpolish(self.status)
        self.status.style().polish(self.status)
        self.status.setText(text)

    def run_job(self, text, func, callback, writing=False):
        if self.job is not None:
            return
        self.message(text)
        self.writing = writing
        self.finished_callback = callback
        self.job = Job(func)
        self.job.signals.complete.connect(self.on_result, Qt.ConnectionType.QueuedConnection)
        self.job.signals.failed.connect(self.on_failure, Qt.ConnectionType.QueuedConnection)
        self.busy_changed(True)
        self.progress.show()
        QThreadPool.globalInstance().start(self.job)

    def finish_job(self):
        callback = self.finished_callback
        self.finished_callback = self.job = None
        self.writing = False
        self.progress.hide()
        self.busy_changed(False)
        return callback

    @Slot(object)
    def on_result(self, value):
        callback = self.finish_job()
        if self.isVisible() and callback is not None:
            callback(value)

    @Slot(str)
    def on_failure(self, error):
        self.finish_job()
        if self.isVisible():
            self.message(error, True)

    def reject(self):
        if self.writing:
            self.message("Дождитесь завершения операции.")
        else:
            super().reject()


class ConnectionDialog(NetworkDialog):
    def __init__(self, parent, engine, server=None):
        super().__init__(parent)
        self.engine = engine
        self.server = server or {}
        self.server_id = None
        title = "Настройки подключения" if server else "Добавить сервер"
        self.setWindowTitle(title + " · Starlight Status")
        self.setMinimumWidth(440)
        self.resize(490, 540)
        self.header(title, "Linux  /  SSH", "server")
        self.form = QFrame()
        self.form.setProperty("role", "panel")
        grid = QGridLayout(self.form)
        grid.setContentsMargins(18, 16, 18, 18)
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(7)
        self.name = QLineEdit(self.server.get("name", ""))
        self.host = QLineEdit(self.server.get("host", ""))
        self.port = QSpinBox()
        self.port.setRange(1, 65535)
        self.port.setValue(int(self.server.get("port", 22)))
        self.user = QLineEdit(self.server.get("user", ""))
        self.password = QLineEdit()
        self.password.setEchoMode(QLineEdit.EchoMode.Password)
        self.name.setPlaceholderText("Например, основной сервер")
        self.host.setPlaceholderText("server.example.org")
        self.user.setPlaceholderText("monitor")
        self.password.setPlaceholderText("Сохранённый пароль" if server else "Введите пароль")
        def place(text, widget, row, col=0, span=2):
            grid.addWidget(label(text, "field"), row, col, 1, span)
            grid.addWidget(widget, row+1, col, 1, span)
        place("Название", self.name, 0)
        place("IP-адрес или имя хоста", self.host, 2, 0, 1)
        place("Порт", self.port, 2, 1, 1)
        place("Пользователь SSH", self.user, 4)
        place("Пароль SSH", self.password, 6)
        grid.setColumnStretch(0, 3)
        grid.setColumnStretch(1, 1)
        reveal = QCheckBox("Показать пароль")
        reveal.toggled.connect(lambda checked: self.password.setEchoMode(
            QLineEdit.EchoMode.Normal if checked else QLineEdit.EchoMode.Password))
        grid.addWidget(reveal, 8, 0, 1, 2)
        self.content.addWidget(self.form)
        self.trust = QFrame()
        self.trust.setProperty("role", "panel")
        box = QVBoxLayout(self.trust)
        box.setContentsMargins(14, 12, 14, 12)
        box.addWidget(label("Ключ сервера", "field"))
        self.fingerprint = label("", "fingerprint")
        self.fingerprint.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.fingerprint.setWordWrap(True)
        box.addWidget(self.fingerprint)
        hint = label("Сверьте отпечаток ключа с администратором перед подключением.")
        hint.setWordWrap(True)
        box.addWidget(hint)
        self.content.addWidget(self.trust)
        self.trust.hide()
        self.content.addWidget(self.progress)
        self.content.addWidget(self.status)
        self.content.addStretch()
        actions = QHBoxLayout()
        actions.addStretch()
        actions.addWidget(button("Отмена", self.reject))
        self.submit = button("Подключить" if not server else "Сохранить", self.begin, True)
        actions.addWidget(self.submit)
        self.content.addLayout(actions)
        self.confirmed_pin = None
        self.values = None
        self.password.returnPressed.connect(self.begin)

    def busy_changed(self, busy):
        self.form.setEnabled(not busy and self.confirmed_pin is None)
        self.submit.setEnabled(not busy)

    def begin(self):
        if self.job:
            return
        if self.confirmed_pin is not None:
            self.authenticate(self.confirmed_pin)
            return
        name, host, user = (field.text().strip() for field in (self.name, self.host, self.user))
        port = self.port.value()
        password = self.password.text()
        same_endpoint = host == self.server.get("host") and port == self.server.get("port")
        if not host or any(char.isspace() for char in host) or "://" in host or "/" in host:
            self.message("Введите IP-адрес или имя хоста.", True)
            self.host.setFocus()
            return
        if not user:
            self.message("Введите имя пользователя SSH.", True)
            self.user.setFocus()
            return
        if not password and not (same_endpoint and self.server.get("user") == user):
            self.message("Введите пароль для этого подключения.", True)
            self.password.setFocus()
            return
        self.values = (name or host, host, port, user, password)
        if same_endpoint and self.server.get("pin"):
            self.authenticate(self.server["pin"])
            return
        self.run_job("Получение ключа SSH…", lambda: self.engine.fingerprint(host, port), self.display_pin)

    def display_pin(self, pin):
        self.confirmed_pin = pin
        self.fingerprint.setText(pin)
        self.trust.show()
        self.form.setEnabled(False)
        self.message("")
        self.submit.setText("Доверять и подключить")
        self.adjustSize()

    def authenticate(self, pin):
        name, host, port, user, password = self.values
        server_id = self.server.get("id")
        def save():
            self.engine.verify(host, port, user, password, pin, id=server_id)
            return self.engine.save(name, host, port, user, password, pin, id=server_id)
        self.run_job("Проверка SSH-подключения…", save, self.saved, writing=True)

    @Slot(str)
    def on_failure(self, error):
        self.confirmed_pin = None
        self.values = None
        self.trust.hide()
        self.submit.setText("Сохранить" if self.server else "Подключить")
        super().on_failure(error)

    def saved(self, server_id):
        self.server_id = server_id
        self.accept()


def edit_connection(parent, engine, server=None):
    dialog = ConnectionDialog(parent, engine, server)
    dialog.exec()
    return dialog.server_id


def human_size(value):
    value = float(value)
    for unit in ("Б", "КиБ", "МиБ", "ГиБ"):
        if value < 1024:
            return (f"{value:.0f}" if unit == "Б" else f"{value:.1f}".replace(".", ",")) + " " + unit
        value /= 1024
    return f"{value:.1f}".replace(".", ",") + " ТиБ"


def choose_name(parent, title, initial=""):
    dialog = QInputDialog(parent)
    dialog.setWindowTitle(title)
    dialog.setLabelText("Имя на сервере")
    dialog.setOkButtonText("Сохранить")
    dialog.setCancelButtonText("Отмена")
    dialog.setTextValue(initial)
    dialog.resize(380, dialog.sizeHint().height())
    return dialog.textValue() if dialog.exec() == QDialog.DialogCode.Accepted else ""


class FileDialog(NetworkDialog):
    def __init__(self, parent, engine, server):
        super().__init__(parent)
        self.engine = engine
        self.server = server
        self.server_id = server["id"]
        self.directory = None
        self.setWindowTitle(f"Файлы · {server['name']}")
        self.resize(880, 610)
        self.setMinimumSize(640, 430)
        self.header("Файлы сервера", f"{server['name']}   ·   {server['user']}@{server['host']}   ·   SFTP", "dir")
        nav = QHBoxLayout()
        nav.setSpacing(8)
        self.up = button("", self.parent_directory)
        self.up.setIcon(icon("up"))
        self.up.setToolTip("На уровень выше")
        self.up.setAccessibleName("На уровень выше")
        nav.addWidget(self.up)
        self.path_box = QLineEdit(".")
        self.path_box.setAccessibleName("Путь к папке на сервере")
        self.path_box.setToolTip("Укажите путь и нажмите Enter")
        self.path_box.returnPressed.connect(self.enter_path)
        nav.addWidget(self.path_box, 1)
        self.refresh = button("", self.reload)
        self.refresh.setIcon(icon("refresh"))
        self.refresh.setToolTip("Обновить папку")
        self.refresh.setAccessibleName("Обновить папку")
        nav.addWidget(self.refresh)
        self.content.addLayout(nav)
        tools = QHBoxLayout()
        tools.setSpacing(7)
        self.new_folder = button("Новая папка", self.create_directory)
        self.upload_button = button("Загрузить", self.upload_file, True)
        self.download_button = button("Скачать", self.download_file)
        for widget in (self.upload_button, self.download_button, self.new_folder):
            tools.addWidget(widget)
        tools.addStretch()
        self.filter = QLineEdit()
        self.filter.setPlaceholderText("Поиск по имени")
        self.filter.setClearButtonEnabled(True)
        self.filter.setMaximumWidth(195)
        self.filter.textChanged.connect(self.filter_entries)
        tools.addWidget(self.filter)
        self.content.addLayout(tools)
        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(["Имя", "Размер", "Изменён", "Права"])
        self.tree.setRootIsDecorated(False)
        self.tree.setUniformRowHeights(True)
        self.tree.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.tree.setTextElideMode(Qt.TextElideMode.ElideMiddle)
        self.tree.header().setStretchLastSection(False)
        self.tree.header().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        for col, width in ((1, 84), (2, 134), (3, 104)):
            self.tree.header().resizeSection(col, width)
        self.tree.setIconSize(QSize(18, 18))
        self.tree.itemDoubleClicked.connect(self.open_entry)
        self.tree.itemSelectionChanged.connect(self.sync_actions)
        self.content.addWidget(self.tree, 1)
        footer = QHBoxLayout()
        self.count = label("Подключение…")
        footer.addWidget(self.count, 1)
        self.rename_button = button("Переименовать", self.rename_entry)
        self.delete_button = button("Удалить", self.delete_entry)
        footer.addWidget(self.rename_button)
        footer.addWidget(self.delete_button)
        self.content.addLayout(footer)
        self.content.addWidget(self.progress)
        self.content.addWidget(self.status)
        self.icons = {kind: icon(kind, tint) for kind, tint in (
            ("file", "#9aaec3"), ("dir", "#74dbc0"), ("link", "#b2a1dd"), ("other", "#8393a9"))}
        self.sync_actions()

    def showEvent(self, event):
        super().showEvent(event)
        if self.directory is None and self.job is None:
            self.load(".")

    def busy_changed(self, busy):
        self.path_box.setEnabled(not busy)
        self.refresh.setEnabled(not busy)
        self.sync_actions()

    def selected(self):
        item = self.tree.currentItem()
        if item is not None and item.isSelected() and not item.isHidden():
            return item.data(0, Qt.ItemDataRole.UserRole)
        return None

    def sync_actions(self):
        ready = self.job is None and self.directory is not None
        entry = self.selected()
        self.up.setEnabled(ready and self.directory != "/")
        self.new_folder.setEnabled(ready)
        self.upload_button.setEnabled(ready)
        self.download_button.setEnabled(bool(ready and entry and entry["type"] == "file"))
        self.rename_button.setEnabled(bool(ready and entry))
        self.delete_button.setEnabled(bool(ready and entry))

    def load(self, path, notice=""):
        def loaded(result):
            base, entries = result
            self.directory = base
            self.path_box.setText(base)
            self.tree.clear()
            self.filter.clear()
            items = []
            for entry in sorted(entries, key=lambda e: (e["type"] != "dir", e["name"].casefold())):
                etype = entry["type"]
                try:
                    stamp = datetime.fromtimestamp(entry["mtime"]).strftime("%d.%m.%Y %H:%M")
                except (ValueError, TypeError, OSError, OverflowError):
                    stamp = "—"
                perm = entry.get("mode") or "—"
                perm = filemode(perm) if isinstance(perm, int) else perm
                item = QTreeWidgetItem([
                    entry["name"], human_size(entry["size"]) if etype == "file" else "—", stamp, perm,
                ])
                item.setData(0, Qt.ItemDataRole.UserRole, entry)
                item.setIcon(0, self.icons.get(etype, self.icons["other"]))
                item.setToolTip(0, entry["name"])
                item.setFont(3, QFont("Consolas", 9))
                items.append(item)
            self.tree.addTopLevelItems(items)
            self.filter_entries("")
            self.message(notice)
            self.sync_actions()
        self.run_job("Чтение каталога…", lambda: self.engine.listdir(self.server_id, path), loaded)

    def enter_path(self):
        if self.job:
            return
        raw = self.path_box.text()
        if raw:
            path = raw if raw.startswith("/") else posixpath.join(self.directory or ".", raw)
            self.path_box.setText(self.directory or ".")
            self.load(path)

    def reload(self):
        self.load(self.directory or ".")

    def parent_directory(self):
        if self.directory:
            self.load(posixpath.dirname(self.directory) or "/")

    def filter_entries(self, text):
        needle = text.casefold()
        visible = 0
        for index in range(self.tree.topLevelItemCount()):
            item = self.tree.topLevelItem(index)
            match = needle in item.text(0).casefold()
            item.setHidden(not match)
            visible += int(match)
        total = self.tree.topLevelItemCount()
        if self.directory is not None:
            self.count.setText(f"Найдено {visible} из {total}" if needle else f"Объектов в папке   {total}")
        self.sync_actions()

    def open_entry(self, item, _column):
        if self.job is None:
            entry = item.data(0, Qt.ItemDataRole.UserRole)
            if entry["type"] == "dir":
                self.load(posixpath.join(self.directory, entry["name"]))
            elif entry["type"] == "file":
                self.download_file()

    def run_change(self, text, func, notice):
        self.run_job(text, func, lambda _: self.load(self.directory, notice), writing=True)

    def new_path(self, name):
        if not name:
            return None
        if name in {".", ".."} or "/" in name or "\x00" in name:
            self.message("Введите имя без разделителей пути.", True)
            return None
        return posixpath.join(self.directory, name)

    def create_directory(self):
        new = self.new_path(choose_name(self, "Новая папка"))
        if new:
            self.run_change("Создание папки…", lambda: self.engine.mkdir(self.server_id, new), "Папка создана.")

    def upload_file(self):
        local, _ = QFileDialog.getOpenFileName(self, "Загрузить файл на сервер")
        if local:
            target = self.new_path(os.path.basename(local))
            if target:
                self.run_change("Передача файла на сервер…", lambda: self.engine.upload(self.server_id, local, target), "Файл загружен.")

    def download_file(self):
        entry = self.selected()
        if not entry or entry["type"] != "file":
            return
        source = posixpath.join(self.directory, entry["name"])
        # A remote filename must never resolve to a local path without the user's choice.
        local_name = "".join("_" if ch in '<>:"/\\|?*' or ord(ch) < 32 else ch for ch in entry["name"])
        local_name = local_name.rstrip(". ") or "file"
        suggested = str(Path.home() / local_name)
        local, _ = QFileDialog.getSaveFileName(
            self, "Скачать в новый файл", suggested, options=QFileDialog.Option.DontConfirmOverwrite)
        if local:
            if os.path.lexists(local):
                self.message("Имя занято. Выберите новый файл назначения.", True)
                return
            self.run_job("Скачивание файла…", lambda: self.engine.download(self.server_id, source, local),
                         lambda _: self.message("Файл сохранён в " + local), writing=True)

    def rename_entry(self):
        entry = self.selected()
        if entry:
            source = posixpath.join(self.directory, entry["name"])
            target = self.new_path(choose_name(self, "Переименовать", entry["name"]))
            if target and source != target:
                self.run_change("Переименование…", lambda: self.engine.rename_file(self.server_id, source, target),
                                "Имя изменено.")

    def delete_entry(self):
        entry = self.selected()
        if entry:
            path = posixpath.join(self.directory, entry["name"])
            if prompt(self, "Удалить с сервера?", path + "\n\nВосстановление через приложение невозможно.",
                      "Удалить", destructive=True):
                self.run_change("Удаление…", lambda: self.engine.remove(self.server_id, path), "Объект удалён.")
