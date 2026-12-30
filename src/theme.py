"""Native Qt palette and stylesheet for the Byonix launcher."""
from dataclasses import dataclass
from pathlib import Path
from PyQt6.QtCore import Qt
from PyQt6.QtGui import QColor, QFont, QFontDatabase, QPalette


@dataclass(frozen=True)
class Theme:
    name: str
    dark: bool
    bg: str
    surface: str
    surface_alt: str
    input_bg: str
    border: str
    border_strong: str
    text: str
    muted: str
    faint: str
    accent: str
    accent_hover: str
    accent_pressed: str
    accent_soft: str
    on_accent: str
    hover: str
    pressed: str
    success: str
    warning: str
    danger: str
    selection: str
    scrollbar: str
    scrollbar_hover: str
    tooltip_bg: str
    tooltip_text: str
    gold: str
    stripe: str
    stripe_edge: str
    list_separator: str
    tab_selected: str
    tab_hover: str
    bg_gradient: str


def _color(value, fallback):
    color = QColor(value)
    return color.name() if color.isValid() else fallback


def _mix(first, second, amount):
    a, b = QColor(first), QColor(second)
    amount = max(0.0, min(1.0, amount))
    return QColor(
        round(a.red() * (1 - amount) + b.red() * amount),
        round(a.green() * (1 - amount) + b.green() * amount),
        round(a.blue() * (1 - amount) + b.blue() * amount),
    ).name()


def _readable(background):
    color = QColor(background)
    luminance = (color.red() * 299 + color.green() * 587 + color.blue() * 114) / 1000
    return '#0c1720' if luminance >= 150 else '#ffffff'


def _argb(value):
    color = QColor(value)
    return f'rgba({color.red()}, {color.green()}, {color.blue()}, {color.alpha()})'


def _musya_theme(name, c, dark):
    bg = c['bg']
    popup = c['popup']
    control = c['control']
    accent = c['accent']
    text = c['text']
    border = c['border']
    if dark:
        success, warning, danger = '#57c969', '#e8c547', '#e46363'
    else:
        success, warning, danger = '#2e7a66', '#a86c1c', '#c84c55'
    return Theme(
        name=name, dark=dark,
        bg=bg, surface=popup, surface_alt=control,
        input_bg=_mix(bg, popup, 0.60),
        border=border, border_strong=c['border_strong'],
        text=text, muted=c['muted'], faint=c['faint'],
        accent=accent, accent_hover=_mix(accent, text, 0.18),
        accent_pressed=_mix(accent, bg, 0.24), accent_soft=c['gold'],
        on_accent=_readable(accent),
        hover=c['hover'], pressed=accent,
        success=success, warning=warning, danger=danger,
        selection=_mix(popup, accent, 0.35),
        scrollbar=_mix(border, bg, 0.20), scrollbar_hover=c['border_strong'],
        tooltip_bg=popup, tooltip_text=text,
        gold=c['gold'], stripe=c['alt'], stripe_edge=c['stripe_edge'],
        list_separator=_argb(c['list_sep']),
        tab_selected=_argb(c['tab_selected']), tab_hover=_argb(c['tab_hover']),
        bg_gradient=bg,
    )


