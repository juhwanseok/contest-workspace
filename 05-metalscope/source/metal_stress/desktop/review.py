"""Deterministic inspection decisions shared by the app and replay validation."""
import math


def assess(scores, before_metrics, after_metrics, shape, quality_limits, policy):
    if len(scores) != 3 or not all(
        math.isfinite(s[k]) and 0 <= s[k] <= 1
        for s in scores for k in ('input_score', 'processed_score', 'threshold')
    ):
        raise ValueError('유효한 검사 모델 3개의 점수가 필요합니다.')
    before_votes = [s['input_score'] >= s['threshold'] for s in scores]
    votes = [s['processed_score'] >= s['threshold'] for s in scores]
    predicted_defect = sum(votes) >= 2
    distance = min(abs(s['processed_score'] - s['threshold']) for s in scores)
    reasons = []
    if before_votes != votes:
        reasons.append('처리 전후 예측 불일치')
    if len(set(votes)) > 1:
        reasons.append('모델 간 예측 불일치')
    if tuple(shape) != (256, 1600):
        reasons.append('검증 해상도 외 입력')
    if before_metrics['normalized_laplacian'] < quality_limits[1]:
        reasons.append('입력 선명도 지표가 검증 기준 미만')
    if after_metrics['mean'] < quality_limits[0]:
        reasons.append('처리 후에도 밝기 지표가 검증 기준 미만')
    margin = policy['normal_margin']
    if not predicted_defect and distance < margin:
        reasons.append('정상 예측 점수가 판정 경계에 가까움')
    review = bool(reasons)
    status = '검토 필요' if review else ('자동 결함 판정' if predicted_defect else '자동 정상 판정')
    action = ('자동 통과를 보류하고 입력 영상과 모델별 근거를 확인하세요.' if review else
              '결함 예측으로 분류했습니다. 결함 위치와 종류는 별도 확인이 필요합니다.' if predicted_defect else
              '현재 검사 기준에서 정상으로 예측했습니다. 실제 양품을 보증하는 결과는 아닙니다.')
    return {'review_required': review, 'review_reasons': reasons, 'status': status,
            'decision': 'review' if review else ('defect' if predicted_defect else 'normal'),
            'recommended_action': action, 'minimum_score_margin': distance,
            'review_policy': dict(policy)}
