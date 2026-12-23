"""Human-readable, deterministic explanations and portable single-inspection reports."""
from datetime import datetime, timezone
from html import escape
import base64
from pathlib import Path

DECISIONS = {'normal':'정상 예측', 'defect':'결함 예측', 'review':'재검토 필요'}
FINAL_LABELS = {'normal':'자동 정상', 'defect':'자동 결함', 'review':'담당자 검토'}
REASONS = {
    '처리 전후 예측 불일치':'영상 처리 전후에 모델 판단이 달라졌습니다.',
    '모델 간 예측 불일치':'세 검사 모델의 정상·결함 판단이 서로 다릅니다.',
    '검증 해상도 외 입력':'이 사진의 크기는 평가에 사용한 1600×256과 다릅니다.',
    '입력 선명도 지표가 검증 기준 미만':'입력의 선명도 지표가 기준보다 낮아 결함을 놓칠 수 있습니다.',
    '처리 후에도 밝기 지표가 검증 기준 미만':'검사 영상의 평균 밝기가 기준보다 낮아 추가 확인이 필요합니다.',
    '정상 예측 점수가 판정 경계에 가까움':'정상으로 예상했지만, 적어도 한 모델의 점수가 판정 경계에 가깝습니다.',
    '결합 판정 점수가 판정 경계에 가까움':'CNN과 ViT를 결합한 점수가 정상·결함을 나누는 경계에 가까워 담당자 확인이 필요합니다.',
    'CNN 판정 점수가 판정 경계에 가까움':'CNN 점수가 정상·결함을 나누는 경계에 가까워 재검토 대상으로 분류했습니다.',
    '잡음 지표가 추가 재검토 기준을 초과함 (실험 기준)':'잡음 지표가 실험 기준을 초과했습니다. 표면 무늬의 영향도 함께 확인하세요.',
}


def inspection_reason(result):
    outcome = (result.get('recheck') or {}).get('outcome')
    if outcome == 'selective_hold':
        return '결합 점수가 두 자동 처리 기준 사이'
    if outcome == 'selective_defect':
        return '결합 점수가 자동 결함 기준 이상'
    if outcome == 'selective_normal':
        return '결합 점수가 자동 정상 기준 이하'
    if outcome == 'agreement':
        return '1차 검사와 재검사 결과 일치'
    if outcome == 'failed':
        return '재검사를 완료하지 못해 담당자 확인 필요'
    if result.get('decision') == 'review':
        reasons = [reason for reason in result.get('review_reasons', [])
                   if reason != '1차 점수가 2차 검사 범위에 있음']
        return ' · '.join(reasons) or result.get('recommended_action') or '검토 사유 미기록'
    return '저장된 자동 처리 기준 적용'


def inspection_summary(result):
    decision = result.get('decision')
    lines = [inspection_reason(result)]
    fusion = result.get('fusion') or {}
    recheck = result.get('recheck') or {}
    if fusion.get('mode') == 'cnn_single':
        lines.append(f"1차 CNN {fusion['score']:.4f} · 결함 기준 {fusion['boundary']:.4f} 이상")
    if 'combined_score' in recheck:
        lines.append(f"결합 점수 {recheck['combined_score']:.4f}")
        lines.append(f"자동 정상 ≤ {recheck['normal_threshold']:.4f} · 자동 결함 ≥ {recheck['defect_threshold']:.4f}")
    if decision == 'review':
        lines.append('다음 조치: 사진과 판정 근거를 담당자가 확인')
    return '\n'.join(lines)


