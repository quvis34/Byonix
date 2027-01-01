#!/usr/bin/env python3
import sys, os, json, random, html
from pathlib import Path
from PyQt6.QtWidgets import (QApplication, QWidget, QLabel, QFrame, QVBoxLayout, QHBoxLayout,
    QStackedWidget, QScrollArea, QPushButton, QLineEdit, QComboBox, QCheckBox, QButtonGroup,
    QDialog, QSizePolicy, QColorDialog, QTableWidgetItem, QPlainTextEdit, QFileDialog, QGridLayout,
    QAbstractItemView)
from PyQt6.QtGui import (QIcon, QDesktopServices, QPixmap, QPainter, QPen, QPolygonF,
                         QFontMetrics, QFont, QColor)
from PyQt6.QtCore import Qt, QTimer, QProcess, QProcessEnvironment, QUrl, QSize, QPointF, QRectF
from PyQt6.QtNetwork import QLocalServer, QLocalSocket
import engine as e
import wineenv, byonix_log, i18n
import hub, session, connection, theme, provision, shortcuts
from monitor import Monitor
from stations import Stations, Favorites, _table

# A checkout keeps resources next to src. An installation keeps them next to main.py.
ASSETS = e.BASE / 'assets'
if not ASSETS.is_dir():
    ASSETS = e.BASE.parent / 'assets'
ICON = ASSETS / 'byonix_icon.png'
i18n.install()


def banner_pixmap(path, height=60):
    pix = QPixmap(str(path))
    if pix.isNull():
        return pix
    width = round(height * 8 / 3)
    return pix.scaled(width, height, Qt.AspectRatioMode.IgnoreAspectRatio,
                      Qt.TransformationMode.SmoothTransformation)


def label(text='', name='', wrap=False):
    w = QLabel(text)
    if name:
        w.setObjectName(name)
    w.setWordWrap(wrap)
    w.setTextFormat(Qt.TextFormat.PlainText)
    return w


def button(text='', name='', check=False):
    b = AngleButton(text, name, check)
    b.setCursor(Qt.CursorShape.PointingHandCursor)
    return b


def icon(name):
    path = ASSETS / 'icons' / name
    return QIcon(str(path)) if path.is_file() else QIcon()


def engine_default(key):
    return e.COLOR_DEFAULTS.get(key, '')


def form_label(text, width=72):
    item = label(text, 'section')
    item.setFixedWidth(width)
    item.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
    return item


def show_message(parent, text, title='Byonix', *, confirm=False, ok_text='Понятно', cancel_text='Отмена'):
    dialog = QDialog(parent)
    dialog.setWindowTitle(title)
    dialog.setModal(True)
    dialog.setMinimumWidth(280)
    dialog.setMaximumWidth(420)
    v = box(dialog, gap=8, pad=(14, 12, 14, 12))
    v.addWidget(label(text, 'dialogText', True))
    row = box(h=True, gap=6)
    row.addStretch()
    if confirm:
        cancel = button(cancel_text, 'bar')
        cancel.setFixedHeight(34)
        cancel.clicked.connect(dialog.reject)
        row.addWidget(cancel)
    ok = button(ok_text, 'barprimary')
    ok.setFixedHeight(34)
    ok.setDefault(True)
    ok.clicked.connect(dialog.accept)
    row.addWidget(ok)
    v.addLayout(row)
    dialog.adjustSize()
    return dialog.exec() == QDialog.DialogCode.Accepted


def confirm(parent, text, title='Byonix'):
    return show_message(parent, text, title, confirm=True, ok_text='Да')


def ask_text(parent, title, prompt, value=''):
    dialog = QDialog(parent)
    dialog.setWindowTitle(title)
    dialog.setModal(True)
    dialog.setMinimumWidth(300)
    dialog.setMaximumWidth(420)
    v = box(dialog, gap=7, pad=(14, 12, 14, 12))
    v.addWidget(label(prompt, 'dialogText', True))
    edit = QLineEdit()
    edit.setText(value)
    edit.selectAll()
    edit.setFixedHeight(28)
    v.addWidget(edit)
    row = box(h=True, gap=6)
    row.addStretch()
    cancel = button('Отмена', 'bar')
    cancel.setFixedHeight(34)
    ok = button('ОК', 'barprimary')
    ok.setFixedHeight(34)
    ok.setDefault(True)
    cancel.clicked.connect(dialog.reject)
    ok.clicked.connect(dialog.accept)
    edit.returnPressed.connect(dialog.accept)
    row.addWidget(cancel)
    row.addWidget(ok)
    v.addLayout(row)
    dialog.adjustSize()
    edit.setFocus()
    accepted = dialog.exec() == QDialog.DialogCode.Accepted
    return edit.text(), accepted


class StripeBar(QFrame):
    def __init__(self, edge='top', height=34, name='stripebar'):
        super().__init__()
        self.setObjectName(name)
        self.edge = edge
        self.setFixedHeight(height)


class AngleButton(QPushButton):
    def __init__(self, text='', name='', checkable=False):
        super().__init__(text)
        if name:
            self.setObjectName(name)
        self.setCheckable(checkable)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setIconSize(QSize(16, 16))
        self.setMinimumHeight(30)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover, True)

    def sizeHint(self):
        fm = QFontMetrics(self.font())
        width = fm.horizontalAdvance(self.text())
        if not self.icon().isNull():
            width += self.iconSize().width() + (7 if self.text() else 0)
        return QSize(width + 28, max(30, fm.height() + 14))

    def enterEvent(self, event):
        super().enterEvent(event)
        self.update()

    def leaveEvent(self, event):
        super().leaveEvent(event)
        self.update()

    def paintEvent(self, event):
        if self.objectName() in ('tab', 'subtab', 'star', 'color'):
            super().paintEvent(event)
            return
        tokens = theme.current()
        if not self.isEnabled():
            background = tokens.surface
        elif self.isChecked() or self.isDown():
            background = tokens.pressed
        elif self.underMouse():
            background = tokens.hover
        else:
            background = tokens.surface_alt
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = float(self.width()), float(self.height())
        cut = min(10.0, w / 3, h / 3)
        polygon = QPolygonF([
            QPointF(0, 0), QPointF(w - cut, 0), QPointF(w, cut),
            QPointF(w, h), QPointF(cut, h), QPointF(0, h - cut),
        ])
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(background))
        painter.drawPolygon(polygon)
        color = tokens.text if self.isEnabled() else tokens.faint
        painter.setPen(QColor(color))
        text = self.text()
        icon = self.icon()
        fm = QFontMetrics(self.font())
        text_w = fm.horizontalAdvance(text)
        icon_w = 0 if icon.isNull() else self.iconSize().width()
        gap = 7 if icon_w and text else 0
        x = (w - icon_w - gap - text_w) / 2
        if icon_w:
            mode = QIcon.Mode.Normal if self.isEnabled() else QIcon.Mode.Disabled
            pixmap = icon.pixmap(self.iconSize(), mode)
            painter.drawPixmap(int(round(x)), int(round((h - pixmap.height()) / 2)), pixmap)
            x += icon_w + gap
        if text:
            painter.setFont(self.font())
            painter.drawText(QRectF(x, 0, max(0.0, w - x), h),
                             int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter), text)
        painter.end()


class DirectConnectDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.url = ''
        self.setWindowTitle('Прямое подключение')
        self.setModal(True)
        self.setMinimumWidth(340)
        self.setMaximumWidth(430)
        v = box(self, gap=7, pad=(12, 10, 12, 10))
        self.input = QLineEdit()
        self.input.setPlaceholderText('byond://station.example:1234')
        self.input.setMaxLength(270)
        self.input.setClearButtonEnabled(True)
        self.input.setFixedHeight(28)
        self.error = label('', 'error', True)
        self.error.hide()
        v.addWidget(self.input)
        v.addWidget(self.error)
        btns = box(h=True, gap=6)
        cancel = AngleButton('Отмена', 'bar')
        cancel.setFixedHeight(34)
        self.ok = AngleButton('Подключиться', 'barprimary')
        self.ok.setFixedHeight(34)
        self.ok.setDefault(True)
        cancel.clicked.connect(self.reject)
        self.ok.clicked.connect(self.submit)
        self.input.returnPressed.connect(self.submit)
        btns.addStretch()
        btns.addWidget(cancel)
        btns.addWidget(self.ok)
        v.addLayout(btns)
        self.input.setFocus()

    def submit(self):
        value = self.input.text().strip()
        if value.lower().startswith('ss14://'):
            value = 'byond://' + value[7:]
        try:
            url = e.address(value)
        except ValueError as err:
            self.error.setText(str(err))
            self.error.show()
            self.adjustSize()
            self.input.setFocus()
            return
        self.url = url
        self.accept()


class AddFavoriteDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.url = ''
        self.setWindowTitle('В избранное')
        self.setModal(True)
        self.setMinimumWidth(340)
        self.setMaximumWidth(430)
        v = box(self, gap=6, pad=(12, 10, 12, 10))
        v.addWidget(label('Добавить сервер', 'dialogTitle'))
        self.name = QLineEdit()
        self.name.setMaxLength(86)
        self.name.setPlaceholderText('Название сервера')
        self.name.setFixedHeight(28)
        self.address = QLineEdit()
        self.address.setMaxLength(270)
        self.address.setPlaceholderText('byond://station.example:1234')
        self.address.setClearButtonEnabled(True)
        self.address.setFixedHeight(28)
        for title, field in [('Название', self.name), ('Адрес', self.address)]:
            line = box(h=True, gap=6)
            line.addWidget(form_label(title, 64))
            line.addWidget(field, 1)
            v.addLayout(line)
        self.error = label('', 'error', True)
        self.error.hide()
        v.addWidget(self.error)
        btns = box(h=True, gap=6)
        cancel = AngleButton('Отмена', 'bar')
        cancel.setFixedHeight(34)
        self.ok = AngleButton('Добавить', 'barprimary')
        self.ok.setFixedHeight(34)
        self.ok.setDefault(True)
        cancel.clicked.connect(self.reject)
        self.ok.clicked.connect(self.submit)
        self.address.returnPressed.connect(self.submit)
        btns.addStretch()
        btns.addWidget(cancel)
        btns.addWidget(self.ok)
        v.addLayout(btns)
        self.name.setFocus()

    def submit(self):
        try:
            url = e.address(self.address.text().strip())
        except ValueError as err:
            self.error.setText(str(err))
            self.error.show()
            self.adjustSize()
            self.address.setFocus()
            return
        name = hub.clean(self.name.text(), 86)
        if not name:
            rows = hub.cached()[0]
            name = rows.get(url, {}).get('name') or url[8:]
        favorites = hub.favorites()
        favorites[url] = name
        try:
            hub.save('favorites.json', favorites)
        except OSError:
            self.error.setText('Не удалось сохранить избранное.')
            self.error.show()
            return
        self.url = url
        self.accept()



class ProxyProfileDialog(QDialog):
    def __init__(self, parent=None, profile=None):
        super().__init__(parent)
        self.profile = None
        self.old_id = profile.get('id', '') if profile else ''
        self.setWindowTitle('Профиль прокси' if profile else 'Новый профиль прокси')
        self.setModal(True)
        self.setMinimumWidth(400)
        self.setMaximumWidth(480)
        v = box(self, gap=5, pad=(12, 10, 12, 10))
        for title, key, placeholder, maximum in [
            ('Название', 'name', 'Например, основной прокси', 60),
            ('Хост', 'host', 'proxy.example.com или 127.0.0.1', 253),
            ('Порт', 'port', '1080', 5),
            ('Логин', 'username', 'Имя пользователя', 255),
            ('Пароль', 'password', 'Пароль', 255),
        ]:
            field = QLineEdit()
            field.setMaxLength(maximum)
            field.setPlaceholderText(placeholder)
            field.setFixedHeight(28)
            if key == 'password':
                field.setEchoMode(QLineEdit.EchoMode.Password)
                self.password = field
            setattr(self, key, field)
        self.port.setFixedWidth(58)
        for title, field in [('Название', self.name)]:
            line = box(h=True, gap=6)
            line.addWidget(form_label(title, 76))
            line.addWidget(field, 1)
            v.addLayout(line)
        line = box(h=True, gap=6)
        line.addWidget(form_label('Хост', 76))
        line.addWidget(self.host, 1)
        line.addWidget(label('Порт', 'section'))
        line.addWidget(self.port)
        v.addLayout(line)
        line = box(h=True, gap=6)
        line.addWidget(form_label('Логин', 76))
        line.addWidget(self.username, 1)
        v.addLayout(line)
        line = box(h=True, gap=6)
        line.addWidget(form_label('Пароль', 76))
        line.addWidget(self.password, 1)
        self.show_password = QCheckBox('Показать')
        self.show_password.setToolTip('Показать пароль')
        self.show_password.toggled.connect(
            lambda on: self.password.setEchoMode(
                QLineEdit.EchoMode.Normal if on else QLineEdit.EchoMode.Password))
        line.addWidget(self.show_password)
        v.addLayout(line)
        self.error = label('', 'error', True)
        self.error.hide()
        v.addWidget(self.error)
        buttons = box(h=True, gap=6)
        cancel = AngleButton('Отмена', 'bar')
        cancel.setFixedHeight(34)
        save = AngleButton('Сохранить', 'barprimary')
        save.setFixedHeight(34)
        save.setDefault(True)
        cancel.clicked.connect(self.reject)
        save.clicked.connect(self.submit)
        self.host.returnPressed.connect(self.submit)
        buttons.addStretch()
        buttons.addWidget(cancel)
        buttons.addWidget(save)
        v.addLayout(buttons)
        if profile:
            self.name.setText(profile.get('name', ''))
            self.host.setText(profile.get('host', ''))
            self.port.setText(str(profile.get('port', '')))
            self.username.setText(profile.get('username', ''))
            self.password.setText(profile.get('password', ''))
        self.name.setFocus()

    def submit(self):
        try:
            host, port, username, password = connection.profile_fields(
                self.host.text(), self.port.text(), self.username.text(), self.password.text())
        except ValueError as err:
            self.error.setText(str(err))
            self.error.show()
            self.adjustSize()
            self.host.setFocus() if self.host.text().strip() else self.name.setFocus()
            return
        name = ' '.join(self.name.text().split())[:60] or host
        self.profile = {
            'id': self.old_id,
            'name': name,
            'host': host,
            'port': port,
            'username': username,
            'password': password,
        }
        self.accept()


class ProxyOptionsDialog(QDialog):
    OPTIONS = [
        ('proxy_launcher', 'Прокси лаунчера', 'Каталог, BYOND и компоненты через SOCKS5.'),
        ('proxy_game', 'Прокси игры', 'Онлайн-игра через SOCKS5; иначе напрямую.'),
        ('proxy_byond', 'Прокси BYOND', 'Вход и аккаунты BYOND через SOCKS5.'),
        ('proxy_block', 'Блокировать при ошибке', 'Не запускать игру, если SOCKS5 недоступен.'),
        ('proxy_bypass_regions', 'Обход регионов', 'Весь трафик через SOCKS5 с удалённым DNS.'),
        ('proxy_debug', 'Debug-консоль', 'Журнал sing-box и сообщения прокси.'),
    ]

    def __init__(self, parent=None, on_change=None, on_console=None):
        super().__init__(parent)
        self.on_change = on_change
        self.on_console = on_console
        self.conf = e.load()
        self.setWindowTitle('Настройки прокси')
        self.setModal(False)
        self.setMinimumWidth(400)
        self.setMaximumWidth(480)
        v = box(self, gap=7, pad=(12, 10, 12, 10))
        v.addWidget(label('Настройки прокси', 'dialogTitle'))
        self.boxes = {}
        for index in range(0, len(self.OPTIONS), 2):
            line = box(h=True, gap=10)
            for key, title, description in self.OPTIONS[index:index + 2]:
                check = QCheckBox(title)
                check.setToolTip(description)
                check.setChecked(bool(self.conf.get(key, e.DEFAULT[key])))
                check.toggled.connect(lambda on, k=key: self.toggle(k, on))
                line.addWidget(check, 1)
                self.boxes[key] = check
            v.addLayout(line)
        self.error = label('', 'error', True)
        self.error.hide()
        v.addWidget(self.error)
        buttons = box(h=True, gap=6)
        self.console = button('Консоль')
        self.console.clicked.connect(self.open_console)
        close = button('Закрыть', 'barprimary')
        close.setFixedHeight(34)
        close.clicked.connect(self.accept)
        buttons.addWidget(self.console)
        buttons.addStretch()
        buttons.addWidget(close)
        v.addLayout(buttons)
        self.update_scopes()

    def update_scopes(self):
        bypass = self.boxes['proxy_bypass_regions'].isChecked()
        for scope in connection.SCOPES:
            self.boxes[connection.SCOPE_KEYS[scope]].setEnabled(not bypass)

    def toggle(self, key, value):
        conf = e.load()
        conf[key] = bool(value)
        try:
            e.save(conf)
        except OSError as err:
            self.conf = e.load()
            box = self.boxes[key]
            box.blockSignals(True)
            box.setChecked(bool(self.conf.get(key, e.DEFAULT[key])))
            box.blockSignals(False)
            self.error.setText(str(err))
            self.error.show()
            return
        self.conf = conf
        self.error.hide()
        self.update_scopes()
        if self.on_change:
            self.on_change()

    def open_console(self):
        if self.on_console:
            self.on_console()


class ProxyConsoleDialog(QDialog):
    LOG_FILES = ('network.log', 'pager-network.log')

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle('Консоль прокси')
        self.setModal(False)
        self.setMinimumSize(420, 180)
        self.resize(580, 240)
        v = box(self, gap=6, pad=(8, 8, 8, 8))
        self.view = QPlainTextEdit(self)
        self.view.setReadOnly(True)
        self.view.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        self.view.setMaximumBlockCount(5000)
        self.view.setFont(QFont('monospace', 9))
        v.addWidget(self.view, 1)
        self.last_text = None
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.refresh)
        self.timer.start(500)
        self.refresh()

    def refresh(self):
        chunks = []
        for name in self.LOG_FILES:
            path = e.BASE / 'online' / name
            try:
                text = path.read_text(errors='replace')
            except FileNotFoundError:
                continue
            except OSError as err:
                text = i18n.text('Could not read {name}: {err}', 'Не удалось прочитать {name}: {err}', name=name, err=err)
            text = text.rstrip()
            if not text:
                continue
            if len(text) > 65536:
                text = '…\n' + text[-65536:]
            chunks.append(f'=== {name} ===\n{text}')
        combined = '\n\n'.join(chunks) or i18n.tr(
            'Журнал пока пуст. Запусти игру или проверку прокси, чтобы увидеть сообщения.')
        if combined == self.last_text:
            return
        bar = self.view.verticalScrollBar()
        at_end = self.last_text is None or bar.value() >= bar.maximum() - 4
        self.last_text = combined
        self.view.setPlainText(combined)
        if at_end:
            bar.setValue(bar.maximum())

    def showEvent(self, event):
        super().showEvent(event)
        self.timer.start(500)
        self.refresh()

    def closeEvent(self, event):
        self.timer.stop()
        super().closeEvent(event)