MUSYA_DARK = dict(
    bg='#25252a', popup='#202025', control='#464966', accent='#3e6c45',
    text='#eeeeee', muted='#aaaaaa', faint='#666666', gold='#ada24b',
    border='#6b6f8f', border_strong='#8e94b8', hover='#575b7f',
    stripe_edge='#525252', list_sep='#aa575b7f', tab_selected='#cc3e6c45', tab_hover='#cc575b7f',
    alt='#26262c',
)
MUSYA_LIGHT = dict(
    bg='#f6f8fc', popup='#ffffff', control='#e6ecf5', accent='#2e7a66',
    text='#1b2230', muted='#6b778a', faint='#6f7a8d', gold='#2e7a66',
    border='#b7c4d9', border_strong='#9caecc', hover='#dce5f2',
    stripe_edge='#d8e1ee', list_sep='#aabac9df', tab_selected='#c02e7a66', tab_hover='#aadce5f2',
    alt='#eef3fa',
)
MUSYA_DARK_RED = dict(
    bg='#1e1719', popup='#231a1d', control='#4a3136', accent='#8a3b48',
    text='#f0e8ea', muted='#b9a5aa', faint='#a49297', gold='#d06b4d',
    border='#7b565f', border_strong='#9a6a76', hover='#66444b',
    stripe_edge='#5c3c43', list_sep='#aa775059', tab_selected='#cc8a3b48', tab_hover='#aa66444b',
    alt='#241b1e',
)
MUSYA_DARK_PURPLE = dict(
    bg='#1c1824', popup='#211c2c', control='#41355a', accent='#6f4ea1',
    text='#eee9f7', muted='#b9afcd', faint='#9e93b3', gold='#b486d8',
    border='#75659c', border_strong='#9383bc', hover='#5b4d79',
    stripe_edge='#544872', list_sep='#aa6b5a8e', tab_selected='#cc6f4ea1', tab_hover='#aa5b4d79',
    alt='#231e2f',
)
MUSYA_MIDNIGHT = dict(
    bg='#141b24', popup='#18212c', control='#2c4158', accent='#3c7fa6',
    text='#e9f1f9', muted='#a9bed1', faint='#91a4b8', gold='#65b0c8',
    border='#4d6986', border_strong='#6585a7', hover='#35506a',
    stripe_edge='#3c536b', list_sep='#aa44617d', tab_selected='#cc3c7fa6', tab_hover='#aa35506a',
    alt='#17202b',
)
MUSYA_EMERALD = dict(
    bg='#12211d', popup='#162a25', control='#27473e', accent='#2f8f73',
    text='#e7f6f0', muted='#a8c6ba', faint='#95b3a8', gold='#78c9a9',
    border='#487a6a', border_strong='#5d9d88', hover='#2e574b',
    stripe_edge='#356154', list_sep='#aa3a6d5e', tab_selected='#cc2f8f73', tab_hover='#aa2e574b',
    alt='#172c26',
)
MUSYA_COPPER = dict(
    bg='#211915', popup='#2a201a', control='#5b4033', accent='#b06a45',
    text='#f6ece5', muted='#cab4a8', faint='#b5a197', gold='#d79a62',
    border='#936551', border_strong='#b07e67', hover='#724d3d',
    stripe_edge='#775242', list_sep='#aa8a5e49', tab_selected='#ccb06a45', tab_hover='#aa724d3d',
    alt='#2b211c',
)

BYONIX = _musya_theme('byonix', MUSYA_DARK, True)
DARK = _musya_theme('dark', MUSYA_DARK, True)
LIGHT = _musya_theme('light', MUSYA_LIGHT, False)
DARK_RED = _musya_theme('dark_red', MUSYA_DARK_RED, True)
DARK_PURPLE = _musya_theme('dark_purple', MUSYA_DARK_PURPLE, True)
MIDNIGHT = _musya_theme('midnight', MUSYA_MIDNIGHT, True)
EMERALD = _musya_theme('emerald', MUSYA_EMERALD, True)
COPPER = _musya_theme('copper', MUSYA_COPPER, True)
PRESETS = {
    'byonix': BYONIX, 'dark': DARK, 'light': LIGHT, 'dark_red': DARK_RED,
    'dark_purple': DARK_PURPLE, 'midnight': MIDNIGHT, 'emerald': EMERALD,
    'copper': COPPER,
}

