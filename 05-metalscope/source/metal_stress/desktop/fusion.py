"""Runtime routing for the frozen six-model CNN/ViT release."""
import numpy as np

SCORE_RANGE_REASON='1차 점수가 2차 검사 범위에 있음'

def assess_fusion(scores, shape, config, profile='5'):
    if config.get('mode')=='cnn_single':
        return assess_single(scores,shape,config,profile)
    cnn_only=config.get('mode')=='cnn_only'
    if len(scores)!=(3 if cnn_only else 6) or profile not in config['review_thresholds']:
        raise ValueError('결합 검사 모델과 재검토 설정을 확인하세요.')
    if not all(np.isfinite(s[k]) and 0<=s[k]<=1 for s in scores for k in ('processed_score','threshold')):
        raise ValueError('유효하지 않은 모델 점수입니다.')
    groups={a:[s['processed_score']-s['threshold'] for s in scores if s['architecture']==a] for a in (['CNN'] if cnn_only else ['CNN','ViT'])}
    if any(len(v)!=3 for v in groups.values()):raise ValueError('CNN과 ViT 모델이 각각 3개 필요합니다.')
    margins={a:float(np.median(v)) for a,v in groups.items()}
    if cnn_only and (config.get('vit_weight')!=0 or any(s['architecture']!='CNN' for s in scores)):
        raise ValueError('CNN 전용 설정에는 CNN 모델만 사용할 수 있습니다.')
    value=margins['CNN'] if cnn_only else (1-config['vit_weight'])*margins['CNN']+config['vit_weight']*margins['ViT']
    boundary=config['offset'];distance=abs(value-boundary);limit=config['review_thresholds'][profile]
    prediction=value>=boundary;reasons=[]
    if distance<limit:reasons.append('CNN 판정 점수가 판정 경계에 가까움' if cnn_only else '결합 판정 점수가 판정 경계에 가까움')
    if tuple(shape)!=(256,1600):reasons.append('검증 해상도 외 입력')
    review=bool(reasons)
    return dict(review_required=review,review_reasons=reasons,
        status='검토 필요' if review else '자동 결함 판정' if prediction else '자동 정상 판정',
        decision='review' if review else 'defect' if prediction else 'normal',
        recommended_action='입력 영상과 결합 점수를 확인하고 담당자 판정을 기록하세요.' if review else '현재 기준의 예측입니다. 필요하면 담당자 확인을 기록하세요.',
        minimum_score_margin=distance,
        review_policy=dict(version='cnn-margin-v1' if cnn_only else 'fusion-margin-v1',profile=profile,margin_threshold=limit,
            calibration_review_budget=int(profile)/100,quality_mode='observation_only'),
        fusion=dict(score=value,boundary=boundary,distance=distance,review_threshold=limit,
            vit_weight=config['vit_weight'],component_margins=margins,
            component_disagreement=False if cnn_only else (margins['CNN']>=config['component_offsets']['CNN'])!=(margins['ViT']>=config['component_offsets']['ViT']),
            predicted_defect=bool(prediction),notice='결합 점수와 문턱의 거리는 정답 확률이나 오류 확률이 아닙니다.'))


def assess_single(scores, shape, config, profile):
    if len(scores)!=1 or scores[0]['architecture']!='CNN':
        raise ValueError('1차 검사에는 CNN 모델 한 개가 필요합니다.')
    score=scores[0]['processed_score']
    if not 0<=score<=1:
        raise ValueError('1차 검사 점수가 올바르지 않습니다.')
    boundary=config['offset']
    limit=config['review_thresholds'][profile]
    distance=abs(score-boundary)
    prediction=score>=boundary
    reasons=[]
    rule=config.get('selective_recheck')
    if rule and rule['bottom']<=score<=rule['top']:
        reasons.append(SCORE_RANGE_REASON)
    elif not rule and distance<limit:
        reasons.append('CNN 판정 점수가 판정 경계에 가까움')
    if tuple(shape)!=(256,1600):
        reasons.append('검증 해상도 외 입력')
    return dict(
        review_required=bool(reasons), review_reasons=reasons,
        status='검토 필요' if reasons else ('자동 결함 판정' if prediction else '자동 정상 판정'),
        decision='review' if reasons else ('defect' if prediction else 'normal'),
        recommended_action='별도 모델 재검사 대상으로 분류했습니다.' if reasons else '1차 판정 결과를 기록했습니다.',
        minimum_score_margin=distance,
        review_policy=dict(version='cnn-single-recheck-v1',profile=profile,margin_threshold=limit),
        fusion=dict(mode='cnn_single',score=score,boundary=boundary,distance=distance,
                    review_threshold=limit,predicted_defect=bool(prediction),
                    **({'recheck_range':[rule['bottom'],rule['top']]} if rule else {}),
                    notice='1차 점수와 거리의 단위는 모델 점수입니다.'),
    )


def apply_recheck(assessment, spec, score=None, error=None, *, rule=None):
    first=assessment['fusion']['predicted_defect']
    recheck={'first_prediction':'defect' if first else 'normal',
             'architecture':spec['architecture'],'seed':spec['seed'],'threshold':spec['threshold']}
    assessment['recheck']=recheck
    if error is not None or score is None or not 0<=score<=1:
        recheck.update(outcome='failed',error=error or '재검사 점수 오류')
        assessment['recommended_action']='재검사를 완료하지 못했습니다. 담당자가 확인하세요.'
        return
    second=score>=spec['threshold']
    recheck.update(score=score,prediction='defect' if second else 'normal')
    if rule:
        apply_selective_recheck(assessment,recheck,rule,score)
        return
    if first!=second:
        recheck['outcome']='disagreement'
        assessment['recommended_action']='1차 판정과 재검사가 다릅니다. 담당자가 확인하세요.'
    elif assessment['review_reasons']!=['CNN 판정 점수가 판정 경계에 가까움']:
        recheck['outcome']='quality_hold'
        assessment['recommended_action']='두 판정이 일치했습니다. 입력 품질 사유는 담당자가 확인하세요.'
    else:
        recheck['outcome']='agreement'
        assessment.update(
            review_required=False, decision='defect' if second else 'normal',
            status='재검사 일치 · 결함' if second else '재검사 일치 · 정상',
            recommended_action='1차 판정과 재검사에서 같은 결과가 나왔습니다.',
        )


def apply_selective_recheck(assessment, recheck, rule, secondary):
    primary=assessment['fusion']['score']
    p,v=np.clip([primary,secondary],1e-6,1-1e-6)
    combined=float(rule['weight']*np.log(p/(1-p))+(1-rule['weight'])*np.log(v/(1-v)))
    low,high=rule['low'],rule['high']
    recheck.update(combined_score=combined,normal_threshold=low,defect_threshold=high)
    if assessment['review_reasons']!=[SCORE_RANGE_REASON]:
        recheck['outcome']='quality_hold'
        assessment['recommended_action']='입력 품질 사유를 담당자가 확인하세요.'
        return
    if low<combined<high:
        recheck['outcome']='selective_hold'
        assessment['recommended_action']='결합 점수가 두 자동 처리 기준 사이입니다. 담당자가 확인하세요.'
        return
    defect=combined>=high
    recheck['outcome']='selective_defect' if defect else 'selective_normal'
    assessment.update(
        review_required=False,decision='defect' if defect else 'normal',
        status='2차 기준 적용 · 결함' if defect else '2차 기준 적용 · 정상',
        recommended_action='CNN·ViT 결합 점수의 2차 처리 기준을 적용했습니다.',
    )