class ServerPlayersDialog(QDialog):
    def __init__(self, parent, url, name=''):
        super().__init__(parent)
        self.url = url
        self.setWindowTitle(i18n.text('Players: {name}', 'Игроки: {name}', name=name or url[8:]))
        self.setModal(False)
        self.setMinimumSize(360, 260)
        self.resize(460, 320)
        v = box(self, gap=8, pad=(12, 10, 12, 10))
        v.addWidget(label(name or url, 'dialogTitle'))
        v.addWidget(label(url, 'detail', True))
        self.view = QPlainTextEdit(self)
        self.view.setReadOnly(True)
        self.view.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        self.view.setMaximumBlockCount(2000)
        self.view.setFont(QFont('monospace', 9))
        self.view.setPlaceholderText('Загрузка списка игроков…')
        v.addWidget(self.view, 1)
        buttons = box(h=True, gap=8)
        self.refresh_button = button('Обновить')
        self.copy_button = button('Скопировать')
        close = button('Закрыть', 'barprimary')
        self.refresh_button.clicked.connect(self.load)
        self.copy_button.clicked.connect(self.copy)
        close.clicked.connect(self.close)
        buttons.addWidget(self.refresh_button)
        buttons.addWidget(self.copy_button)
        buttons.addStretch()
        buttons.addWidget(close)
        v.addLayout(buttons)
        self.proc = QProcess(self)
        self.proc.finished.connect(self.finished)
        self.proc.errorOccurred.connect(self.error)
        self.last_text = ''
        self.load()

    def load(self):
        if self.proc.state() != QProcess.ProcessState.NotRunning:
            self.proc.kill()
            self.proc.waitForFinished(500)
        self.last_text = ''
        self.view.setPlainText(i18n.tr('Загрузка списка игроков…'))
        self.refresh_button.setEnabled(False)
        self.proc.start(e.python(), ['-B', str(e.BASE / 'hub.py'), 'players', self.url])

    def error(self, error):
        if error == QProcess.ProcessError.FailedToStart:
            self.show_error(i18n.tr('Не удалось запустить запрос списка игроков.'))

    def finished(self, code, status):
        self.refresh_button.setEnabled(True)
        out = bytes(self.proc.readAllStandardOutput()).decode(errors='replace').strip()
        err = bytes(self.proc.readAllStandardError()).decode(errors='replace').strip()
        if code or status != QProcess.ExitStatus.NormalExit:
            self.show_error(i18n.tr(err) if err else i18n.tr('Сервер не ответил на запрос игроков.'))
            return
        try:
            data = json.loads(out)
        except ValueError:
            self.show_error(i18n.tr(out) if out else i18n.tr('Некорректный ответ сервера.'))
            return
        names = [str(name) for name in data.get('names') or [] if str(name).strip()]
        count = data.get('count')
        lines = []
        if count is not None:
            lines.append(i18n.text('Players online: {count}', 'Игроков онлайн: {count}', count=count))
        if names:
            lines.extend(['', *names])
        elif count:
            lines.extend(['', i18n.tr('Сервер не отдаёт имена игроков через статус.')])
        else:
            lines.extend(['', i18n.tr('На сервере сейчас нет игроков.')])
        self.last_text = '\n'.join(lines)
        self.view.setPlainText(self.last_text)

    def show_error(self, text):
        self.refresh_button.setEnabled(True)
        self.last_text = str(text)
        self.view.setPlainText(str(text))

    def copy(self):
        text = self.view.toPlainText()
        QApplication.clipboard().setText(text)
        self.copy_button.setText(i18n.tr('Скопировано'))

    def closeEvent(self, event):
        if self.proc.state() != QProcess.ProcessState.NotRunning:
            self.proc.kill()
            self.proc.waitForFinished(500)
        super().closeEvent(event)


def box(parent=None, h=False, gap=10, pad=0):
    b = (QHBoxLayout if h else QVBoxLayout)(parent)
    if isinstance(pad, (tuple, list)):
        b.setContentsMargins(*pad)
    else:
        b.setContentsMargins(pad, pad, pad, pad)
    b.setSpacing(gap)
    return b


def rule():
    q = QFrame()
    q.setObjectName('rule')
    q.setFixedHeight(1)
    return q


def row(*items):
    x = box(h=True, gap=8)
    for item in items:
        if item is None:
            x.addStretch()
        elif isinstance(item, int):
            x.addSpacing(item)
        elif isinstance(item, QWidget):
            x.addWidget(item)
        else:
            x.addLayout(item)
    return x


class Banner(QFrame):
    """Compact connection block for the selected game profile."""

    def __init__(self):
        super().__init__()
        self.setObjectName('hero')
        self.mode = 1
        v = box(self, gap=8, pad=(16, 14, 16, 14))
        top = box(h=True, gap=10)
        self.k = label('', 'eyebrow')
        self.title = label('', 'h2')
        top.addWidget(self.k)
        top.addWidget(self.title)
        top.addStretch()
        v.addLayout(top)
        self.addr = label('', 'muted')
        v.addWidget(self.addr)

        self.url = QLineEdit()
        self.url.setMaxLength(270)
        self.url.setPlaceholderText('byond://адрес:порт')
        self.url.setClearButtonEnabled(True)
        self.url.setToolTip('Введи byond://адрес:порт или оставь поле пустым для выбора сервера.')
        self.star = button('☆', 'star')
        self.star.setFixedWidth(34)
        self.star.setToolTip('В избранное')
        v.addLayout(row(self.url, self.star, None))

        self.native = QCheckBox('Панели Chromium')
        self.native.setToolTip('Экспериментальный режим. Часть команд TGUI ещё не поддерживается.\n'
                               'Для смены режима в онлайне полностью выйди из BYOND. '
                               'Вход в аккаунт выполняется через WebView2.')
        v.addWidget(self.native)

    def choose(self, i):
        self.mode = i
        online = i == 1
        self.k.setText('ОНЛАЙН' if online else 'ЛОКАЛЬНАЯ ИГРА')
        self.title.setText('Подключение к серверу' if online else 'Локальный сервер')
        self.addr.setText(e.LOCAL_URL[8:])
        self.addr.setVisible(not online)
        for control in (self.url, self.star):
            control.setVisible(online)