# Editable palette values exposed on the Interface settings page.
COLOR_SETTINGS = (
    ('ui_bg', 'Фон', 'Основной фон лаунчера.', '#25252a'),
    ('ui_panel', 'Панели', 'Карточки, таблицы и всплывающие окна.', '#202025'),
    ('ui_input', 'Поля', 'Поля ввода.', '#2e2e37'),
    ('ui_control', 'Кнопки', 'Заливка обычных кнопок и элементов управления.', '#464966'),
    ('ui_border', 'Границы', 'Рамки карточек, полей и разделители.', '#6b6f8f'),
    ('ui_text', 'Текст', 'Основной текст интерфейса.', '#eeeeee'),
    ('ui_muted', 'Второстепенный текст', 'Подписи и пояснения.', '#aaaaaa'),
    ('ui_accent', 'Акцент', 'Активные вкладки и отметки.', '#3e6c45'),
)


def custom_theme(values):
    values = values or {}
    bg = _color(values.get('ui_bg'), BYONIX.bg)
    surface = _color(values.get('ui_panel'), BYONIX.surface)
    control = _color(values.get('ui_control'), BYONIX.surface_alt)
    input_bg = _color(values.get('ui_input'), BYONIX.input_bg)
    border = _color(values.get('ui_border'), BYONIX.border)
    text = _color(values.get('ui_text'), BYONIX.text)
    muted = _color(values.get('ui_muted'), BYONIX.muted)
    accent = _color(values.get('ui_accent'), BYONIX.accent)
    dark = QColor(bg).lightness() < 128
    if dark:
        success, warning, danger = BYONIX.success, BYONIX.warning, BYONIX.danger
    else:
        success, warning, danger = '#2e7a66', '#a86c1c', '#c84b55'
    return Theme(
        name='custom', dark=dark,
        bg=bg, surface=surface, surface_alt=control, input_bg=input_bg,
        border=border, border_strong=_mix(border, text, 0.24),
        text=text, muted=muted, faint=_mix(muted, bg, 0.34),
        accent=accent, accent_hover=_mix(accent, text, 0.18),
        accent_pressed=_mix(accent, bg, 0.24), accent_soft=accent,
        on_accent=_readable(accent),
        hover=_mix(control, accent, 0.20), pressed=_mix(control, accent, 0.38),
        success=success, warning=warning, danger=danger,
        selection=_mix(surface, accent, 0.35),
        scrollbar=_mix(border, bg, 0.20), scrollbar_hover=_mix(border, text, 0.30),
        tooltip_bg=surface, tooltip_text=text,
        gold=accent, stripe=_mix(surface, bg, 0.35), stripe_edge=border,
        list_separator=_rgba(_mix(border, bg, 0.40), 170),
        tab_selected=_rgba(accent, 204), tab_hover=_rgba(_mix(control, accent, 0.35), 170),
        bg_gradient=bg,
    )

CURRENT = BYONIX
SYSTEM_PALETTE = None


def current():
    return CURRENT


def _rgba(hex_color, alpha):
    c = QColor(hex_color)
    return f'rgba({c.red()}, {c.green()}, {c.blue()}, {alpha})'


def system_dark(app):
    try:
        scheme = app.styleHints().colorScheme()
        if scheme == Qt.ColorScheme.Dark:
            return True
        if scheme == Qt.ColorScheme.Light:
            return False
    except (AttributeError, TypeError):
        pass
    try:
        return app.palette().window().color().lightness() < 128
    except Exception:
        return False


