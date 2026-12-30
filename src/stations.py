"""Qt server lists: the catalog tab and the favorites tab."""
import sys
import os
import signal
from html import escape
from PyQt6.QtCore import Qt, QProcess, QSize, pyqtSignal, QEvent, QTimer
from PyQt6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
                             QLineEdit, QTableWidget, QTableWidgetItem, QHeaderView,
                             QAbstractItemView, QCheckBox, QFrame, QSizePolicy, QScrollArea, QGridLayout)
from PyQt6.QtGui import QIcon, QFontMetrics, QColor
import hub, i18n
import engine as e

ASSETS = e.BASE / 'assets'
if not ASSETS.is_dir():
    ASSETS = e.BASE.parent / 'assets'

PLAYERS_W = 88
MAP_W = 104
PING_W = 68
ROUND_TIME_W = 92
MODE_W = 118
COLUMN_TITLES = {'players': 'Игроки', 'map': 'Карта', 'ping': 'Пинг',
                 'round_time': 'Время', 'mode': 'Режим'}
COLUMN_MAX = {'players': PLAYERS_W, 'map': MAP_W, 'ping': PING_W,
              'round_time': ROUND_TIME_W, 'mode': MODE_W}
CONNECT_W = 112
ARROW_W = 16
TABLE_PAD = 4
TABLE_MARGIN = 2


def _start_new_session(proc):
    fn = getattr(proc, 'setUnixProcessParameters', None)
    flags = getattr(QProcess, 'UnixProcessFlag', None)
    create = getattr(flags, 'CreateNewSession', None) if flags is not None else None
    if not callable(fn) or create is None:
        return False
    try:
        fn(create)
    except (AttributeError, TypeError):
        return False
    try:
        proc._byonix_new_session = True
    except AttributeError:
        pass
    return True


def _icon(name):
    path = ASSETS / 'icons' / name
    return QIcon(str(path)) if path.is_file() else QIcon()


def _rule():
    line = QFrame()
    line.setObjectName('listRule')
    line.setFixedHeight(1)
    return line


def _vsep():
    line = QFrame()
    line.setObjectName('cellSep')
    line.setFrameShape(QFrame.Shape.NoFrame)
    line.setFixedWidth(2)
    line.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Expanding)
    return line


def _cell(label, width, align):
    label.setFixedWidth(width)
    label.setContentsMargins(TABLE_PAD, 0, TABLE_PAD, 0)
    label.setAlignment(align | Qt.AlignmentFlag.AlignVCenter)
    return label


def _columns(values=None):
    values=values if isinstance(values,dict) else {}
    return {key:bool(values.get(key,e.DEFAULT_COLUMNS.get(key,False)))
            for key in e.SERVER_COLUMNS}


def _details(values=None):
    values=values if isinstance(values,dict) else {}
    return {key:bool(values.get(key,e.DEFAULT_DETAILS.get(key,True)))
            for key in e.SERVER_DETAILS}


def _order(values=None):
    result=[]
    if isinstance(values,(list,tuple)):
        for key in values:
            if key in e.SERVER_ORDER and key not in result:
                result.append(key)
    for key in e.SERVER_ORDER:
        if key not in result:
            result.append(key)
    return result


def _players(row):
    count=row.get('players')
    return str(count) if count is not None else '-'


def _ping_text(row):
    ping=row.get('ping')
    return i18n.text('{ping} ms', '{ping} мс', ping=ping) if ping is not None else '-'


def _ping_color(row, tokens):
    if tokens is None:
        return ''
    ping = row.get('ping')
    if not isinstance(ping, (int, float)) or isinstance(ping, bool):
        return tokens.faint
    if ping <= 60:
        return tokens.success
    if ping <= 120:
        return tokens.warning
    return tokens.danger


def _mode(row):
    return str(row.get('mode') or '-')


def _round_time(row):
    return _duration(str(row.get('round_time') or ''))


def _duration(value):
    if not isinstance(value,str) or not value.isdigit():
        return value or '-'
    seconds=int(value)
    hours, rest=divmod(seconds,3600)
    minutes, seconds=divmod(rest,60)
    return f'{hours}:{minutes:02d}:{seconds:02d}' if hours else f'{minutes}:{seconds:02d}'


def _cell_text(row, key):
    if key == 'players':
        return _players(row)
    if key == 'map':
        return str(row.get('map') or '-')
    if key == 'ping':
        return _ping_text(row)
    if key == 'round_time':
        return _round_time(row)
    return _mode(row)


