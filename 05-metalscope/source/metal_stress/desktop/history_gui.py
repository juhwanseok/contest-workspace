"""Direct inspection-history page. No document search or Wiki."""
import json
from PySide6.QtCore import QThread,Signal,Qt
from PySide6.QtWidgets import (QWidget,QVBoxLayout,QHBoxLayout,QLabel,QLineEdit,QPushButton,QComboBox,QCheckBox,
 QPlainTextEdit,QTableWidget,QTableWidgetItem,QHeaderView,QTabWidget,QDialog,QDialogButtonBox)
from desktop.history_service import HistoryService,local_time

EXAMPLES=['최근 재검토 기록 3건 보여줘','오늘 검사 기록 보여줘','review.png 검사 기록 보여줘','최근 10건 전체 이력 통계','선택한 두 검사 기록을 비교해줘','전체 이력 날짜별 재검토 추이를 보여줘','현재 CNN 검사 기준을 보여줘']
def text(value):
    w=QLabel(value);w.setWordWrap(True);return w

class HistoryWorker(QThread):
    progress=Signal(str);completed=Signal(dict);failed=Signal(str)
    def __init__(self,action,*args):
        super().__init__();self.action=action;self.args=args
    def run(self):
        try:self.completed.emit(self.action(*self.args,progress=self.progress.emit))
        except Exception as exc:self.failed.emit(str(exc))

