"""Read experiment records without turning test scores into per-image confidence."""
import json
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QWidget,QVBoxLayout,QLabel,QTabWidget,QTableWidget,QTableWidgetItem,QHeaderView
from service import ROOT


def read(relative):
    return json.loads((ROOT/relative).read_text(encoding='utf-8'))


def pct(value):
    return '자동 판정 없음' if value is None else f'{value:.2%}'


def text(value):
    label=QLabel(value);label.setWordWrap(True);label.setTextInteractionFlags(Qt.TextSelectableByMouse)
    return label


def table(headers,rows):
    widget=QTableWidget(len(rows),len(headers));widget.setHorizontalHeaderLabels(headers)
    widget.verticalHeader().hide();widget.setEditTriggers(QTableWidget.NoEditTriggers)
    widget.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeToContents)
    widget.horizontalHeader().setStretchLastSection(True)
    for r,row in enumerate(rows):
        for c,value in enumerate(row):widget.setItem(r,c,QTableWidgetItem(str(value)))
    return widget


class EvidencePage(QWidget):
    def __init__(self,engine):
        super().__init__();layout=QVBoxLayout(self)
        heading=text('현재 검사 모델: '+engine.model_label+'\n'+engine.version)
        heading.setObjectName('title');layout.addWidget(heading)
        self.tabs=QTabWidget();layout.addWidget(self.tabs,1)
        self.tables={};self.report_paths={}
        items=[
            ('최신 모델 비교',self.latest_models,'fusion_review_20261010_v1/report.md'),
            ('재검토량 선택',self.review_budgets,'review_budget_20261010_v1/report.md'),
            ('데이터 사용',self.dataset,'mixup_pairing/report.md'),
            ('MixUp 비교',self.mixup,'mixup_pairing/report.md'),
            ('잡음 영향',self.noise,'noise_only_recheck_20261005_v1/report.md'),
            ('재검토 효과',self.review,'three_followups/report.md')]
        if (engine.fusion_config or {}).get('selective_recheck'):
            items=[('고정 2차 기준',self.selective_recheck,engine.release['validation_report'])]
        elif engine.fusion_config and engine.fusion_config.get('mode')=='cnn_single':
            items=[('단일 CNN과 재검사',self.single_recheck,engine.release['validation_report'])]
        elif engine.fusion_config and engine.fusion_config.get('mode')=='cnn_only':
            items=[('CNN 성능',self.cnn_current,engine.release['validation_report']),('재검토량',self.cnn_review,engine.release['validation_report'])]
        for title,method,report in items:
            page=QWidget();body=QVBoxLayout(page)
            try:method(body)
            except (OSError,ValueError,KeyError,TypeError) as exc:
                body.addWidget(text('실험 기록을 읽지 못했습니다.\n'+str(exc)))
            index=self.tabs.addTab(page,title);self.report_paths[index]=report
        layout.addWidget(text('성능은 정답이 있는 실험 자료에서 계산했습니다. 지금 선택한 사진의 정답 확률이나 실제 공장 성능을 뜻하지 않습니다.'))

    def add_table(self,layout,key,headers,rows):
        widget=table(headers,rows);self.tables[key]=widget;layout.addWidget(widget,1)

    def selective_recheck(self,layout):
        result=read('second_stage_fp_20261111_v1/nested_selection_results.json')['all_condition_caps_reserve0']
        rows=[]
        for scope,entry in [('전체 39,000개',result),('원본 3,000장',result['per_condition']['clean'])]:
            for label,key in [('전량 사람 확인','baseline'),('CNN·ViT 2차 기준','candidate')]:
                counts=entry[key]
                rows.append([scope,label,*(f"{counts[k]:,}" for k in ('pending','fp','fn'))])
        self.add_table(layout,'selective_recheck',['시험 범위','처리 방식','사람 확인','자동 FP','자동 FN'],rows)

    def single_recheck(self,layout):
        data=read('desktop/releases/cnn-single-recheck-v1/summary.json')
        layout.addWidget(text(
            f"1차 정확도 {data['primary_test_accuracy']:.2%} · 결함 검출률 {data['primary_test_defect_recall']:.2%} · "
            f"정상 오경보율 {data['primary_test_normal_false_alarm_rate']:.2%}\n"
            f"시험 입력 {data['test_inputs']:,}개에서 거리 기준으로 재검사 대상을 골랐습니다."
        ))
        rows=[]
        for target in ('0','5','10','15','20'):
            row=data['results'][target]
            rows.append([target+'%',f"{row['initial_review']:,}",f"{row['agreement_normal']:,}",
                         f"{row['agreement_defect']:,}",f"{row['pending']:,}",f"{row['agreement_wrong']:,}"])
        self.add_table(layout,'single_recheck',['보정 목표','재검사','정상 일치','결함 일치','사람 확인 대기','일치한 오판'],rows)

    def cnn_current(self,layout):
        data=read('cnn_simple_20261023_v1/02_evaluation/summary.json')['classification']
        layout.addWidget(text('현재 모델: D4 ResNet18 CNN 3개. 학습 8,368장 / 모델 선택 600장 / 별도 보정 600장 / 시험 3,000장.\n기존 학습 모델을 유지하고 ViT와 문서 검색·Wiki를 기본 경로에서 제외했습니다.'))
        self.add_table(layout,'cnn_current',['입력','정확도','결함 검출률','오경보율'],[[name]+[pct(data[k][v]) for v in ['accuracy','defect_recall','false_positive_rate']] for k,name in [('clean','원본 3,000장'),('base13','원본 포함 13조건')]])
        layout.addWidget(text('보류 전 전체 분류 성능입니다. 39,000입력은 3,000원본의 상관된 변형이며 외부 공장 검증이 아닙니다.'))

    def cnn_review(self,layout):
        data=read('cnn_simple_20261023_v1/02_evaluation/summary.json')['classification']['review']
        layout.addWidget(text('CNN 점수의 판정 경계 거리를 별도 보정 600원본의 13조건에서 고정했습니다. 시험에서 보류율을 다시 맞추지 않았습니다.'))
        self.add_table(layout,'cnn_review',['기준 자료 설정','실제 시험 보류율','새 오판 포착률','자동 놓친 결함'],[[p+'%',pct(v['hold_rate']),pct(v['new_error_capture']),v['auto_missed_defects']] for p,v in data.items()])
        layout.addWidget(text('새 오판 분모는 CNN이 원본에서는 맞고 변형 후 틀린 937입력입니다. 이력의 재검토 비율이나 전체 오판 포착률과 다릅니다.'))

    def dataset(self,layout):
        layout.addWidget(text('현재 결합 모델: 학습 원본 8,368장 / 검증 600장 / 별도 기준 조정 600장 / 시험 3,000장. CNN·ViT 모두 같은 분할을 사용합니다.\n4개 저장 학습 입력은 33,472개이며 MixUp은 학습 중 생성합니다. 아래는 이전 MixUp 비교 실험의 데이터입니다.'))
        protocol=read('mixup_pairing/protocol.json');counts=protocol['source_counts']
        layout.addWidget(text('Severstal: 원본 12,568장\n정상 주석 기준 5,902장 / 결함 주석 있음 6,666장\n결함 위치 표시가 없는 사진을 정상으로 사용했습니다.'))
        self.add_table(layout,'dataset',['용도','원본 수','사용 방법'],[
            ['학습',counts['train'],'사진과 정답으로 AI 학습'],
            ['학습 중 검증',counts['validation'],'모델·판정 기준 선택'],
            ['최종 성능 시험',counts['fresh_test'],'고정한 AI를 평가'],
        ])
        layout.addWidget(text(f"학습 원본 {counts['train']:,}장에 4가지 모습을 적용해 {protocol['training_items']:,}개 입력을 사용했습니다. MixUp은 학습 중 적용합니다.\n시험용 사진에는 MixUp을 적용하지 않습니다. {counts['fresh_test']}장 × {len(protocol['conditions'])}조건 = {counts['fresh_test']*len(protocol['conditions']):,}시험 사례이며, 독립 원본은 {counts['fresh_test']}장입니다.\n13조건은 원본·밝기·대비·흐림·잡음·JPEG 등을 포함합니다. 다른 후속 실험의 원본 수와는 별도입니다."))

    def mixup(self,layout):
        arms=read('mixup_pairing/summary.json')['arms']
        layout.addWidget(text('학습 원본 2,400장, 시험 원본 600장\n같은 13조건에서 각 방식의 모델 3개 다수결을 비교했습니다.'))
        names=[('augmentation','기존 증강'),('random','무작위 혼합'),('same_class','정상끼리·결함끼리'),('defect_only','결함끼리만 (이전 비교)')]
        self.add_table(layout,'mixup',['학습 방식','평균 정확도','결함 검출률','오경보율'],
            [[label]+[pct(arms[key][field]) for field in ['accuracy','recall','false_positive_rate']] for key,label in names])
        base,chosen=arms['augmentation'],arms['defect_only']
        layout.addWidget(text(f"결함끼리만 혼합: 놓친 결함 {base['fn']} → {chosen['fn']}건\n정상을 결함으로 오판: {base['fp']} → {chosen['fp']}건\n각 분모는 3,900시험 사례입니다. 원본 사진을 반복 변형한 사례를 독립 제품처럼 세지 않습니다.\n오경보 증가는 재검사 부담입니다. MixUp이 항상 더 좋은 것은 아닙니다."))
        layout.addWidget(text('별도 오경보 목표 비교에서도 MixUp 우월성은 확정되지 않았습니다. 보정 데이터에서는 5%로 맞췄지만 새 시험에서는 오경보가 7.51%·7.90%였습니다. 새 문턱은 앱에 적용하지 않았습니다.'))

    def noise(self,layout):
        rows=read('noise_only_recheck_20261005_v1/results.json')['conditions']
        layout.addWidget(text('같은 시험 원본 600장에 Gaussian 잡음만 추가\n각 세기는 5가지 잡음 패턴의 평균이며, 원본은 1회입니다.'))
        self.add_table(layout,'noise',['추가한 세기 σ','정확도','원본 대비','결함 검출률'],
            [[r['sigma'] or '원본',pct(r['accuracy']),f"{r['delta_accuracy_pp']:+.2f}%p",pct(r['defect_recall'])] for r in rows])
        layout.addWidget(text('σ는 0~255 밝기값에 더한 무작위 변화의 표준편차입니다. 숫자가 클수록 변화가 큽니다. 픽셀의 비율(%)이 아닙니다.\n이 실험에서 추가한 σ와 입력 화면에서 측정한 잡음 지표는 서로 다른 값입니다.'))

    def review(self,layout):
        metrics=read('three_followups/results.json')
        layout.addWidget(text('이전 CNN의 기본 재검토 규칙 평가\n별도 시험 원본 600장 × 13조건. 현재 결합 모델의 평가는 재검토량 선택 탭에서 확인하세요.'))
        self.add_table(layout,'review',['규칙','자동 처리율','보류율','자동 구간 정확도','통과 결함'],
            [[name,pct(metrics[key]['auto_rate']),pct(metrics[key]['review_rate']),pct(metrics[key]['auto_accuracy']),
              f"{metrics[key]['escaped_defect_count']}/{metrics[key]['defect_cases']}"]
             for key,name in [('baseline','경계 추가 보류 전'),('margin','현재 기본 규칙')]])
        layout.addWidget(text('자동 구간 정확도는 보류를 제외한 사례의 정확도입니다. 전체 정확도와 분모가 다릅니다. 자동 처리율과 함께 봐야 합니다.\n추가 잡음 기준(실험)은 σ=60 주 평가에서 전부 보류했습니다. 이 경우 자동 정확도는 계산할 수 없습니다. 작업량이 커져 기본값은 미사용입니다.'))

    def current_report(self):
        return ROOT/self.report_paths[self.tabs.currentIndex()]

    def latest_models(self,layout):
        s=read('fusion_review_20261010_v1/summary.json')['base13']['classification']
        layout.addWidget(text('같은 시험 원본 3,000장 × 13조건. 별도 기준 조정 자료에서 오경보 목표 5%를 정했습니다.\n현재 GUI는 CNN·ViT 50:50 결합 모델을 사용합니다. 단일 사진의 정답 확률을 뜻하지 않습니다.'))
        self.add_table(layout,'latest',['모델','평균 정확도','결함 검출률','오경보율'],
            [[name]+[pct(s[k][v]) for v in ['accuracy','defect_recall','false_positive_rate']] for k,name in [('CNN','D4 CNN'),('ViT','조정 ViT'),('fusion','현재 CNN·ViT 결합')]])
        layout.addWidget(text('깨끗한 원본 정확도: CNN 96.37%, 결합 96.30%. 결합의 이득은 13조건 평균에서 확인했습니다. 검사에는 모델 6개를 사용합니다.'))

    def review_budgets(self,layout):
        s=read('review_budget_20261010_v1/summary.json')['base13']
        layout.addWidget(text('판정 경계에 가까운 입력을 담당자 재검토로 보냅니다. 정상·결함 예측 모두에 적용합니다.\n기본 5%, 누락 감소 10%는 별도 기준 조정 자료의 목표입니다. 실제 보류율은 입력에 따라 달라집니다.'))
        self.add_table(layout,'budgets',['규칙','실제 보류율','오류 포착률','변형 오류 포착률','자동 놓침'],
            [[name,pct(s[k]['hold_rate']),pct(s[k]['error_capture']),pct(s[k]['new_error_capture']),str(s[k]['auto_missed_defects'])] for k,name in [('none','보류 없음'),('near_5','기본 5%'),('near_10','누락 감소 10%'),('near_15','15% 비교'),('near_20','20% 비교'),('prior_near_plus_quality','이전 경계 + 품질')]])
        layout.addWidget(text('품질 기준을 추가하면 보류가 약 46%까지 늘었습니다. 현재 결합 모델에서는 밝기·선명도를 참고 경고로 표시합니다.\n재검토는 정답 수정이 아닙니다. 반복 사용한 공개 데이터의 합성 변형 시험이며 실제 공장 검증은 남아 있습니다.'))
