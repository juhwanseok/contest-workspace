"""Animated conveyor demonstration backed by the existing surface inspection engine."""

from collections import deque
from pathlib import Path

from PySide6.QtCore import QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QImageReader, QLinearGradient, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (
    QDialog, QFileDialog, QFrame, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget,
)

from desktop.presentation import FINAL_LABELS, inspection_reason


ACCENT = '#56e2d3'
OUTCOMES = {
    'normal': ('#56e2ae', '통과', '검사 기준에 따라 자동 정상으로 처리'),
    'defect': ('#ff7d88', '결함 분류', '자동 결함으로 기록 · 분류 영상 확인'),
    'review': ('#ffc56d', '담당자 확인', '사진과 판정 근거를 담당자가 확인'),
}
SCAN_POSITION = 525
EXIT_POSITION = 805


class Conveyor(QWidget):
    """Draw the moving sample at its original aspect ratio beneath the fixed head."""

    def __init__(self):
        super().__init__()
        self.setMinimumHeight(240)
        self.sample = QPixmap()
        self.position = 190
        self.belt = 0
        self.scanning = False
        self.tint = ACCENT

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        p.fillRect(self.rect(), QColor('#111c29'))
        scale = min(self.width() / 1000, self.height() / 330)
        p.translate((self.width() - 1000 * scale) / 2, (self.height() - 330 * scale) / 2)
        p.scale(scale, scale)

        def box(x, y, w, h, fill, border=None, radius=0):
            p.setBrush(fill if isinstance(fill, QLinearGradient) else QColor(fill))
            p.setPen(QPen(QColor(border), 1) if border else Qt.NoPen)
            p.drawRoundedRect(QRectF(x, y, w, h), radius, radius)

        def line(x, y, width, color):
            box(x, y, width, 1, color)

        def label(x, y, w, text, color='#b7c8d8', size=12):
            p.setFont(QFont('Malgun Gothic', size, QFont.Weight.DemiBold))
            p.setPen(QColor(color))
            p.drawText(QRectF(x, y, w, 28), Qt.AlignHCenter | Qt.AlignVCenter, text)

        for y in range(16, 330, 24):
            line(0, y, 1000, '#1a2838')
        label(65, 34, 140, '투입', '#a6bdd1', 12)
        label(800, 34, 120, '배출', '#a6bdd1', 12)

        box(30, 164, 940, 130, '#090f16', '#3e566a', 16)
        p.save()
        p.setClipRect(QRectF(38, 174, 924, 109))
        for x in range(-22 + self.belt, 985, 26):
            roller = QLinearGradient(x, 0, x + 20, 0)
            roller.setColorAt(0, QColor('#14202d'))
            roller.setColorAt(.40, QColor('#364857'))
            roller.setColorAt(.58, QColor('#465562'))
            roller.setColorAt(1, QColor('#14202d'))
            box(x, 172, 21, 115, roller, radius=2)
        p.restore()
        for y in (161, 282):
            rail = QLinearGradient(0, y, 0, y + 14)
            rail.setColorAt(0, QColor('#a0afbb'))
            rail.setColorAt(.24, QColor('#647887'))
            rail.setColorAt(1, QColor('#2b3c4b'))
            box(30, y, 940, 14, rail, radius=5)
            for x in range(50, 968, 40):
                box(x, y + 5, 4, 4, '#24323c', radius=2)

        if not self.sample.isNull():
            aspect = self.sample.width() / self.sample.height()
            width = min(360, 94 * aspect)
            height = width / aspect
            rect = QRectF(self.position - width / 2, 228 - height / 2, width, height)
            box(rect.x() - 2, rect.y() + 4, width + 4, height + 4, '#080d13', radius=2)
            p.drawPixmap(rect, self.sample, QRectF(self.sample.rect()))
            p.setBrush(Qt.NoBrush)
            p.setPen(QPen(QColor(self.tint), 1.5))
            p.drawRect(rect)

        box(SCAN_POSITION - 59, 32, 118, 18, '#324957', '#61798d', 4)
        box(SCAN_POSITION - 76, 48, 152, 67, '#1b2a37', '#587282', 11)
        label(SCAN_POSITION - 76, 56, 152, '표면 검출기', '#e3eef6', 12)
        box(SCAN_POSITION - 26, 99, 52, 22, '#233f4e', '#7296a5', 5)
        box(SCAN_POSITION - 10, 107, 20, 16, self.tint, radius=4)
        beam = QLinearGradient(0, 123, 0, 281)
        beam.setColorAt(0, QColor(54, 228, 213, 100 if self.scanning else 36))
        beam.setColorAt(1, QColor(54, 228, 213, 14))
        box(SCAN_POSITION - 12, 123, 24, 157, beam)
        box(SCAN_POSITION - 1, 176, 2, 104, self.tint)
        label(386, 300, 278, '검사 지점', '#aec6d9', 11)


