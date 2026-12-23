"""Qt view for the existing pipeline, with background execution and saved run browsing."""
import json
from pathlib import Path
from PySide6.QtCore import Qt,QThread,Signal,QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (QDialog,QVBoxLayout,QHBoxLayout,QLabel,QLineEdit,QPushButton,
    QFileDialog,QComboBox,QCheckBox,QTableWidget,QTableWidgetItem,QHeaderView,QProgressBar,
    QPlainTextEdit,QSplitter,QWidget)
from pipeline import INSPECTION_REPORT_MARKER, Pipeline, STAGES
from service import ROOT
from desktop.presentation import FINAL_LABELS, inspection_summary

STATUS={'pending':'대기','running':'실행 중','completed':'완료','completed_with_warning':'완료',
        'completed_with_warnings':'완료','partial_failure':'일부 실패','failed':'실패',
        'cancelled':'중지됨','interrupted':'중단됨','warning':'경고','skipped':'생략'}


class PipelineWorker(QThread):
    progress=Signal(str); changed=Signal(dict); completed=Signal(dict); failed=Signal(str)
    def __init__(self,source,store,output,recursive,noise_guard=False,review_profile='5',release_path=None):
        super().__init__(); self.source=source; self.release_path=release_path
        self.store=store; self.output=output; self.recursive=recursive; self.pipeline=None
        self.noise_guard=noise_guard
        self.review_profile=review_profile
    def on_event(self,event):
        items=[]
        for item in self.pipeline.state['items']:
            items.append({k:item.get(k) for k in ['index','filename','status','stages','error']})
        # Signals carry a copy so later worker mutations cannot race the UI.
        if event['stage']=='agent':
            return
        self.changed.emit(json.loads(json.dumps({'event':event,'items':items})))
    def run(self):
        try:
            self.pipeline=Pipeline(self.output,store=self.store,progress=self.progress.emit,
                                   on_event=self.on_event,cancelled=self.isInterruptionRequested,noise_guard=self.noise_guard,review_profile=self.review_profile,release_path=self.release_path)
            state=self.pipeline.run(self.source,self.recursive)
            self.completed.emit(state)
        except Exception as exc:self.failed.emit(str(exc))