def _column_widths(items, columns, font):
    metrics = QFontMetrics(font)
    widths = {}
    for key in e.SERVER_COLUMNS:
        if not columns.get(key):
            continue
        texts = [COLUMN_TITLES[key]]
        texts.extend(_cell_text(row, key) for _, row in items)
        needed = max(metrics.horizontalAdvance(text) for text in texts) + TABLE_PAD * 2 + 8
        widths[key] = min(COLUMN_MAX[key], max(metrics.horizontalAdvance(COLUMN_TITLES[key]) + 8, needed))
    return widths


class _TableWidget(QTableWidget):
    """Plain table used for the proxy and diagnostics lists."""

    def __init__(self, rows, columns):
        super().__init__(rows, columns)
        self.tokens = None
        self._fitting_height = False

    def set_tokens(self, tokens):
        self.tokens = tokens

    def reset_hover(self):
        pass

    def fit_height(self):
        if self._fitting_height:
            return
        self._fitting_height = True
        try:
            self.resizeRowsToContents()
            height = self.horizontalHeader().height() + self.frameWidth() * 2
            for row in range(self.rowCount()):
                height += self.rowHeight(row)
            self.setFixedHeight(height)
        finally:
            self._fitting_height = False

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if not self._fitting_height:
            self.fit_height()

    def wheelEvent(self, event):
        event.ignore()


def _table(headers, widths, stretch=0):
    table = _TableWidget(0, len(headers))
    table.setHorizontalHeaderLabels(headers)
    table.setFrameShape(QFrame.Shape.NoFrame)
    table.verticalHeader().hide()
    table.verticalHeader().setDefaultSectionSize(24)
    table.verticalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Fixed)
    table.setAlternatingRowColors(False)
    table.setShowGrid(False)
    table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
    table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
    table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
    table.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
    table.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    table.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    table.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
    table.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
    head = table.horizontalHeader()
    head.setDefaultAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
    head.setHighlightSections(False)
    head.setFixedHeight(24)
    head.setSectionResizeMode(QHeaderView.ResizeMode.Fixed)
    head.setSectionResizeMode(stretch, QHeaderView.ResizeMode.Stretch)
    for col, width in enumerate(widths):
        if width:
            table.setColumnWidth(col, width)
    return table


class ElidedLabel(QLabel):
    def __init__(self, text='', mode=Qt.TextElideMode.ElideRight):
        super().__init__()
        self._full = ''
        self._mode = mode
        self.setTextFormat(Qt.TextFormat.PlainText)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        self.setMinimumWidth(0)
        self.set_full_text(text)

    def sizeHint(self):
        return QSize(0, QFontMetrics(self.font()).height() + 4)

    def minimumSizeHint(self):
        return self.sizeHint()

    def set_full_text(self, text):
        self._full = text or ''
        self.setToolTip(self._full)
        self._refresh()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._refresh()

    def _refresh(self):
        margins = self.contentsMargins()
        width = max(0, self.width() - margins.left() - margins.right() - 2)
        text = QFontMetrics(self.font()).elidedText(self._full, self._mode, width)
        if self.text() != text:
            super().setText(text)


class _ClickableHeader(QWidget):
    clicked = pyqtSignal()

    def __init__(self):
        super().__init__()
        self.setObjectName('serverHeader')
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def mouseReleaseEvent(self, event):
        if (event.button() == Qt.MouseButton.LeftButton
                and self.rect().contains(event.position().toPoint())):
            self.clicked.emit()
        super().mouseReleaseEvent(event)


