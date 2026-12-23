"""MetalScope desktop application. Run using the workspace Python environment."""
import argparse,sys,traceback
from pathlib import Path
from datetime import datetime
from PySide6.QtCore import Qt,QThread,Signal,QTimer,QUrl
from PySide6.QtGui import QPixmap,QFont,QFontDatabase,QDesktopServices
from PySide6.QtWidgets import (QApplication,QMainWindow,QWidget,QLabel,QPushButton,QVBoxLayout,QHBoxLayout,
 QFrame,QFileDialog,QSplitter,QPlainTextEdit,QLineEdit,QComboBox,QTabWidget,QTableWidget,QTableWidgetItem,QHeaderView,QProgressBar,QMessageBox,QScrollArea,QCheckBox,QInputDialog)
from service import ROOT,Engine,Store,inspect_batch
from desktop.presentation import (FINAL_LABELS, inspection_reason, inspection_summary,
                                  record_human_review, export_inspection_html)
from desktop.evidence_gui import EvidencePage
from desktop.local_chat_gui import LocalChatPage

STYLE='''
QWidget { background: #f3f6fa; color: #17283c; font-family: "Malgun Gothic"; font-size: 12px; }
QMainWindow { background: #f3f6fa; }
QFrame#card { background: white; border: 1px solid #dce4ed; border-radius: 12px; }
QFrame#card QLabel, QFrame#card QWidget { background: transparent; }
QLabel#brand {font-size: 27px; font-weight: 700; color:#11283b;}
QLabel#title {font-size:17px; font-weight:700;}
QLabel#muted {color:#64778b;}
QLabel#metric {font-size:23px; font-weight:700; color:#087f83;}
QLabel#badge {background:#e0f4ef; color:#087960; border-radius:8px; padding:8px 12px;}
QPushButton {background:white; border:1px solid #cdd9e5; border-radius:7px; padding:10px 14px; font-weight:600;}
QPushButton:hover {background:#eaf1f8;}
QPushButton:disabled {color:#9ba9b8; background:#edf1f5;}
QPushButton#primary {background:#087f83; color:white; border:1px solid #087f83;}
QPushButton#primary:hover {background:#076c70;}
QPushButton#primary:disabled {background:#99bdbc; border-color:#99bdbc;}
QComboBox {background:white; border:1px solid #cdd9e5; border-radius:7px; padding:8px; min-width:210px;}
QPlainTextEdit {background:white; border:1px solid #e1e7ee; border-radius:8px; padding:10px; font-size:13px;}
QTableWidget {background:white; border:0; gridline-color:#e6ecf2; selection-background-color:#d9eeec; selection-color:#17283c;}
QHeaderView::section {background:#edf3f8; border:0; padding:8px; color:#52697e; font-weight:600;}
QTabWidget::pane {background:white; border:1px solid #dce4ed; border-radius:8px;}
QTabBar::tab {background:#e7edf4; padding:10px 18px; margin-right:3px; border-top-left-radius:6px; border-top-right-radius:6px;}
QTabBar::tab:selected {background:white; color:#087f83; font-weight:700;}
QProgressBar {height:7px; border:0; background:#e1e8ef; border-radius:3px;}
QProgressBar::chunk {background:#087f83; border-radius:3px;}
'''

def label(text,kind=None):
    w=QLabel(text)
    if kind:w.setObjectName(kind)
    w.setWordWrap(True); return w

def card():
    w=QFrame(); w.setObjectName('card'); layout=QVBoxLayout(w); layout.setContentsMargins(18,16,18,16); layout.setSpacing(12); return w,layout

class ImageView(QLabel):
    def __init__(self):
        super().__init__('이미지를 선택하세요'); self.image=None; self.setMinimumSize(270,120); self.setAlignment(Qt.AlignCenter)
        self.setStyleSheet('background:#e8edf3; border-radius:7px; color:#718297;')
    def set_image(self,path):
        pix=QPixmap(str(path))
        self.image=pix if not pix.isNull() else None; self.refresh()
    def refresh(self):
        if self.image: self.setPixmap(self.image.scaled(self.size(),Qt.KeepAspectRatio,Qt.SmoothTransformation))
        else:self.clear(); self.setText('이미지를 선택하세요')
    def resizeEvent(self,event): super().resizeEvent(event); self.refresh()

class Worker(QThread):
    progress=Signal(str); completed=Signal(dict); failed=Signal(str)
    def __init__(self,engine,path,mode):
        super().__init__(); self.engine=engine; self.path=path; self.mode=mode
    def run(self):
        try:self.completed.emit(self.engine.inspect(self.path,self.mode,self.progress.emit))
        except Exception as exc:self.failed.emit(str(exc)); traceback.print_exc()