def system_theme(app):
    palette = SYSTEM_PALETTE
    if palette is None:
        try:
            palette = app.palette()
        except Exception:
            palette = None
    if palette is None:
        return DARK if system_dark(app) else LIGHT
    role = QPalette.ColorRole
    bg = palette.color(role.Window).name()
    base = palette.color(role.Base).name()
    button = palette.color(role.Button).name()
    text = palette.color(role.WindowText).name()
    highlight = palette.color(role.Highlight).name()
    if not QColor(bg).isValid() or not QColor(text).isValid() or bg == text:
        return DARK if system_dark(app) else LIGHT
    dark = QColor(bg).lightness() < 128
    surface = _mix(bg, base, 0.55)
    control = button
    if abs(QColor(button).lightness() - QColor(bg).lightness()) < 10:
        control = _mix(bg, text, 0.14)
    if abs(QColor(highlight).lightness() - QColor(bg).lightness()) < 18:
        highlight = _mix(text, bg, 0.35)
    border = _mix(control, text, 0.28)
    muted = _mix(text, bg, 0.46)
    faint = _mix(text, bg, 0.66)
    success, warning, danger = (('#57c969', '#e8c547', '#e46363') if dark
                                else ('#2e7a66', '#a86c1c', '#c84b55'))
    return Theme(
        name='system', dark=dark,
        bg=bg, surface=surface, surface_alt=control, input_bg=base,
        border=border, border_strong=_mix(border, text, 0.24),
        text=text, muted=muted, faint=faint,
        accent=highlight, accent_hover=_mix(highlight, text, 0.18),
        accent_pressed=_mix(highlight, bg, 0.24), accent_soft=highlight,
        on_accent=_readable(highlight),
        hover=_mix(control, highlight, 0.25), pressed=_mix(control, highlight, 0.45),
        success=success, warning=warning, danger=danger,
        selection=_mix(surface, highlight, 0.35),
        scrollbar=_mix(border, bg, 0.20), scrollbar_hover=_mix(border, text, 0.35),
        tooltip_bg=surface, tooltip_text=text,
        gold=highlight, stripe=_mix(surface, bg, 0.40), stripe_edge=border,
        list_separator=_rgba(_mix(border, bg, 0.40), 170),
        tab_selected=_rgba(highlight, 204),
        tab_hover=_rgba(_mix(control, highlight, 0.35), 170),
        bg_gradient=bg,
    )


def resolve(app, name, values=None):
    name = (name or 'byonix').lower()
    if name == 'system':
        return system_theme(app)
    if name == 'custom':
        return custom_theme(values)
    if name in PRESETS:
        return PRESETS[name]
    return BYONIX


def _palette(t):
    p = QPalette()
    roles = QPalette.ColorRole

    def color(role, value):
        p.setColor(role, QColor(value))

    color(roles.Window, t.bg)
    color(roles.WindowText, t.text)
    color(roles.Base, t.input_bg)
    color(roles.AlternateBase, t.stripe)
    color(roles.ToolTipBase, t.tooltip_bg)
    color(roles.ToolTipText, t.tooltip_text)
    color(roles.Text, t.text)
    color(roles.Button, t.surface_alt)
    color(roles.ButtonText, t.text)
    color(roles.BrightText, '#ffffff')
    color(roles.Highlight, t.selection)
    color(roles.HighlightedText, t.text)
    color(roles.PlaceholderText, t.faint)
    color(roles.Link, t.gold)
    color(roles.LinkVisited, t.gold)
    color(roles.Mid, t.border)
    color(roles.Dark, t.border_strong)
    color(roles.Light, t.surface)
    return p


def load_fonts(app, assets):
    folder = Path(assets) / 'fonts'
    loaded = []
    if folder.is_dir():
        for path in sorted(folder.glob('*.ttf')):
            ident = QFontDatabase.addApplicationFont(str(path))
            if ident >= 0:
                loaded.extend(QFontDatabase.applicationFontFamilies(ident))
    family = 'Noto Sans' if 'Noto Sans' in loaded else (loaded[0] if loaded else app.font().family())
    font = QFont(family, 10)
    font.setStyleStrategy(QFont.StyleStrategy.PreferAntialias)
    app.setFont(font)
    return family