class ServerEntry(QWidget):
    selected = pyqtSignal(str)
    connect_requested = pyqtSignal(str)
    favorite_toggled = pyqtSignal(str)
    favorite_raised = pyqtSignal(str)
    expansion_changed = pyqtSignal(str, bool)
    players_requested = pyqtSignal(str)

    def __init__(self, url, row, favorite=False, expanded=False, raiseable=False,
                 columns=None, widths=None, details=None, order=None):
        super().__init__()
        self.url = url
        self.row = row
        self.is_favorite = favorite
        self.columns = _columns(columns)
        self.order = _order(order)
        self.widths = dict(widths or {})
        self.expanded = False
        self.details = None
        self.details_config = _details(details)
        self.favorite_button = None
        self.raise_button = None
        self.players_button = None
        self.tokens = None
        self.raiseable = raiseable
        self.setObjectName('serverEntry')
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        self.setProperty('hovered', False)
        self.setProperty('expanded', False)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover, True)

        self.header = _ClickableHeader()
        self.header.setFixedHeight(28)
        self.header.setToolTip('Нажми, чтобы раскрыть информацию о сервере')
        h = QHBoxLayout(self.header)
        h.setContentsMargins(TABLE_MARGIN, 0, TABLE_MARGIN, 0)
        h.setSpacing(0)

        self.arrow = QLabel('▶')
        self.arrow.setObjectName('entryArrow')
        self.arrow.setFixedWidth(ARROW_W)
        self.arrow.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.name = ElidedLabel(row.get('name') or url[8:])
        self.name.setObjectName('serverName')
        self.name.setContentsMargins(TABLE_PAD, 0, TABLE_PAD, 0)
        self.players = QLabel('-')
        self.players.setObjectName('serverPlayers')
        self.map = ElidedLabel(row.get('map') or '-')
        self.map.setObjectName('serverMeta')
        self.map.setContentsMargins(TABLE_PAD, 0, TABLE_PAD, 0)
        self.map.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        self.ping = QLabel('-')
        self.ping.setObjectName('serverMeta')
        self.round_time = QLabel('-')
        self.round_time.setObjectName('serverMeta')
        self.mode = ElidedLabel(_mode(row))
        self.mode.setObjectName('serverMeta')
        self.mode.setContentsMargins(TABLE_PAD, 0, TABLE_PAD, 0)
        self.mode.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        self.connect_cell = QWidget()
        self.connect_cell.setFixedWidth(CONNECT_W)
        cl = QHBoxLayout(self.connect_cell)
        cl.setContentsMargins(TABLE_PAD, 0, TABLE_PAD, 0)
        cl.setSpacing(0)
        self.connect_button = QPushButton('Подключиться')
        self.connect_button.setObjectName('rowconnect')
        self.connect_button.setFixedHeight(22)
        self.connect_button.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.connect_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.connect_button.clicked.connect(lambda: self.connect_requested.emit(self.url))
        cl.addWidget(self.connect_button)

        h.addWidget(self.arrow)
        visible=[self.arrow]
        widgets = {'players': self.players, 'map': self.map, 'ping': self.ping,
                   'round_time': self.round_time, 'mode': self.mode}
        first = True
        for key in self.order:
            if key == 'server':
                if not first:
                    h.addWidget(_vsep())
                h.addWidget(self.name, 1)
                visible.append(self.name)
            elif key == 'connect':
                if not first:
                    h.addWidget(_vsep())
                h.addWidget(self.connect_cell)
            else:
                if not self.columns.get(key):
                    continue
                if not first:
                    h.addWidget(_vsep())
                widget = widgets[key]
                width = self.widths.get(key, COLUMN_MAX[key])
                if key in ('map', 'mode'):
                    widget.setFixedWidth(width)
                else:
                    _cell(widget, width, Qt.AlignmentFlag.AlignLeft)
                h.addWidget(widget)
                visible.append(widget)
            first = False
        for widget in visible:
            widget.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self._update_values()
        layout.addWidget(self.header)
        self.header.clicked.connect(self._clicked)
        if expanded:
            self.set_expanded(True, notify=False)

    def _repolish(self, *widgets):
        for widget in widgets:
            style = widget.style()
            if style is not None:
                style.unpolish(widget)
                style.polish(widget)
            widget.update()

    def _set_state(self, name, value):
        if bool(self.property(name)) == bool(value):
            return
        self.setProperty(name, bool(value))
        if name == 'expanded':
            self.arrow.setProperty('expanded', bool(value))
        self._repolish(self, self.arrow)

    def enterEvent(self, event):
        self._set_state('hovered', True)
        super().enterEvent(event)

    def leaveEvent(self, event):
        self._set_state('hovered', False)
        super().leaveEvent(event)

    def _update_values(self):
        row = self.row
        self.players.setText(_players(row))
        self.map.set_full_text(row.get('map') or '-')
        self.ping.setText(_ping_text(row))
        color = _ping_color(row, self.tokens)
        self.ping.setStyleSheet(f'color: {color};' if color else '')
        self.round_time.setText(_round_time(row))
        self.mode.set_full_text(_mode(row))

    def set_tokens(self, tokens):
        self.tokens = tokens
        self._update_values()

    def _clicked(self):
        self.selected.emit(self.url)
        self.set_expanded(not self.expanded)

    def set_expanded(self, value, notify=True):
        if value and self.details is None:
            self._build_details()
        if self.details is not None:
            self.details.setVisible(value)
        self.expanded = bool(value)
        self._set_state('expanded', self.expanded)
        self.arrow.setText('▼' if value else '▶')
        self.header.setToolTip('Нажми, чтобы свернуть информацию о сервере' if value
                               else 'Нажми, чтобы раскрыть информацию о сервере')
        self.layout().activate()
        parent = self.parentWidget()
        if parent is not None and parent.layout() is not None:
            parent.layout().activate()
        self.updateGeometry()
        if notify:
            self.expansion_changed.emit(self.url, value)

    def _build_details(self):
        row = self.row
        details = QWidget()
        details.setObjectName('serverDetails')
        details.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        v = QVBoxLayout(details)
        v.setContentsMargins(TABLE_MARGIN + ARROW_W, 5, TABLE_MARGIN, 7)
        v.setSpacing(5)

        extra = row.get('extra') if self.details_config.get('extra') else None
        fields = []
        def add(key, title, value, wide=False, selectable=False):
            if self.details_config.get(key) and value not in (None, '', '-'):
                fields.append((title, str(value), wide, selectable))
        add('players', 'Игроков', _players(row))
        add('map', 'Карта', row.get('map'))
        add('ping', 'Пинг', _ping_text(row) if row.get('ping') is not None else '')
        add('mode', 'Режим', row.get('mode'))
        add('round_id', 'Раунд', row.get('round_id'))
        add('round_time', 'Время раунда', _round_time(row) if row.get('round_time') else '')
        add('game_state', 'Состояние', row.get('game_state'))
        add('version', 'Версия BYOND', row.get('version'))
        if isinstance(extra, dict):
            for key, value in list(extra.items())[:8]:
                if key and value is not None and str(value):
                    fields.append((str(key), str(value), False, False))
        add('address', 'Адрес', self.url, True, True)

        regular = [field for field in fields if not field[2]]
        wide_fields = [field for field in fields if field[2]]
        if regular or wide_fields:
            meta = QGridLayout()
            meta.setContentsMargins(0, 0, 0, 0)
            meta.setHorizontalSpacing(14)
            meta.setVerticalSpacing(4)
            def add_field(field, grid_row, column, span=1):
                title, value, _, selectable = field
                column_layout = QVBoxLayout()
                column_layout.setContentsMargins(0, 0, 0, 0)
                column_layout.setSpacing(0)
                title_label = QLabel(title)
                title_label.setObjectName('fieldLabel')
                value_label = QLabel(value)
                value_label.setObjectName('fieldValue')
                if title == 'Пинг' and self.tokens is not None:
                    color = _ping_color(row, self.tokens)
                    if color:
                        value_label.setStyleSheet(f'color: {color}; font-weight: 600;')
                value_label.setWordWrap(True)
                value_label.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
                if selectable:
                    value_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
                column_layout.addWidget(title_label)
                column_layout.addWidget(value_label)
                meta.addLayout(column_layout, grid_row, column, 1, span)
            grid_row = 0
            for index in range(0, len(regular), 3):
                for column, field in enumerate(regular[index:index + 3]):
                    add_field(field, grid_row, column)
                grid_row += 1
            for field in wide_fields:
                add_field(field, grid_row, 0, 3)
                grid_row += 1
            for column_index in range(3):
                meta.setColumnStretch(column_index, 1)
            v.addLayout(meta)

        buttons = QHBoxLayout()
        buttons.setContentsMargins(0, 0, 0, 0)
        buttons.setSpacing(6)
        self.players_button = QPushButton('Текущие игроки')
        self.players_button.setToolTip('Запросить список игроков на сервере')
        self.players_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.players_button.clicked.connect(lambda: self.players_requested.emit(self.url))
        buttons.addWidget(self.players_button)
        buttons.addStretch()
        self.raise_button = QPushButton('Поднять вверх')
        self.raise_button.setObjectName('rowfavorite')
        self.raise_button.setFixedHeight(24)
        self.raise_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.raise_button.setToolTip('Переместить сервер на первое место в избранном')
        self.raise_button.clicked.connect(lambda: self.favorite_raised.emit(self.url))
        self._update_raise_button()
        buttons.addWidget(self.raise_button)
        self.favorite_button = QPushButton()
        self.favorite_button.setObjectName('rowfavorite')
        self.favorite_button.setFixedHeight(24)
        self.favorite_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.favorite_button.clicked.connect(lambda: self.favorite_toggled.emit(self.url))
        self._update_favorite_button()
        buttons.addWidget(self.favorite_button)
        v.addLayout(buttons)

        self.details = details
        self.layout().insertWidget(1, details)

    def _update_favorite_button(self):
        button = self.favorite_button
        if button is None:
            return
        button.setText('★ Убрать из избранного' if self.is_favorite else '☆ В избранное')
        button.setToolTip('Убрать сервер из избранного' if self.is_favorite else 'Добавить сервер в избранное')
        self._update_raise_button()

    def _update_raise_button(self):
        button = self.raise_button
        if button is not None:
            button.setVisible(bool(self.raiseable and self.is_favorite))

    def set_favorite(self, favorite):
        self.is_favorite = bool(favorite)
        self._update_favorite_button()