class Window(QWidget):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(f'Byonix {e.VERSION}')
        self.setWindowIcon(QIcon(str(ICON)))
        self.setObjectName('root')
        self.resize(800, 500)
        self.setMinimumSize(800, 500)

        self.conf = e.load()
        self.mode = self.conf['mode']
        self.last = {}
        self.busy = False
        self.stopping = False
        self.pending = None
        self.controls = {}
        self.tokens = theme.apply(QApplication.instance(), self.conf.get('ui_theme', 'byonix'), ASSETS, self.conf)

        self.build_ui()
        self.update_account_button()
        self.settings()
        self.checks()
        self.stations = Stations(self.conf.get('server_columns'), self.conf.get('server_details'),
                                 self.conf.get('server_order'))
        self.stations.set_theme(self.tokens)
        self.pages.addWidget(self.stations)
        self.network_settings()
        self.settings_extra()
        self.wine_settings()
        self.logs_settings()
        self.favorites.set_theme(self.tokens)
        self.stations.picked.connect(self.accept_url)
        self.stations.changed.connect(self.action_text)
        self.stations.connect_requested.connect(self.connect_url)
        self.stations.loaded.connect(self.on_stations_loaded)
        self.stations.stars_changed.connect(self.on_stars_changed)
        self.stations.players_requested.connect(self.show_server_players)
        self.favorites.picked.connect(self.connect_url)
        self.favorites.stars_changed.connect(self.on_stars_changed)
        self.favorites.players_requested.connect(self.show_server_players)
        self.favorites.add_requested.connect(self.open_add_favorite)
        self.favorites.goto_servers.connect(lambda: self.switch(3))
        self.banner.url.textChanged.connect(self.star_state)
        self.banner.star.clicked.connect(self.toggle_star)
        self.banner.url.returnPressed.connect(self.launch)
        self.banner.native.toggled.connect(self.set_native)

        self.tabs.idClicked.connect(self.main_tab_clicked)
        self.tabs.button(0).setChecked(True)
        self.banner.url.setText(self.conf['address'])
        self.banner.url.editingFinished.connect(self.save)
        self.modes.idClicked.connect(self.choose)
        self.checker = QProcess(self)
        checker_env = QProcessEnvironment.systemEnvironment()
        checker_env.insert('BYONIX_INTERNAL_STATUS', '1')
        self.checker.setProcessEnvironment(checker_env)
        self.checker.finished.connect(self.checked)
        try:
            self.styleHints().colorSchemeChanged.connect(self.system_theme_changed)
        except (AttributeError, TypeError):
            pass
        self.choose(self.conf['mode'])
        self.star_state()
        self.favorites.reload()
        byonix_log.write('launcher', 'Byonix window started', 'info')

    def build_ui(self):
        root = box(self, gap=0, pad=0)

        header = QWidget()
        header.setObjectName('header')
        h = box(header, h=True, gap=10, pad=(4, 8, 14, 8))
        logo = QLabel()
        logo.setObjectName('bannerLogo')
        logo.setFixedHeight(60)
        banner_dir = ASSETS / 'banners'
        banners = sorted(p for p in banner_dir.iterdir()
                         if p.is_file() and p.suffix.lower() in ('.png', '.jpg', '.jpeg')) if banner_dir.is_dir() else []
        if banners:
            logo.setPixmap(banner_pixmap(random.choice(banners), 60))
        else:
            logo.setPixmap(self.windowIcon().pixmap(48, 48))
        h.addWidget(logo)
        h.addStretch()
        nav = QWidget()
        nl = box(nav, h=True, gap=4, pad=0)
        self.byond_accounts = AngleButton('Аккаунты BYOND', 'bar')
        self.byond_accounts.setFixedHeight(30)
        self.byond_accounts.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self.byond_accounts.clicked.connect(lambda: self.open_byond_accounts())
        nl.addWidget(self.byond_accounts)
        h.addWidget(nav)
        root.addWidget(header)
        goldline = rule()
        goldline.setObjectName('goldline')
        goldline.setFixedHeight(2)
        root.addWidget(goldline)

        content = QWidget()
        outer = box(content, gap=8, pad=(4, 10, 4, 8))
        self.settings_host = QWidget()
        self.settings_host_layout = box(self.settings_host, gap=8, pad=0)
        self.settings_host.hide()
        outer.addWidget(self.settings_host)
        self.pages = QStackedWidget()
        outer.addWidget(self.pages, 1)

        # Legacy profile widgets stay alive and functional for incoming links and tests.
        self.modes = QButtonGroup(self)
        for i, text in [(1, 'Онлайн'), (2, 'Локальный сервер')]:
            b = button(text, 'mode', True)
            b.setParent(self)
            b.hide()
            self.modes.addButton(b, i)
        self.banner = Banner()
        self.banner.setParent(self)
        self.banner.hide()

        home = QWidget()
        hv = box(home, gap=8)
        top = box(h=True, gap=6)
        top.addWidget(label('Избранные серверы', 'nano'))
        top.addStretch()
        self.home_add = AngleButton('Добавить по IP', 'bar')
        self.home_add.setIcon(icon('plus.png'))
        self.home_add.setToolTip('Добавить сервер в избранное по IP и порту')
        self.home_add.setFixedHeight(30)
        self.home_reload = AngleButton('', 'iconbutton')
        self.home_reload.setIcon(icon('refresh.png'))
        self.home_reload.setToolTip('Обновить избранные сервера')
        self.home_reload.setFixedSize(34, 30)
        self.home_add.clicked.connect(self.open_add_favorite)
        self.home_reload.clicked.connect(self.reload_home)
        top.addWidget(self.home_add)
        top.addWidget(self.home_reload)
        hv.addLayout(top)

        self.favorites = Favorites(self.conf.get('server_columns'), self.conf.get('server_details'),
                                   self.conf.get('server_order'))
        hv.addWidget(self.favorites, 1)

        bar = QWidget()
        bar.setObjectName('homebar')
        bl = box(bar, h=True, gap=4, pad=(0, 4, 0, 0))
        self.start = AngleButton('Прямое подключение', 'homeaction')
        self.start.setToolTip('Ввести адрес сервера и сразу подключиться')
        self.start.setFixedHeight(30)
        self.start.clicked.connect(self.primary)
        self.byond = AngleButton('Запустить BYOND', 'homeaction')
        self.byond.setToolTip('Открыть BYOND без подключения к серверу')
        self.byond.setFixedHeight(30)
        self.byond.clicked.connect(lambda: self.launch_mode(1, pager=True))
        self.stop_byond = AngleButton('Закрыть BYOND', 'homeaction')
        self.stop_byond.setToolTip('Закрыть игру, BYOND и фоновые процессы Wine')
        self.stop_byond.setFixedHeight(30)
        self.stop_byond.clicked.connect(self.close_byond)
        bl.addWidget(self.start)
        bl.addWidget(self.byond)
        bl.addWidget(self.stop_byond)
        bl.addStretch()
        hv.addWidget(bar)
        self.pages.addWidget(home)
        root.addWidget(content, 1)

        footer = StripeBar('top', 34, 'homebar')
        fv = box(footer, h=True, gap=0, pad=(0, 0, 12, 0))
        self.tabs = QButtonGroup(self)
        for i, text in [(0, 'Главная'), (3, 'Серверы'), (1, 'Настройки')]:
            b = button(text, 'tab', True)
            b.setFixedHeight(34)
            self.tabs.addButton(b, i)
            fv.addWidget(b)
        fv.addStretch()
        fv.addWidget(label('v' + e.VERSION, 'version'), 0, Qt.AlignmentFlag.AlignVCenter)
        root.addWidget(footer)

    def settings(self):
        self.settings_tabs = QButtonGroup(self)
        self.settings_targets = [1, 5, 7, 6, 4, 8, 2]
        self.settings_tab_titles = ['Интерфейс', 'Графика', 'Окружение', 'Совместимость', 'Прокси', 'Логи', 'Диагностика']
        saved_tab = self.conf.get('settings_tab', 1)
        if isinstance(saved_tab, bool) or saved_tab not in self.settings_targets:
            saved_tab = 1
        self.settings_current = saved_tab
        self.settings_host_layout.addWidget(label('Настройки', 'nano'))
        subtabs = StripeBar('top', 34, 'subbar')
        sh = box(subtabs, h=True, gap=0, pad=(0, 0, 12, 0))
        self.settings_host_layout.addWidget(subtabs)
        for i, title in enumerate(self.settings_tab_titles):
            b = button(title, 'subtab', True)
            b.setFixedHeight(34)
            self.settings_tabs.addButton(b, i)
            sh.addWidget(b)
        sh.addStretch()
        self.settings_tabs.idClicked.connect(self.settings_tab_click)
        self.settings_tabs.button(self.settings_targets.index(self.settings_current)).setChecked(True)

        page = self.settings_group('Интерфейс', [
            ('language', 'Язык лаунчера', 'Применяется после перезапуска.',
             [('en', 'English'), ('ru', 'Русский')]),
            ('ui_theme', 'Тема лаунчера', 'Оформление лаунчера.',
             [('byonix', 'Тёмная'), ('light', 'Светлая'),
              ('dark_red', 'Тёмно-красная'), ('dark_purple', 'Тёмно-фиолетовая'),
              ('midnight', 'Полночная синяя'), ('emerald', 'Изумрудные сумерки'),
              ('copper', 'Медная ночь'), ('system', 'Системная'), ('custom', 'Своя тема')]),
            ('theme', 'Тема игры', 'Оформление TGUI и панелей.',
             [('light', 'Светлая'), ('dark', 'Тёмная'), ('midnight', 'Тёмно-синяя'), ('amoled', 'Чёрная (AMOLED)')]),
            ('chat_theme', 'Тема чата', 'Отдельная тема чата.',
             [('', 'Как в игре'), ('light', 'Светлая'), ('dark', 'Тёмная')]),
            ('compact', 'Сворачивать при запуске', 'Оставлять игру на переднем плане.', None),
            ('autostart_byond', 'Автозапуск BYOND', 'Запускать BYOND в фоне при старте.', None),
        ])
        self.add_shortcut_controls(page)
        self.add_server_controls(page)
        self.add_palette_controls(page)
        self.pages.addWidget(page)

    def add_shortcut_controls(self, scroll):
        self.shortcut_controls = {}
        body = QWidget()
        layout = box(body, gap=0)
        layout.addWidget(rule())
        layout.addWidget(label('Ярлыки', 'section'))
        for app, name, desc in (
                ('byonix', 'Byonix', ''),
                ('byond', 'BYOND', '')):
            item = QWidget()
            row = box(item, h=True, gap=14, pad=(2, 6, 2, 6))
            column = box(gap=1)
            column.addWidget(label(name, 'checkName'))
            if desc:
                column.addWidget(label(desc, 'detail', True))
            row.addLayout(column, 1)
            for place, text, tip in (
                    ('desktop', 'На рабочий стол', 'Добавить или убрать ярлык на рабочем столе.'),
                    ('menu', 'В меню приложений', 'Добавить или убрать ярлык в меню приложений.')):
                check = QCheckBox(text)
                check.setToolTip(tip)
                check.setChecked(shortcuts.enabled(app, place))
                check.toggled.connect(lambda on, a=app, p=place: self.shortcut_toggled(a, p, on))
                self.shortcut_controls[(app, place)] = check
                row.addWidget(check, 0, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            layout.addWidget(item)
            layout.addWidget(rule())
        self.shortcut_note = label('', 'muted', True)
        self.shortcut_note.hide()
        layout.addWidget(self.shortcut_note)
        self.shortcut_box = body
        scroll.widget().layout().insertWidget(scroll.widget().layout().count() - 1, body)

    def shortcut_toggled(self, app, place, on):
        names = {'byonix': 'Byonix', 'byond': 'BYOND'}
        name = names.get(app, app)
        try:
            shortcuts.set_shortcut(app, place, on)
        except (OSError, RuntimeError, ValueError) as err:
            check = self.shortcut_controls.get((app, place))
            if check is not None:
                check.blockSignals(True)
                check.setChecked(shortcuts.enabled(app, place))
                check.blockSignals(False)
            self.shortcut_note.setText(i18n.text(
                'Could not change the {app} shortcut: {error}',
                'Не удалось изменить ярлык {app}: {error}',
                app=name, error=i18n.english(str(err))))
            self.shortcut_note.show()
            return
        if place == 'desktop':
            message = i18n.text(
                '{app} shortcut added to the desktop.' if on else '{app} shortcut removed from the desktop.',
                'Ярлык {app} добавлен на рабочий стол.' if on else 'Ярлык {app} удалён с рабочего стола.', app=name)
        else:
            message = i18n.text(
                '{app} shortcut added to the application menu.' if on else '{app} shortcut removed from the application menu.',
                'Ярлык {app} добавлен в меню приложений.' if on else 'Ярлык {app} удалён из меню приложений.', app=name)
        self.shortcut_note.setText(message)
        self.shortcut_note.show()

    def add_server_controls(self, scroll):
        self.server_controls = {}
        body = QWidget()
        layout = box(body, gap=0)
        layout.addWidget(rule())
        layout.addWidget(label('Список серверов', 'section'))
        for kind, title, keys in (
                ('columns', 'Столбцы', [
                    (key, {'players': 'Игроки', 'map': 'Карта', 'ping': 'Пинг',
                           'round_time': 'Время', 'mode': 'Режим игры'}[key])
                    for key in e.SERVER_COLUMNS]),
                ('details', 'Описание сервера', [
                    (key, {'players': 'Игроки', 'map': 'Карта', 'ping': 'Пинг',
                           'mode': 'Режим', 'round_id': 'Раунд', 'round_time': 'Время раунда',
                           'game_state': 'Состояние', 'version': 'Версия BYOND',
                           'address': 'Адрес', 'extra': 'Доп. поля'}[key])
                    for key in e.SERVER_DETAILS])):
            layout.addWidget(label(title, 'checkName'))
            grid = QGridLayout()
            grid.setContentsMargins(2, 2, 2, 6)
            grid.setHorizontalSpacing(18)
            grid.setVerticalSpacing(3)
            defaults = e.DEFAULT_COLUMNS if kind == 'columns' else e.DEFAULT_DETAILS
            saved = self.conf.get('server_columns' if kind == 'columns' else 'server_details')
            saved = saved if isinstance(saved, dict) else {}
            for index, (key, text) in enumerate(keys):
                check = QCheckBox(text)
                check.setChecked(bool(saved.get(key, defaults.get(key, False))))
                check.toggled.connect(lambda on, k=key, t=kind: self.server_option(t, k, on))
                self.server_controls[(kind, key)] = check
                grid.addWidget(check, index // 2, index % 2)
            layout.addLayout(grid)
        layout.addWidget(label('Порядок столбцов', 'checkName'))
        self.order_host = QWidget()
        self.order_grid = QGridLayout(self.order_host)
        self.order_grid.setContentsMargins(2, 2, 2, 6)
        self.order_grid.setHorizontalSpacing(4)
        self.order_grid.setVerticalSpacing(2)
        self.order_grid.setColumnStretch(0, 1)
        layout.addWidget(self.order_host)
        self.order_controls = {}
        self._render_order_controls()
        layout.addWidget(rule())
        layout.addWidget(label('Каталог серверов', 'checkName'))
        catalog_row = QWidget()
        cr = box(catalog_row, h=True, gap=8, pad=(2, 6, 2, 6))
        self.catalog_url = QLineEdit()
        self.catalog_url.setMaxLength(4096)
        self.catalog_url.setPlaceholderText(hub.DEFAULT_ENDPOINT)
        self.catalog_url.setText(hub.configured_text())
        self.catalog_url_apply = button('Сохранить адрес')
        self.catalog_url_apply.setFixedHeight(30)
        self.catalog_url_apply.clicked.connect(self.save_catalog_url)
        cr.addWidget(self.catalog_url, 1)
        cr.addWidget(self.catalog_url_apply)
        layout.addWidget(catalog_row)
        self.catalog_note = label('', 'muted', True)
        self.catalog_note.hide()
        layout.addWidget(self.catalog_note)
        layout.addWidget(rule())
        layout.addWidget(label('Избранное', 'checkName'))
        layout.addWidget(label('Удалить все серверы из избранного.', 'detail', True))
        data_actions = box(h=True, gap=8, pad=(2, 6, 2, 6))
        self.clear_favorites = button('Очистить избранное')
        self.clear_favorites.setFixedHeight(30)
        self.clear_favorites.clicked.connect(self.clear_favorites_list)
        data_actions.addWidget(self.clear_favorites)
        data_actions.addStretch()
        layout.addLayout(data_actions)
        self.server_box = body
        scroll.widget().layout().insertWidget(scroll.widget().layout().count() - 1, body)

    def _render_order_controls(self):
        while self.order_grid.count():
            item = self.order_grid.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.hide()
                widget.setParent(None)
                widget.deleteLater()
        self.order_controls = {}
        labels = {'server': 'Сервер', 'mode': 'Режим игры', 'map': 'Карта',
                  'ping': 'Пинг', 'round_time': 'Время', 'players': 'Количество игроков',
                  'connect': 'Кнопка подключения'}
        order = self.conf.get('server_order', list(e.SERVER_ORDER))
        for position, key in enumerate(order):
            self.order_grid.addWidget(label(labels.get(key, key), 'checkName'), position, 0)
            up = QPushButton('↑')
            up.setObjectName('bar')
            up.setFixedSize(32, 30)
            up.setCursor(Qt.CursorShape.PointingHandCursor)
            up.setToolTip('Переместить выше')
            up.setEnabled(position > 0)
            up.clicked.connect(lambda _=False, p=position: self.move_server_column(p, -1))
            down = QPushButton('↓')
            down.setObjectName('bar')
            down.setFixedSize(32, 30)
            down.setCursor(Qt.CursorShape.PointingHandCursor)
            down.setToolTip('Переместить ниже')
            down.setEnabled(position < len(order) - 1)
            down.clicked.connect(lambda _=False, p=position: self.move_server_column(p, 1))
            self.order_grid.addWidget(up, position, 1)
            self.order_grid.addWidget(down, position, 2)
            self.order_controls[key] = (up, down)

    def save_catalog_url(self):
        try:
            urls = hub.save_catalog_urls(self.catalog_url.text())
        except (OSError, ValueError, RuntimeError) as err:
            self.catalog_note.setText(str(err))
            self.catalog_note.show()
            return
        self.catalog_url.setText(', '.join(urls))
        source = i18n.tr('внешний адрес из BYONIX_CATALOG_URL') if os.environ.get(hub.ENDPOINT_ENV) else (
            i18n.text('Saved: {n} source(s).', 'Сохранено: {n} источник(а).', n=len(urls))
            if urls else i18n.tr('Сохранён каталог SS13 по умолчанию.'))
        self.catalog_note.setText(source)
        self.catalog_note.show()

    def clear_server_cache(self):
        if not confirm(self, 'Удалить кэш каталога и пинга?'):
            return
        if self.stations.worker.state() != QProcess.ProcessState.NotRunning:
            self.stations.shutdown()
            self.stations.reload.setEnabled(True)
        for name in ('stations.json', 'pings.json'):
            try:
                (e.DATA / name).unlink()
            except FileNotFoundError:
                pass
            except OSError:
                self.catalog_note.setText('Не удалось очистить кэш серверов.')
                self.catalog_note.show()
                return
        self.stations.rows, self.stations.stamp = {}, ''
        self.stations.populate()
        self.favorites.reload()
        self.catalog_note.setText('Кэш серверов очищен.')
        self.catalog_note.show()
        self.set_info('Кэш серверов очищен.')

    def clear_favorites_list(self):
        if not hub.favorites():
            return
        if not confirm(self, 'Удалить все серверы из избранного?'):
            return
        try:
            (e.DATA / 'favorites.json').unlink()
        except FileNotFoundError:
            pass
        except OSError:
            self.catalog_note.setText('Не удалось очистить избранное.')
            self.catalog_note.show()
            return
        self.favorites.reload()
        self.stations.reload_favorites()
        self.stations.populate()
        self.star_state()
        self.catalog_note.setText('Избранное очищено.')
        self.catalog_note.show()

    def move_server_column(self, position, delta):
        order = list(self.conf.get('server_order', list(e.SERVER_ORDER)))
        target = position + delta
        if not (0 <= position < len(order) and 0 <= target < len(order)):
            return
        order[position], order[target] = order[target], order[position]
        self.conf['server_order'] = order
        e.save(self.conf)
        self.stations.set_order(order)
        self.favorites.set_order(order)
        self._render_order_controls()

    def server_option(self, kind, key, value):
        field = 'server_columns' if kind == 'columns' else 'server_details'
        defaults = e.DEFAULT_COLUMNS if kind == 'columns' else e.DEFAULT_DETAILS
        current = self.conf.get(field)
        values = dict(current) if isinstance(current, dict) else dict(defaults)
        values[key] = bool(value)
        self.conf[field] = values
        e.save(self.conf)
        if kind == 'columns':
            self.stations.set_columns(values)
            self.favorites.set_columns(values)
        else:
            self.stations.set_details(values)
            self.favorites.set_details(values)

    def add_palette_controls(self, scroll):
        self.color_controls = {}
        body = QWidget()
        layout = box(body, gap=0)
        layout.addWidget(rule())
        layout.addWidget(label('Своя тема', 'section'))
        for key, title, desc, default in theme.COLOR_SETTINGS:
            item = QWidget()
            row_layout = box(item, h=True, gap=20, pad=(2, 6, 2, 6))
            column = box(gap=1)
            column.addWidget(label(title, 'checkName'))
            if desc:
                column.addWidget(label(desc, 'detail', True))
            row_layout.addLayout(column, 1)
            swatch = QPushButton()
            swatch.setObjectName('color')
            swatch.setFixedSize(58, 26)
            swatch.setCursor(Qt.CursorShape.PointingHandCursor)
            swatch.clicked.connect(lambda _=False, k=key: self.pick_color(k))
            self.color_controls[key] = swatch
            row_layout.addWidget(swatch, 0, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            layout.addWidget(item)
            layout.addWidget(rule())
        reset = QPushButton('Сбросить цвета')
        reset.setObjectName('bar')
        reset.setFixedHeight(30)
        reset.setCursor(Qt.CursorShape.PointingHandCursor)
        reset.clicked.connect(self.reset_colors)
        row_reset = QHBoxLayout()
        row_reset.setContentsMargins(2, 6, 2, 0)
        row_reset.addWidget(reset)
        row_reset.addStretch()
        layout.addLayout(row_reset)
        self.color_box = body
        scroll.widget().layout().insertWidget(scroll.widget().layout().count() - 1, body)
        self.update_color_controls()

    def update_color_controls(self):
        if not hasattr(self, 'color_box'):
            return
        tokens = self.tokens
        for key, title, _, _ in theme.COLOR_SETTINGS:
            swatch = self.color_controls.get(key)
            if swatch is None:
                continue
            color = self.conf.get(key, engine_default(key))
            swatch.setStyleSheet(f'QPushButton#color {{ background: {color}; '
                                 f'border: 1px solid {tokens.border_strong}; border-radius: 0; '
                                 f'padding: 0; }} QPushButton#color:hover {{ border-color: {tokens.accent}; }}')
            swatch.setToolTip(f'{i18n.tr(title)}: {color}')
        self.color_box.setVisible(self.conf.get('ui_theme', 'byonix') == 'custom')

    def reset_colors(self):
        for key, _, _, default in theme.COLOR_SETTINGS:
            self.conf[key] = e.COLOR_DEFAULTS.get(key, default)
        self.apply_theme()
        self.save()

    def pick_color(self, key):
        title = next((item[1] for item in theme.COLOR_SETTINGS if item[0] == key), key)
        color = QColorDialog.getColor(QColor(self.conf.get(key, engine_default(key))), self,
                                      i18n.text('Color: {title}', 'Цвет: {title}', title=i18n.tr(title)))
        if color.isValid():
            self.setting(key, color.name())

    def settings_tab(self, i):
        target = self.settings_targets[i]
        self.switch(target)

    def settings_tab_click(self, i):
        self.switch(self.settings_targets[i])
        self.settings_tab_changed(self.settings_targets[i])

    def settings_tab_changed(self, page):
        self.conf['settings_tab'] = page
        try:
            e.save(self.conf)
        except OSError:
            pass

    def main_tab_clicked(self, i):
        if i == 1:
            self.switch(self.settings_current)
            return
        self.switch(i)

    def settings_group(self, section_title, cfg):
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        inner = QWidget()
        scroll.setWidget(inner)
        v = box(inner, gap=0, pad=(0, 0, 10, 8))
        for idx, (key, title, desc, options) in enumerate(cfg):
            item = QWidget()
            r = box(item, h=True, gap=20, pad=(2, 6, 2, 6))
            col = box(gap=1)
            col.addWidget(label(title, 'checkName'))
            if desc:
                col.addWidget(label(desc, 'detail', True))
            r.addLayout(col, 1)
            if options:
                w = QComboBox()
                values = []
                for option in options:
                    val, text = option if isinstance(option, tuple) else (option, str(option) if option else 'Без лимита')
                    values.append(val)
                    w.addItem(text, val)
                w.setCurrentIndex(values.index(self.conf[key]) if self.conf[key] in values else 0)
                w.setMinimumWidth(168)
                w.currentIndexChanged.connect(lambda _, k=key, c=w: self.setting(k, c.currentData()))
            else:
                w = QCheckBox()
                w.setChecked(bool(self.conf[key]))
                w.toggled.connect(lambda on, k=key: self.setting(k, on))
            self.controls[key] = w
            r.addWidget(w, 0, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            v.addWidget(item)
            if idx != len(cfg) - 1:
                v.addWidget(rule())
        v.addStretch()
        return scroll

    def settings_extra(self):
        self.pages.addWidget(self.settings_group('Графика и производительность', [
            ('renderer', 'Графика', 'Vulkan быстрее. DXVK: обычный режим.', e.RENDERERS),
            ('fps', 'Лимит FPS', 'Ограничение частоты кадров. Без ограничения: 0.', [30, 60, 90, 120, 0]),
            ('web', 'Процессы WebView2', 'Лимит процессов для чата и панелей.', [4, 6, 8, 0]),
            ('quiet', 'Программный WebView2', 'Отключить GPU-ускорение панелей.', None),
        ]))
        self.pages.addWidget(self.settings_group('Совместимость', [
            ('init_system', 'Служба запуска', 'Способ запуска игры и фоновых процессов.',
             [('auto', 'Авто'), ('systemd', 'systemd'), ('runit', 'runit'),
              ('openrc', 'OpenRC'), ('none', 'Без службы')]),
            ('panels', 'Стабильное меню', 'Скрывать карту под полноэкранным меню.', None),
            ('guard', 'Защита памяти', 'Ограничение памяти игры при запуске через службу.', None),
            ('legacy_theme', 'Скрипт старых окон', 'Тёмная тема старых HTML-окон. Экспериментально.', None),
        ]))

    def wine_settings(self):
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        inner = QWidget()
        scroll.setWidget(inner)
        v = box(inner, gap=12, pad=(0, 0, 10, 10))

        def card(title, subtitle=''):
            frame = QWidget()
            layout = box(frame, gap=4, pad=0)
            head = box(gap=2)
            head.addWidget(label(title, 'section'))
            if subtitle:
                head.addWidget(label(subtitle, 'detail', True))
            layout.addLayout(head)
            return frame, layout

        def setting_row(title, desc, widget=None, right=None, width=280):
            item = QWidget()
            r = box(item, h=True, gap=16, pad=(0, 2, 0, 2))
            col = box(gap=1)
            col.addWidget(label(title, 'checkName'))
            if desc:
                col.addWidget(label(desc, 'detail', True))
            r.addLayout(col, 1)
            if right is not None:
                r.addWidget(right, 0, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            elif widget is not None:
                widget.setFixedWidth(width)
                r.addWidget(widget, 0, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            return item

        wine_card, wine_layout = card('Wine')
        self.wine_select = QComboBox()
        self.wine_select.setToolTip('Wine для всех профилей. Применяется после перезапуска игры.')
        self.controls['wine_version'] = self.wine_select
        wine_layout.addWidget(setting_row(
            'Сборка Wine', 'Для всех профилей. Применяется после перезапуска.', self.wine_select))

        self.wine_path = QLineEdit()
        self.wine_path.setMaxLength(4096)
        self.wine_path.setPlaceholderText('/usr/bin/wine или /opt/wine/bin/wine')
        self.wine_path.setText(self.conf.get('wine_path', ''))
        self.wine_path.editingFinished.connect(self.save_wine_path)
        self.controls['wine_path'] = self.wine_path
        self.wine_path_row = setting_row(
            'Своя сборка', 'Путь к wine. wineserver ищется рядом или в PATH.', self.wine_path)
        wine_layout.addWidget(self.wine_path_row)

        self.wine_note = label('', 'hint', True)
        wine_layout.addWidget(self.wine_note)
        v.addWidget(wine_card)
        self.reload_wine_options()
        self.wine_select.currentIndexChanged.connect(self.wine_version_changed)

        byond_card, byond_layout = card('BYOND')
        byond_box = QWidget()
        bl = box(byond_box, h=True, gap=6, pad=0)
        self.byond_select = QComboBox()
        self.byond_select.setMinimumWidth(128)
        self.controls['byond_version'] = self.byond_select
        self.byond_install = button('Скачать')
        self.byond_install.setFixedHeight(30)
        self.byond_install.setToolTip('Скачать официальный BYOND и переключить профили.')
        self.byond_install_file = button('Из файла…')
        self.byond_install_file.setFixedHeight(30)
        self.byond_install_file.setToolTip('Установить BYOND из вручную выбранного установщика .exe.')
        self.byond_install_file.clicked.connect(self.install_byond_file)
        bl.addWidget(self.byond_select)
        bl.addWidget(self.byond_install)
        bl.addWidget(self.byond_install_file)
        byond_layout.addWidget(setting_row(
            'Версия BYOND', 'Dream Seeker для всех профилей. Перед сменой закрой BYOND.', right=byond_box))

        self.web_engine_select = QComboBox()
        self.controls['web_engine'] = self.web_engine_select
        for value, text in [('auto', 'Авто (по версии BYOND)'),
                            ('chromium', 'Chromium (WebView2)'),
                            ('ie', 'Internet Explorer (MSHTML)')]:
            self.web_engine_select.addItem(text, value)
        self.web_engine_select.setCurrentIndex(max(0, self.web_engine_select.findData(self.conf.get('web_engine', 'auto'))))
        self.web_engine_select.currentIndexChanged.connect(self.environment_changed)
        byond_layout.addWidget(setting_row(
            'Движок браузера BYOND', 'Авто: Chromium для BYOND 516+, Internet Explorer для 515 и ниже.',
            self.web_engine_select))
        v.addWidget(byond_card)
        self.byond_select.currentIndexChanged.connect(self.byond_changed)
        self.byond_install.clicked.connect(self.install_byond)
        self.reload_byond_options()

        prefix_card, pv = card('Префикс Wine', 'Общий префикс Wine для всех профилей.')
        path_row = QWidget()
        pth = box(path_row, h=True, gap=8, pad=(0, 2, 0, 2))
        self.prefix_path = QLineEdit()
        self.prefix_path.setMaxLength(4096)
        self.prefix_path.setPlaceholderText('/абсолютный/путь/к/префиксу')
        self.prefix_path.editingFinished.connect(self.save_prefix_path)
        self.prefix_browse = button('Выбрать…')
        self.prefix_browse.setFixedHeight(30)
        self.prefix_browse.clicked.connect(self.browse_prefix_path)
        pth.addWidget(self.prefix_path, 1)
        pth.addWidget(self.prefix_browse)
        pv.addWidget(path_row)
        self.prefix_note = label('', 'hint', True)
        pv.addWidget(self.prefix_note)
        buttons = box(h=True, gap=6, pad=0)
        self.prefix_apply = button('Сохранить')
        self.prefix_apply.setFixedHeight(30)
        self.prefix_apply.setToolTip('Сохранить путь к префиксу.')
        self.prefix_apply.clicked.connect(self.save_prefix_path)
        self.prefix_reset = button('По умолчанию')
        self.prefix_reset.setFixedHeight(30)
        self.prefix_reset.setToolTip('Вернуть путь по умолчанию.')
        self.prefix_reset.clicked.connect(self.reset_prefix_path)
        self.prefix_open = button('Открыть')
        self.prefix_open.setFixedHeight(30)
        self.prefix_open.setToolTip('Открыть папку префикса.')
        self.prefix_open.clicked.connect(self.open_prefix_folder)
        self.prefix_console = button('Консоль')
        self.prefix_console.setFixedHeight(30)
        self.prefix_console.setToolTip('Открыть консоль Wine.')
        self.prefix_console.clicked.connect(lambda: self.prefix_action('console'))
        self.prefix_winecfg = button('Winecfg')
        self.prefix_winecfg.setFixedHeight(30)
        self.prefix_winecfg.setToolTip('Открыть настройки Wine.')
        self.prefix_winecfg.clicked.connect(lambda: self.prefix_action('winecfg'))
        self.prefix_regedit = button('Regedit')
        self.prefix_regedit.setFixedHeight(30)
        self.prefix_regedit.setToolTip('Открыть редактор реестра Wine.')
        self.prefix_regedit.clicked.connect(lambda: self.prefix_action('regedit'))
        self.prefix_prepare = button('Подготовить')
        self.prefix_prepare.setFixedHeight(30)
        self.prefix_prepare.setToolTip('Подготовить префикс Wine.')
        self.prefix_prepare.clicked.connect(self.prepare_prefix)
        for control in (self.prefix_apply, self.prefix_reset, self.prefix_open):
            buttons.addWidget(control)
        buttons.addStretch()
        for control in (self.prefix_console, self.prefix_winecfg, self.prefix_regedit, self.prefix_prepare):
            buttons.addWidget(control)
        pv.addLayout(buttons)
        v.addWidget(prefix_card)

        components_card, cv = card('Компоненты BYOND', 'BYOND, WebView2, Gecko, VC++ и DirectX.')
        components_line = QWidget()
        cl = box(components_line, h=True, gap=6, pad=(0, 2, 0, 2))
        self.components_note = label('', 'hint', True)
        cl.addWidget(self.components_note, 1)
        self.components_install = button('Установить недостающее')
        self.components_install.setFixedHeight(30)
        self.components_install.clicked.connect(lambda: self.start_provision())
        self.components_file = button('Выбрать установщик…')
        self.components_file.setFixedHeight(30)
        self.components_file.clicked.connect(self.choose_component_file)
        self.components_folder = button('Папка загрузок')
        self.components_folder.setFixedHeight(30)
        self.components_folder.clicked.connect(self.open_downloads)
        cl.addWidget(self.components_install)
        cl.addWidget(self.components_file)
        cl.addWidget(self.components_folder)
        cv.addWidget(components_line)
        v.addWidget(components_card)

        advanced_card, av = card('Дополнительно', 'EGL, отладочные каналы, DLL, DXVK и переменные окружения.')
        self.wine_egl_select = QComboBox()
        self.controls['wine_egl'] = self.wine_egl_select
        for value, text in [('auto', 'Авто (как в сборке Wine)'),
                            ('on', 'Включить EGL'),
                            ('off', 'Отключить EGL')]:
            self.wine_egl_select.addItem(text, value)
        self.wine_egl_select.setCurrentIndex(max(0, self.wine_egl_select.findData(self.conf.get('wine_egl', 'auto'))))
        self.wine_egl_select.currentIndexChanged.connect(self.environment_changed)
        av.addWidget(setting_row('EGL в Wine', 'Режим EGL для выбранной сборки Wine.', self.wine_egl_select))

        def text_row(title, desc, key, normalizer, placeholder):
            edit = QLineEdit()
            edit.setMaxLength(4096)
            edit.setPlaceholderText(placeholder)
            edit.setText(str(self.conf.get(key, '')))
            edit.editingFinished.connect(lambda k=key, w=edit, fn=normalizer: self.save_wine_text(k, w, fn))
            self.controls[key] = edit
            av.addWidget(setting_row(title, desc, edit))
            return edit

        text_row('WINEDEBUG', 'Каналы отладки Wine. По умолчанию -all.',
                 'wine_debug', wineenv.normalize_debug, '-all')
        text_row('Переопределения DLL', 'Формат dll=режим через ;. n: native, b: builtin, d: disabled.',
                 'wine_dll_overrides', wineenv.normalize_dll, 'd3d9=n,b')
        text_row('DXVK HUD', 'HUD DXVK через запятую. Пусто: выключен.',
                 'dxvk_hud', wineenv.normalize_hud, 'fps, gpuload')
        text_row('DXVK_CONFIG', 'Параметры DXVK: key = value через ;.',
                 'dxvk_config', wineenv.normalize_config, 'dxvk.hud = fps')

        env_box = QWidget()
        ev = box(env_box, gap=4, pad=(0, 4, 0, 0))
        ev.addWidget(label('Переменные окружения', 'checkName'))
        ev.addWidget(label('KEY=VALUE по одному на строку. Служебные переменные задаются отдельно.', 'detail', True))
        self.wine_env_edit = QPlainTextEdit()
        self.wine_env_edit.setFixedHeight(78)
        self.wine_env_edit.setPlaceholderText('WINEFSYNC=1\nLANG=ru_RU.UTF-8')
        self.wine_env_edit.setPlainText(self.conf.get('wine_env', ''))
        self.controls['wine_env'] = self.wine_env_edit
        ev.addWidget(self.wine_env_edit)
        env_buttons = box(h=True, gap=8, pad=0)
        self.wine_env_apply = button('Применить переменные')
        self.wine_env_apply.setFixedHeight(30)
        self.wine_env_apply.clicked.connect(self.save_wine_env)
        env_buttons.addWidget(self.wine_env_apply)
        env_buttons.addStretch()
        ev.addLayout(env_buttons)
        av.addWidget(env_box)
        v.addWidget(advanced_card)

        self.wine_error = label('', 'error', True)
        self.wine_error.hide()
        v.addWidget(self.wine_error)
        self.wine_message = label('', 'muted', True)
        self.wine_message.hide()
        v.addWidget(self.wine_message)
        v.addStretch()
        self.pages.addWidget(scroll)
        self.update_wine_controls()
        self.reload_prefix_controls()

    def logs_settings(self):
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        inner = QWidget()
        scroll.setWidget(inner)
        v = box(inner, gap=0, pad=(0, 0, 10, 8))
        self.log_controls = {}

        def add_row(title, description, widget):
            item = QWidget()
            r = box(item, h=True, gap=20, pad=(2, 6, 2, 6))
            col = box(gap=1)
            col.addWidget(label(title, 'checkName'))
            if description:
                col.addWidget(label(description, 'detail', True))
            r.addLayout(col, 1)
            r.addWidget(widget, 0, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            v.addWidget(item)
            v.addWidget(rule())

        self.log_enabled = QCheckBox()
        self.log_enabled.setChecked(bool(self.conf.get('log_enabled', True)))
        self.log_enabled.toggled.connect(lambda on: self.setting('log_enabled', on))
        self.controls['log_enabled'] = self.log_enabled
        self.log_controls['log_enabled'] = self.log_enabled
        add_row('Включить логирование', '', self.log_enabled)

        levels = [('error', 'Только ошибки'), ('warning', 'Ошибки и предупреждения'),
                  ('info', 'Основные события'), ('debug', 'Подробный (отладка)')]
        self.log_level = QComboBox()
        self.log_level.setMinimumWidth(210)
        for value, text in levels:
            self.log_level.addItem(text, value)
        index = self.log_level.findData(self.conf.get('log_level', 'info'))
        self.log_level.setCurrentIndex(index if index >= 0 else 2)
        self.log_level.currentIndexChanged.connect(
            lambda _: self.setting('log_level', self.log_level.currentData()))
        self.controls['log_level'] = self.log_level
        self.log_controls['log_level'] = self.log_level
        add_row('Режим логирования', '', self.log_level)

        sizes = QComboBox()
        sizes.setMinimumWidth(130)
        for value in e.LOG_SIZES:
            sizes.addItem(i18n.text('{n} MB', '{n} МБ', n=value // 1024) if value >= 1024
                          else i18n.text('{n} KB', '{n} КБ', n=value), value)
        sizes.setCurrentIndex(max(0, sizes.findData(int(self.conf.get('log_max_kb', 1024)))))
        sizes.currentIndexChanged.connect(
            lambda _: self.setting('log_max_kb', sizes.currentData()))
        self.controls['log_max_kb'] = sizes
        self.log_controls['log_max_kb'] = sizes
        add_row('Размер журнала', '', sizes)

        categories = QWidget()
        grid = QGridLayout(categories)
        grid.setContentsMargins(2, 4, 2, 6)
        grid.setHorizontalSpacing(18)
        grid.setVerticalSpacing(4)
        self.log_category_boxes = {}
        for index, (key, text) in enumerate((
                ('log_launcher', 'Лаунчер и интерфейс'),
                ('log_network', 'Каталог и проверка сети'),
                ('log_proxy', 'Прокси и подключения'),
                ('log_launch', 'Запуск игры и Wine'))):
            check = QCheckBox(text)
            check.setChecked(bool(self.conf.get(key, True)))
            check.toggled.connect(lambda on, k=key: self.setting(k, on))
            self.controls[key] = check
            self.log_category_boxes[key] = check
            grid.addWidget(check, index // 2, index % 2)
        v.addWidget(label('Источники записей', 'section'))
        v.addWidget(categories)
        v.addWidget(rule())

        v.addWidget(label('Просмотр журналов', 'section'))
        source_row = box(h=True, gap=8, pad=(2, 6, 2, 6))
        self.log_source = QComboBox()
        self.log_source.setMinimumWidth(260)
        self.log_source.addItem('Все журналы', 'all')
        self.log_files = [
            ('Byonix: основные события', 'data', 'byonix.log'),
            ('Игра: онлайн', 'data', 'client.log'),
            ('Игра: локальная', 'data', 'mode2.log'),
            ('SS13: локальная станция', 'data', 'ss13-local.log'),
            ('Прокси: сеть', 'base', 'online/network.log'),
            ('BYOND: сеть', 'base', 'online/pager-network.log'),
            ('DXVK: онлайн', 'data', 'dxvk-1.log'),
            ('DXVK: локальная', 'data', 'dxvk-2.log'),
        ]
        for title, _, _ in self.log_files:
            self.log_source.addItem(title, title)
        self.log_source.currentIndexChanged.connect(lambda _: self.refresh_logs())
        source_row.addWidget(self.log_source, 1)
        refresh = button('Обновить')
        refresh.setFixedHeight(30)
        refresh.clicked.connect(self.refresh_logs)
        source_row.addWidget(refresh)
        copy = button('Скопировать')
        copy.setFixedHeight(30)
        copy.clicked.connect(self.copy_logs)
        source_row.addWidget(copy)
        open_logs = button('Открыть журналы')
        open_logs.setFixedHeight(30)
        open_logs.clicked.connect(lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(e.DATA))))
        source_row.addWidget(open_logs)
        report = button('Скопировать отчёт')
        report.setFixedHeight(30)
        report.clicked.connect(self.report)
        source_row.addWidget(report)
        v.addLayout(source_row)

        self.log_viewer = QPlainTextEdit()
        self.log_viewer.setReadOnly(True)
        self.log_viewer.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        self.log_viewer.setMaximumBlockCount(5000)
        self.log_viewer.setFont(QFont('monospace', 9))
        self.log_viewer.setMinimumHeight(180)
        self.log_viewer.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        v.addWidget(self.log_viewer, 1)
        self.log_status = label('', 'hint', True)
        v.addWidget(self.log_status)
        self._log_last_text = None
        self.log_timer = QTimer(self)
        self.log_timer.setInterval(1500)
        self.log_timer.timeout.connect(self._auto_refresh_logs)
        self.log_timer.start()
        self._refresh_categories_enabled()
        self.pages.addWidget(scroll)

    def _refresh_categories_enabled(self):
        if not hasattr(self, 'log_category_boxes'):
            return
        enabled = self.log_enabled.isChecked()
        self.log_level.setEnabled(enabled)
        for box in self.log_category_boxes.values():
            box.setEnabled(enabled)

    def _auto_refresh_logs(self):
        if hasattr(self, 'log_viewer') and self.pages.currentIndex() == 8:
            self.refresh_logs()

    def _log_file_sections(self):
        selected = self.log_source.currentData()
        entries = []
        for title, kind, relative in self.log_files:
            if selected != 'all' and selected != title:
                continue
            root = e.DATA if kind == 'data' else e.BASE
            path = root / relative
            if not path.exists():
                continue
            text = byonix_log.read(path, limit=131072).rstrip()
            if text:
                entries.append(f'=== {i18n.tr(title)} ===\n{i18n.tr(text)}')
        return entries

    def refresh_logs(self):
        if not hasattr(self, 'log_viewer'):
            return
        sections = self._log_file_sections()
        text = '\n\n'.join(sections) if sections else i18n.tr('Журналов пока нет.')
        if text == self._log_last_text:
            return
        bar = self.log_viewer.verticalScrollBar()
        at_end = self._log_last_text is None or bar.value() >= bar.maximum() - 4
        value = bar.value()
        self._log_last_text = text
        self.log_viewer.setPlainText(text)
        if at_end:
            bar.setValue(bar.maximum())
        else:
            bar.setValue(min(value, bar.maximum()))

    def copy_logs(self):
        QApplication.clipboard().setText(self.log_viewer.toPlainText())
        self.log_status.setText('Журнал скопирован в буфер обмена.')

    def reload_wine_options(self):
        if not hasattr(self, 'wine_select'):
            return
        current = self.conf.get('wine_version', 'byonix')
        self.wine_select.blockSignals(True)
        self.wine_select.clear()
        for option in wineenv.available_wines(self.conf):
            self.wine_select.addItem(option['label'], option['id'])
        index = self.wine_select.findData(current)
        if index < 0:
            self.wine_select.addItem(current, current)
            index = self.wine_select.count() - 1
        self.wine_select.setCurrentIndex(index)
        self.wine_select.blockSignals(False)

    def reload_byond_options(self):
        if not hasattr(self, 'byond_select'):
            return
        current = self.conf.get('byond_version', wineenv.DEFAULT_BYOND)
        self.byond_select.blockSignals(True)
        self.byond_select.clear()
        for version in wineenv.installed_byond(self.conf):
            self.byond_select.addItem(version, version)
        index = self.byond_select.findData(current)
        if index < 0:
            self.byond_select.addItem(current, current)
            index = self.byond_select.count() - 1
        self.byond_select.setCurrentIndex(index)
        self.byond_select.blockSignals(False)

    def update_wine_controls(self):
        if not hasattr(self, 'wine_note'):
            return
        conf = self.conf
        custom = conf.get('wine_version', 'byonix') == 'custom'
        self.wine_path.setEnabled(custom)
        if hasattr(self, 'wine_path_row'):
            self.wine_path_row.setVisible(custom)
        status = wineenv.wine_status(conf)
        text = status.get('detail', '')
        if status.get('id') == 'byonix':
            text = i18n.tr(text)
        elif not status.get('ok'):
            text = i18n.tr(text)
        else:
            prefix = wineenv._display_name(status.get('id', ''), conf.get('wine_path', ''))
            text = i18n.tr(prefix) + text[len(prefix):] if text.startswith(prefix) else i18n.tr(text)
        if not e.renderer_compatible(conf):
            text += '\n' + i18n.tr('Патченая сборка Vulkan и DXVK Trace работают только со встроенным Wine. '
                                    'Выбери DXVK или встроенный Wine.')
        label_text = wineenv.browser_label(conf)
        details = i18n.tr('Браузер: ') + label_text
        if not e.browser_compatible(conf):
            version = conf.get('byond_version', wineenv.DEFAULT_BYOND)
            details += i18n.text(
                ' {label} is incompatible with BYOND {version}: Chromium is required for 516+, '
                'Internet Explorer for 515 and older.',
                ' {label} несовместим с BYOND {version}: для 516 и новее нужен Chromium, '
                'для 515 и ниже нужен Internet Explorer.',
                label=label_text, version=version)
        egl = wineenv.egl_status(conf)
        details += ' ' + i18n.tr(egl['detail'])
        if not egl['ok']:
            details += ' ' + i18n.tr('Выбери поддерживаемый режим или «Авто».')
        text += '\n' + details
        self.wine_note.setText(text)

    def reload_prefix_controls(self, *_):
        if not hasattr(self, 'prefix_path'):
            return
        path = e.profile()
        self.prefix_path.blockSignals(True)
        self.prefix_path.setText(str(path))
        self.prefix_path.blockSignals(False)
        status = wineenv.prefix_status(self.conf)
        custom = e.PREFIX is not None
        state = 'папка создана' if status['exists'] else 'папка ещё не создана'
        registry = 'реестр OK' if status['registry'] else 'реестр не инициализирован'
        byond = 'BYOND установлен' if status['byond'] else 'BYOND не установлен'
        webview = 'WebView2 есть' if status['webview'] else 'WebView2 нет'
        source = 'свой путь' if custom else 'путь по умолчанию'
        self.prefix_note.setText(i18n.text('Status: {value}', 'Состояние: {value}',
                                           value=', '.join(i18n.tr(part) for part in (source, state, registry, byond, webview))))
        self.prefix_reset.setEnabled(custom)
        self.update_component_controls()

    def update_component_controls(self):
        if not hasattr(self, 'components_note'):
            return
        try:
            missing = provision.missing(self.conf)
        except (OSError, RuntimeError, ValueError):
            missing = ['компоненты']
        if missing:
            self.components_note.setText(i18n.text('Missing: {items}', 'Не хватает: {items}',
                                                   items=', '.join(i18n.tr(name) for name in missing)))
        else:
            self.components_note.setText(i18n.tr('Все компоненты на месте.'))
        busy = hasattr(self, 'provision_proc') and self.provision_proc.state() != QProcess.ProcessState.NotRunning
        self.components_install.setEnabled(bool(missing) and not busy)
        self.components_file.setEnabled(not busy)

    def open_downloads(self):
        folder = e.DATA / 'downloads'
        folder.mkdir(parents=True, exist_ok=True, mode=0o700)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder)))

    def choose_component_file(self):
        path, _ = QFileDialog.getOpenFileName(self, 'Выбрать установщик компонента',
                                              str(e.DATA / 'downloads'),
                                              'Установщики (*.exe *.msi)')
        if path:
            self.start_provision(path)

    def start_provision(self, path=None):
        if hasattr(self, 'provision_proc') and self.provision_proc.state() != QProcess.ProcessState.NotRunning:
            return
        self.provision_proc = QProcess(self)
        self.provision_proc.finished.connect(self.provision_finished)
        self.provision_proc.errorOccurred.connect(self.provision_error)
        args = ['ensure'] if not path else ['install-file', str(path)]
        self.set_info(i18n.tr('Проверка и установка компонентов… Это может занять несколько минут.'))
        self.stat.setText(i18n.tr('Подготовка окружения'))
        self.update_component_controls()
        self.provision_proc.start(e.python(), ['-B', str(e.BASE / 'provision.py'), *args])

    def provision_error(self, error):
        if error == QProcess.ProcessError.FailedToStart:
            self.set_info(i18n.tr('Не удалось запустить установку компонентов.'))
            self.offer_manual_install(i18n.tr('Установщик компонентов не запустился.'))
            self.update_component_controls()

    def provision_finished(self, code, status):
        out = bytes(self.provision_proc.readAllStandardOutput()).decode(errors='replace').strip()
        err = bytes(self.provision_proc.readAllStandardError()).decode(errors='replace').strip()
        result = {}
        try:
            result = json.loads(out.splitlines()[-1]) if out else {}
        except (ValueError, IndexError):
            pass
        self.conf = e.load()
        self.update_component_controls()
        if code == 0 and not result.get('errors'):
            self.set_info(i18n.tr('Компоненты готовы.'))
            self.reload_byond_options()
            self.reload_prefix_controls()
            self.update_wine_controls()
            self.last = {}
            self.refresh()
            if getattr(self, '_autostart_after_provision', False):
                self._autostart_after_provision = False
                QTimer.singleShot(600, self.autostart_byond)
            return
        detail = '; '.join(result.get('errors') or []) or err.splitlines()[-1] if (result.get('errors') or err) else i18n.tr('Не удалось установить компоненты.')
        self.set_info(i18n.tr(detail[:180]))
        self.offer_manual_install(detail)

    def offer_manual_install(self, detail):
        dialog = QDialog(self)
        dialog.setWindowTitle(i18n.tr('Компоненты не установились'))
        dialog.setModal(True)
        dialog.setMinimumWidth(340)
        dialog.setMaximumWidth(420)
        v = box(dialog, gap=7, pad=(12, 10, 12, 10))
        missing = provision.missing(self.conf)
        lines = []
        for item in provision.manual_info(missing, self.conf):
            links = []
            for entry in item['files']:
                filename = html.escape(entry['filename'])
                if entry.get('url'):
                    filename = f'<a href="{html.escape(entry["url"])}">{filename}</a>'
                links.append(filename)
            lines.append(f"{html.escape(item['name'])}: {', '.join(links)}")
        text = i18n.tr('Не удалось установить компоненты.')
        if lines:
            text += '<br>' + '<br>'.join(lines)
        message = label(text, 'dialogText', True)
        message.setTextFormat(Qt.TextFormat.RichText)
        message.setOpenExternalLinks(True)
        v.addWidget(message)
        if detail:
            v.addWidget(label(i18n.tr(detail[:240]), 'hint', True))
        v.addWidget(label(i18n.tr('Положи файлы в папку загрузок или выбери установщик вручную.'), 'hint', True))
        row = box(h=True, gap=6)
        retry = button('Повторить')
        choose = button('Выбрать файл…')
        folder = button('Загрузки')
        close = button('Закрыть', 'barprimary')
        for control in (retry, choose, folder, close):
            control.setFixedHeight(34)
        choose.setToolTip('Выбрать скачанный установщик')
        folder.setToolTip('Открыть папку загрузок')
        choice = ['close']
        retry.clicked.connect(lambda: (choice.__setitem__(0, 'retry'), dialog.accept()))
        choose.clicked.connect(lambda: (choice.__setitem__(0, 'choose'), dialog.accept()))
        folder.clicked.connect(lambda: (choice.__setitem__(0, 'folder'), dialog.accept()))
        close.clicked.connect(dialog.reject)
        row.addWidget(retry)
        row.addWidget(choose)
        row.addWidget(folder)
        row.addStretch()
        row.addWidget(close)
        v.addLayout(row)
        dialog.adjustSize()
        dialog.exec()
        if choice[0] == 'retry':
            self.start_provision()
        elif choice[0] == 'choose':
            self.choose_component_file()
        elif choice[0] == 'folder':
            self.open_downloads()

    def offer_prepare(self, missing):
        dialog = QDialog(self)
        dialog.setWindowTitle(i18n.tr('Подготовка компонентов'))
        dialog.setModal(True)
        dialog.setMinimumWidth(320)
        dialog.setMaximumWidth(400)
        v = box(dialog, gap=7, pad=(12, 10, 12, 10))
        items = ', '.join(i18n.tr(name) for name in missing)
        v.addWidget(label(i18n.text('Missing: {items}', 'Не хватает: {items}', items=items),
                          'dialogText', True))
        v.addWidget(label(i18n.tr('Скачать и установить всё автоматически?'), 'hint', True))
        row = box(h=True, gap=6)
        row.addStretch()
        later = button('Позже', 'bar')
        prepare = button('Подготовить всё', 'barprimary')
        later.setFixedHeight(34)
        prepare.setFixedHeight(34)
        prepare.setDefault(True)
        later.clicked.connect(dialog.reject)
        prepare.clicked.connect(dialog.accept)
        row.addWidget(later)
        row.addWidget(prepare)
        v.addLayout(row)
        dialog.adjustSize()
        return dialog.exec() == QDialog.DialogCode.Accepted

    def save_prefix_path(self):
        if not hasattr(self, 'prefix_path'):
            return
        value = self.prefix_path.text().strip()
        if not value:
            self.set_wine_error('Укажи абсолютный путь к папке префикса или нажми «Путь по умолчанию».')
            return
        try:
            wineenv.set_prefix(value)
        except (RuntimeError, ValueError, OSError) as err:
            self.set_wine_error(str(err))
            self.reload_prefix_controls()
            return
        self.set_wine_error('')
        self.set_wine_message('Путь префикса сохранён. Он применяется при следующем запуске.')
        self.reload_prefix_controls()
        self.update_wine_controls()
        self.last = {}
        self.refresh()

    def reset_prefix_path(self):
        try:
            wineenv.set_prefix(None)
        except (RuntimeError, ValueError, OSError) as err:
            self.set_wine_error(str(err))
            return
        self.set_wine_error('')
        self.set_wine_message('Восстановлен путь префикса по умолчанию.')
        self.reload_prefix_controls()
        self.update_wine_controls()
        self.last = {}
        self.refresh()

    def browse_prefix_path(self):
        current = self.prefix_path.text().strip() or str(e.profile())
        directory = QFileDialog.getExistingDirectory(self, 'Выбрать папку префикса Wine', current)
        if directory:
            self.prefix_path.setText(directory)
            self.save_prefix_path()

    def open_prefix_folder(self):
        path = e.profile()
        try:
            if path.exists() and not path.is_dir():
                raise ValueError('Путь префикса указывает на файл, а не на папку.')
            path.mkdir(parents=True, exist_ok=True, mode=0o700)
        except (OSError, ValueError) as err:
            self.set_wine_error(str(err))
            return
        self.set_wine_error('')
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))
        self.reload_prefix_controls()

    def prefix_action(self, action):
        try:
            if action == 'console':
                kind = wineenv.open_console(1, self.conf)
                message = 'Открыта консоль Wine.' if kind == 'terminal' else 'Открыта консоль wineconsole.'
            elif action in ('winecfg', 'regedit'):
                wineenv.open_tool(1, self.conf, action + '.exe')
                message = i18n.text('Started Wine application: {action}.', 'Запущено приложение Wine: {action}.', action=action)
            else:
                return
        except (RuntimeError, ValueError, OSError) as err:
            self.set_wine_error(str(err))
            return
        self.set_wine_error('')
        self.set_wine_message(message)
        self.last = {}
        self.refresh()

    def prepare_prefix(self):
        if getattr(self, 'prefix_preparing', False):
            return
        try:
            if e.running(1, True):
                raise RuntimeError('Сначала полностью закрой BYOND.')
        except (OSError, RuntimeError) as err:
            self.set_wine_error(str(err))
            return
        self.prefix_preparing = True
        self.prefix_prepare.setEnabled(False)
        self.set_wine_error('')
        self.set_wine_message('Подготовка префикса Wine…')
        self.prefix_proc = QProcess(self)
        self.prefix_proc.finished.connect(self.prefix_prepared)
        self.prefix_proc.errorOccurred.connect(self.prefix_prepare_failed)
        self.prefix_proc.start(e.python(), [str(e.BASE / 'wineenv.py'), 'prepare-prefix'])

    def prefix_prepared(self, code, reason):
        if not getattr(self, 'prefix_preparing', False):
            return
        self.prefix_preparing = False
        self.prefix_prepare.setEnabled(True)
        out = bytes(self.prefix_proc.readAllStandardOutput()).decode(errors='replace').strip()
        err = bytes(self.prefix_proc.readAllStandardError()).decode(errors='replace').strip()
        self.reload_prefix_controls()
        self.update_wine_controls()
        if code or reason != QProcess.ExitStatus.NormalExit:
            self.set_wine_error((err or out or 'Не удалось подготовить префикс Wine.')[:300])
            self.set_wine_message('')
        else:
            self.set_wine_error('')
            self.set_wine_message(out or 'Префикс Wine подготовлен.')
        self.last = {}
        self.refresh()

    def prefix_prepare_failed(self, error):
        if error == QProcess.ProcessError.FailedToStart and getattr(self, 'prefix_preparing', False):
            self.prefix_preparing = False
            self.prefix_prepare.setEnabled(True)
            self.set_wine_message('')
            self.set_wine_error('Не удалось запустить подготовку префикса Wine.')

    def environment_changed(self, index=0):
        widget = self.sender()
        if widget is None:
            return
        key = 'web_engine' if widget is self.web_engine_select else 'wine_egl'
        value = widget.currentData()
        if value is None or value == self.conf.get(key):
            return
        self.setting(key, value)
        self.conf = e.load()
        self.update_wine_controls()
        self.set_wine_error('')
        if key == 'web_engine':
            if not wineenv.browser_compatible(self.conf):
                self.set_wine_message('Выбранный движок несовместим с версией BYOND. Проверь совместимость перед запуском.')
            else:
                self.set_wine_message('Движок браузера сохранён. Он применится при следующем запуске.')
        else:
            status = wineenv.egl_status(self.conf)
            if status['ok']:
                self.set_wine_message('Настройка EGL сохранена. Она применится при следующем запуске.')
            else:
                self.set_wine_message(status['detail'])
        self.last = {}
        self.refresh()

    def set_wine_error(self, text=''):
        if not hasattr(self, 'wine_error'):
            return
        self.wine_error.setText(text)
        self.wine_error.setVisible(bool(text))

    def set_wine_message(self, text=''):
        if not hasattr(self, 'wine_message'):
            return
        self.wine_message.setText(text)
        self.wine_message.setVisible(bool(text))

    def wine_version_changed(self, index):
        value = self.wine_select.itemData(index)
        if not value or value == self.conf.get('wine_version'):
            return
        self.setting('wine_version', value)
        self.set_wine_error('')
        self.set_wine_message('Версия Wine сохранена. Она применится при следующем запуске.')
        self.last = {}
        self.refresh()

    def save_wine_path(self):
        value = self.wine_path.text().strip()
        if len(value) > 4096 or any(ch in value for ch in '\x00\r\n'):
            self.set_wine_error('Путь к Wine содержит недопустимые символы.')
            return
        self.set_wine_error('')
        if value != self.conf.get('wine_path', ''):
            self.setting('wine_path', value)
            self.last = {}
            self.refresh()

    def save_wine_text(self, key, widget, normalizer):
        try:
            value = normalizer(widget.text())
        except ValueError as err:
            self.set_wine_error(str(err))
            return
        self.set_wine_error('')
        widget.setText(value)
        if value == self.conf.get(key):
            return
        self.setting(key, value)
        self.set_wine_message('Настройка Wine сохранена.')
        self.last = {}
        self.refresh()

    def save_wine_env(self):
        try:
            value = wineenv.normalize_env(self.wine_env_edit.toPlainText())
        except ValueError as err:
            self.set_wine_error(str(err))
            return
        self.set_wine_error('')
        self.wine_env_edit.setPlainText(value)
        if value != self.conf.get('wine_env'):
            self.setting('wine_env', value)
            self.set_wine_message('Переменные окружения Wine сохранены.')
            self.last = {}
            self.refresh()

    def byond_changed(self, index):
        value = self.byond_select.itemData(index)
        if not value or value == self.conf.get('byond_version'):
            return
        try:
            wineenv.switch_byond(value, self.conf)
        except (RuntimeError, ValueError, OSError) as err:
            self.set_wine_error(str(err))
            self.reload_byond_options()
            return
        self.conf = e.load()
        self.reload_byond_options()
        self.update_wine_controls()
        self.reload_prefix_controls()
        self.set_wine_error('')
        self.set_wine_message(i18n.text('BYOND {value} selected for all profiles.', 'BYOND {value} выбран для всех профилей.', value=value))
        self.last = {}
        self.refresh()

    def _byond_busy(self, busy):
        self.byond_install.setEnabled(not busy)
        self.byond_install_file.setEnabled(not busy)
        self.byond_select.setEnabled(not busy)

    def _start_byond_install(self, version, args, message):
        self.byond_installing = version
        self._byond_busy(True)
        self.set_wine_error('')
        self.set_wine_message(message)
        self.byond_proc = QProcess(self)
        self.byond_proc.finished.connect(self.byond_installed)
        self.byond_proc.errorOccurred.connect(self.byond_install_error)
        self.byond_proc.start(e.python(), [str(e.BASE / 'wineenv.py'), *args])

    def _select_installed_byond(self, version):
        self.reload_byond_options()
        if not wineenv.byond_source(version):
            return False
        index = self.byond_select.findData(version)
        if index >= 0:
            self.byond_select.setCurrentIndex(index)
        if self.conf.get('byond_version') != version:
            self.byond_changed(self.byond_select.currentIndex())
        return True

    def install_byond(self):
        if getattr(self, 'byond_installing', None):
            return
        version, ok = ask_text(
            self, 'Установить BYOND', 'Версия BYOND (например, 516.1694):',
            self.conf.get('byond_version', wineenv.DEFAULT_BYOND))
        version = version.strip()
        if not ok or not version:
            return
        if not wineenv.valid_byond(version):
            show_message(self, 'Укажи версию BYOND в формате 516.1694.')
            return
        if any(e.running(m, True) for m in (0, 1, 2)):
            show_message(self, 'Сначала полностью закрой BYOND.')
            return
        if self._select_installed_byond(version):
            return
        self._start_byond_install(version, ['install-byond', version],
                                  i18n.text('Downloading and installing BYOND {version}…', 'Загрузка и установка BYOND {version}…', version=version))

    def install_byond_file(self):
        if getattr(self, 'byond_installing', None):
            return
        version, ok = ask_text(
            self, 'Установить BYOND из файла', 'Версия BYOND (например, 516.1694):',
            self.conf.get('byond_version', wineenv.DEFAULT_BYOND))
        version = version.strip()
        if not ok or not version:
            return
        if not wineenv.valid_byond(version):
            show_message(self, 'Укажи версию BYOND в формате 516.1694.')
            return
        if any(e.running(m, True) for m in (0, 1, 2)):
            show_message(self, 'Сначала полностью закрой BYOND.')
            return
        if self._select_installed_byond(version):
            return
        path, ok = QFileDialog.getOpenFileName(
            self, 'Выбрать установщик BYOND', str(Path.home()),
            'Установщики BYOND (*.exe);;Все файлы (*)')
        if not ok or not path:
            return
        if not Path(path).is_file():
            show_message(self, 'Файл установщика BYOND не найден.')
            return
        self._start_byond_install(version, ['install-byond-file', version, path],
                                  i18n.text('Installing BYOND {version} from file…', 'Установка BYOND {version} из файла…', version=version))

    def byond_installed(self, code, reason):
        version = getattr(self, 'byond_installing', None)
        self.byond_installing = None
        self._byond_busy(False)
        out = bytes(self.byond_proc.readAllStandardOutput()).decode(errors='replace').strip()
        err = bytes(self.byond_proc.readAllStandardError()).decode(errors='replace').strip()
        if code or reason != QProcess.ExitStatus.NormalExit:
            self.set_wine_error((err or out or 'Не удалось установить BYOND.')[:300])
            self.set_wine_message('')
            self.conf = e.load()
            self.reload_byond_options()
            self.update_wine_controls()
            self.reload_prefix_controls()
            return
        self.conf = e.load()
        self.reload_byond_options()
        self.update_wine_controls()
        self.reload_prefix_controls()
        self.set_wine_error('')
        self.set_wine_message(i18n.text('BYOND {version} installed and selected.', 'BYOND {version} установлен и выбран.', version=version))
        self.last = {}
        self.refresh()

    def byond_install_error(self, error):
        if error == QProcess.ProcessError.FailedToStart and getattr(self, 'byond_installing', None):
            self.byond_installing = None
            self._byond_busy(False)
            self.set_wine_message('')
            self.set_wine_error('Не удалось запустить установщик BYOND.')

    def set_setting_widget(self, key, value):
        if key in e.COLOR_DEFAULTS and key in getattr(self, 'color_controls', {}):
            self.update_color_controls()
            return
        w = self.controls.get(key)
        if w is None:
            return
        w.blockSignals(True)
        if isinstance(w, QComboBox):
            idx = w.findData(value)
            if idx >= 0:
                w.setCurrentIndex(idx)
        elif isinstance(w, QCheckBox):
            w.setChecked(bool(value))
        elif isinstance(w, QLineEdit):
            w.setText(str(value))
        elif isinstance(w, QPlainTextEdit):
            w.setPlainText(str(value))
        w.blockSignals(False)

    def network_settings(self):
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        page = QWidget()
        scroll.setWidget(page)
        v = box(page, gap=6, pad=(0, 0, 8, 6))

        top = box(h=True, gap=6)
        self.proxy_current = label('', 'detail', True)
        top.addWidget(self.proxy_current, 1)
        self.proxy_connect = button('Подключить', 'barprimary')
        self.proxy_connect.setToolTip('Подключить выбранный профиль прокси')
        self.direct_apply = button('Напрямую')
        self.direct_apply.setToolTip('Отключить прокси и работать напрямую')
        self.proxy_extra = button('Опции')
        self.proxy_extra.setToolTip('Маршруты лаунчера, игры и BYOND, обход регионов и консоль прокси')
        for control in (self.proxy_connect, self.direct_apply, self.proxy_extra):
            control.setFixedHeight(30)
            top.addWidget(control)
        v.addLayout(top)

        self.proxy_table = _table(['Профиль', 'Адрес', 'TCP', 'UDP', 'Пинг'], [170, 190, 58, 58, 78])
        self.proxy_table.setToolTip('Выбери профиль. Двойной клик изменит его.')
        self.proxy_table.set_tokens(self.tokens)
        v.addWidget(self.proxy_table)

        actions = box(h=True, gap=6)
        self.proxy_add = button('Добавить')
        self.proxy_edit = button('Изменить')
        self.proxy_remove = button('Удалить')
        self.proxy_test = button('Проверить')
        self.proxy_test.setToolTip('Проверить выбранный профиль')
        self.proxy_test_all = button('Проверить все')
        self.proxy_test_all.setToolTip('Проверить все профили')
        for control in (self.proxy_add, self.proxy_edit, self.proxy_remove,
                        self.proxy_test, self.proxy_test_all):
            control.setFixedHeight(30)
        actions.addWidget(self.proxy_add)
        actions.addWidget(self.proxy_edit)
        actions.addWidget(self.proxy_remove)
        actions.addStretch()
        actions.addWidget(self.proxy_test)
        actions.addWidget(self.proxy_test_all)

        self.direct_apply.clicked.connect(self.apply_direct)
        self.proxy_status = label('')
        self.proxy_status.hide()
        v.addStretch()
        v.addLayout(actions)
        self.pages.addWidget(scroll)

        self.proxy_add.clicked.connect(self.add_profile)
        self.proxy_edit.clicked.connect(self.edit_selected_profile)
        self.proxy_remove.clicked.connect(self.remove_selected_profile)
        self.proxy_connect.clicked.connect(self.connect_selected_profile)
        self.proxy_test.clicked.connect(self.test_selected_profile)
        self.proxy_test_all.clicked.connect(self.test_all_profiles)
        self.proxy_extra.clicked.connect(self.open_proxy_options)
        self.proxy_table.itemSelectionChanged.connect(self.proxy_selection)
        self.proxy_table.cellDoubleClicked.connect(self.edit_selected_profile)

        # Legacy widgets remain available for old callers and tests, but the
        # profile list above is the visible SOCKS5 interface.
        self.legacy_proxy = QWidget(self)
        self.legacy_proxy.hide()
        legacy_row = box(self.legacy_proxy, h=True, gap=8, pad=0)
        self.proxy_input = QLineEdit()
        self.proxy_input.setAccessibleName('Адрес и порт SOCKS5')
        self.proxy_input.setPlaceholderText('Адрес:порт, например 127.0.0.1:1080')
        self.proxy_input.setMaxLength(320)
        self.proxy_input.setClearButtonEnabled(True)
        self.proxy_apply = button('Сохранить и проверить')
        legacy_row.addWidget(self.proxy_input, 1)
        legacy_row.addWidget(self.proxy_apply)
        self.proxy_input.returnPressed.connect(self.apply_proxy)
        self.proxy_apply.clicked.connect(self.apply_proxy)

        self._profiles_loading = False
        self.proxy_testing = False
        self.proxy_test_queue = []
        self.proxy_test_pending = set()
        self.proxy_test_ids = []
        self.proxy_test_current = None
        self.profile_results = {}
        self.proxy_profile_check = QProcess(self)
        self.proxy_profile_check.finished.connect(self._profile_test_finished)
        self.proxy_profile_check.errorOccurred.connect(self._profile_test_error)
        self.proxy_check = QProcess(self)
        self.proxy_check.finished.connect(self.proxy_result)
        self.proxy_check.errorOccurred.connect(self.proxy_failure)

        last = connection.previous()
        if last:
            self.proxy_input.setText(last.address)
        self.network_state()
        self.refresh_profiles()

    def network_state(self):
        try:
            route = connection.selected()
        except RuntimeError:
            return
        direct = route == connection.DIRECT
        self.direct_apply.setEnabled(not direct)
        self.proxy_apply.setText('Включить и проверить' if direct else 'Сохранить и проверить')
        if direct:
            current = 'Прямое подключение'
        else:
            profile = next((item for item in connection.profiles() if item.id == connection.active_profile_id()), None)
            name = profile.name if profile else route.address
            current = i18n.text('Active profile: {name} ({address})', 'Активный профиль: {name} ({address})',
                                name=name, address=route.address)
        self.proxy_current.setText(current)
        if hasattr(self, 'proxy_connect'):
            self._set_profile_buttons()

    def open_proxy_options(self):
        dialog = getattr(self, 'proxy_options', None)
        if dialog is None:
            dialog = ProxyOptionsDialog(self, on_change=self.proxy_options_changed,
                                        on_console=self.open_proxy_console)
            dialog.finished.connect(lambda _: setattr(self, 'proxy_options', None))
            self.proxy_options = dialog
        dialog.show()
        dialog.raise_()
        dialog.activateWindow()

    def proxy_options_changed(self):
        try:
            self.conf = e.load()
        except RuntimeError:
            pass
        self.network_state()
        self.last = {}
        self.action_text()
        self.refresh()

    def open_proxy_console(self):
        dialog = getattr(self, 'proxy_console', None)
        if dialog is None:
            dialog = ProxyConsoleDialog(self)
            self.proxy_console = dialog
        dialog.show()
        dialog.raise_()
        dialog.activateWindow()

    def apply_direct(self):
        if self.busy:
            return
        try:
            connection.save_direct()
        except OSError:
            return
        byonix_log.write('proxy', 'Direct connection', 'info')
        self.network_state()
        self.refresh_profiles()
        self.last = {}
        self.action_text()
        self.refresh()

    def apply_proxy(self):
        if self.busy or not self.proxy_apply.isEnabled():
            return
        try:
            endpoint = connection.save(self.proxy_input.text())
        except (ValueError, OSError):
            return
        self.proxy_input.setText(endpoint.address)
        self.network_state()
        self.refresh_profiles()
        self.direct_apply.setEnabled(False)
        self.proxy_input.setEnabled(False)
        self.proxy_apply.setEnabled(False)
        self.proxy_check.start(e.python(), ['-B', str(e.BASE / 'connection.py'), 'test'])
        self.last = {}
        self.action_text()

    def proxy_failure(self, err):
        if err == QProcess.ProcessError.FailedToStart:
            self.proxy_result(1, None)

    def proxy_result(self, code, reason):
        self.proxy_input.setEnabled(True)
        self.proxy_apply.setEnabled(True)
        self.network_state()
        msg = bytes(self.proxy_check.readAllStandardError()).decode(errors='replace').strip()
        ok = not code and reason == QProcess.ExitStatus.NormalExit
        self.refresh()

    def selected_profile_id(self):
        items = self.proxy_table.selectedItems()
        return items[0].data(Qt.ItemDataRole.UserRole) if items else ''

    def _profile_row(self, profile_id):
        for row in range(self.proxy_table.rowCount()):
            item = self.proxy_table.item(row, 0)
            if item and item.data(Qt.ItemDataRole.UserRole) == profile_id:
                return row
        return -1

    def _format_ms(self, value):
        if value is None:
            return i18n.text('n/a', 'н/д')
        return i18n.tr('<1 мс') if value < 1 else i18n.text('{value:.0f} ms', '{value:.0f} мс', value=value)

    def _update_profile_row(self, profile_id):
        row = self._profile_row(profile_id)
        if row < 0:
            return
        checking = self.proxy_testing and (profile_id in self.proxy_test_pending
                                           or profile_id == self.proxy_test_current)
        result = self.profile_results.get(profile_id)
        active = profile_id == connection.active_profile_id()
        tokens = self.tokens
        not_checked = i18n.text('Not checked.', 'Не проверялся.')
        tcp_text = '-'
        udp_text = '-'
        ping_text = '-'
        tcp_color = udp_color = ping_color = tokens.faint
        tcp_tip = udp_tip = not_checked
        ping_tip = i18n.tr('Задержка TCP.')
        if checking:
            tcp_text = udp_text = ping_text = '…'
            tcp_color = udp_color = ping_color = tokens.muted
            tcp_tip = udp_tip = i18n.text('Checking profile…', 'Проверка профиля…')
        elif result:
            error = str(result.get('error') or '')
            tcp = result.get('tcp_ms')
            connect = result.get('connect_ms')
            tcp_details = []
            if tcp is not None:
                tcp_details.append(i18n.text('TCP RTT {value}', 'TCP RTT {value}', value=self._format_ms(tcp)))
            if connect is not None:
                tcp_details.append(i18n.text('TCP connect {value}', 'TCP connect {value}', value=self._format_ms(connect)))
            if error:
                tcp_details.append(error)
            tcp_ok = not error and tcp is not None and connect is not None
            tcp_text = 'OK' if tcp_ok else 'FAIL'
            tcp_color = tokens.success if tcp_ok else tokens.danger
            tcp_tip = '; '.join(tcp_details) or tcp_text
            if result.get('udp_ok'):
                udp_text = 'OK'
                udp_color = tokens.success
                udp_tip = 'UDP OK'
            elif result.get('udp_error'):
                udp_text = 'FAIL'
                udp_color = tokens.danger
                udp_tip = result['udp_error']
            elif tcp_ok:
                udp_text = 'FAIL'
                udp_color = tokens.danger
                udp_tip = i18n.text('UDP is unavailable.', 'UDP недоступен.')
            value = tcp if tcp is not None else connect
            if value is not None:
                ping_text = self._format_ms(value)
                ping_color = (tokens.success if value <= 60 else
                              tokens.warning if value <= 120 else tokens.danger)
            else:
                ping_color = tokens.danger if error else tokens.faint
        elif active:
            tcp_tip = udp_tip = i18n.text('Profile selected. Check the connection.', 'Профиль выбран. Проверь подключение.')
        for column, text, text_color, tooltip in ((2, tcp_text, tcp_color, tcp_tip),
                                                  (3, udp_text, udp_color, udp_tip),
                                                  (4, ping_text, ping_color, ping_tip)):
            cell = self.proxy_table.item(row, column)
            if cell is None:
                cell = QTableWidgetItem()
                self.proxy_table.setItem(row, column, cell)
            cell.setText(text)
            cell.setToolTip(tooltip)
            cell.setForeground(QColor(text_color))
        name_item = self.proxy_table.item(row, 0)
        address_item = self.proxy_table.item(row, 1)
        if name_item is not None:
            name_item.setForeground(QColor(tokens.success if active else tokens.text))
            name_item.setToolTip(name_item.text())
        if address_item is not None:
            address_item.setForeground(QColor(tokens.text))
            address_item.setToolTip(address_item.text())

    def refresh_profiles(self, select=None):
        if not hasattr(self, 'proxy_table'):
            return
        profiles = connection.profiles()
        active_id = connection.active_profile_id()
        selected = active_id if select is None else select
        ids = {profile.id for profile in profiles}
        if selected not in ids:
            selected = ''
        self._profiles_loading = True
        table = self.proxy_table
        table.setUpdatesEnabled(False)
        table.blockSignals(True)
        table.clearContents()
        table.setRowCount(len(profiles))
        table.reset_hover()
        for row, profile in enumerate(profiles):
            values = [profile.name, profile.address, '', '', '']
            for column, text in enumerate(values):
                item = QTableWidgetItem(text)
                item.setData(Qt.ItemDataRole.UserRole, profile.id)
                item.setToolTip(text)
                table.setItem(row, column, item)
            self._update_profile_row(profile.id)
        table.clearSelection()
        if selected:
            row = self._profile_row(selected)
            if row >= 0:
                table.setCurrentCell(row, 0)
                table.selectRow(row)
        table.blockSignals(False)
        table.setUpdatesEnabled(True)
        table.fit_height()
        self._profiles_loading = False
        self.proxy_selection()

    def _set_profile_buttons(self):
        profile_id = self.selected_profile_id()
        selected = bool(profile_id)
        busy = self.proxy_testing
        active = bool(profile_id) and profile_id == connection.active_profile_id()
        self.proxy_add.setEnabled(not busy)
        self.proxy_edit.setEnabled(selected and not busy)
        self.proxy_remove.setEnabled(selected and not busy)
        if hasattr(self, 'proxy_connect'):
            self.proxy_connect.setEnabled(selected and not busy and not active)
        self.proxy_test.setEnabled(selected and not busy)
        self.proxy_test_all.setEnabled(self.proxy_table.rowCount() > 0 and not busy)

    def proxy_selection(self):
        if getattr(self, '_profiles_loading', False):
            return
        self._set_profile_buttons()

    def connect_selected_profile(self):
        if self.proxy_testing:
            return
        profile_id = self.selected_profile_id()
        if not profile_id or profile_id == connection.active_profile_id():
            return
        self.activate_profile(profile_id)

    def activate_profile(self, profile_id):
        try:
            connection.activate_profile(profile_id)
        except (RuntimeError, ValueError, OSError):
            return False
        self.network_state()
        profile = connection.find_profile(profile_id)
        byonix_log.write('proxy', 'Connected profile ' + (profile.name if profile else profile_id), 'info')
        self._set_profile_buttons()
        self.last = {}
        self.action_text()
        self.refresh()
        return True

    def add_profile(self):
        if self.proxy_testing:
            return
        dialog = ProxyProfileDialog(self)
        if dialog.exec() != QDialog.DialogCode.Accepted or not dialog.profile:
            return
        data = dialog.profile
        try:
            profile = connection.upsert_profile(
                data['name'], data['host'], data['port'], data['username'], data['password'])
        except (ValueError, RuntimeError, OSError) as err:
            show_message(self, str(err))
            return
        byonix_log.write('proxy', f'Added profile {profile.name} ({profile.address})', 'info')
        self.profile_results.pop(profile.id, None)
        self.refresh_profiles(select=profile.id)
        self.network_state()
        self.last = {}
        self.action_text()
        self.refresh()

    def edit_selected_profile(self, *_):
        if self.proxy_testing:
            return
        profile_id = self.selected_profile_id()
        profile = connection.find_profile(profile_id) if profile_id else None
        if profile is None:
            return
        dialog = ProxyProfileDialog(self, {
            'id': profile.id, 'name': profile.name, 'host': profile.host,
            'port': profile.port, 'username': profile.username, 'password': profile.password,
        })
        if dialog.exec() != QDialog.DialogCode.Accepted or not dialog.profile:
            return
        data = dialog.profile
        was_active = connection.active_profile_id() == profile.id
        try:
            updated = connection.upsert_profile(
                data['name'], data['host'], data['port'], data['username'], data['password'],
                profile_id=profile.id)
            if was_active:
                connection.activate_profile(updated.id)
        except (ValueError, RuntimeError, OSError) as err:
            show_message(self, str(err))
            return
        byonix_log.write('proxy', f'Edited profile {updated.name} ({updated.address})', 'info')
        self.profile_results.pop(updated.id, None)
        self.refresh_profiles(select=updated.id)
        self.network_state()
        self.last = {}
        self.action_text()
        self.refresh()

    def remove_selected_profile(self):
        if self.proxy_testing:
            return
        profile_id = self.selected_profile_id()
        if not profile_id:
            return
        profiles = connection.profiles()
        index = next((i for i, profile in enumerate(profiles) if profile.id == profile_id), -1)
        if index < 0:
            return
        was_active = connection.active_profile_id() == profile_id
        try:
            remaining = connection.delete_profile(profile_id)
        except (ValueError, RuntimeError, OSError) as err:
            show_message(self, str(err))
            return
        self.profile_results.pop(profile_id, None)
        select = ''
        if was_active:
            try:
                connection.save_direct()
            except OSError:
                pass
            if remaining:
                select = remaining[min(index, len(remaining) - 1)].id
        else:
            active = connection.active_profile_id()
            select = active if active in {profile.id for profile in remaining} else ''
        byonix_log.write('proxy', f'Deleted profile {profile_id}', 'info')
        self.refresh_profiles(select=select)
        self.network_state()
        self.last = {}
        self.action_text()
        self.refresh()

    def test_selected_profile(self):
        profile_id = self.selected_profile_id()
        if profile_id:
            self._test_profiles([profile_id])

    def test_all_profiles(self):
        ids = [profile.id for profile in connection.profiles()]
        if ids:
            self._test_profiles(ids)

    def _test_profiles(self, ids):
        if self.proxy_testing or not ids:
            return
        self.proxy_testing = True
        self.proxy_test_ids = list(ids)
        self.proxy_test_queue = list(ids)
        self.proxy_test_pending = set(ids)
        self.proxy_test_current = None
        for profile_id in ids:
            self.profile_results.pop(profile_id, None)
            self._update_profile_row(profile_id)
        self._set_profile_buttons()
        self._start_next_profile_test()

    def _start_next_profile_test(self):
        if not self.proxy_testing:
            return
        if not self.proxy_test_queue:
            self.proxy_testing = False
            self.proxy_test_current = None
            self.proxy_test_pending.clear()
            self._set_profile_buttons()
            return
        profile_id = self.proxy_test_queue.pop(0)
        profile = connection.find_profile(profile_id)
        if profile is None:
            self.proxy_test_pending.discard(profile_id)
            self._start_next_profile_test()
            return
        self.proxy_test_current = profile_id
        self._update_profile_row(profile_id)
        payload = json.dumps({'host': profile.host, 'port': profile.port,
                              'username': profile.username, 'password': profile.password},
                             ensure_ascii=False).encode('utf-8')
        self.proxy_profile_check.start(
            e.python(), ['-B', str(e.BASE / 'connection.py'), 'profile-test'])
        self.proxy_profile_check.write(payload)
        self.proxy_profile_check.closeWriteChannel()

    def _profile_test_error(self, error):
        if error == QProcess.ProcessError.FailedToStart and self.proxy_test_current:
            self._complete_profile_test(
                self.proxy_test_current,
                {'tcp_ms': None, 'connect_ms': None, 'udp_ok': False,
                 'udp_error': '', 'error': 'Не удалось запустить проверку прокси.'})

    def _profile_test_finished(self, code, status):
        profile_id = self.proxy_test_current
        if not profile_id:
            return
        raw = bytes(self.proxy_profile_check.readAllStandardOutput()).decode(errors='replace').strip()
        err = bytes(self.proxy_profile_check.readAllStandardError()).decode(errors='replace').strip()
        result = None
        if raw:
            try:
                parsed = json.loads(raw)
                if isinstance(parsed, dict):
                    result = parsed
            except ValueError:
                result = None
        if result is None:
            result = {'tcp_ms': None, 'connect_ms': None, 'udp_ok': False,
                      'udp_error': '', 'error': err[:160] or 'Проверка профиля прервана.'}
        self._complete_profile_test(profile_id, result)

    def _complete_profile_test(self, profile_id, result):
        if profile_id != self.proxy_test_current:
            return
        self.proxy_test_current = None
        self.proxy_test_pending.discard(profile_id)
        self.profile_results[profile_id] = {
            'tcp_ms': result.get('tcp_ms'),
            'connect_ms': result.get('connect_ms'),
            'udp_ok': bool(result.get('udp_ok')),
            'udp_error': str(result.get('udp_error') or ''),
            'error': str(result.get('error') or ''),
        }
        self._update_profile_row(profile_id)
        QTimer.singleShot(0, self._start_next_profile_test)

    def checks(self):
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        page = QWidget()
        scroll.setWidget(page)
        v = box(page, gap=10, pad=(0, 0, 10, 8))
        head = box(h=True, gap=10)
        self.diagtitle = label('', 'detail')
        head.addWidget(self.diagtitle)
        head.addStretch()
        self.monitor = Monitor()
        self.monitor.set_theme(self.tokens)
        hud = QCheckBox('Монитор FPS')
        hud.setToolTip('FPS и кадр поверх игры.')
        hud.setChecked(self.conf['monitor'])
        hud.toggled.connect(lambda on: self.setting('monitor', on))
        hud.toggled.connect(self.monitor.toggle)
        self.monitor.toggle(hud.isChecked())
        self.controls['monitor'] = hud
        refresh = button('Обновить')
        refresh.setToolTip('Обновить диагностику сейчас')
        refresh.clicked.connect(self.refresh)
        head.addWidget(hud, 0, Qt.AlignmentFlag.AlignVCenter)
        head.addWidget(refresh, 0, Qt.AlignmentFlag.AlignVCenter)
        v.addLayout(head)

        self.diag_table = _table(['Компонент', 'Описание', 'Статус'], [170, 0, 96], stretch=1)
        self.diag_table.setWordWrap(True)
        self.diag_table.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self.diag_table.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        v.addWidget(self.diag_table)

        statusline = QWidget()
        sl = box(statusline, h=True, gap=12, pad=0)
        self.stat = label('Сканирование…', 'status')
        self.info = label('', 'info', True)
        self.info.setToolTip('Чат пуст: OOC → Fix chat. Интерфейс: OOC → Refresh TGUI.')
        self.info.hide()
        sl.addWidget(self.stat)
        sl.addWidget(self.info, 1)
        v.addWidget(statusline)

        self.service_box = QWidget()
        self.service_box.hide()
        sv = box(self.service_box, h=True, gap=6, pad=0)
        self.service_note = label('', 'hint', True)
        sv.addWidget(self.service_note, 1)
        self.service_start = button('Включить')
        self.service_stop = button('Выключить')
        self.service_restart = button('Перезапустить')
        for control in (self.service_start, self.service_stop, self.service_restart):
            control.setFixedHeight(30)
            sv.addWidget(control)
        self.service_start.clicked.connect(lambda: self.service_request('start'))
        self.service_stop.clicked.connect(lambda: self.service_request('stop'))
        self.service_restart.clicked.connect(lambda: self.service_request('restart'))
        self.service_proc = QProcess(self)
        self.service_proc.finished.connect(self.service_finished)
        self.service_proc.errorOccurred.connect(self.service_error)
        self.service_action = ''
        self.service_known = {}
        if e.LOCAL_UNIT:
            self.service_box.show()
            self.service_note.setText('Локальная служба: ' + e.LOCAL_UNIT)
            for control in (self.service_start, self.service_stop, self.service_restart):
                control.setEnabled(False)
        v.addWidget(self.service_box)

        self.check_timer = QTimer(self)
        self.check_timer.setInterval(5000)
        self.check_timer.timeout.connect(self._auto_refresh_check)
        self.check_timer.start()

        self.metrics = label('', 'mono', True)
        self.metrics.hide()
        v.addWidget(self.metrics)
        self.rec = button('Восстановить реестр')
        self.rec.clicked.connect(self.restore)
        clear = button('Сбросить кэш серверов')
        clear.setFixedHeight(30)
        clear.clicked.connect(self.clear_server_cache)
        v.addLayout(row(clear, None, self.rec))
        self.pages.addWidget(scroll)

    def apply_theme(self):
        self.tokens = theme.apply(QApplication.instance(), self.conf.get('ui_theme', 'byonix'), ASSETS, self.conf)
        if hasattr(self, 'stations'):
            self.stations.set_theme(self.tokens)
        if hasattr(self, 'favorites'):
            self.favorites.set_theme(self.tokens)
        if hasattr(self, 'proxy_table'):
            self.proxy_table.set_tokens(self.tokens)
        if hasattr(self, 'monitor'):
            self.monitor.set_theme(self.tokens)
        self.update_color_controls()
        self.recolor_checks()
        self.update()

    def system_theme_changed(self, *_):
        if self.conf.get('ui_theme', 'byonix') == 'system':
            self.apply_theme()

    def _diagnostic_label(self, key):
        mapping = {
            'BYOND · Dream Seeker': 'BYOND',
            'Wine · EGL': 'EGL в Wine',
            'Реестр Wine': 'Реестр Wine',
            'Браузер WebView2': 'Браузер',
            'Браузер IE': 'Браузер',
            'Прямое подключение': 'Сеть',
            connection.LABEL: 'Прокси',
            'sing-box': 'sing-box',
            'Radmin VPN': 'Radmin VPN',
        }
        if key.startswith('Графика · '):
            return 'Графика'
        if key == e.CHROMIUM_LABEL or key.endswith(' · BYOND 516+'):
            return 'Панели Chromium'
        return mapping.get(key, key)

    def _diagnostic_items(self, data=None):
        data = data or self.last
        items = list(data.get('diagnostics') or [])
        if items:
            return items
        items = []
        for key, ok in (data.get('checks') or {}).items():
            items.append(dict(label=self._diagnostic_label(key), status='ok' if ok else 'error',
                              detail='' if ok else i18n.text('Component is unavailable.', 'Компонент недоступен.')))
        return items

    def _diagnostic_colors(self, status):
        tokens = self.tokens
        color = (tokens.success if status == 'ok' else
                 tokens.warning if status == 'warn' else
                 tokens.danger if status == 'error' else tokens.muted)
        detail = tokens.muted if status == 'ok' else color
        return tokens.text, detail, color

    def _render_diagnostics(self, items, state_text=None):
        states = state_text or {'ok': 'Готов', 'warn': 'Внимание', 'error': 'Ошибка'}
        table = self.diag_table
        table.setUpdatesEnabled(False)
        table.setRowCount(len(items))
        for row, item in enumerate(items):
            status = item.get('status', 'error')
            name_color, detail_color, status_color = self._diagnostic_colors(status)
            values = [i18n.tr(item.get('label', '')),
                      i18n.tr(item.get('detail', '')) if item.get('detail') else '',
                      i18n.tr(states.get(status, states['error']))]
            colors = [name_color, detail_color, status_color]
            for column, (text, color) in enumerate(zip(values, colors)):
                cell = QTableWidgetItem(text)
                cell.setForeground(QColor(color))
                cell.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable)
                table.setItem(row, column, cell)
        table.setUpdatesEnabled(True)
        table.fit_height()

    def _recolor_diagnostics(self):
        items = self._diagnostic_items()
        if not hasattr(self, 'diag_table') or self.diag_table.rowCount() != len(items):
            if hasattr(self, 'diag_table'):
                self._render_diagnostics(items)
            return
        for row, item in enumerate(items):
            status = item.get('status', 'error')
            colors = self._diagnostic_colors(status)
            for column, color in zip((0, 1, 2), colors):
                cell = self.diag_table.item(row, column)
                if cell is not None:
                    cell.setForeground(QColor(color))

    def recolor_checks(self):
        self._recolor_diagnostics()

    def _auto_refresh_check(self):
        if (self.pages.currentIndex() == 2 and not self.busy
                and self.checker.state() == QProcess.ProcessState.NotRunning):
            self.refresh()

    def switch(self, i):
        self.pages.setCurrentIndex(i)
        if i in self.settings_targets:
            self.settings_host.show()
            self.settings_current = i
            self.settings_tabs.button(self.settings_targets.index(i)).setChecked(True)
            self.tabs.button(1).setChecked(True)
        else:
            self.settings_host.hide()
            if self.tabs.button(i) is not None:
                self.tabs.button(i).setChecked(True)
        if i == 0:
            self.favorites.populate()
        if i == 2:
            self.refresh()
            if e.LOCAL_UNIT and self.service_proc.state() == QProcess.ProcessState.NotRunning:
                self.service_request('')
        if i == 4 and hasattr(self, 'proxy_table'):
            self.proxy_table.setFocus()
        if i == 8 and hasattr(self, 'log_viewer'):
            self.refresh_logs()
        if i == 3:
            self.stations.populate()
            self.stations.query.setFocus()
        self.star_state()
        self.action_text()

    def set_info(self, text):
        self.info.setText(text)
        self.info.setVisible(bool(text))

    def action_text(self):
        if self.busy:
            return
        self.start.setText('Прямое подключение')
        if hasattr(self, 'byond'):
            self.byond.setEnabled(not self.stopping)
        if hasattr(self, 'byond_accounts'):
            self.byond_accounts.setEnabled(not self.stopping)
        if hasattr(self, 'stop_byond'):
            self.stop_byond.setEnabled(not self.stopping)

    def update_account_button(self):
        if not hasattr(self, 'byond_accounts'):
            return
        try:
            name = wineenv.account_name()
        except (OSError, RuntimeError):
            name = ''
        if name:
            short = name if len(name) <= 18 else name[:17] + '…'
            self.byond_accounts.setText(f'{short} (BYOND)')
            self.byond_accounts.setToolTip(i18n.text('BYOND account: {name}. Open BYOND and key management',
                                                       'Аккаунт BYOND: {name}. Открыть BYOND и управление ключами', name=name))
        else:
            self.byond_accounts.setText('Аккаунты BYOND')
            self.byond_accounts.setToolTip('Открыть BYOND, вход в аккаунт и управление ключами')

    def close_byond(self):
        if self.busy or self.stopping:
            return
        self.stopping = True
        self.stop_byond.setEnabled(False)
        self.byond.setEnabled(False)
        self.byond_accounts.setEnabled(False)
        self.set_info('Закрытие BYOND…')
        self.stop_proc = QProcess(self)
        self.stop_proc.finished.connect(self.stop_finished)
        self.stop_proc.errorOccurred.connect(self.stop_error)
        self.stop_proc.start(e.python(), [str(e.BASE / 'launch.py'), 'stop'])

    def stop_finished(self, code, status):
        self.stopping = False
        out = bytes(self.stop_proc.readAllStandardOutput()).decode(errors='replace').strip()
        err = bytes(self.stop_proc.readAllStandardError()).decode(errors='replace').strip()
        self.update_account_button()
        self.action_text()
        self.set_info((err or out or ('BYOND закрыт' if not code else 'Не удалось закрыть BYOND.'))[:140])
        self.last = {}
        QTimer.singleShot(200, self.refresh)

    def stop_error(self, error):
        if error == QProcess.ProcessError.FailedToStart:
            self.stopping = False
            self.action_text()
            self.set_info('Не удалось запустить закрытие BYOND.')

    def service_request(self, action=''):
        if not e.LOCAL_UNIT:
            return
        if self.service_proc.state() != QProcess.ProcessState.NotRunning:
            return
        self.service_action = action
        for control in (self.service_start, self.service_stop, self.service_restart):
            control.setEnabled(False)
        self.service_note.setText('Проверка локальной службы…' if not action
                                  else 'Операция с локальной службой…')
        args = ['local', action] if action else ['local-status']
        self.service_proc.start(e.python(), [str(e.BASE / 'launch.py'), *args])

    def service_apply(self, data, action=''):
        self.service_known = data if isinstance(data, dict) else {}
        data = self.service_known
        unit = data.get('unit') or e.LOCAL_UNIT
        active = bool(data.get('active'))
        state = data.get('state') or ('active' if active else 'inactive')
        title = 'активна' if active else ('остановлена' if state in ('inactive', 'failed', '') else state)
        self.service_note.setText(i18n.text('Local service: {unit}, {title}', 'Локальная служба: {unit}, {title}',
                                            unit=unit, title=i18n.tr(title)))
        self.service_start.setEnabled(not active)
        self.service_stop.setEnabled(active)
        self.service_restart.setEnabled(True)
        if action:
            names = {'start': 'включение', 'stop': 'выключение', 'restart': 'перезапуск'}
            self.set_info(i18n.text('Service: {action} completed.', 'Служба: {action} выполнено.',
                                    action=i18n.tr(names.get(action, action))))

    def service_finished(self, code, status):
        out = bytes(self.service_proc.readAllStandardOutput()).decode(errors='replace').strip()
        err = bytes(self.service_proc.readAllStandardError()).decode(errors='replace').strip()
        action = self.service_action
        if code:
            self.service_apply(self.service_known, '')
            self.set_info((err or out or 'Не удалось управлять локальной службой.')[:140])
            return
        lines = out.splitlines()
        try:
            data = json.loads(lines[-1]) if lines else {}
        except ValueError:
            data = {}
        self.service_apply(data, action)
        if action:
            QTimer.singleShot(350, lambda: self.service_request(''))

    def service_error(self, error):
        if error == QProcess.ProcessError.FailedToStart:
            for control in (self.service_start, self.service_stop, self.service_restart):
                control.setEnabled(True)
            self.service_note.setText('Ошибка проверки локальной службы')

    def open_byond_accounts(self, hide_after=False):
        if self.busy or self.stopping:
            return
        if hasattr(self, 'pager_hide_timer'):
            self.pager_hide_timer.stop()
        if hasattr(self, 'accounts_proc') and self.accounts_proc.state() != QProcess.ProcessState.NotRunning:
            return
        if self.conf.get('proxy_debug'):
            self.open_proxy_console()
        self.accounts_proc = QProcess(self)
        environment = QProcessEnvironment.systemEnvironment()
        environment.insert('BYONIX_AUTO_PROVISION', '1')
        self.accounts_proc.setProcessEnvironment(environment)
        self.accounts_proc.finished.connect(lambda code, status: self.accounts_finished(code, status, hide_after))
        self.accounts_proc.start(e.python(), [str(e.BASE / 'launch.py'), 'pager'])

    def accounts_finished(self, code, status, hide_after):
        out = bytes(self.accounts_proc.readAllStandardOutput()).decode(errors='replace').strip()
        err = bytes(self.accounts_proc.readAllStandardError()).decode(errors='replace').strip()
        self.update_account_button()
        if code:
            self.set_info((err or out or 'Не удалось открыть BYOND.')[:160])
            return
        self.set_info(out[:110])
        if hide_after:
            if not hasattr(self, 'pager_hide_timer'):
                self.pager_hide_timer = QTimer(self)
                self.pager_hide_timer.timeout.connect(self.hide_pager_tick)
            self.pager_hide_left = 35
            self.pager_hide_timer.start(800)
        else:
            for delay in (300, 1200, 3000):
                QTimer.singleShot(delay, lambda: session.show_pager(1))

    def hide_pager_tick(self):
        hidden = session.hide_pager(1)
        self.pager_hide_left -= 1
        if hidden or self.pager_hide_left <= 0:
            self.pager_hide_timer.stop()

    def startup_prepare(self):
        if not self.isVisible():
            return
        if not getattr(self, '_servers_started', False):
            self._servers_started = True
            if self.stations.reload.isEnabled() and not self.busy:
                self.stations.refresh_all()
        self._autostart_after_provision = bool(self.conf.get('autostart_byond', True))
        try:
            missing = provision.missing(self.conf)
        except (OSError, RuntimeError, ValueError):
            missing = []
        if missing:
            self.start_provision()
        elif self._autostart_after_provision:
            self._autostart_after_provision = False
            self.autostart_byond()

    def autostart_byond(self):
        if not self.conf.get('autostart_byond', True):
            return
        if self.busy or not self.isVisible():
            return
        if e.running(1, True) or e.running(2, True):
            for delay in (300, 1200):
                QTimer.singleShot(delay, lambda: session.hide_pager(1))
            return
        self.open_byond_accounts(hide_after=True)

    def showEvent(self, event):
        super().showEvent(event)
        if not getattr(self, '_startup_done', False):
            self._startup_done = True
            QTimer.singleShot(300, self.startup_prepare)

    def launch_mode(self, mode, pager=False):
        if self.busy:
            return
        if self.mode != mode or self.last.get('mode') != mode:
            self.pending = (mode, pager)
            self.choose(mode)
            return
        self.pending = None
        self.launch(pager=pager)

    def primary(self):
        if self.busy:
            return
        page = self.pages.currentIndex()
        if page == 4:
            self.switch(0)
            return
        if page == 3:
            if self.stations.selected():
                self.stations.choose()
            else:
                self.choose(1)
                self.switch(0)
        elif page == 0:
            self.open_direct()

    def open_direct(self):
        if self.busy:
            return
        dialog = DirectConnectDialog(self)
        if dialog.exec() == QDialog.DialogCode.Accepted and dialog.url:
            self.connect_url(dialog.url)

    def show_server_players(self, url):
        rows, _ = hub.cached()
        name = rows.get(url, {}).get('name') or url[8:]
        byonix_log.write('network', f'Player request {url}', 'info')
        dialog = ServerPlayersDialog(self, url, name)
        dialog.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        self.players_dialog = dialog
        dialog.show()
        dialog.raise_()
        dialog.activateWindow()

    def open_add_favorite(self):
        dialog = AddFavoriteDialog(self)
        if dialog.exec() == QDialog.DialogCode.Accepted and dialog.url:
            self.favorites.reload()
            self.stations.reload_favorites()
            self.star_state()

    def reload_home(self):
        self.favorites.reload()
        if self.stations.reload.isEnabled() and not self.busy:
            self.stations.refresh_all()

    def on_stations_loaded(self):
        self.favorites.reload()
        self.star_state()

    def on_stars_changed(self):
        self.favorites.reload()
        if hasattr(self, 'stations'):
            self.stations.reload_favorites()
        self.star_state()

    def connect_url(self, value):
        if self.busy:
            return
        url = hub.address(value)
        if not url:
            self.accept_url(value)
            return
        self.banner.url.setText(url)
        self.choose(1)
        self.switch(0)
        self.launch_mode(1)

    def star_state(self, *_):
        url = hub.address(self.banner.url.text())
        saved = url in self.stations.stars if hasattr(self, 'stations') else False
        self.banner.star.setEnabled(bool(url))
        self.banner.star.setText('★' if saved else '☆')
        self.banner.star.setToolTip('Убрать из избранного' if saved else 'В избранное')
        self.action_text()

    def toggle_star(self):
        try:
            self.stations.toggle_url(hub.address(self.banner.url.text()))
        except OSError:
            self.set_info('Не удалось сохранить избранное.')
        self.star_state()

    def accept_url(self, value):
        if self.busy:
            return
        try:
            url = hub.address(value)
        except ValueError:
            url = ''
        if not url:
            self.set_info('Некорректная ссылка BYOND. Проверь адрес и порт.')
            return
        self.banner.url.setText(url)
        self.choose(1)
        self.switch(0)
        self.set_info('Проверь адрес перед запуском. Открытая игра продолжит работу.')

    def choose(self, i):
        self.modes.button(i).setChecked(True)
        self.banner.choose(i)
        self.conf['mode'] = i
        self.native_key = 'native_online' if i == 1 else 'native_local'
        self.banner.native.blockSignals(True)
        self.banner.native.setChecked(self.conf[self.native_key])
        self.banner.native.blockSignals(False)
        self.banner.native.setEnabled(not (self.last.get('mode') == i and self.last.get('game')))
        self.mode = i
        self.save()
        self.action_text()
        self.refresh()

    def save(self, *args):
        self.conf['address'] = self.banner.url.text().strip()
        e.save(self.conf)

    def set_native(self, on):
        self.setting(self.native_key, on)
        self.last = {}
        self.action_text()
        self.refresh()

    def setting(self, k, v):
        self.conf[k] = v
        if k == 'theme':
            self.conf['chat_theme'] = ''
            self.set_setting_widget('chat_theme', '')
        if k == 'ui_theme':
            self.set_setting_widget('ui_theme', v)
        if k == 'ui_theme' or k in e.COLOR_DEFAULTS:
            self.apply_theme()
        if k in ('wine_version', 'wine_path', 'renderer', 'byond_version', 'web_engine', 'wine_egl') and hasattr(self, 'wine_note'):
            self.update_wine_controls()
        if k == 'log_enabled' and hasattr(self, 'log_category_boxes'):
            self._refresh_categories_enabled()
        self.save()

    def report(self):
        states = {'ok': 'Готов', 'warn': 'Внимание', 'error': 'Ошибка'}
        info = [f'Byonix: {i18n.tr(e.NAMES[self.mode])}']
        for item in self._diagnostic_items():
            line = f'{i18n.tr(item.get("label", ""))}: {i18n.tr(states.get(item.get("status"), "Ошибка"))}'
            detail = item.get('detail')
            if detail:
                line += f', {i18n.tr(detail)}'
            info.append(line)
        ping = self.last.get('ping')
        info.append(i18n.text('RTT: {ping} ms', 'RTT: {ping} мс', ping=ping if ping is not None else 'n/a'))
        QApplication.clipboard().setText('\n'.join(info))
        self.set_info('Отчёт без адресов и ключей скопирован.')

    def restore(self):
        if not confirm(self, 'Восстановить повреждённый профиль из его копии? '
                       'Текущие файлы сохранятся отдельно.', 'Реестр Wine'):
            return
        try:
            e.restore(self.mode)
        except Exception as err:
            show_message(self, str(err))
        self.refresh()

    def refresh(self):
        if self.checker.state() != QProcess.ProcessState.NotRunning or self.busy:
            return
        self.checker.start(e.python(), [str(e.BASE / 'launch.py'), 'check', str(self.mode)])

    def checked(self, code, reason):
        raw = bytes(self.checker.readAllStandardOutput()).decode()
        if code:
            self.stat.setText('Сканирование прервано')
            self.set_info(raw.strip()[:98])
            return
        try:
            data = json.loads(raw)
        except ValueError:
            return
        if data['mode'] != self.mode:
            QTimer.singleShot(30, self.refresh)
            return
        if (e.CHROMIUM_LABEL in data['checks']) != self.conf[self.native_key]:
            QTimer.singleShot(30, self.refresh)
            return
        if self.mode == 1 and 'direct' in data and data['direct'] != connection.direct_route('game'):
            QTimer.singleShot(30, self.refresh)
            return
        self.last = data
        checks = data['checks']
        proxy_blocked = data.get('proxy_blocked', bool(data.get('proxy_error')))
        blocked = [k for k, v in checks.items() if not v and not (
            self.mode == 1 and k == connection.LABEL and not proxy_blocked)]
        ready = not blocked
        game = data['game']
        self.diagtitle.setText(i18n.tr(e.NAMES[self.mode]))
        self.rec.setEnabled(not checks['Реестр Wine'] and not game)
        diagnostics = self._diagnostic_items(data)
        self._render_diagnostics(diagnostics)
        live = data.get('live', {})
        readings = []
        if 'size' in live:
            readings.append(i18n.text('Map {size}', 'Карта {size}', size=live['size']))
        if 'frame_ms' in live:
            readings.append(i18n.text('{backend}: {frame:.2f} ms, p95 {p95:.2f} ms',
                                      '{backend}: {frame:.2f} мс, p95 {p95:.2f} мс',
                                      backend=live['backend'], frame=live['frame_ms'], p95=live['p95_ms']))
        if 'reuse' in live:
            readings.append(i18n.text('From cache: {pct}% pixels', 'Из кэша {pct}% пикселей', pct=live['reuse']))
        if 'transfer_ms' in live:
            readings.append(i18n.text('Transfer {ms:.2f} ms', 'Передача {ms:.2f} мс', ms=live['transfer_ms']))
        if 'rss' in live:
            readings.append(i18n.text('Dream Seeker {rss} MiB', 'Dream Seeker {rss} МиБ', rss=live['rss']))
        self.metrics.setText('    '.join(readings))
        self.metrics.setVisible(bool(readings))
        direct = data.get('direct', False)
        if self.busy:
            return
        self.stat.setText('Игра открыта' if game else 'Проблем не найдено' if ready else 'Есть проблемы')
        msg = ''
        self.banner.native.setEnabled(not game)
        if not game and self.mode == 1 and not data.get('account', True):
            msg = 'Гостевой вход. Для аккаунта BYOND нужен WebView2.'
        if not game and not ready:
            failed = [i18n.tr(item.get('label', '')) for item in diagnostics if item.get('status') == 'error']
            msg = data.get('proxy_error') or i18n.text('Errors: {items}', 'Ошибки: {items}', items=', '.join(failed))
        elif not game and not proxy_blocked and data.get('proxy_error'):
            msg = data['proxy_error'] + i18n.tr(' Запуск продолжится без проверки прокси.')
        if game and data.get('fps') is not None:
            msg = i18n.text('Map: {fps} fps over the last {sec} s', 'Карта: {fps} кадр/с за последние {sec} с',
                            fps=data['fps'], sec=2 if 'frame_ms' in live else 10)
        if self.mode == 1 and game and data.get('proxy_changed'):
            msg = connection.SWITCH
        elif game and self.mode == 1 and direct:
            if not data.get('route'):
                msg = 'Не удалось подтвердить прямое подключение.'
        elif game and self.mode == 1 and (not data.get('route') or not checks.get(connection.LABEL)):
            msg = 'Проверь прокси в настройках → Прокси. Не удалось подтвердить туннель или доступность SOCKS5.'
        self.set_info(msg)
        self.update_account_button()
        self.action_text()
        if (e.LOCAL_UNIT and self.pages.currentIndex() == 2
                and self.service_proc.state() == QProcess.ProcessState.NotRunning):
            self.service_request('')
        pending, self.pending = self.pending, None
        if pending and pending[0] == self.mode:
            mode, pager = pending
            QTimer.singleShot(0, lambda m=mode, p=pager: self.launch(pager=p))

    def launch(self, *, pager=False):
        if self.busy:
            return
        if self.last.get('mode') != self.mode:
            self.refresh()
            return
        if self.last['game']:
            if session.focus(self.mode):
                self.showMinimized()
            else:
                self.set_info('Окно игры пока недоступно.')
                self.refresh()
            return
        proxy_blocked = self.last.get('proxy_blocked', True)
        if self.mode == 1 and self.last.get('checks', {}).get(connection.LABEL) is False and proxy_blocked:
            self.switch(4)
            return
        if self.mode == 1 and not pager and not self.banner.url.text().strip():
            self.switch(3)
            return
        checks = self.last['checks']
        blocked = [k for k, v in checks.items() if not v and not (
            self.mode == 1 and k == connection.LABEL and not proxy_blocked)]
        if blocked:
            self.switch(2)
            return
        if self.mode == 1 and not pager:
            try:
                if not e.address(self.banner.url.text()):
                    raise ValueError('Укажи адрес сервера.')
            except ValueError as ex:
                self.set_info(str(ex))
                self.switch(0)
                return
        self.save()
        byonix_log.write('launcher', f'Game launch: mode {self.mode}, {self.banner.url.text().strip() or "no address"}', 'info')
        if self.mode == 1 and self.conf.get('proxy_debug'):
            self.open_proxy_console()
        self.busy = True
        self.start.setEnabled(False)
        self.start.setText('Запуск…')
        self.byond.setEnabled(False)
        self.byond_accounts.setEnabled(False)
        if hasattr(self, 'stop_byond'):
            self.stop_byond.setEnabled(False)
        self.stat.setText(i18n.text('Launching: {mode}', 'Запуск: {mode}', mode=i18n.tr(e.NAMES[self.mode])))
        self.set_info('')
        self.banner.setEnabled(False)
        for b in self.modes.buttons():
            b.setEnabled(False)
        self.job = QProcess(self)
        environment = QProcessEnvironment.systemEnvironment()
        environment.insert('BYONIX_AUTO_PROVISION', '1')
        self.job.setProcessEnvironment(environment)
        self.job.finished.connect(self.finished)
        self.job.start(e.python(), [str(e.BASE / 'launch.py'), 'play', str(self.mode),
                                        self.conf['address'] if self.mode == 1 and not pager else ''])

    def finished(self, code, reason):
        self.busy = False
        self.start.setEnabled(True)
        self.start.setText('Прямое подключение')
        self.byond.setEnabled(True)
        self.byond_accounts.setEnabled(True)
        if hasattr(self, 'stop_byond'):
            self.stop_byond.setEnabled(True)
        self.update_account_button()
        self.banner.setEnabled(True)
        for b in self.modes.buttons():
            b.setEnabled(True)
        self.action_text()
        msg = bytes(self.job.readAllStandardOutput()).decode().strip()
        confirmed = msg.startswith('Dream Seeker')
        self.stat.setText('Ошибка запуска' if code else 'Игра открыта' if confirmed else 'Клиент запускается')
        self.set_info(msg[:110])
        if code:
            show_message(self, msg or 'Проверь журнал запуска.')
        elif self.conf['compact'] and not msg.startswith('Пока'):
            self.showMinimized()
        if confirmed:
            for delay in (0, 1200, 3000):
                QTimer.singleShot(delay, lambda m=self.mode: session.hide_pager(m))
            self.refresh()

    def closeEvent(self, event):
        if self.busy:
            self.showMinimized()
            event.ignore()
            return
        if hasattr(self, 'pager_hide_timer'):
            self.pager_hide_timer.stop()
        if hasattr(self, 'check_timer'):
            self.check_timer.stop()
        self.monitor.toggle(False)
        self.monitor.close()
        if self.proxy_check.state() != QProcess.ProcessState.NotRunning:
            self.proxy_check.kill()
            self.proxy_check.waitForFinished(700)
        self.proxy_testing = False
        self.proxy_test_queue = []
        self.proxy_test_pending.clear()
        self.proxy_test_current = None
        if self.proxy_profile_check.state() != QProcess.ProcessState.NotRunning:
            self.proxy_profile_check.kill()
            self.proxy_profile_check.waitForFinished(700)
        if hasattr(self, 'byond_proc') and self.byond_proc.state() != QProcess.ProcessState.NotRunning:
            self.byond_proc.kill()
            self.byond_proc.waitForFinished(700)
        if hasattr(self, 'provision_proc') and self.provision_proc.state() != QProcess.ProcessState.NotRunning:
            self.provision_proc.kill()
            self.provision_proc.waitForFinished(700)
        for name in ('stop_proc', 'service_proc'):
            proc = getattr(self, name, None)
            if proc is not None and proc.state() != QProcess.ProcessState.NotRunning:
                proc.kill()
                proc.waitForFinished(700)
        self.stations.shutdown()
        self.checker.kill()
        self.checker.waitForFinished(700)
        event.accept()

    def changeEvent(self, event):
        super().changeEvent(event)
        if event.type() == event.Type.WindowStateChange and not self.isMinimized():
            QTimer.singleShot(0, self.refresh)

    def bring(self):
        self.showNormal()
        self.raise_()
        self.activateWindow()
        self.update_account_button()
        self.refresh()


def forward(server, win):
    client = server.nextPendingConnection()
    if not client:
        return
    client.setReadBufferSize(280)
    def receive():
        if not client.canReadLine():
            return
        value = bytes(client.readLine(280)).strip().decode('ascii', 'replace')
        client.disconnectFromServer()
        win.bring()
        if value:
            win.accept_url(value)
    client.disconnected.connect(client.deleteLater)
    client.readyRead.connect(receive)
    timer = QTimer(client)
    timer.setSingleShot(True)
    timer.timeout.connect(client.abort)
    timer.start(1500)
    receive()


if __name__ == '__main__':
    minimized = sys.argv[1:] == ['--minimized']
    args = [] if minimized else sys.argv[1:]
    value = ''
    if args:
        if len(args) != 1 or not args[0].lower().startswith('byond://') or not (value := hub.address(args[0])):
            sys.exit('Expected a byond://address:port link')
    app = QApplication([sys.argv[0]])
    app.setApplicationName('Byonix')
    app.setStyle('Fusion')
    app.setDesktopFileName('byonix')
    app.setWindowIcon(QIcon(str(ICON)))
    name = str(e.runtime_dir() / 'byonix.sock')
    sock = QLocalSocket()
    sock.connectToServer(name)
    if sock.waitForConnected(250):
        sock.write(value.encode('ascii') + b'\n')
        sock.waitForBytesWritten(500)
        sys.exit(0)
    server = QLocalServer()
    server.setSocketOptions(QLocalServer.SocketOption.UserAccessOption)
    if not server.listen(name):
        if sock.error() != QLocalSocket.LocalSocketError.ConnectionRefusedError:
            sys.exit(1)
        server.removeServer(name)
        if not server.listen(name):
            sys.exit(1)
    win = Window()
    server.newConnection.connect(lambda: forward(server, win))
    if value:
        win.accept_url(value)
    if minimized:
        win.showMinimized()
    else:
        win.show()
    sys.exit(app.exec())
