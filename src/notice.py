"""Desktop-neutral errors for asynchronous launch tasks."""
import sys
from pathlib import Path
from PyQt6.QtCore import Qt
from PyQt6.QtGui import QIcon
from PyQt6.QtWidgets import QApplication, QDialog, QLabel, QPushButton, QHBoxLayout, QVBoxLayout

BASE = Path(__file__).resolve().parent
ASSETS = BASE / 'assets'
if not ASSETS.is_dir():
    ASSETS = BASE.parent / 'assets'
ICON = ASSETS / 'byonix_icon.png'


def main():
    app = QApplication(['Byonix'])
    app.setApplicationName('Byonix')
    app.setDesktopFileName('byonix')
    icon = QIcon(str(ICON))
    app.setWindowIcon(icon)
    dialog = QDialog()
    dialog.setWindowTitle('Byonix')
    dialog.setWindowIcon(icon)
    dialog.setModal(True)
    dialog.setMinimumWidth(280)
    dialog.setMaximumWidth(420)
    dialog.setStyleSheet(
        'QDialog { background: #202025; }'
        'QLabel { color: #eeeeee; font-size: 13px; }'
        'QPushButton { background: #464966; color: #eeeeee; border: none; '
        'padding: 4px 14px; font-size: 13px; }'
        'QPushButton:hover { background: #575b7f; }')
    layout = QVBoxLayout(dialog)
    layout.setContentsMargins(14, 12, 14, 12)
    layout.setSpacing(8)
    message = QLabel(sys.argv[1] if len(sys.argv) > 1 else 'Launch failed.')
    message.setWordWrap(True)
    message.setTextFormat(Qt.TextFormat.PlainText)
    layout.addWidget(message)
    buttons = QHBoxLayout()
    buttons.setSpacing(6)
    buttons.addStretch()
    close = QPushButton('Понятно')
    close.setDefault(True)
    close.clicked.connect(dialog.accept)
    buttons.addWidget(close)
    layout.addLayout(buttons)
    dialog.adjustSize()
    dialog.exec()


if __name__ == '__main__':
    main()