class ServerListView(QWidget):
    entry_selected = pyqtSignal(str)
    connect_requested = pyqtSignal(str)
    favorite_toggled = pyqtSignal(str)
    favorite_raised = pyqtSignal(str)
    players_requested = pyqtSignal(str)

    def __init__(self, raiseable=False, columns=None, details=None, order=None):
        super().__init__()
        self.raiseable = raiseable
        self.columns = _columns(columns)
        self.details = _details(details)
        self.order = _order(order)
        self.widths = {}
        self.entries = {}
        self.expanded = set()
        self._items = []
        self._stars = set()
        self._empty_text = ''
        self.tokens = None
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        header = QWidget()
        header.setObjectName('listHeader')
        header.setFixedHeight(26)
        self.header = header
        self.header_layout = QHBoxLayout(header)
        self.header_layout.setContentsMargins(TABLE_MARGIN, 0, TABLE_MARGIN, 0)
        self.header_layout.setSpacing(0)
        self._build_header()
        layout.addWidget(header)
        layout.addWidget(_rule())

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.content = QWidget()
        self.content.setObjectName('serverContent')
        self.content.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.rows_layout = QVBoxLayout(self.content)
        self.rows_layout.setContentsMargins(0, 0, 0, 0)
        self.rows_layout.setSpacing(0)
        self.scroll.setWidget(self.content)
        self.scroll.verticalScrollBar().rangeChanged.connect(self._range_changed)
        self.scroll.verticalScrollBar().installEventFilter(self)
        self.scroll.viewport().installEventFilter(self)
        layout.addWidget(self.scroll, 1)
        self._scroll_value = 0
        self._scroll_retries = 0
        self._scroll_timer = QTimer(self)
        self._scroll_timer.setInterval(25)
        self._scroll_timer.timeout.connect(self._apply_scroll)

    def _build_header(self):
        h = self.header_layout
        while h.count():
            item = h.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.hide()
                widget.setParent(None)
                widget.deleteLater()
        h.addSpacing(ARROW_W)
        columns = []
        for key in self.order:
            if key == 'server':
                columns.append(('Сервер', 0, Qt.AlignmentFlag.AlignLeft))
            elif key == 'connect':
                columns.append(('', CONNECT_W, Qt.AlignmentFlag.AlignRight))
            elif self.columns.get(key):
                width = self.widths.get(key, COLUMN_MAX[key])
                columns.append((COLUMN_TITLES[key], width, Qt.AlignmentFlag.AlignLeft))
        for index, (text, width, align) in enumerate(columns):
            if index:
                h.addWidget(_vsep())
            column = QLabel(text)
            column.setObjectName('columnHeader')
            column.setContentsMargins(TABLE_PAD, 0, TABLE_PAD, 0)
            column.setAlignment(align | Qt.AlignmentFlag.AlignVCenter)
            if width:
                column.setFixedWidth(width)
            h.addWidget(column, 1 if not width else 0)

    def set_theme(self, tokens):
        self.tokens = tokens
        for entry in self.entries.values():
            entry.set_tokens(tokens)

    def set_columns(self, columns):
        columns = _columns(columns)
        if columns == self.columns:
            return
        self.columns = columns
        self._render_items()
        self._sync_header()
        QTimer.singleShot(0, self._sync_header)

    def set_details(self, details):
        details = _details(details)
        if details == self.details:
            return
        self.details = details
        self._render_items()

    def set_order(self, order):
        order = _order(order)
        if order == self.order:
            return
        self.order = order
        self._render_items()

    def _sync_header(self, *_):
        if not hasattr(self, 'scroll'):
            return
        extra = max(0, self.scroll.width() - self.scroll.viewport().width())
        self.header_layout.setContentsMargins(TABLE_MARGIN, 0, TABLE_MARGIN + extra, 0)

    def _range_changed(self, *_):
        self._sync_header()
        if self._scroll_retries > 0:
            bar = self.scroll.verticalScrollBar()
            bar.setValue(min(max(0, self._scroll_value), bar.maximum()))

    def eventFilter(self, obj, event):
        if (obj in (self.scroll.verticalScrollBar(), self.scroll.viewport())
                and event.type() in (QEvent.Type.Show, QEvent.Type.Hide, QEvent.Type.Resize)):
            self._sync_header()
        return super().eventFilter(obj, event)

    def showEvent(self, event):
        super().showEvent(event)
        self._sync_header()
        QTimer.singleShot(0, self._sync_header)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._sync_header()
        QTimer.singleShot(0, self._sync_header)

    def set_items(self, items, stars, empty_text=''):
        self._items = list(items)
        self._stars = set(stars)
        self._empty_text = empty_text
        self._render_items()

    def _apply_scroll(self):
        bar = self.scroll.verticalScrollBar()
        bar.setValue(min(max(0, self._scroll_value), bar.maximum()))
        self._scroll_retries -= 1
        if self._scroll_retries <= 0:
            self._scroll_timer.stop()

    def _restore_scroll(self, value):
        self._scroll_value = max(0, int(value))
        self._scroll_retries = 8
        self._apply_scroll()
        self._scroll_timer.start()

    def _render_items(self):
        scroll_value = self.scroll.verticalScrollBar().value()
        self.widths = _column_widths(self._items, self.columns, self.font())
        self._build_header()
        while self.rows_layout.count():
            item = self.rows_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.hide()
                widget.setParent(None)
                widget.deleteLater()
        self.entries = {}
        if not self._items:
            self.rows_layout.addStretch(1)
            if self._empty_text:
                empty = QLabel(self._empty_text)
                empty.setObjectName('muted')
                empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
                empty.setMinimumHeight(56)
                self.rows_layout.addWidget(empty)
            self.rows_layout.addStretch(1)
            self.rows_layout.activate()
            self.content.adjustSize()
            self._sync_header()
            QTimer.singleShot(0, self._sync_header)
            self._restore_scroll(scroll_value)
            return
        for index, (url, row) in enumerate(self._items):
            entry = ServerEntry(url, row, url in self._stars, url in self.expanded,
                                self.raiseable, self.columns, self.widths, self.details, self.order)
            entry.setProperty('alt', index % 2 == 1)
            entry.selected.connect(self.entry_selected)
            entry.connect_requested.connect(self.connect_requested)
            entry.favorite_toggled.connect(self.favorite_toggled)
            entry.favorite_raised.connect(self.favorite_raised)
            entry.players_requested.connect(self.players_requested)
            entry.expansion_changed.connect(self._expansion_changed)
            entry.set_tokens(self.tokens)
            self.entries[url] = entry
            self.rows_layout.addWidget(entry)
        self.rows_layout.addStretch(1)
        self.rows_layout.activate()
        self.content.adjustSize()
        self._sync_header()
        QTimer.singleShot(0, self._sync_header)
        self._restore_scroll(scroll_value)

    def set_stars(self, stars):
        self._stars = set(stars)
        for url, entry in self.entries.items():
            entry.set_favorite(url in self._stars)

    def _expansion_changed(self, url, expanded):
        if expanded:
            self.expanded.add(url)
        else:
            self.expanded.discard(url)