class BatchWorker(QThread):
    progress=Signal(str); completed=Signal(dict); failed=Signal(str)
    def __init__(self,engine,paths):super().__init__(); self.engine=engine; self.paths=paths
    def run(self):
        try:self.completed.emit(inspect_batch(self.engine,self.paths,self.progress.emit,self.isInterruptionRequested))
        except Exception as exc:self.failed.emit(str(exc))

class Window(QMainWindow):
    def __init__(self,store=None,probe=True,release_path=None):
        super().__init__(); self.setWindowTitle('MetalScope | 금속 표면 검사 에이전트'); self.resize(1380,900); self.setMinimumSize(1000,700)
        self.store=store or Store(); self.engine=Engine(self.store,release_path=release_path); self.input_path=None; self.current=None; self.worker=None; self.pipeline_dialog=None; self.quality_dialog=None
        self.release_path=release_path
        self.setWindowTitle('MetalScope | '+self.engine.model_label+' | '+self.engine.version)
        host=QWidget(); self.setCentralWidget(host); root=QVBoxLayout(host); root.setContentsMargins(25,20,25,15); root.setSpacing(16)
        top=QHBoxLayout(); brand=QVBoxLayout(); brand.addWidget(label('MetalScope','brand')); brand.addWidget(label('금속 표면 검사 · 추가 확인이 필요한 판단과 사유를 함께 표시','muted')); top.addLayout(brand,1)
        root.addLayout(top)
        toolbar=QHBoxLayout(); self.open_btn=QPushButton('이미지 열기'); self.demo_btn=QPushButton('예제 불러오기'); self.folder_btn=QPushButton('폴더 검사'); self.export_btn=QPushButton('결과 폴더'); self.report_btn=QPushButton('실험 보고서')
        self.folder_btn.setToolTip('선택한 폴더의 이미지를 일괄 검사합니다.')
        self.demo_kind=QComboBox(); self.demo_kind.setStyleSheet('min-width:130px;'); self.demo_kind.setFixedWidth(170)
        if (self.engine.fusion_config or {}).get('selective_recheck'):
            samples=ROOT/'data/severstal/train_images'
            for title,name in [('2차 검사 · 자동 결함','000a4bcdd.jpg'),('2차 검사 · 담당자 검토','059000a4f.jpg')]:
                if (samples/name).is_file():self.demo_kind.addItem(title,str(samples/name))
        elif self.engine.fusion_config and self.engine.fusion_config.get('mode')=='cnn_single':
            samples=ROOT/'data/severstal/train_images'
            for title,name in [('재검사 · 정상 일치','1bf758d80.jpg'),('재검사 · 결함 일치','0973e56f0.jpg'),
                               ('재검사 · 불일치','0aafd7471.jpg')]:
                if (samples/name).is_file():self.demo_kind.addItem(title,str(samples/name))
        for title,name in [('경계 점수 · 검토 예제',str(ROOT/'desktop/releases/cnn-simple-v1/demo/review.png')),('정상 판정 예제',str(ROOT/'desktop/releases/cnn-simple-v1/demo/normal.png')),('결함 판정 예제',str(ROOT/'desktop/releases/cnn-simple-v1/demo/defect.png')),('흐림 · 품질 예제','review_blur.png'),
            ('잡음 비교 · 원본',str(ROOT/'noise_only_recheck_20261005_v1/examples/sigma_0.png')),
            ('잡음 시연 · σ40',str(ROOT/'noise_only_recheck_20261005_v1/examples/sigma_40.png')),
            ('잡음 시연 · σ60',str(ROOT/'noise_only_recheck_20261005_v1/examples/sigma_60.png'))]:
            if (ROOT/'desktop/demo'/name).is_file():
                self.demo_kind.addItem(title,name)
        self.pipeline_btn=QPushButton('파이프라인');self.pipeline_btn.clicked.connect(self.open_pipeline)
        self.factory_btn=QPushButton('공정 시연');self.factory_btn.clicked.connect(self.open_factory)
        for b in [self.open_btn,self.demo_kind,self.demo_btn,self.folder_btn,self.factory_btn,self.pipeline_btn,self.export_btn,self.report_btn]:toolbar.addWidget(b)
        toolbar.addStretch();root.addLayout(toolbar)
        options=QHBoxLayout();self.quality_btn=QPushButton('영상 품질 바꿔 보기');self.quality_btn.clicked.connect(self.open_quality_demo);options.addWidget(self.quality_btn)
        self.noise_guard=QCheckBox('추가 잡음 재검토 기준 사용 (실험)');self.noise_guard.setToolTip('기본값은 미사용. 강한 잡음에서 거의 전부 보류할 수 있습니다. 기준은 실험 기록에서 고정한 26.69입니다.')
        self.noise_guard.toggled.connect(self.guard_changed);options.addWidget(self.noise_guard)
        self.review_profile=QComboBox();self.review_profile.setMinimumWidth(210)
        self.review_profile.addItem('기준 자료 5% 보류 설정','5');self.review_profile.addItem('기준 자료 10% 보류 설정','10')
        if (self.engine.fusion_config or {}).get('selective_recheck'):
            self.review_profile.clear()
            self.review_profile.addItem('실험용 고정 2차 기준','5')
        self.review_profile.setToolTip('별도 기준 조정용 자료에서 정한 비율입니다. 실제 입력의 보류율을 보장하지 않습니다. 새 검사부터 적용합니다.')
        self.review_profile.currentIndexChanged.connect(lambda:self.profile_changed());options.addWidget(self.review_profile)
        options.addStretch();root.addLayout(options)
        self.open_btn.clicked.connect(self.open_file); self.demo_btn.clicked.connect(self.load_demo); self.export_btn.clicked.connect(self.open_artifacts)
        self.folder_btn.clicked.connect(self.open_folder)
        self.report_btn.clicked.connect(self.open_report)
        split=QSplitter(Qt.Horizontal); root.addWidget(split,1); left=QWidget(); lv=QVBoxLayout(left); lv.setContentsMargins(0,0,8,0); lv.setSpacing(14)
        c,cl=card(); c.setMinimumHeight(300); heading=QHBoxLayout(); heading.addWidget(label('입력과 검사 결과','title')); heading.addStretch(); self.result_badge=label('대기','badge'); heading.addWidget(self.result_badge); cl.addLayout(heading)
        self.filename=label('검사할 이미지를 열거나 예제를 선택하세요.','muted'); cl.addWidget(self.filename)
        pictures=QHBoxLayout(); self.before=ImageView(); self.after=ImageView(); self.before_label=label('입력 영상','title'); self.after_label=label('처리 영상','title')
        for text,im,outcome in [('INPUT',self.before,self.before_label),('PROCESSED',self.after,self.after_label)]:
            col=QVBoxLayout(); col.addWidget(label(text,'muted')); col.addWidget(im,1); col.addWidget(outcome); pictures.addLayout(col,1)
        cl.addLayout(pictures,1); self.method=label('처리 방법: 아직 실행하지 않음','muted'); cl.addWidget(self.method); lv.addWidget(c,3)
        metrics_row=QHBoxLayout(); self.metrics=[]
        for title in ['평균 밝기 · 0–255','대비 · 표준편차','검사 시간']:
            w,l=card(); l.addWidget(label(title,'muted')); value=label('—','metric'); l.addWidget(value); self.metrics.append(value); metrics_row.addWidget(w,1)
        lv.addLayout(metrics_row)
        bottom,bl=card(); bl.addWidget(label('검사 근거','title'))
        self.table=QTableWidget(3,5); self.table.setHorizontalHeaderLabels(['검사 모델','입력 결함 점수','처리 결함 점수','판정 문턱','문턱과 거리']); self.table.verticalHeader().hide(); self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch); self.table.setFixedHeight(132); self.table.setEditTriggers(QTableWidget.NoEditTriggers); bl.addWidget(self.table)
        self.notice=label('점수는 모델 출력입니다. 예측 일치는 정답을 보장하지 않습니다.','muted'); bl.addWidget(self.notice); lv.addWidget(bottom,2)
        quality,qv=card();qv.addWidget(label('사진 품질과 재검토 기준','title'))
        self.quality_table=QTableWidget(4,4);self.quality_table.setHorizontalHeaderLabels(['품질 항목','측정값','비교 기준','상태']);self.quality_table.verticalHeader().hide();self.quality_table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch);self.quality_table.setEditTriggers(QTableWidget.NoEditTriggers);self.quality_table.setFixedHeight(162);qv.addWidget(self.quality_table)
        self.quality_note=label('밝기와 선명도는 검사 영상의 지표입니다. 잡음 지표만으로 기계 고장이나 실제 잡음 세기를 확정하지 않습니다.','muted');qv.addWidget(self.quality_note);lv.addWidget(quality)
        controls=QHBoxLayout(); self.baseline_btn=QPushButton('입력 유지 검사'); self.auto_btn=QPushButton('검사 실행·기록 저장'); self.auto_btn.setObjectName('primary')
        for b,mode in [(self.baseline_btn,'baseline'),(self.auto_btn,'adaptive')]:b.clicked.connect(lambda checked=False,m=mode:self.start(m)); controls.addWidget(b)
        self.baseline_btn.setVisible(self.engine.release.get('policy_mode')!='identity')
        self.stop_btn=QPushButton('일괄 중지'); self.stop_btn.clicked.connect(self.stop_batch); self.stop_btn.setEnabled(False); controls.addWidget(self.stop_btn)
        root.addLayout(controls);left_scroll=QScrollArea();left_scroll.setWidgetResizable(True);left_scroll.setFrameShape(QFrame.NoFrame);left_scroll.setWidget(left);split.addWidget(left_scroll)
        tabs=QTabWidget(); self.tabs=tabs; agent=QWidget(); al=QVBoxLayout(agent); al.setContentsMargins(16,16,16,16)
        al.addWidget(label('최종 처리 결과','title')); self.action=label('이미지를 선택하고 검사를 실행하세요.');self.action.setObjectName('title'); al.addWidget(self.action)
        self.evidence=QPlainTextEdit();self.evidence.setReadOnly(True);self.evidence.setMinimumHeight(170);self.evidence.setPlaceholderText('측정값과 규칙에 따른 재검토 사유를 표시합니다.');al.addWidget(self.evidence,2)
        self.gemma_worker=None
        self.gemma_btn=QPushButton('Gemma로 쉽게 설명')
        self.gemma_btn.clicked.connect(self.start_gemma_explanation)
        al.addWidget(self.gemma_btn)
        self.gemma_answer=QPlainTextEdit()
        self.gemma_answer.setReadOnly(True)
        self.gemma_answer.setMinimumHeight(100)
        self.gemma_answer.hide()
        al.addWidget(self.gemma_answer,1)
        human=QHBoxLayout();self.human_normal=QPushButton('정상 확인');self.human_defect=QPushButton('결함 확인');self.human_pending=QPushButton('확인 보류')
        for button,verdict in [(self.human_normal,'normal'),(self.human_defect,'defect'),(self.human_pending,'pending')]:button.clicked.connect(lambda checked=False,v=verdict:self.confirm_human(v));human.addWidget(button)
        al.addLayout(human);self.human_note=label('담당자 확인은 AI 예측과 구분해 저장합니다.','muted');al.addWidget(self.human_note)
        tabs.addTab(agent,'검사 결과')
        history=QWidget();self.history_page=history; hl=QVBoxLayout(history); hl.setContentsMargins(12,14,12,12); hl.addWidget(label('검사 기록 조회','title')); hl.addWidget(label('파일명이나 검사 ID로 검색 · 행을 두 번 눌러 상세 결과 열기','muted'))
        filters=QHBoxLayout();self.history_filter=QComboBox()
        for title,value in [('모든 상태','all'),('담당자 검토','review'),('담당자 미확인 검토','pending'),('자동 정상','normal'),('자동 결함','defect')]:self.history_filter.addItem(title,value)
        self.history_search=QLineEdit();self.history_search.setPlaceholderText('파일명 또는 검사 ID');self.history_search.setMaxLength(500)
        self.save_search=QPushButton('검색 저장');self.save_search.clicked.connect(self.save_history_search)
        self.history_search.returnPressed.connect(self.save_history_search)
        filters.addWidget(self.history_filter);filters.addWidget(self.history_search,1);filters.addWidget(self.save_search);hl.addLayout(filters)
        self.history_filter.currentIndexChanged.connect(self.refresh_history);self.history_search.textChanged.connect(self.refresh_history)
        self.history=QTableWidget(0,4); self.history.setHorizontalHeaderLabels(['파일','최종 결과','판정 근거','검사 시각']); self.history.verticalHeader().hide(); self.history.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeToContents);self.history.horizontalHeader().setSectionResizeMode(2,QHeaderView.Stretch);self.history.setSelectionBehavior(QTableWidget.SelectRows); self.history.setEditTriggers(QTableWidget.NoEditTriggers); self.history.cellDoubleClicked.connect(self.open_history); hl.addWidget(self.history)
        self.history_summary=label('','muted');hl.addWidget(self.history_summary);tabs.addTab(history,'기록 조회'); split.addWidget(tabs); split.setSizes([780,550])
        self.local_chat=LocalChatPage(self.engine)
        self.local_chat.busy_changed.connect(self.set_busy)
        self.local_chat.record_selected.connect(self.open_saved_record)
        tabs.addTab(self.local_chat,'로컬 대화')
        self.evidence_page=EvidencePage(self.engine);tabs.addTab(self.evidence_page,'성능과 데이터');self.validation_table=self.evidence_page.tables.get('cnn_current',self.evidence_page.tables.get('review'))
        self.save_report_btn=QPushButton('현재 검사 보고서 저장');self.save_report_btn.clicked.connect(self.save_current_report);hl.addWidget(self.save_report_btn)
        self.progress=QProgressBar(); self.progress.setRange(0,1); self.progress.setValue(0); self.progress.setTextVisible(False); root.addWidget(self.progress)
        self.footer=label('이미지 파일 기반 · 원본 보존 · 로컬 실행','muted'); root.addWidget(self.footer)
        self.refresh_history(); self.set_busy(False)
    def open_report(self):
        if self.tabs.currentWidget() is self.evidence_page:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.evidence_page.current_report())));return
        if self.noise_guard.isChecked():candidates=['noise_guard_experiment_20261005_v1/report.md']
        elif self.engine.fusion_config and self.engine.fusion_config.get('mode') in ('cnn_only','cnn_single'):candidates=[self.engine.release['validation_report']]
        elif self.engine.fusion_config:candidates=[str(Path(self.engine.fusion_config['source']).parent/'report.md')]
        else:candidates=[self.engine.release.get('validation_report','agent_v2_validation/report.md')]
        for candidate in candidates:
            if (ROOT/candidate).exists():QDesktopServices.openUrl(QUrl.fromLocalFile(str(ROOT/candidate)));return
    def set_busy(self,busy):
        busy=busy or bool(self.gemma_worker and self.gemma_worker.isRunning()) or self.local_chat.is_running()
        self.local_chat.set_external_busy(busy)
        for w in [self.open_btn,self.demo_btn,self.demo_kind,self.folder_btn,self.factory_btn,self.pipeline_btn,self.history,self.noise_guard,self.review_profile,self.history_filter,self.history_search,self.save_search]: w.setEnabled(not busy)
        self.quality_btn.setEnabled(not busy and self.input_path is not None)
        for w in [self.human_normal,self.human_defect,self.human_pending,self.save_report_btn]:w.setEnabled(not busy and self.current is not None)
        for w in [self.baseline_btn,self.auto_btn]:w.setEnabled(not busy and self.input_path is not None)
        self.export_btn.setEnabled(not busy and self.current is not None)
        self.gemma_btn.setEnabled(not busy and self.current is not None)
        self.stop_btn.setEnabled(busy and isinstance(self.worker,BatchWorker))
        self.progress.setRange(0,0 if busy else 1); self.progress.setValue(0)
    def open_file(self):
        path,_=QFileDialog.getOpenFileName(self,'검사 이미지 선택',str(ROOT/'data'),'Images (*.png *.jpg *.jpeg *.bmp *.tif *.tiff)')
        if path:self.load_image(path)
    def open_pipeline(self):
        if self.worker and self.worker.isRunning():return
        if self.pipeline_dialog is None:
            from pipeline_gui import PipelineDialog
            self.pipeline_dialog=PipelineDialog(self.store,self,release_path=self.release_path)
            self.pipeline_dialog.busy_changed.connect(self.set_busy)
            self.pipeline_dialog.result_selected.connect(self.show_pipeline_result)
        self.pipeline_dialog.noise_guard.setChecked(self.noise_guard.isChecked())
        self.pipeline_dialog.review_profile.setCurrentIndex(self.review_profile.currentIndex())
        self.pipeline_dialog.show();self.pipeline_dialog.raise_();self.pipeline_dialog.activateWindow()
    def open_factory(self):
        if not self.factory_btn.isEnabled():return
        from desktop.factory_gui import FactoryDialog
        if (self.engine.fusion_config or {}).get('selective_recheck'):
            directory=ROOT/'data/severstal/train_images'
            samples=[directory/name for name in ('5a8644849.jpg','000a4bcdd.jpg','059000a4f.jpg')]
        else:
            directory=ROOT/'desktop/releases/cnn-simple-v1/demo'
            samples=[directory/name for name in ('normal.png','defect.png','review.png')]
        dialog=FactoryDialog(self.engine,Worker,[p for p in samples if p.is_file()],self)
        dialog.exec()
        dialog.deleteLater()
        self.refresh_history()
    def show_pipeline_result(self,result):
        self.show_result(result);self.set_busy(False);self.tabs.setCurrentIndex(0)
        self.pipeline_dialog.hide();self.raise_();self.activateWindow()
    def load_demo(self):
        sample=self.demo_kind.currentData()
        if sample:self.load_image(ROOT/'desktop/demo'/sample)
        else:QMessageBox.information(self,'예제 사진','사진을 직접 열거나 README의 예제 사진 설치 방법을 확인하세요.')
    def guard_changed(self,enabled):
        self.engine.noise_guard_enabled=bool(enabled)
        if hasattr(self,'footer'):self.footer.setText('새 검사부터 추가 잡음 기준을 '+('사용합니다. 강한 잡음에서 보류 작업량이 늘 수 있습니다.' if enabled else '사용하지 않습니다.'))
    def profile_changed(self):
        self.engine.review_profile=self.review_profile.currentData()
        if hasattr(self,'footer'):self.footer.setText('새 검사부터 '+self.review_profile.currentText()+'을 적용합니다. 기존 기록은 당시 설정을 유지합니다.')
    def open_quality_demo(self):
        if not self.input_path or (self.worker and self.worker.isRunning()):return
        from desktop.quality_demo import QualityDemoDialog
        self.quality_dialog=QualityDemoDialog(self.engine,self.input_path,self)
        def inspect_variant(path):self.load_image(path);self.start('adaptive')
        self.quality_dialog.image_ready.connect(inspect_variant);self.quality_dialog.show()
    def confirm_human(self,verdict):
        if not self.current or (self.worker and self.worker.isRunning()):return
        note,ok=QInputDialog.getMultiLineText(self,'담당자 확인 기록','입력 영상과 근거를 확인한 결과를 기록합니다.\nAI의 예측과 자동 검사 상태는 그대로 보존합니다.\n확인 메모 (선택):')
        if not ok:return
        try:self.show_result(record_human_review(self.store,self.current['id'],verdict,note));self.set_busy(False)
        except Exception as exc:QMessageBox.warning(self,'확인 기록 실패',str(exc))
    def save_current_report(self):
        if not self.current:return
        path,_=QFileDialog.getSaveFileName(self,'검사 보고서 저장',str(Path(self.current['artifact_dir'])/'report.html'),'HTML (*.html)')
        if path:
            try:export_inspection_html(self.current,path);self.footer.setText('검사 보고서를 저장했습니다: '+path)
            except Exception as exc:QMessageBox.warning(self,'보고서 저장 실패',str(exc))
    def open_folder(self):
        folder=QFileDialog.getExistingDirectory(self,'품질 확인 검사할 폴더 선택',str(ROOT/'data'))
        if not folder:return
        paths=sorted(p for p in Path(folder).iterdir() if p.is_file() and p.suffix.lower() in {'.png','.jpg','.jpeg','.bmp','.tif','.tiff'})
        if not paths:QMessageBox.information(self,'이미지 없음','선택한 폴더에 이미지가 없습니다. 하위 폴더는 포함하지 않습니다.'); return
        self.worker=BatchWorker(self.engine,paths); self.set_busy(True); self.evidence.clear(); self.result_badge.setText('일괄 검사 중')
        self.gemma_answer.clear();self.gemma_answer.hide()
        self.worker.progress.connect(self.on_progress); self.worker.completed.connect(self.batch_done); self.worker.failed.connect(self.on_error); self.worker.finished.connect(lambda:self.set_busy(False)); self.worker.start()
    def stop_batch(self):
        if isinstance(self.worker,BatchWorker) and self.worker.isRunning():self.worker.requestInterruption(); self.footer.setText('현재 이미지 검사가 끝나면 일괄 작업을 중지합니다.')
    def batch_done(self,data):
        if data['last']:self.show_result(data['last'])
        b=data['batch']; self.footer.setText(f"{'중지됨' if b['cancelled'] else '일괄 검사 완료'} · 완료 {len(b['completed_ids'])}/{b['total']} · 오류 {len(b['errors'])}"); self.refresh_history()
    def load_image(self,path):
        try:
            a=self.engine.read(path)
            self.input_path=str(Path(path).resolve()); self.current=None; self.before.set_image(path); self.after.image=None; self.after.refresh(); self.filename.setText(f'{Path(path).name} · {a.shape[1]} × {a.shape[0]}')
            self.before_label.setText('입력 영상'); self.after_label.setText('처리 대기'); self.method.setText('처리 방법: 아직 실행하지 않음'); self.result_badge.setText('검사 준비')
            self.table.clearContents()
            self.evidence.clear();self.quality_table.clearContents();self.human_note.setText('담당자 확인은 AI 예측과 구분해 저장합니다.')
            self.gemma_answer.clear();self.gemma_answer.hide()
            self.action.setText('검사 실행·기록 저장을 누르면 판정과 보류 근거를 저장합니다. 저장된 결과는 기록 조회에서 볼 수 있습니다.')
            self.notice.setText('점수는 모델 출력입니다. 예측 일치는 정답을 보장하지 않습니다.')
            for m in self.metrics:m.setText('—')
            self.set_busy(False)
        except Exception as exc:QMessageBox.warning(self,'이미지 열기 실패',str(exc))
    def start(self,mode):
        if not self.input_path or (self.worker and self.worker.isRunning()):return
        self.tabs.setCurrentIndex(0);self.set_busy(True);self.evidence.clear();self.result_badge.setText('실행 중')
        self.gemma_answer.clear();self.gemma_answer.hide()
        self.worker=Worker(self.engine,self.input_path,mode)
        self.worker.progress.connect(self.on_progress);self.worker.completed.connect(self.show_result)
        self.worker.failed.connect(self.on_error);self.worker.finished.connect(lambda:self.set_busy(False));self.worker.start()
    def on_progress(self,text):self.footer.setText(text)
    def show_result(self,r):
        self.current=r; self.input_path=r['source_path']; folder=Path(r['artifact_dir']); self.before.set_image(folder/'input.png'); self.after.set_image(folder/'processed.png')
        final_label=FINAL_LABELS.get(r.get('decision'),r['status'])
        self.filename.setText(f'{r["filename"]} · 검사 {r["id"]} · {r.get("model_version","이전 모델 기록")}'); self.before_label.setText(r['before_label']); self.after_label.setText(r['after_label']); self.result_badge.setText(final_label); self.method.setText('적용한 처리: '+r['method_label'])
        self.action.setText(final_label)
        self.evidence.setPlainText(inspection_summary(r))
        self.gemma_answer.clear();self.gemma_answer.hide()
        human=r.get('human_review')
        self.human_note.setText(('담당자: '+{'normal':'정상으로 확인','defect':'결함으로 확인','pending':'추가 확인 유지'}[human['verdict']]+'\n'+human.get('note','')) if human else '담당자 확인 기록 없음 · AI 예상은 최종 정답이 아닙니다.')
        colors=('#fff0d6','#905d1d') if r['review_required'] else (('#fde7e7','#9a3030') if r.get('decision')=='defect' else ('#e0f4ef','#087960'))
        self.result_badge.setStyleSheet(f'background:{colors[0]}; color:{colors[1]}; border-radius:7px; padding:7px 10px;')
        self.metrics[0].setText(f"{r['before_metrics']['mean']:.1f} → {r['after_metrics']['mean']:.1f}"); self.metrics[1].setText(f"{r['before_metrics']['std']:.1f} → {r['after_metrics']['std']:.1f}"); self.metrics[2].setText(f"{r['elapsed_seconds']:.2f}초")
        limits=r.get('quality_thresholds',self.engine.quality_limits);observed=r.get('noise_observation');sharp=r['before_metrics']['normalized_laplacian'];mean=r['after_metrics']['mean']
        size=r.get('input_size') or ([self.before.image.width(),self.before.image.height()] if self.before.image else [0,0])
        quality_rows=[['검사 영상 밝기',f'{mean:.1f}/255',f'{limits[0]:.2f} 이상','기준 미달' if mean<limits[0] else '기준 충족'],
            ['입력 선명도',f'{sharp:.4f}',f'{limits[1]:.4f} 이상','기준 미달' if sharp<limits[1] else '기준 충족'],
            ['잡음 지표',f"{observed['value']:.2f}" if observed else '기록 없음',f"{observed['threshold']:.2f} 초과" if observed else '이전 기록',
             ('기준 초과' if observed['exceeds_threshold'] else '기준 이내')+(' · 실험 사용' if observed['enabled'] else ' · 미사용') if observed else '다시 검사 필요'],
            ['입력 크기',f'{size[0]}×{size[1]}','1600×256','검증 범위' if size==[1600,256] else '범위 밖 · 재검토']]
        for row,values in enumerate(quality_rows):
            if r.get('fusion') and row<2:values[3]+=' · 참고 경고'
            for col,value in enumerate(values):self.quality_table.setItem(row,col,QTableWidgetItem(value))
        self.table.setRowCount(len(r['models']));self.table.setFixedHeight(38+30*len(r['models']))
        for row,m in enumerate(r['models']):
            values=[f"{m.get('architecture','CNN')} · {m['seed']}",f"{m['input_score']:.3f}",f"{m['processed_score']:.3f}",f"{m['threshold']:.3f}",f"{abs(m['processed_score']-m['threshold']):.3f}"]
            for col,v in enumerate(values):self.table.setItem(row,col,QTableWidgetItem(v))
        self.notice.setText((' / '.join(r['review_reasons'])+'\n' if r['review_reasons'] else '')+r['notice']); self.footer.setText('검사 결과와 이미지가 저장되었습니다.'); self.refresh_history(); self.export_btn.setEnabled(True)
    def on_error(self,text):self.current=None;self.result_badge.setText('실행 오류');self.action.setText('검사를 완료하지 못했습니다.');self.evidence.setPlainText(text); self.footer.setText('검사를 완료하지 못했습니다.'); self.set_busy(False)
    def refresh_history(self):
        self.history_rows,total=self.store.search_inspections(self.history_search.text(),self.history_filter.currentData())
        self.history.setRowCount(len(self.history_rows))
        for row,r in enumerate(self.history_rows):
            when=datetime.fromisoformat(r['created']).astimezone().strftime('%Y-%m-%d %H:%M')
            values=[r['filename'],FINAL_LABELS.get(r.get('decision'),r['status']),inspection_reason(r),when]
            for col,value in enumerate(values):
                item=QTableWidgetItem(value)
                if col==0:item.setToolTip('검사 ID '+r['id'])
                if col==2:item.setToolTip(value)
                self.history.setItem(row,col,item)
        self.history_summary.setText(f'{total:,}건 검색 · 최근 {len(self.history_rows):,}건 표시' if total else '조건에 맞는 검사 기록이 없습니다.')
    def save_history_search(self):
        if not self.save_search.isEnabled():return
        text=self.history_search.text().strip()
        status=self.history_filter.currentData()
        rows,total=self.store.search_inspections(text,status)
        self.local_chat.service.save_direct_search(text,status,rows,total)
        self.local_chat.refresh_searches()
        self.history_summary.setText(f'검색 저장 완료 · {total:,}건 일치 · 로컬 대화에서 다시 열 수 있습니다.')
    def open_saved_record(self,identifier):
        record=self.store.get(identifier)
        if record is None:
            self.local_chat.status.setText('이 검사 기록을 현재 데이터베이스에서 찾을 수 없습니다.')
            return
        self.show_result(record)
        self.set_busy(False)
        self.tabs.setCurrentIndex(0)
    def open_history(self,row,col):
        if row<len(self.history_rows):self.show_result(self.history_rows[row]); self.set_busy(False); self.tabs.setCurrentIndex(0)
    def start_gemma_explanation(self):
        if not self.gemma_btn.isEnabled() or self.current is None:return
        from desktop.inspection_explanation import explanation_worker
        self.gemma_worker=explanation_worker(self.current)
        self.gemma_answer.setToolTip('')
        self.gemma_answer.show()
        self.gemma_answer.setPlainText('Gemma 설명을 불러오는 중…')
        self.gemma_worker.progress.connect(self.gemma_answer.setPlainText)
        self.gemma_worker.completed.connect(self.show_gemma_explanation)
        self.gemma_worker.failed.connect(self.gemma_explanation_failed)
        self.gemma_worker.finished.connect(self.finish_gemma_explanation)
        self.set_busy(True)
        self.gemma_worker.start()
    def show_gemma_explanation(self,result):
        source=result['source']
        self.gemma_answer.setPlainText(
            result['answer']+f"\n\n[S1] {source['title']} · 검사 ID {source['record_id']}")
    def gemma_explanation_failed(self,detail):
        self.gemma_answer.setPlainText('Gemma 설명을 불러오지 못했습니다. 위의 저장 판정과 근거를 확인하세요.')
        self.gemma_answer.setToolTip(detail)
    def finish_gemma_explanation(self):
        worker=self.gemma_worker
        self.gemma_worker=None
        worker.deleteLater()
        self.set_busy(False)
    def open_artifacts(self):
        if self.current:QDesktopServices.openUrl(QUrl.fromLocalFile(self.current['artifact_dir']))
    def closeEvent(self,event):
        if self.local_chat.is_running():self.footer.setText('로컬 대화 응답이 끝난 뒤 닫을 수 있습니다.');event.ignore()
        elif self.gemma_worker and self.gemma_worker.isRunning():self.footer.setText('Gemma 설명 요청이 끝난 뒤 닫을 수 있습니다.');event.ignore()
        elif self.pipeline_dialog and self.pipeline_dialog.is_running():self.footer.setText('파이프라인 처리가 끝난 뒤 닫을 수 있습니다.');event.ignore()
        elif self.worker and self.worker.isRunning():self.footer.setText('진행 중인 검사가 끝난 뒤 닫을 수 있습니다.'); event.ignore()
        else:event.accept()

