"""Conversation and saved search views for the inspection desktop."""

from html import escape
from pathlib import Path
import uuid

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QComboBox, QDialog, QHBoxLayout, QLabel, QLineEdit, QPushButton, QTextBrowser, QVBoxLayout, QWidget,
)

from desktop.history_gui import HistoryWorker
from desktop.local_chat import IDENTIFIER, LocalChat


class LocalChatPage(QWidget):
    busy_changed = Signal(bool)
    record_selected = Signal(str)

    def __init__(self, engine, parent=None):
        super().__init__(parent)
        self.service = LocalChat(engine)
        self.session = uuid.uuid4().hex
        self.worker = None
        self.external_busy = False
        self.pending = ''
        root = QVBoxLayout(self)
        title = QLabel('Gemma와 대화')
        title.setObjectName('title')
        root.addWidget(title)
        intro = QLabel('일반 질문을 하거나 검사 이력을 찾을 수 있습니다. '
                       '예: “최근 담당자 검토 3건 보여줘” → “아까 찾은 결과 다시 보여줘”')
        intro.setWordWrap(True)
        root.addWidget(intro)

        sessions = QHBoxLayout()
        self.session_box = QComboBox()
        self.session_box.setStyleSheet('min-width: 80px')
        self.session_box.currentIndexChanged.connect(self.select_session)
        self.new = QPushButton('새 대화')
        self.new.clicked.connect(self.new_session)
        sessions.addWidget(self.session_box, 1)
        sessions.addWidget(self.new)
        root.addLayout(sessions)
        saved = QHBoxLayout()
        self.saved = QComboBox()
        self.saved.setStyleSheet('min-width: 80px')
        self.reopen = QPushButton('이전 검색 열기')
        self.reopen.clicked.connect(self.reopen_selected)
        self.saved.currentIndexChanged.connect(self.update_reopen)
        saved.addWidget(self.saved, 1)
        saved.addWidget(self.reopen)
        root.addLayout(saved)

        self.conversation = QTextBrowser()
        self.conversation.setOpenLinks(False)
        self.conversation.setOpenExternalLinks(False)
        self.conversation.anchorClicked.connect(self.open_link)
        root.addWidget(self.conversation, 1)
        composer = QHBoxLayout()
        self.input = QLineEdit()
        self.input.setMaxLength(1500)
        self.input.setPlaceholderText('Gemma에게 메시지 보내기')
        self.input.returnPressed.connect(self.send)
        self.send_button = QPushButton('보내기')
        self.send_button.setObjectName('primary')
        self.send_button.clicked.connect(self.send)
        composer.addWidget(self.input, 1)
        composer.addWidget(self.send_button)
        root.addLayout(composer)
        self.status = QLabel('현재 PC에 대화와 검색 기록 저장')
        self.status.setWordWrap(True)
        root.addWidget(self.status)
        self.refresh()

    def is_running(self):
        return self.worker is not None

    def set_external_busy(self, busy):
        self.external_busy = busy
        enabled = not busy and not self.is_running()
        for widget in (self.session_box, self.new, self.saved, self.input, self.send_button,
                       self.conversation):
            widget.setEnabled(enabled)
        self.update_reopen()

    def update_reopen(self):
        self.reopen.setEnabled(not self.external_busy and not self.is_running()
                               and self.saved.currentData() is not None)

    def refresh(self):
        self.session_box.blockSignals(True)
        self.session_box.clear()
        for identifier, question in self.service.sessions():
            self.session_box.addItem(question, identifier)
        if self.session_box.findData(self.session) < 0:
            self.session_box.insertItem(0, '새 대화', self.session)
        self.session_box.setCurrentIndex(self.session_box.findData(self.session))
        self.session_box.blockSignals(False)
        self.refresh_searches()
        self.render()

    def refresh_searches(self):
        chosen = self.saved.currentData()
        self.saved.clear()
        self.saved.addItem('저장된 검색 선택', None)
        for identifier, question in self.service.saved_searches():
            self.saved.addItem(f'{question[:60]} [{identifier}]', identifier)
        self.saved.setCurrentIndex(max(0, self.saved.findData(chosen)))

    def select_session(self):
        identifier = self.session_box.currentData()
        if identifier:
            self.session = identifier
            self.render()

    def new_session(self):
        self.session = uuid.uuid4().hex
        self.input.clear()
        self.refresh()
        self.input.setFocus()

    @staticmethod
    def paragraph(text):
        return escape(str(text)).replace('\n', '<br>')

    def render(self):
        clean = self.paragraph
        blocks = []
        for turn in self.service.turns(self.session):
            answer = clean(turn['answer'])
            query_id = turn['query_id']
            if query_id:
                saved = self.service.saved_query(query_id)
                if saved:
                    heading = '이전 버전의 저장 응답' if saved['archived'] else '검색 원본'
                    answer += f"<p><b>{heading}</b> {clean(saved['question'])} [{clean(query_id)}]<br>{clean(saved['answer'])}</p>"
                    records = saved.get('records', [])
                    for row in records[:8]:
                        identifier = row.get('id', '')
                        if IDENTIFIER.fullmatch(identifier):
                            status = clean(row.get('status', ''))
                            answer += f'<p><a href="record:{identifier}" title="저장 원본 이미지 보기">{clean(row["filename"])}</a> · {status}</p>'
                    if len(records) > 8:
                        answer += f'<p><a href="query:{query_id}">저장된 전체 결과 {len(records)}건 보기</a></p>'
            role = 'Gemma' if turn['status'] == 'gemma' else 'MetalScope'
            blocks.append(f'<p style="color:#00727a"><b>나</b><br>{clean(turn["question"])}</p>'
                          f'<p><b>{role}</b><br>{answer}</p><hr>')
        if self.pending:
            blocks.append(f'<p style="color:#00727a"><b>나</b><br>{clean(self.pending)}</p>'
                          '<p>응답을 준비하는 중…</p>')
        self.conversation.setHtml(''.join(blocks) or '<p>메시지를 보내거나 저장된 검색을 선택하세요.</p>')
        bar = self.conversation.verticalScrollBar()
        bar.setValue(bar.maximum())

    def send(self):
        message = self.input.text().strip()
        if message and self.send_button.isEnabled():
            self.input.clear()
            self.start(message)

    def reopen_selected(self):
        if self.reopen.isEnabled() and self.saved.currentData():
            self.start(f'검색 ID {self.saved.currentData()} 다시 열기')

    def start(self, question):
        if self.is_running():
            return
        self.pending = question
        self.worker = HistoryWorker(self.service.ask, self.session, question)
        self.worker.progress.connect(self.status.setText)
        self.worker.completed.connect(self.completed)
        self.worker.failed.connect(self.failed)
        self.worker.finished.connect(self.finished)
        self.render()
        self.status.setText('저장 기록을 확인하는 중…')
        self.set_external_busy(True)
        self.busy_changed.emit(True)
        self.worker.start()

    def completed(self, result):
        self.status.setText('프로그램 직접 조회 · Gemma 호출 없음' if result['status'] == 'local' else
                            'Gemma 응답 확인 완료' if result['status'] == 'gemma' else 'Gemma 응답 실패')
        self.status.setToolTip(result.get('detail', ''))
        self.pending = ''
        self.refresh()

    def failed(self, error):
        self.status.setText('대화를 저장하거나 불러오지 못했습니다.')
        self.status.setToolTip(error)
        self.input.setText(self.pending)
        self.pending = ''
        self.render()

    def finished(self):
        self.worker.deleteLater()
        self.worker = None
        self.set_external_busy(False)
        self.busy_changed.emit(False)
        self.input.setFocus()

    def open_link(self, url):
        identifier = url.path()
        if not IDENTIFIER.fullmatch(identifier):
            return
        if url.scheme() == 'record':
            self.show_record_image(identifier)
        elif url.scheme() == 'query':
            self.show_saved_dialog(identifier)

    def show_record_image(self, identifier, parent=None):
        record = self.service.store.get(identifier)
        if record is None:
            self.status.setText('이 검사 기록을 현재 데이터베이스에서 찾을 수 없습니다.')
            return
        directory = record.get('artifact_dir')
        photo = QPixmap(str(Path(directory) / 'input.png')) if directory else QPixmap()
        dialog = QDialog(parent or self)
        dialog.setWindowTitle('검사 원본 이미지')
        layout = QVBoxLayout(dialog)
        filename = QLabel(f"{record['filename']}  ·  검사 ID {identifier}")
        filename.setTextFormat(Qt.PlainText)
        filename.setWordWrap(True)
        layout.addWidget(filename)
        preview = QLabel()
        preview.setObjectName('recordImagePreview')
        preview.setAlignment(Qt.AlignCenter)
        if photo.isNull():
            preview.setText('저장된 원본 이미지 파일을 찾거나 읽을 수 없습니다.')
        else:
            screen = dialog.screen().availableGeometry()
            preview.setPixmap(photo.scaled(QSize(min(1100, screen.width() - 80),
                                                 min(680, screen.height() - 180)),
                                          Qt.KeepAspectRatio, Qt.SmoothTransformation))
        layout.addWidget(preview)
        controls = QHBoxLayout()
        controls.addStretch()
        details = QPushButton('검사 상세 열기')
        details.clicked.connect(dialog.accept)
        close = QPushButton('닫기')
        close.clicked.connect(dialog.reject)
        controls.addWidget(details)
        controls.addWidget(close)
        layout.addLayout(controls)
        if dialog.exec() == QDialog.Accepted:
            if parent is not None:
                parent.accept()
            self.record_selected.emit(identifier)

    def show_saved_dialog(self, identifier):
        saved = self.service.saved_query(identifier)
        if not saved:
            return
        dialog = QDialog(self)
        dialog.setWindowTitle('저장된 검색 결과')
        dialog.resize(700, 505)
        root = QVBoxLayout(dialog)
        rows = QTextBrowser()
        rows.setOpenLinks(False)
        rows.setOpenExternalLinks(False)
        clean = self.paragraph
        links = ''.join(
            f'<p><a href="record:{r["id"]}">{clean(r["filename"])}</a> · {clean(r.get("status", ""))}</p>'
            for r in saved.get('records', []) if IDENTIFIER.fullmatch(r.get('id', ''))
        )
        rows.setHtml(f'<p><b>{clean(saved["question"])}</b><br>{clean(saved["answer"])}</p>{links}')
        def open_record(url):
            if url.scheme() == 'record' and IDENTIFIER.fullmatch(url.path()):
                self.show_record_image(url.path(), parent=dialog)
        rows.anchorClicked.connect(open_record)
        root.addWidget(rows)
        dialog.exec()
