"""Small non-interactive monitor. Its timer also runs when Byonix is minimized."""
from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtWidgets import QLabel
import engine
import session
import theme


def caption(sample):
    first = f"{sample['fps']:.1f} FPS    {sample['size']}"
    if 'frame_ms' not in sample:
        return first + (f"    ≈ {1000 / sample['fps']:.1f} мс" if sample['fps'] else '')
    frame = f"{sample['backend']}: кадр {sample['frame_ms']:.2f} мс    p95 {sample['p95_ms']:.2f} мс"
    if 'p99_ms' in sample:
        frame += f"    p99 {sample['p99_ms']:.2f} мс"
    lines = [first, frame]
    inputs = []
    if 'down_ms' in sample:
        inputs.append(f"↓ {sample['down_ms']:.1f} мс")
    if 'up_ms' in sample:
        inputs.append(f"↑ {sample['up_ms']:.1f} мс")
    if 'click_ms' in sample:
        inputs.append(f"клик {sample['click_ms']:.1f} мс")
    if inputs:
        lines.append('Ввод: ' + ', '.join(inputs))
    if sample.get('empty_draws') or sample.get('empty_clears'):
        lines.append(f"Пропущено: отрисовок {sample['empty_draws']:.0f}, очисток {sample['empty_clears']:.0f}")
    return '\n'.join(lines)


class Monitor(QLabel):
    def __init__(self):
        flags = Qt.WindowType
        super().__init__(None, flags.Tool | flags.FramelessWindowHint | flags.WindowStaysOnTopHint |
                         flags.WindowDoesNotAcceptFocus | flags.WindowTransparentForInput)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WidgetAttribute.WA_QuitOnClose, False)
        self.setTextFormat(Qt.TextFormat.PlainText)
        self.setWordWrap(True)
        self.tokens = theme.current()
        self.set_theme(self.tokens)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.poll)

    def set_theme(self, tokens=None):
        tokens = tokens or theme.current()
        self.tokens = tokens
        self.setStyleSheet(
            f'background:{tokens.surface};color:{tokens.text};'
            f'border:1px solid {tokens.border_strong};border-left:3px solid {tokens.accent};'
            'font:600 13px "DejaVu Sans Mono";padding:8px 12px;')

    def toggle(self, enabled):
        if enabled:
            self.timer.start(1000)
            self.poll()
        else:
            self.timer.stop()
            self.hide()

    def poll(self):
        for mode, log in [(1, engine.BASE / 'online/network.log'), (2, engine.DATA / 'mode2.log')]:
            sample = session.live_frames(mode, log)
            if sample and engine.running(mode):
                text = caption(sample)
                if self.text() != text:
                    self.setText(text)
                    self.adjustSize()
                if not self.isVisible():
                    screen = self.screen()
                    if screen is not None:
                        area = screen.availableGeometry()
                        self.setMaximumWidth(max(200, min(380, area.width() - 32)))
                        self.move(area.x() + 16, area.y() + 38)
                    self.show()
                return
        self.hide()