def configure(app):
    for filename in ['malgun.ttf','malgunbd.ttf']:
        path=Path('C:/Windows/Fonts')/filename
        if path.exists():QFontDatabase.addApplicationFont(str(path))
    app.setFont(QFont('Malgun Gothic',10)); app.setStyle('Fusion'); app.setStyleSheet(STYLE)

def restore_latest_current(window):
    """Avoid presenting an old six-model result as the current CNN release."""
    rows=window.store.recent(5000)
    latest=next((r for r in rows if r.get('model_version')==window.engine.version),None)
    if latest:
        window.show_result(latest);window.set_busy(False)
    else:
        window.footer.setText('현재 CNN 검사 기록이 없습니다. 이미지를 선택해 검사하세요. 이전 기록은 검사 이력에서 확인할 수 있습니다.')
    return latest

def main():
    parser=argparse.ArgumentParser(); parser.add_argument('--latest',action='store_true'); parser.add_argument('--demo',action='store_true'); parser.add_argument('--screenshot'); parser.add_argument('--pipeline',action='store_true')
    parser.add_argument('--selective-recheck',action='store_true',help='Severstal 실험용 고정 2차 기준')
    parser.add_argument('--factory',action='store_true',help='시작 시 공정 검사 시연 창 열기')
    args=parser.parse_args()
    release=ROOT/'second_stage_fp_20261111_v1/selective_release.json' if args.selective_recheck else None
    app=QApplication(sys.argv); configure(app); w=Window(probe=not bool(args.screenshot),release_path=release); w.show()
    if not args.screenshot and app.primaryScreen():
        available=app.primaryScreen().availableGeometry();w.resize(min(w.width(),available.width()-40),min(w.height(),available.height()-60))
    if args.latest:restore_latest_current(w)
    elif args.demo:w.load_demo()
    if args.pipeline:w.open_pipeline()
    if args.factory:QTimer.singleShot(0,w.open_factory)
    if args.screenshot:
        def capture():w.grab().save(args.screenshot); app.quit()
        QTimer.singleShot(600,capture)
    sys.exit(app.exec())

if __name__=='__main__':main()