class HistoryPage(QWidget):
    open_record=Signal(str);busy_changed=Signal(bool)
    def __init__(self,engine,model_provider,parent=None):
        super().__init__(parent);self.service=HistoryService(engine);self.model_provider=model_provider
        self.setStyleSheet('QComboBox { min-width:0; padding:5px; }')
        self.worker=None;self.result=None;self.external_busy=False
        root=QVBoxLayout(self);root.setContentsMargins(14,14,14,14)
        title=text('검사 이력 조회·기록 설명');title.setObjectName('title');root.addWidget(title)
        root.addWidget(text('자연어 조회는 Gemma가 요청을 조회 조건으로 바꾸고, 프로그램이 저장 기록을 읽습니다. 통계·비교는 기본 조회에서 이용할 수 있습니다.'))
        examples=QHBoxLayout();self.examples=QComboBox()
        for q in EXAMPLES:self.examples.addItem(q)
        self.examples.setMinimumWidth(0);examples.addWidget(self.examples,1)
        self.example_btn=QPushButton('질문 넣기');self.example_btn.clicked.connect(lambda:self.question.setText(self.examples.currentText()));examples.addWidget(self.example_btn);root.addLayout(examples)
        scope=QHBoxLayout();self.primary=QComboBox();self.secondary=QComboBox()
        for combo in [self.primary,self.secondary]:combo.setMinimumWidth(0);combo.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon);combo.setMinimumContentsLength(10)
        scope.addWidget(text('검사 A'));scope.addWidget(self.primary,1);scope.addWidget(text('비교 B'));scope.addWidget(self.secondary,1);root.addLayout(scope)
        query=QHBoxLayout();self.question=QLineEdit();self.question.setMaxLength(1500);self.question.setPlaceholderText('예: 최근 재검토 기록 3건 보여줘')
        self.prompt_btn=QPushButton('자연어 조회');self.prompt_btn.setObjectName('primary');self.prompt_btn.clicked.connect(self.prompt_lookup);self.question.returnPressed.connect(self.prompt_lookup)
        self.ask_btn=QPushButton('기본 조회');self.ask_btn.clicked.connect(self.ask)
        query.addWidget(self.question,1);query.addWidget(self.prompt_btn);query.addWidget(self.ask_btn);root.addLayout(query)
        options=QHBoxLayout();self.use_llm=QCheckBox('선택 기록 Gemma 설명 (선택)');self.use_llm.setChecked(False);options.addWidget(self.use_llm)
        self.refresh_btn=QPushButton('자료 새로고침');self.refresh_btn.clicked.connect(self.reload_sources);options.addWidget(self.refresh_btn);options.addStretch();root.addLayout(options)
        self.status=text('질문은 검사 실행 없이도 가능합니다. Gemma 없이 이력 조회와 통계가 동작합니다.');root.addWidget(self.status)
        self.content_tabs=QTabWidget();root.addWidget(self.content_tabs,1)
        answer_page=QWidget();av=QVBoxLayout(answer_page);av.setContentsMargins(0,0,0,0)
        self.answer=QPlainTextEdit();self.answer.setReadOnly(True);self.answer.setMinimumHeight(100);self.answer.setPlaceholderText('질문에 대한 답변과 출처를 표시합니다.');av.addWidget(self.answer);self.content_tabs.addTab(answer_page,'답변')
        self.facts=QPlainTextEdit();self.facts.setReadOnly(True);self.content_tabs.addTab(self.facts,'조회·계산')
        evidence_page=QWidget();ev=QVBoxLayout(evidence_page);ev.setContentsMargins(0,0,0,0)
        self.sources=QTableWidget(0,3);self.sources.setHorizontalHeaderLabels(['출처','자료 종류','근거 제목']);self.sources.verticalHeader().hide()
        self.sources.horizontalHeader().setSectionResizeMode(0,QHeaderView.ResizeToContents);self.sources.horizontalHeader().setSectionResizeMode(1,QHeaderView.ResizeToContents);self.sources.horizontalHeader().setSectionResizeMode(2,QHeaderView.Stretch)
        self.sources.setSelectionBehavior(QTableWidget.SelectRows);self.sources.setEditTriggers(QTableWidget.NoEditTriggers);self.sources.cellDoubleClicked.connect(self.show_source);self.sources.setMinimumHeight(100);ev.addWidget(self.sources)
        buttons=QHBoxLayout();self.source_btn=QPushButton('선택한 근거 보기');self.source_btn.clicked.connect(lambda:self.show_source(self.sources.currentRow(),0));buttons.addWidget(self.source_btn)
        self.record_btn=QPushButton('선택한 검사 열기');self.record_btn.clicked.connect(self.open_selected_record);buttons.addWidget(self.record_btn);ev.addLayout(buttons);self.content_tabs.addTab(evidence_page,'근거 원문')
        record_page=QWidget();rv=QVBoxLayout(record_page);rv.setContentsMargins(0,0,0,0)
        self.records=QTableWidget(0,7);self.records.setHorizontalHeaderLabels(['검사 ID','파일','모델 예측','검사 상태','종합 점수','최종 판단선','재검토 사유']);self.records.verticalHeader().hide();self.records.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeToContents);self.records.horizontalHeader().setStretchLastSection(True)
        self.records.setSelectionBehavior(QTableWidget.SelectRows);self.records.setSelectionMode(QTableWidget.SingleSelection);self.records.setEditTriggers(QTableWidget.NoEditTriggers);self.records.cellDoubleClicked.connect(lambda row,col:self.open_result_record(row));self.records.setMinimumHeight(85);rv.addWidget(self.records)
        self.explain_btn=QPushButton('선택 기록 쉽게 설명');self.explain_btn.clicked.connect(self.explain_record);rv.addWidget(self.explain_btn);self.content_tabs.addTab(record_page,'검사 목록')
        saved=QHBoxLayout();saved.addWidget(text('저장된 질문'));self.saved=QComboBox();self.saved.setMinimumWidth(0);self.saved.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon);self.saved.setMinimumContentsLength(10);saved.addWidget(self.saved,1)
        self.saved_btn=QPushButton('답변 다시 보기');self.saved_btn.clicked.connect(self.load_saved);saved.addWidget(self.saved_btn);root.addLayout(saved)
        root.addWidget(text('이력 비율은 정확도가 아닙니다. 과거 검사는 당시 기준을 사용합니다. 근거가 없는 고장 원인이나 실제 정답은 확인할 수 없습니다.'))
        self.refresh()
    def is_running(self):return bool(self.worker and self.worker.isRunning())
    def set_external_busy(self,busy):
        self.external_busy=busy;enabled=not busy and not self.is_running()
        for w in [self.ask_btn,self.prompt_btn,self.explain_btn,self.question,self.primary,self.secondary,self.use_llm,self.refresh_btn,self.example_btn,self.examples,self.saved_btn,self.saved,self.record_btn]:w.setEnabled(enabled)
    def refresh(self,current_id=None):
        if self.is_running():return
        selected=self.primary.currentData();other=self.secondary.currentData();rows=self.service.store.recent(200)
        if current_id and current_id not in {r['id'] for r in rows}:
            current=self.service.store.get(current_id)
            if current:rows.insert(0,current)
        self.primary.clear();self.secondary.clear();self.primary.addItem('최근 검사 사용',None);self.secondary.addItem('A보다 이전 기록 자동 선택',None)
        for r in rows:
            title=local_time(r['created']).strftime('%m/%d %H:%M')+' '+r.get('filename','')+' ['+r['id']+']'
            self.primary.addItem(title,r['id']);self.secondary.addItem(title,r['id'])
        for combo,identifier in [(self.primary,current_id or selected),(self.secondary,other)]:
            idx=combo.findData(identifier)
            if idx>=0:combo.setCurrentIndex(idx)
        self.saved_rows=self.service.recent_answers();self.saved.clear()
        for r in self.saved_rows:self.saved.addItem(r['question'][:60]+' · '+r['llm_status'],r['id'])
    def reload_sources(self):
        self.refresh();self.status.setText('저장 이력을 새로 읽었습니다. 문서 검색·Wiki는 사용하지 않습니다.')
    def ask(self):
        q=self.question.text().strip()
        if q:self.start_request(self.service.ask,q,self.primary.currentData(),self.secondary.currentData(),self.model_provider(),self.use_llm.isChecked())
    def prompt_lookup(self):
        q=self.question.text().strip()
        if q:self.start_request(self.service.lookup_with_prompt,q,self.model_provider())
    def explain_record(self):
        row=self.records.currentRow()
        if not self.result or not 0<=row<len(self.result['records']):
            self.status.setText('먼저 목록에서 설명할 검사 기록을 선택해 주세요.')
            return
        self.start_request(self.service.explain_selected,self.result['records'][row]['id'],self.model_provider())
    def start_request(self,action,*args):
        if self.external_busy or self.is_running():return
        self.worker=HistoryWorker(action,*args)
        self.worker.progress.connect(self.status.setText);self.worker.completed.connect(self.show_result);self.worker.failed.connect(self.on_error);self.worker.finished.connect(self.finished)
        self.worker.start();self.set_external_busy(True);self.busy_changed.emit(True)
    def finished(self):self.set_external_busy(False);self.refresh();self.busy_changed.emit(False)
    def on_error(self,error):self.status.setText('조회 실패: '+error)
    def show_result(self,result):
        self.result=result;self.question.setText(result['question']);self.answer.setPlainText(result['answer']);self.facts.setPlainText(result['facts']);self.content_tabs.setCurrentIndex(0)
        names={'connected':'실제 Gemma 응답 · 출처/숫자 형식 확인','fallback':'Gemma 연결·답변 검증 실패 · 검색 근거 표시','retrieval_only':'LLM 미사용 · 검색 근거 표시'}
        if result.get('execution',{}).get('name')=='prompt_lookup':
            if result['plan']['status']=='ok':
                names['connected']='Gemma로 조회 조건 해석 · 데이터베이스 원본 조회'
                self.content_tabs.setCurrentIndex(3)
            else:names['connected']='조회 조건 확인 · '+result['answer']
        if result.get('execution',{}).get('name')=='direct':names['retrieval_only']='프로그램 직접 조회 · Gemma 호출 생략'
        if result.get('execution',{}).get('name')=='unsupported':names['retrieval_only']='지원 범위 밖의 조회 조건 · 질문 조건을 확인하세요'
        if result.get('execution',{}).get('name')=='capability_boundary':names['retrieval_only']='프로그램의 설명 범위 안내 · Gemma 호출 생략'
        self.status.setText(names[result['llm_status']]+f" · {result['seconds']:.1f}초 · 검사 기록·집계 {len(result['sources'])}개");self.status.setToolTip(result.get('llm_error',''))
        types={'record':'검사 기록','statistics':'계산 통계','comparison':'계산 비교','configuration':'현재 설정','document':'문서','experiment':'학습 실험','similarity':'유사 검색','trend':'날짜별 추이','wiki':'실험 Wiki','lookup':'조회 결과','scope':'평가 범위·분모'}
        self.sources.setRowCount(len(result['sources']))
        for row,s in enumerate(result['sources']):
            for col,v in enumerate(['['+s['citation']+']',types[s['kind']],s['title']]):self.sources.setItem(row,col,QTableWidgetItem(v))
        self.records.setRowCount(min(200,len(result['records'])))
        for row,r in enumerate(result['records'][:200]):
            fusion=r.get('fusion',{})
            values=[r['id'],r['filename'],r['prediction'],r['status'],fusion.get('score',''),
                    fusion.get('boundary',''),' / '.join(r.get('reasons',[]))]
            for col,v in enumerate(values):self.records.setItem(row,col,QTableWidgetItem(str(v)))
        if len(result['records'])>200:self.status.setText(self.status.text()+' · 목록은 최근 200건 표시, 통계는 전체 조회 범위 계산')
    def load_saved(self):
        idx=self.saved.currentIndex()
        if 0<=idx<len(self.saved_rows):self.show_result(self.saved_rows[idx])
    def open_result_record(self,row):
        if self.result and 0<=row<len(self.result['records']):self.open_record.emit(self.result['records'][row]['id'])
    def open_selected_record(self):
        row=self.sources.currentRow()
        if self.result and 0<=row<len(self.result['sources']):
            identifier=self.result['sources'][row].get('record_id')
            if identifier:self.open_record.emit(identifier);return
        self.open_result_record(self.records.currentRow())
    def show_source(self,row,col=0):
        if not self.result or not 0<=row<len(self.result['sources']):return
        s=self.result['sources'][row];dialog=QDialog(self);dialog.setWindowTitle('['+s['citation']+'] '+s['title']);dialog.resize(740,540);layout=QVBoxLayout(dialog)
        content=QPlainTextEdit();content.setReadOnly(True)
        info={k:v for k,v in s.items() if k not in ('text',)}
        content.setPlainText(json.dumps(info,ensure_ascii=False,indent=2)+'\n\n'+s['text']);layout.addWidget(content)
        buttons=QDialogButtonBox(QDialogButtonBox.Close);buttons.rejected.connect(dialog.reject);layout.addWidget(buttons);dialog.exec()