def evidence_text(result):
    reasons = result.get('review_reasons', [])
    lines = [f"AI 예상: {result.get('after_label', '기록 없음')}",
             f"검사 상태: {result.get('status', '기록 없음')}"]
    if reasons:
        lines += ['재검토 대상으로 보낸 이유:'] + [f'• {REASONS.get(reason, reason)}' for reason in reasons]
    else:
        lines.append('현재 적용한 재검토 기준에 해당하지 않습니다. 실제 정답이 확인됐다는 뜻은 아닙니다.')
    if result.get('fusion'):
        f=result['fusion']
        name=('1차 CNN 결함 점수' if f.get('mode')=='cnn_single' else
              'CNN 중앙값 점수' if f.get('vit_weight')==0 else 'CNN·ViT 50:50 결합 점수')
        lines.append(f"{name} {f['score']:.4f}, 판정 경계 {f['boundary']:.4f}")
        if 'recheck_range' in f:
            low,high=f['recheck_range']
            lines.append(f"ViT 호출 범위 {low:.3f} ~ {high:.3f}")
        else:
            lines.append(f"경계와 거리 {f['distance']:.4f}, 재검토 기준 {f['review_threshold']:.4f} 미만")
        lines.append('밝기·선명도는 참고 경고입니다. 이 두 지표만으로 자동 보류하지 않습니다.')
        lines.append(f['notice'])
    recheck=result.get('recheck')
    if recheck:
        first='결함' if recheck['first_prediction']=='defect' else '정상'
        outcomes={'agreement':'일치', 'disagreement':'불일치', 'quality_hold':'일치 · 품질 확인 대기', 'failed':'실행 실패'}
        outcomes.update(selective_hold='사람 확인 대기',selective_normal='2차 정상',selective_defect='2차 결함')
        lines.append(f"재검사 기록 · 1차 {first} · ViT 시드 {recheck['seed']} · {outcomes[recheck['outcome']]}")
        if 'combined_score' in recheck:
            lines.append(f"결합 점수 {recheck['combined_score']:.4f} · 정상 기준 {recheck['normal_threshold']:.4f} · 결함 기준 {recheck['defect_threshold']:.4f}")
        if 'prediction' in recheck:
            second='결함' if recheck['prediction']=='defect' else '정상'
            lines.append(f"ViT 판정 {second} · 점수 {recheck['score']:.4f} · 판단선 {recheck['threshold']:.4f}")
    metrics = result.get('before_metrics', {})
    if 'mean' in metrics:
        lines.append(f"평균 밝기 {metrics['mean']:.1f}/255, 선명도 지표 {metrics['normalized_laplacian']:.4f}")
    noise = result.get('noise_observation')
    if noise:
        lines.append(f"잡음 지표 {noise['value']:.2f}, 비교 기준 {noise['threshold']:.2f} "
                     f"(추가 보류 {'사용' if noise['enabled'] else '미사용'})")
    if result.get('method') == 'identity':
        lines.append('추가 영상 보정 없이 입력을 유지했습니다.')
    else:
        lines.append('적용한 처리: '+result.get('method_label', '기록 없음'))
    lines.append('다음 조치: '+result.get('recommended_action', '입력과 근거를 확인하세요.'))
    lines.append('사진의 품질 지표로 기계 고장 원인을 확정할 수 없습니다. 결함 위치·종류는 이 분류 모델의 출력에 포함되지 않습니다.')
    return '\n'.join(lines)


def record_human_review(store, result_id, verdict, note=''):
    if verdict not in {'normal','defect','pending'}:
        raise ValueError('지원하지 않는 확인 결과입니다.')
    if len(note) > 2000:
        raise ValueError('확인 메모는 2000자까지 입력할 수 있습니다.')
    result = store.get(result_id)
    if result is None:
        raise ValueError('저장된 검사 결과가 없습니다.')
    # Human review is an additional record; automatic status and scores remain intact.
    entry = {'verdict':verdict, 'note':note.strip(), 'created':datetime.now(timezone.utc).isoformat(),
             'source':'operator_input'}
    result.setdefault('human_review_history', []).append(entry)
    result['human_review'] = entry
    store.save(result)
    return result


def export_inspection_html(result, destination):
    path = Path(destination)
    source = Path(result['artifact_dir'])/'input.png'
    image = base64.b64encode(source.read_bytes()).decode('ascii')
    human = result.get('human_review')
    human_text = ('담당자 입력: '+{'normal':'정상으로 확인','defect':'결함으로 확인','pending':'추가 확인 유지'}[human['verdict']]
                  +'\n메모: '+human['note']) if human else '담당자 확인 기록 없음'
    rows = ''.join(f"<tr><td>모델 {i+1}</td><td>{m['processed_score']:.3f}</td><td>{m['threshold']:.3f}</td><td>{abs(m['processed_score']-m['threshold']):.3f}</td></tr>"
                   for i,m in enumerate(result.get('models', [])))
    text = f'''<!doctype html><html lang="ko"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>MetalScope 검사 결과</title><style>body{{font:16px/1.6 "Malgun Gothic",sans-serif;max-width:1040px;margin:auto;padding:30px;color:#17283c}} img{{width:100%;max-height:250px;object-fit:contain}} pre{{white-space:pre-wrap;font:inherit;background:#f3f6fa;padding:18px}}table{{width:100%;border-collapse:collapse}}td,th{{padding:8px;border:1px solid #dce4ed}} h1{{color:#087f83}}</style>
<h1>MetalScope 검사 결과</h1><p>{escape(result['filename'])} · {escape(result['id'])}</p>
<p>모델: {escape(result.get('model_version','이전 버전'))}</p><img src="data:image/png;base64,{image}" alt="검사 입력">
<h2>측정과 규칙에 따른 근거</h2><pre>{escape(evidence_text(result))}</pre>
<h2>모델별 점수</h2><p>결함 점수는 정답 확률이 아닙니다.</p>
<table><tr><th>모델</th><th>결함 점수</th><th>판정 문턱</th><th>문턱과 거리</th></tr>{rows}</table>
<h2>담당자 확인</h2><pre>{escape(human_text)}</pre><p>담당자 입력은 AI의 예측과 구분해 저장합니다. 단일 입력에서 정확도를 계산하지 않습니다.</p></html>'''
    path.write_text(text, encoding='utf-8')
    return path