class Stations(QWidget):
    picked = pyqtSignal(str)
    changed = pyqtSignal()
    connect_requested = pyqtSignal(str)
    stars_changed = pyqtSignal()
    loaded = pyqtSignal()
    players_requested = pyqtSignal(str)

    def __init__(self, columns=None, details=None, order=None):
        super().__init__()
        self.rows, self.stamp = hub.cached()
        self.stars = hub.favorites()
        self.tokens = None
        self._selected = ''
        self.worker = QProcess(self)
        self.worker.finished.connect(self.finished)
        self.worker.errorOccurred.connect(self.error)
        self.ping_worker = QProcess(self)
        self.ping_worker.finished.connect(self.pings_finished)
        self._ping_after_fetch = False
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        self.list = ServerListView(columns=columns, details=details, order=order)
        self.list.entry_selected.connect(self._entry_selected)
        self.list.connect_requested.connect(self.connect_requested)
        self.list.players_requested.connect(self.players_requested)
        self.list.favorite_toggled.connect(self.toggle_url)
        layout.addWidget(self.list, 1)

        bar = QWidget()
        bar.setObjectName('stationbar')
        row = QHBoxLayout(bar)
        row.setContentsMargins(0, 3, 0, 0)
        row.setSpacing(6)
        self.query = QLineEdit()
        self.query.setObjectName('serverSearch')
        self.query.setPlaceholderText('Поиск серверов…')
        self.query.setClearButtonEnabled(True)
        self.query.setMaxLength(270)
        self.query.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.note = QLabel(self)
        self.note.setObjectName('muted')
        self.note.hide()
        self.reload = QPushButton('Обновить')
        self.reload.setObjectName('bar')
        self.reload.setIcon(_icon('refresh.png'))
        self.reload.setIconSize(QSize(13, 13))
        self.reload.setToolTip('Обновить список серверов и проверить пинг')
        self.reload.setFixedHeight(32)
        self.query.setFixedHeight(32)
        self.reload.setCursor(Qt.CursorShape.PointingHandCursor)
        row.addWidget(self.query, 1)
        row.addWidget(self.reload)
        layout.addWidget(bar)

        # Kept hidden for the compatibility API: favorites live on the Home tab now.
        self.only = QCheckBox('Избранное', self)
        self.only.hide()
        self.favorite = QPushButton('☆ В избранное', self)
        self.favorite.hide()

        self.reload.clicked.connect(self.refresh_all)
        self.query.textChanged.connect(self.populate)
        self.query.returnPressed.connect(self.choose)
        self.favorite.clicked.connect(self.toggle)
        self.populate()

    def set_theme(self, tokens):
        self.tokens = tokens
        self.list.set_theme(tokens)

    def set_columns(self, columns):
        self.list.set_columns(columns)

    def set_details(self, details):
        self.list.set_details(details)

    def set_order(self, order):
        self.list.set_order(order)

    def selected(self):
        return self._selected

    def _entry_selected(self, url):
        if url:
            self._selected = url
            self.selection()

    def selection(self):
        url = self.selected()
        self.favorite.setEnabled(bool(url))
        self.favorite.setText('★ Убрать из избранного' if url in self.stars else '☆ В избранное')
        self.changed.emit()

    def populate(self, *_):
        previous = self.selected()
        query = self.query.text().casefold().strip()
        rows = self.rows

        def order(url):
            n = rows[url]['players']
            return -(n if n is not None else -1), rows[url]['name'].casefold()

        links = [url for url in sorted(rows, key=order)
                 if query in ' '.join((url, rows[url]['name'], rows[url]['map'])).casefold()]
        if previous in links:
            self._selected = previous
        else:
            self._selected = links[0] if links else ''
        self.stars = hub.favorites()
        stale = i18n.tr(', данные устарели, обнови каталог') if self.stamp and hub.stale() else ''
        if links:
            self.note.setText(i18n.text('{n} servers, click a server for details{stale}',
                                        '{n} серверов, нажми на сервер, чтобы раскрыть информацию{stale}',
                                        n=len(links), stale=stale))
            empty_text = ''
        elif query:
            self.note.setText(i18n.tr('Ничего не найдено') + stale)
            empty_text = i18n.tr('Ничего не найдено')
        elif self.stamp:
            self.note.setText(i18n.tr('Список серверов пуст') + stale)
            empty_text = i18n.tr('Список серверов пуст')
        else:
            self.note.setText('Список ещё не загружался')
            empty_text = 'Список ещё не загружался'
        self.list.set_items([(url, rows[url]) for url in links], self.stars, empty_text)
        self.selection()

    def choose(self):
        if url := self.selected():
            self.picked.emit(url)

    def toggle(self):
        if url := self.selected():
            try:
                self.toggle_url(url)
            except OSError:
                self.note.setText('Не удалось сохранить избранное.')

    def toggle_url(self, url):
        if not url or hub.address(url) != url:
            return
        stars = self.stars.copy()
        if url in stars:
            del stars[url]
            hub.forget_favorite(url)
        else:
            rows = self.rows
            row = dict(rows.get(url, {}))
            row['name'] = row.get('name') or url[8:]
            stars[url] = row['name']
            hub.remember_favorite(url, row)
        hub.save('favorites.json', stars)
        self.stars = stars
        self.list.set_stars(stars)
        self.selection()
        self.stars_changed.emit()

    def reload_favorites(self):
        self.stars = hub.favorites()
        self.list.set_stars(self.stars)
        self.selection()

    def refresh_all(self):
        self.fetch(ping=True)

    def fetch(self, ping=False):
        if not self.reload.isEnabled():
            return
        self._ping_after_fetch = bool(ping)
        self._stop_process(self.ping_worker)
        self.reload.setEnabled(False)
        self.note.setText('Загрузка списка…')
        _start_new_session(self.worker)
        self.worker.start(e.python(), ['-B', str(e.BASE / 'hub.py')])

    def error(self, code):
        if code == QProcess.ProcessError.FailedToStart:
            self._ping_after_fetch = False
            self.reload.setEnabled(True)
            self.note.setText('Не удалось запустить обновление.')

    def finished(self, code, status):
        out = bytes(self.worker.readAllStandardOutput()).decode(errors='replace').strip()
        err = bytes(self.worker.readAllStandardError()).decode(errors='replace').strip()
        self.reload.setEnabled(True)
        ping = self._ping_after_fetch
        self._ping_after_fetch = False
        if code or status != QProcess.ExitStatus.NormalExit:
            detail = (err or out).splitlines()[-1] if (err or out) else ''
            self.note.setText(detail[:170] or 'Нет связи с каталогом. Проверь подключение или прокси.')
            return
        self.rows, self.stamp = hub.cached()
        self.loaded.emit()
        self.populate()
        if ping:
            self.start_pings()

    def start_pings(self):
        if self.ping_worker.state() != QProcess.ProcessState.NotRunning or not self.rows:
            return
        self.reload.setEnabled(False)
        self.note.setText('Проверка пинга…')
        _start_new_session(self.ping_worker)
        self.ping_worker.start(e.python(), ['-B', str(e.BASE / 'hub.py'), 'ping'])

    def pings_finished(self, code, status):
        self.reload.setEnabled(True)
        if code or status != QProcess.ExitStatus.NormalExit:
            self.note.setText('Проверка пинга не удалась.')
            return
        self.rows, self.stamp = hub.cached()
        self.populate()
        self.loaded.emit()

    @staticmethod
    def _stop_process(proc):
        if proc.state() == QProcess.ProcessState.NotRunning:
            return
        pid = proc.processId()
        if pid > 1 and getattr(proc, '_byonix_new_session', False):
            try:
                os.killpg(pid, signal.SIGTERM)
            except OSError:
                proc.kill()
        else:
            proc.kill()
        proc.waitForFinished(700)

    def shutdown(self):
        self._stop_process(self.worker)
        self._stop_process(self.ping_worker)