class FactoryDialog(QDialog):
    inspected = Signal(dict)

    def __init__(self, engine, worker_type, samples, parent=None):
        super().__init__(parent)
        self.engine = engine
        self.worker_type = worker_type
        self.samples = tuple(samples)
        self.queue = deque()
        self.worker = None
        self.phase = 'idle'
        self.result = None
        self.path = None
        self.setWindowTitle('MetalScope | 공정 검사 시연')
        self.resize(1130, 735)
        self.setMinimumSize(750, 590)
        self.setStyleSheet("""
            QDialog, QWidget {background:#101923; color:#e9f3fa}
            QLabel {color:#e9f3fa; font-size:14px}
            QLabel#caption {color:#a9bfd1; font-size:13px}
            QLabel#title {font-size:29px; font-weight:700; color:#f0f8fd}
            QFrame#strip {background:#192838; border:1px solid #344a5e; border-radius:10px}
            QFrame#strip QLabel {background:transparent}
            QPushButton {background:#203347; border:1px solid #426176; color:#e9f3fa; padding:10px 16px}
            QPushButton:hover {background:#2b4760}
            QPushButton#primary {background:#56e2d3; border-color:#56e2d3; color:#10222b}
            QPushButton:disabled, QPushButton#primary:disabled {background:#1a2735; border-color:#2c3d4d; color:#8197a8}
        """)
        root = QVBoxLayout(self)
        root.setContentsMargins(28, 20, 28, 20)
        root.setSpacing(11)
        self.add_label(root, 'MetalScope   /   표면 검사 라인', 'title')
        self.add_label(root, '컨베이어 시뮬레이션  ·  실제 금속 표면 사진과 검사 모델 사용', 'caption')
        buttons = QHBoxLayout()
        self.demo = QPushButton('예제 순차 검사')
        self.demo.setObjectName('primary')
        self.choose = QPushButton('사진 선택 후 검사')
        self.stop = QPushButton('다음 투입 중지')
        self.demo.clicked.connect(lambda: self.start(self.samples))
        self.choose.clicked.connect(self.choose_image)
        self.stop.clicked.connect(self.stop_queue)
        for button in (self.demo, self.choose, self.stop):
            buttons.addWidget(button)
        buttons.addStretch()
        self.sequence = self.add_label(buttons, '', 'caption')
        root.addLayout(buttons)
        self.belt = Conveyor()
        root.addWidget(self.belt, 1)

        strip = QFrame()
        strip.setObjectName('strip')
        columns = QHBoxLayout(strip)
        columns.setContentsMargins(16, 11, 16, 11)
        stream = QVBoxLayout()
        evidence = QVBoxLayout()
        self.add_label(stream, '금속 표면 상태', 'caption')
        self.outcome = self.add_label(stream, '투입 대기')
        self.add_label(evidence, '판정 근거 및 다음 조치', 'caption')
        self.reason = self.add_label(evidence, '예제 또는 사진을 선택하면 검사 지점에서 자동 검사')
        self.reason.setMinimumHeight(42)
        self.scores = self.add_label(evidence, '', 'caption')
        self.scores.setMinimumHeight(20)
        columns.addLayout(stream, 2)
        columns.addLayout(evidence, 5)
        root.addWidget(strip)
        self.add_label(root, '화면의 레일과 검출기는 시연용이며, 표면 상태는 프로그램의 검사 판정 기준으로 표시', 'caption')
        self.timer = QTimer(self)
        self.timer.setInterval(20)
        self.timer.timeout.connect(self.tick)
        self.exit_delay = QTimer(self)
        self.exit_delay.setSingleShot(True)
        self.exit_delay.timeout.connect(self.next_sample)
        self.stop.setEnabled(False)
        self.demo.setEnabled(bool(self.samples))
        self.set_status('투입 대기', ACCENT)

    @staticmethod
    def add_label(layout, text, name=''):
        label = QLabel(text)
        label.setTextFormat(Qt.PlainText)
        label.setObjectName(name)
        label.setWordWrap(True)
        layout.addWidget(label)
        return label

    def set_status(self, text, color):
        self.outcome.setText(text)
        self.outcome.setStyleSheet(f'font-size:26px; font-weight:700; color:{color}')
        self.belt.tint = color
        self.belt.update()

    def choose_image(self):
        path, _ = QFileDialog.getOpenFileName(
            self, '금속 표면 이미지 선택', '', 'Images (*.jpg *.jpeg *.png *.bmp *.tif *.tiff)',
        )
        if path:
            self.start([Path(path)])

    def start(self, paths):
        if self.phase != 'idle' or not paths:
            return
        self.queue = deque(paths)
        self.total = len(self.queue)
        self.demo.setEnabled(False)
        self.choose.setEnabled(False)
        self.stop.setEnabled(self.total > 1)
        self.next_sample()

    def stop_queue(self):
        self.queue.clear()
        self.stop.setEnabled(False)

    def next_sample(self):
        if not self.queue:
            self.phase = 'idle'
            self.timer.stop()
            self.demo.setEnabled(bool(self.samples))
            self.choose.setEnabled(True)
            self.stop.setEnabled(False)
            return
        number = self.total - len(self.queue) + 1
        self.path = self.queue.popleft()
        self.stop.setEnabled(bool(self.queue))
        self.sequence.setText(f'{number}/{self.total}   {self.path.name}')
        self.result = None
        self.belt.sample = QPixmap()
        self.belt.position = 190
        self.scores.clear()
        reader = QImageReader(str(self.path))
        size = reader.size()
        if min(size.width(), size.height()) >= 3 and size.width() * size.height() <= 20_000_000:
            self.belt.sample = QPixmap.fromImage(reader.read())
        if self.belt.sample.isNull():
            self.failed('사진을 읽을 수 없습니다. 지원하는 형식과 이미지 크기를 확인하세요.')
            self.next_sample()
            return
        self.phase = 'moving'
        self.set_status('이송 중', ACCENT)
        self.reason.setText('원본 사진을 검사 지점까지 이송')
        self.timer.start()

    def tick(self):
        if self.phase == 'moving':
            self.belt.position = min(SCAN_POSITION, self.belt.position + 4)
            if self.belt.position == SCAN_POSITION:
                self.begin_inspection()
        elif self.phase == 'leaving':
            self.belt.position += 4
            if self.belt.position >= EXIT_POSITION:
                self.timer.stop()
                self.phase = 'display'
                self.exit_delay.start(1550)
        else:
            return
        self.belt.belt = (self.belt.belt + 4) % 26
        self.belt.update()

    def begin_inspection(self):
        self.timer.stop()
        self.phase = 'scanning'
        self.belt.scanning = True
        self.set_status('표면 검사 중', ACCENT)
        self.reason.setText('사진이 검출기에 도착 · 검사 결과 대기')
        self.worker = self.worker_type(self.engine, self.path, 'adaptive')
        self.worker.progress.connect(self.reason.setText)
        self.worker.completed.connect(self.show_result)
        self.worker.failed.connect(self.failed)
        self.worker.finished.connect(self.finish_inspection)
        self.worker.start()

    def show_result(self, result):
        self.result = result
        decision = result['decision']
        color, route, action = OUTCOMES[decision]
        self.set_status(FINAL_LABELS[decision], color)
        self.reason.setText(f'{route}  ·  {inspection_reason(result)}\n{action}')
        fusion = result.get('fusion') or {}
        recheck = result.get('recheck') or {}
        scores = []
        if 'score' in fusion:
            name = '1차 CNN' if fusion.get('mode') == 'cnn_single' else '모델 점수'
            scores.append(f"{name} {fusion['score']:.4f}")
        if 'combined_score' in recheck:
            scores.append(f"결합 로짓 {recheck['combined_score']:.4f}")
        elif recheck.get('outcome') == 'failed':
            scores.append('ViT 재검사 실패')
        scores.append(f"검사 ID {result['id']}")
        self.scores.setText('  ·  '.join(scores))
        self.inspected.emit(result)

    def failed(self, message):
        self.set_status('검사 오류', '#ff7d88')
        self.reason.setText(message)
        self.scores.clear()

    def finish_inspection(self):
        self.worker.deleteLater()
        self.worker = None
        self.belt.scanning = False
        self.phase = 'leaving'
        self.timer.start()

    def closeEvent(self, event):
        if self.worker is not None:
            self.queue.clear()
            event.ignore()
            return
        self.timer.stop()
        self.exit_delay.stop()
        self.queue.clear()
        super().closeEvent(event)

    def reject(self):
        # Escape follows the same worker lifetime rule as the window close button.
        if self.worker is not None:
            self.queue.clear()
            return
        self.timer.stop()
        self.exit_delay.stop()
        self.queue.clear()
        super().reject()
