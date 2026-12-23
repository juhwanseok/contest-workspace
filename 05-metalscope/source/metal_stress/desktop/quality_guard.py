"""Optional frozen noise-review candidate. It changes routing, not CNN predictions."""
import hashlib
import json
from pathlib import Path
import numpy as np

SELECTION = Path(__file__).resolve().parents[1] / 'noise_guard_experiment_20261005_v1/selection.json'


def noise_observation(image, enabled=False):
    selection_bytes = SELECTION.read_bytes()
    selected = json.loads(selection_bytes)['selected']
    if selected['metric'] != 'haar_global_mad':
        raise ValueError('지원하지 않는 잡음 재검토 기준입니다.')
    threshold = float(selected['threshold'])
    if not np.isfinite(threshold) or threshold <= 0:
        raise ValueError('잡음 재검토 기준이 올바르지 않습니다.')
    # Crop odd edges for measurement only. The original inspection pixels are kept.
    h, w = image.shape
    x = image[:h-h % 2, :w-w % 2].astype(np.float32)
    hh = (x[::2, ::2]-x[1::2, ::2]-x[::2, 1::2]+x[1::2, 1::2])/2.
    value = float(np.median(np.abs(hh-np.median(hh))) / .6744897501960817)
    eligible = tuple(image.shape) == (256, 1600)
    return {
        'metric': 'haar_global_mad', 'value': value, 'threshold': threshold,
        'enabled': bool(enabled), 'eligible': eligible,
        'exceeds_threshold': value > threshold,
        'candidate_review': eligible and value > threshold,
        'source': 'noise_guard_experiment_20261005_v1/selection.json',
        'selection_sha256': hashlib.sha256(selection_bytes).hexdigest(),
        'note': '영상의 잡음 지표입니다. 표면 무늬와 결함도 영향을 주므로 실제 잡음 세기나 기계 고장을 확정하지 않습니다.',
    }


def apply_noise_guard(assessment, observation):
    output = dict(assessment)
    output['review_reasons'] = list(assessment['review_reasons'])
    output['base_decision'] = assessment['decision']
    output['noise_observation'] = observation
    if observation['enabled'] and observation['candidate_review']:
        output['review_reasons'].append('잡음 지표가 추가 재검토 기준을 초과함 (실험 기준)')
        output.update(review_required=True, decision='review', status='검토 필요',
                      recommended_action='자동 판정을 보류하고 입력 영상과 모델별 근거를 확인하세요. 잡음 지표만으로 기계 고장을 판단하지 않습니다.')
    return output