class Favorites(QWidget):
    picked = pyqtSignal(str)
    goto_servers = pyqtSignal()
    add_requested = pyqtSignal()
    stars_changed = pyqtSignal()
    players_requested = pyqtSignal(str)

    def __init__(self, columns=None, details=None, order=None):
        super().__init__()
        self.rows, self.stamp = hub.cached()
        self.stars = hub.favorites()
        self.tokens = None
        self._selected = ''
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        self.list = ServerListView(raiseable=True, columns=columns, details=details, order=order)
        self.list.entry_selected.connect(self._entry_selected)
        self.list.connect_requested.connect(self.picked)
        self.list.players_requested.connect(self.players_requested)
        self.list.favorite_toggled.connect(self.toggle_url)
        self.list.favorite_raised.connect(self.raise_url)
        layout.addWidget(self.list, 1)

        self.empty = QWidget()
        ev = QVBoxLayout(self.empty)
        ev.setContentsMargins(16, 16, 16, 16)
        ev.setSpacing(8)
        ev.addStretch()
        self.empty_text = QLabel('Здесь появятся избранные сервера.')
        self.empty_text.setObjectName('muted')
        self.empty_text.setAlignment(Qt.AlignmentFlag.AlignCenter)
        ev.addWidget(self.empty_text)
        self.goto = QPushButton('Перейти к серверам')
        self.goto.setObjectName('bar')
        self.goto.setCursor(Qt.CursorShape.PointingHandCursor)
        self.goto.setFixedHeight(32)
        self.goto.clicked.connect(self.goto_servers.emit)
        self.add = QPushButton('Добавить по IP')
        self.add.setObjectName('bar')
        self.add.setCursor(Qt.CursorShape.PointingHandCursor)
        self.add.setFixedHeight(32)
        self.add.clicked.connect(self.add_requested.emit)
        actions = QHBoxLayout()
        actions.setSpacing(8)
        actions.addStretch()
        actions.addWidget(self.add)
        actions.addWidget(self.goto)
        actions.addStretch()
        ev.addLayout(actions)
        ev.addStretch()
        layout.addWidget(self.empty, 1)

        self.connect_button = QPushButton('Подключиться', self)
        self.connect_button.hide()
        self.connect_button.clicked.connect(self.choose)
        self.populate()

    def set_theme(self, tokens):
        self.tokens = tokens
        self.list.set_theme(tokens)

    def set_columns(self, columns):
        self.list.set_columns(columns)

    def set_details(self, details):
        self.list.set_details(details)

    def set_order(self, order):
        self.list.set_order(order)

    def reload(self):
        self.rows, self.stamp = hub.cached()
        self.stars = hub.favorites()
        self.populate()

    def populate(self, *_):
        stars = hub.favorites()
        self.stars = stars
        rows = self.rows
        links = list(reversed(list(stars.items())))
        urls = [url for url, _ in links]
        if self._selected not in urls:
            self._selected = urls[0] if urls else ''
        items = []
        for url, name in links:
            row = dict(rows.get(url, {}))
            row['name'] = name
            items.append((url, row))
        self.list.set_items(items, stars, '')
        if links:
            self.list.show()
            self.empty.hide()
        else:
            self.list.hide()
            self.empty.show()
        self.selection()

    def _entry_selected(self, url):
        if url:
            self._selected = url
            self.selection()

    def selected(self):
        return self._selected

    def selection(self):
        self.connect_button.setEnabled(bool(self.selected()))

    def toggle_url(self, url):
        if not url or hub.address(url) != url:
            return
        stars = self.stars.copy()
        if url in stars:
            del stars[url]
            hub.forget_favorite(url)
        else:
            rows = self.rows
            row = dict(rows.get(url, {}))
            row['name'] = row.get('name') or url[8:]
            stars[url] = row['name']
            hub.remember_favorite(url, row)
        hub.save('favorites.json', stars)
        self.stars = stars
        self.list.set_stars(stars)
        self.selection()
        self.stars_changed.emit()

    def raise_url(self, url):
        stars = self.stars.copy()
        if url not in stars or list(stars)[-1] == url:
            return
        name = stars.pop(url)
        stars[url] = name
        hub.save('favorites.json', stars)
        self.stars = stars
        self._selected = url
        self.populate()
        self.stars_changed.emit()

    def choose(self):
        if url := self.selected():
            self.picked.emit(url)