class PipelineDialog(QDialog):
    busy_changed=Signal(bool)
    result_selected=Signal(dict)
    def __init__(self,store,parent=None,output=None,release_path=None):
        super().__init__(parent)
        self.store=store;self.release_path=release_path;self.output=Path(output or ROOT/'pipeline_runs')
        self.worker=None;self.state=None;self.report_available=False
        self.setWindowTitle('MetalScope · 실행 파이프라인');self.resize(1180,860);self.setMinimumSize(960,700)
        layout=QVBoxLayout(self);layout.setContentsMargins(24,20,24,20);layout.setSpacing(12)
        heading=QLabel('검사 파이프라인');heading.setObjectName('brand');layout.addWidget(heading)
        subtitle=QLabel('이미지 입력 → 품질 분석 → 결함 검사·보류 → 기록 저장. 검사 후 기록 조회에서 결과와 근거를 확인할 수 있습니다.')
        subtitle.setWordWrap(True);layout.addWidget(subtitle)
        inputs=QHBoxLayout();self.source=QLineEdit(str(ROOT/'desktop/demo'));self.source.setMinimumHeight(36)
        self.file_btn=QPushButton('이미지 선택');self.folder_btn=QPushButton('폴더 선택');self.demo_btn=QPushButton('예제 4장')
        inputs.addWidget(self.source,1)
        for w in [self.file_btn,self.folder_btn,self.demo_btn]:inputs.addWidget(w)
        layout.addLayout(inputs)
        options=QHBoxLayout();self.recursive=QCheckBox('하위 폴더 포함')
        self.noise_guard=QCheckBox('추가 잡음 기준 (실험)');self.noise_guard.setToolTip('강한 잡음에서 거의 모든 입력을 보류할 수 있습니다. 기본 미사용입니다.');options.addWidget(self.noise_guard)
        self.review_profile=QComboBox();self.review_profile.addItem('기준 자료 5% 보류 설정','5');self.review_profile.addItem('기준 자료 10% 보류 설정','10');options.addWidget(self.review_profile)
        self.review_profile.setToolTip('보정 자료에서 정한 목표입니다. 실제 입력의 보류율을 보장하지 않습니다.')
        options.addWidget(self.recursive);options.addStretch();layout.addLayout(options)
        actions=QHBoxLayout();self.start_btn=QPushButton('파이프라인 실행');self.start_btn.setObjectName('primary')
        self.stop_btn=QPushButton('현재 이미지 후 중지');self.load_btn=QPushButton('저장된 실행 열기')
        self.report_btn=QPushButton('HTML 보고서');self.output_btn=QPushButton('결과 폴더')
        for w in [self.start_btn,self.stop_btn,self.load_btn,self.report_btn,self.output_btn]:actions.addWidget(w)
        layout.addLayout(actions)
        self.summary=QLabel('예제 4장이 준비됐습니다. 실행 버튼을 누르세요.');self.summary.setWordWrap(True);layout.addWidget(self.summary)
        self.progress=QProgressBar();self.progress.setRange(0,1);self.progress.setValue(0);layout.addWidget(self.progress)
        self.table=QTableWidget(0,6);self.table.setHorizontalHeaderLabels(['이미지','상태','입력','품질','검사·보류','저장'])
        self.table.verticalHeader().hide();self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.table.setSelectionBehavior(QTableWidget.SelectRows);self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.table.horizontalHeader().setSectionResizeMode(0,QHeaderView.ResizeToContents);layout.addWidget(self.table,2)
        split=QSplitter(Qt.Horizontal);self.details=QPlainTextEdit();self.details.setReadOnly(True)
        self.details.setPlaceholderText('완료된 이미지의 행을 선택하면 최종 결과와 판정 근거를 볼 수 있습니다.')
        self.log=QPlainTextEdit();self.log.setReadOnly(True);self.log.setPlaceholderText('실행 단계가 여기에 표시됩니다.')
        split.addWidget(self.details);split.addWidget(self.log);split.setSizes([650,450]);layout.addWidget(split,2)
        self.inspect_btn=QPushButton('선택 결과를 검사 화면에서 보기');layout.addWidget(self.inspect_btn)
        note=QLabel('보류 건은 담당자가 사진과 근거를 확인합니다.')
        note.setWordWrap(True);layout.addWidget(note)
        self.file_btn.clicked.connect(self.choose_file);self.folder_btn.clicked.connect(self.choose_folder)
        self.demo_btn.clicked.connect(lambda:self.source.setText(str(ROOT/'desktop/demo')))
        self.start_btn.clicked.connect(self.start);self.stop_btn.clicked.connect(self.stop)
        self.report_btn.clicked.connect(self.open_report);self.output_btn.clicked.connect(self.open_output)
        self.load_btn.clicked.connect(self.choose_run);self.table.itemSelectionChanged.connect(self.show_selected)
        self.inspect_btn.clicked.connect(self.open_selected);self.set_busy(False)

    def is_running(self):return self.worker is not None and self.worker.isRunning()
    def set_busy(self,busy):
        for w in [self.source,self.file_btn,self.folder_btn,self.demo_btn,self.recursive,self.noise_guard,self.review_profile,self.start_btn,self.load_btn]:w.setEnabled(not busy)
        self.stop_btn.setEnabled(busy)
        self.output_btn.setEnabled(not busy and self.state is not None)
        self.report_btn.setEnabled(not busy and self.report_available)
        self.inspect_btn.setEnabled(not busy and self.selected_result() is not None)
        self.busy_changed.emit(busy)
    def choose_file(self):
        path,_=QFileDialog.getOpenFileName(self,'검사 이미지 선택',str(ROOT/'desktop/demo'),'Images (*.png *.jpg *.jpeg *.bmp *.tif *.tiff)')
        if path:self.source.setText(path)
    def choose_folder(self):
        path=QFileDialog.getExistingDirectory(self,'검사 폴더 선택',str(ROOT/'desktop/demo'))
        if path:self.source.setText(path)
    def start(self):
        if self.is_running():return
        parent_worker=getattr(self.parent(),'worker',None)
        if parent_worker and parent_worker.isRunning():
            self.summary.setText('기존 검사 화면의 작업이 끝난 뒤 실행하세요.');return
        source=Path(self.source.text().strip())
        if not self.source.text().strip() or not source.exists():self.summary.setText('존재하는 이미지 또는 폴더를 선택하세요.');return
        self.state=None;self.report_available=False;self.table.setRowCount(0);self.log.clear();self.details.clear()
        self.worker=PipelineWorker(source,self.store,self.output,self.recursive.isChecked(),self.noise_guard.isChecked(),self.review_profile.currentData(),self.release_path)
        self.worker.progress.connect(self.log.appendPlainText);self.worker.changed.connect(self.update_progress)
        self.worker.completed.connect(self.finished_run);self.worker.failed.connect(self.failed_run)
        self.worker.finished.connect(lambda:self.set_busy(False))
        self.set_busy(True);self.summary.setText('모델 및 입력 확인 중입니다.');self.progress.setRange(0,0);self.worker.start()
    def stop(self):
        if self.is_running():
            self.worker.requestInterruption();self.stop_btn.setEnabled(False)
            self.summary.setText('중지 요청됨 · 현재 이미지의 검사가 끝나면 멈춥니다.')
    def rows(self,items):
        self.table.setRowCount(len(items))
        for row,item in enumerate(items):
            values=[item['filename'],STATUS.get(item['status'],item['status'])]
            values.extend(STATUS.get(item['stages'].get(k,{}).get('status'),'—') for k in ['input','quality','inspection','export'])
            for col,value in enumerate(values):self.table.setItem(row,col,QTableWidgetItem(value))
    def update_progress(self,data):
        items=data['items'];self.rows(items)
        done=sum(i['status'] in {'completed','completed_with_warning','failed'} for i in items)
        self.progress.setRange(0,max(len(items),1));self.progress.setValue(done)
        if not (self.worker and self.worker.isInterruptionRequested()):
            event=data['event'];self.summary.setText(f"{done}/{len(items)}장 처리 · {STAGES.get(event['stage'],event['stage'])} · {STATUS.get(event['status'],event['status'])}")
    def finished_run(self,state):
        self.state=state;self.rows(state['items'])
        report=Path(state['output_dir'])/'report.html'
        try:
            with report.open(encoding='utf-8') as stream:
                self.report_available=INSPECTION_REPORT_MARKER in stream.readline()
        except OSError:
            self.report_available=False
        results=[i['result'] for i in state['items'] if 'result' in i]
        counts={k:sum(r['decision']==k for r in results) for k in ['normal','defect','review']}
        failed=sum(i['status']=='failed' for i in state['items'])
        done=sum(i['status'] in {'completed','completed_with_warning','failed'} for i in state['items'])
        self.progress.setRange(0,max(len(state['items']),1));self.progress.setValue(done)
        self.summary.setText(f"{STATUS.get(state['status'],state['status'])} · {done}/{len(state['items'])}장 · 자동 정상 {counts['normal']} · 자동 결함 {counts['defect']} · 검토 필요 {counts['review']} · 실패 {failed}" + ('\n'+state['error'] if state.get('error') else ''))
        if state['items']:self.table.selectRow(0)
        self.show_selected()
    def failed_run(self,error):
        self.summary.setText('실행 실패: '+error);self.progress.setRange(0,1);self.progress.setValue(0)
    def selected_result(self):
        row=self.table.currentRow()
        if self.state and 0<=row<len(self.state['items']):
            result=self.state['items'][row].get('result')
            return (self.store.get(result['id']) or result) if result else None
        return None
    def show_selected(self):
        r=self.selected_result();self.inspect_btn.setEnabled(r is not None and not self.is_running())
        if r:
            self.details.setPlainText(r['filename']+'\n'+FINAL_LABELS.get(r.get('decision'),r['status'])+'\n\n'+inspection_summary(r))
        elif self.state and 0<=self.table.currentRow()<len(self.state['items']):
            i=self.state['items'][self.table.currentRow()];self.details.setPlainText(i.get('error','아직 검사 결과가 없습니다.'))
    def open_selected(self):
        r=self.selected_result()
        if r and not self.is_running():self.result_selected.emit(r)
    def choose_run(self):
        path,_=QFileDialog.getOpenFileName(self,'저장된 파이프라인 실행 열기',str(self.output),'실행 기록 (run.json)')
        if path:self.load_run(path)
    def load_run(self,path):
        if self.is_running():return
        try:
            state=json.loads(Path(path).read_text(encoding='utf-8'))
            if not isinstance(state.get('items'),list):raise ValueError('실행 기록 형식이 아닙니다.')
            self.source.setText(state.get('input',self.source.text()))
            self.recursive.setChecked(bool(state.get('recursive',False)))
            self.noise_guard.setChecked(bool(state.get('noise_guard_enabled',False)))
            self.review_profile.setCurrentIndex(1 if state.get('review_profile')=='10' else 0)
            self.finished_run(state);self.set_busy(False)
            log=Path(path).parent/'events.jsonl'
            shown=[]
            if log.exists():
                for line in log.read_text(encoding='utf-8').splitlines():
                    event=json.loads(line)
                    if event['stage'] in {'input','quality','inspection','export'}:
                        shown.append(f"{STAGES[event['stage']]} · {STATUS.get(event['status'],event['status'])}")
            self.log.setPlainText('\n'.join(shown) or '이벤트 기록 없음')
        except (OSError,ValueError,KeyError,TypeError) as exc:self.summary.setText('기록 열기 실패: '+str(exc))
    def open_report(self):
        if self.report_available:QDesktopServices.openUrl(QUrl.fromLocalFile(str(Path(self.state['output_dir'])/'report.html')))
    def open_output(self):
        if self.state:QDesktopServices.openUrl(QUrl.fromLocalFile(self.state['output_dir']))
    def closeEvent(self,event):
        if self.is_running():
            self.summary.setText('현재 실행 중입니다. 중지 버튼을 누른 후 처리가 끝나면 닫을 수 있습니다.');event.ignore()
        else:event.accept()
    def reject(self):
        if self.is_running():self.summary.setText('진행 중인 작업은 중지 버튼으로 멈춘 뒤 닫아 주세요.')
        else:super().reject()