def stylesheet(t, assets):
    tick = str((Path(assets) / 'icons' / ('check-light.svg' if t.dark else 'tick.svg')).resolve()).replace('\\', '/')
    chevron = str((Path(assets) / 'chevron.svg').resolve()).replace('\\', '/')
    stripe = str((Path(assets) / 'icons' / 'stripe.svg').resolve()).replace('\\', '/')
    stripe_bg = (f"background-image: url({stripe}); background-repeat: repeat;"
                 if t.name == 'byonix' else f"background: {t.stripe};")
    row_hover = _mix(t.bg, t.hover, 0.45)
    row_selected = _mix(t.surface, t.hover, 0.72)
    return f"""
* {{ outline: none; }}
QWidget {{
    color: {t.text}; font-family: "Noto Sans"; font-size: 15px;
}}
QWidget#root {{ background: {t.bg_gradient}; }}
QDialog, QMessageBox {{ background: {t.surface}; }}
QLabel#dialogTitle {{ color: {t.text}; font-size: 15px; font-weight: 700; }}
QLabel#dialogText {{ color: {t.text}; font-size: 13px; }}
QLabel#hint {{ color: {t.muted}; font-size: 12px; }}
QLabel#proxyStatus {{ color: {t.text}; font-size: 12px; font-weight: 600; }}
QDialog QLabel#nano {{ font-size: 16px; }}
QDialog QLabel#section {{ color: {t.muted}; font-size: 12px; font-weight: 500; }}
QDialog QLabel#detail, QDialog QLabel#muted {{ font-size: 12px; }}
QDialog QLineEdit, QDialog QComboBox, QDialog QPlainTextEdit {{ padding: 3px 8px; min-height: 18px; }}
QDialog QCheckBox {{ font-size: 12px; spacing: 6px; }}
QDialog QCheckBox::indicator {{ width: 14px; height: 14px; }}
QDialog QPushButton {{ font-size: 13px; }}
QMessageBox QLabel {{ font-size: 13px; }}
QMessageBox QPushButton {{ min-width: 64px; padding: 3px 10px; font-size: 13px; }}
QPushButton#mini {{ font-size: 12px; }}
QWidget#header {{ background: transparent; }}

QLabel#nano, QLabel#h1 {{ color: {t.gold}; font-size: 20px; font-weight: 700; }}
QLabel#h2 {{ color: {t.text}; font-size: 16px; font-weight: 600; }}
QLabel#version {{ color: {t.faint}; font-size: 12px; }}
QLabel#section {{ color: {t.muted}; font-size: 13px; font-weight: 500; }}
QLabel#eyebrow {{ color: {t.gold}; font-size: 13px; font-weight: 700; }}
QLabel#muted {{ color: {t.muted}; }}
QLabel#detail {{ color: {t.muted}; font-size: 13px; }}
QLabel#faint {{ color: {t.faint}; font-size: 13px; }}
QLabel#mono {{ color: {t.muted}; font-family: "DejaVu Sans Mono", monospace; font-size: 13px; }}
QLabel#status {{ color: {t.muted}; font-size: 13px; }}
QLabel#info {{ color: {t.muted}; font-size: 13px; }}
QLabel#error {{ color: {t.danger}; font-size: 13px; }}
QLabel#checkName {{ color: {t.text}; font-weight: 500; }}
QLabel#checkValue {{ color: {t.text}; font-weight: 500; }}
QLabel#columnHeader {{ color: {t.muted}; font-size: 12px; font-weight: 500; }}
QLabel#serverName {{ color: {t.text}; font-size: 14px; font-weight: 500; }}
QLabel#serverMeta {{ color: {t.muted}; font-size: 12px; font-weight: 500; }}
QLabel#serverPlayers {{
    color: {t.text}; font-family: "DejaVu Sans Mono", monospace; font-size: 12px; font-weight: 500;
}}
QLabel#entryArrow {{ color: {t.muted}; font-size: 9px; }}
QLabel#entryArrow[expanded="true"] {{ color: {t.gold}; }}
QLabel#fieldLabel {{ color: {t.muted}; font-size: 12px; }}
QLabel#fieldValue {{ color: {t.text}; font-size: 13px; }}

QFrame#goldline {{ background: {t.gold}; border: none; min-height: 2px; max-height: 2px; }}
QFrame#hero {{ background: {t.surface}; border: 1px solid {t.border}; border-radius: 0; }}
QFrame#homebar, QFrame#subbar {{
    {stripe_bg} border: none; border-top: 2px solid {t.stripe_edge}; border-radius: 0;
}}
QFrame#rule, QFrame#listRule {{ background: {t.stripe_edge}; border: none; max-height: 1px; min-height: 1px; }}
QFrame#cellSep {{
    background: {t.list_separator}; border: none; min-width: 2px; max-width: 2px;
}}
QWidget#serverContent {{ background: transparent; }}
QWidget#serverEntry, QWidget#listHeader, QWidget#serverHeader {{
    background: transparent;
}}
QWidget#serverEntry[alt="true"] {{ background: {t.stripe}; }}
QWidget#serverEntry[hovered="true"], QWidget#serverEntry[expanded="true"] {{
    background: {row_hover};
}}
QWidget#serverDetails {{
    background: {t.surface}; border: none; border-top: 1px solid {t.stripe_edge};
}}

QPushButton {{
    background: {t.surface_alt}; color: {t.text}; border: none; border-radius: 0;
    padding: 5px 14px; font-size: 15px; font-weight: 500;
}}
QPushButton:hover {{ background: {t.hover}; }}
QPushButton:pressed {{ background: {t.pressed}; color: {t.text}; }}
QPushButton:checked {{ background: {t.pressed}; color: {t.text}; }}
QPushButton:disabled {{ background: {t.surface}; color: {t.faint}; }}
QPushButton#barprimary, QPushButton#primary {{ background: {t.surface_alt}; color: {t.text}; }}
QPushButton#barprimary:hover, QPushButton#primary:hover {{ background: {t.hover}; }}
QPushButton#homeaction {{
    background: {t.surface_alt}; color: {t.text}; border: none;
    padding: 2px 8px; font-size: 13px;
}}
QPushButton#homeaction:hover {{ background: {t.hover}; }}
QPushButton#homeaction:pressed {{ background: {t.pressed}; }}
QPushButton#rowconnect {{ padding: 1px 5px; font-size: 12px; font-weight: 700; border-radius: 0; }}
QPushButton#rowfavorite {{ padding: 1px 8px; font-size: 12px; font-weight: 700; }}
QPushButton#iconbutton {{ padding: 0; }}
QPushButton#tab, QPushButton#subtab {{
    background: transparent; border: none; border-radius: 0;
    padding: 0 16px; color: {t.text}; font-weight: 500;
}}
QPushButton#tab:hover, QPushButton#subtab:hover {{
    background: {t.tab_hover}; color: {t.text};
}}
QPushButton#tab:checked, QPushButton#subtab:checked {{
    background: {t.tab_selected}; color: {t.text}; font-weight: 500;
}}
QPushButton#tab:pressed, QPushButton#subtab:pressed {{
    background: {t.tab_selected}; color: {t.text};
}}
QPushButton#star {{
    background: transparent; border: none; padding: 2px 8px;
    color: {t.text}; font-size: 16px;
}}
QPushButton#star:hover {{ background: {t.hover}; }}
QPushButton#star:disabled {{ color: {t.faint}; }}

QLineEdit, QComboBox, QPlainTextEdit {{
    background: {t.input_bg}; color: {t.text};
    border: 1px solid {t.border}; border-radius: 0;
    padding: 3px 10px; min-height: 20px;
    selection-background-color: {t.hover}; selection-color: {t.text};
}}
QLineEdit:hover, QComboBox:hover, QPlainTextEdit:hover {{ border-color: {t.border_strong}; }}
QLineEdit#serverSearch {{
    border-color: {t.border}; background: {t.input_bg};
    padding: 4px 10px; min-height: 22px;
}}
QLineEdit#serverSearch:hover {{ border-color: {t.border_strong}; }}
QLineEdit:disabled, QComboBox:disabled, QPlainTextEdit:disabled {{ color: {t.faint}; background: {t.surface}; border-color: {t.border}; }}
QComboBox {{ background: {t.surface_alt}; border: none; padding-right: 26px; }}
QComboBox:hover {{ background: {t.hover}; }}
QComboBox::drop-down {{ border: none; width: 26px; }}
QComboBox::down-arrow {{ image: url({chevron}); width: 10px; height: 10px; }}
QComboBox QAbstractItemView {{
    background: {t.surface}; color: {t.text}; border: 1px solid {t.border_strong};
    padding: 3px; outline: none;
    selection-background-color: {t.hover}; selection-color: {t.text};
}}

QCheckBox {{ spacing: 7px; color: {t.text}; }}
QCheckBox::indicator {{
    width: 18px; height: 18px; border-radius: 0;
    border: 1px solid {t.border}; background: transparent;
}}
QCheckBox::indicator:hover {{ border-color: {t.border_strong}; }}
QCheckBox::indicator:checked {{
    border-color: {t.border_strong}; background: transparent; image: url({tick});
}}
QCheckBox::indicator:disabled {{ background: transparent; border-color: {t.border}; }}

QTableWidget {{
    background: transparent; alternate-background-color: transparent;
    border: none; border-radius: 0; gridline-color: transparent; outline: none;
    selection-background-color: {row_selected}; selection-color: {t.text};
}}
QTableWidget::item {{ padding: 0 6px; border: none; }}
QTableWidget::item:selected {{
    background: {row_selected}; color: {t.text}; border: none;
}}
QHeaderView {{ background: transparent; border: none; }}
QHeaderView::section {{
    background: transparent; color: {t.muted};
    border: none; border-bottom: 1px solid {t.stripe_edge};
    padding: 3px 6px; font-size: 12px; font-weight: 500;
}}
QHeaderView::section:last {{ border-right: none; }}
QTableCornerButton::section {{ background: transparent; border: none; }}
QScrollArea {{ background: transparent; border: none; }}
QScrollArea > QWidget > QWidget {{ background: transparent; }}
QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: {t.scrollbar}; border-radius: 4px; min-height: 28px; }}
QScrollBar::handle:vertical:hover {{ background: {t.scrollbar_hover}; }}
QScrollBar::handle:vertical:disabled {{ background: transparent; }}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{ background: transparent; }}
QScrollBar:horizontal {{ background: transparent; height: 10px; margin: 2px; }}
QScrollBar::handle:horizontal {{ background: {t.scrollbar}; border-radius: 4px; min-width: 28px; }}
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{ width: 0; }}
QScrollBar::add-page:horizontal, QScrollBar::sub-page:horizontal {{ background: transparent; }}

QToolTip {{
    background: {t.tooltip_bg}; color: {t.tooltip_text};
    border: 1px solid {t.border_strong}; padding: 4px 7px;
}}
QMenu {{ background: {t.surface}; color: {t.text}; border: 1px solid {t.border_strong}; padding: 3px; }}
QMenu::item {{ padding: 5px 16px; }}
QMenu::item:selected {{ background: transparent; color: {t.text}; }}
"""

def apply(app, name, assets, values=None):
    global CURRENT, SYSTEM_PALETTE
    if SYSTEM_PALETTE is None:
        try:
            SYSTEM_PALETTE = QPalette(app.palette())
        except Exception:
            pass
    tokens = resolve(app, name, values)
    CURRENT = tokens
    try:
        app.setStyle('Fusion')
    except Exception:
        pass
    load_fonts(app, assets)
    app.setPalette(_palette(tokens))
    app.setStyleSheet(stylesheet(tokens, assets))
    return tokens
