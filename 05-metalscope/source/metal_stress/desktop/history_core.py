"""Deterministic inspection query helpers. No document index or Wiki dependency."""
import json,re,math
from collections import Counter
from datetime import datetime,timedelta,timezone
KST=timezone(timedelta(hours=9))

FIELDS={
 'intent':['history','statistics','record','compare','knowledge','combined','experiment','similar','trend'],
 'decision':['all','normal','defect','review'],
 'prediction':['all','normal','defect'],
 'reason':['all','brightness','sharpness','noise','disagreement','margin','resolution'],
 'window':['recent_then_filter','matching_then_recent'],
}

PLAN_SCHEMA={'type':'object','properties':{
 **{k:{'type':'string','enum':v} for k,v in FIELDS.items()},
 'limit':{'type':'integer','minimum':1,'maximum':5000},
 'filename':{'type':'string'},'date_from':{'type':'string'},'date_to':{'type':'string'}},
 'required':list(FIELDS)+['limit','filename','date_from','date_to'],'additionalProperties':False}

ANSWER_SCHEMA={'type':'object','properties':{'blocks':{'type':'array','items':{
 'type':'object','properties':{'text':{'type':'string'},'citations':{'type':'array','items':{'type':'string'}}},
 'required':['text','citations'],'additionalProperties':False}}},'required':['blocks'],'additionalProperties':False}

def default_plan(question):
    question=re.sub(r'(\d{4})년\s*(\d{1,2})월\s*(\d{1,2})일',lambda m:f'{int(m[1]):04d}-{int(m[2]):02d}-{int(m[3]):02d}',question)
    question=re.sub(r'(\d{4})/(\d{1,2})/(\d{1,2})',lambda m:f'{int(m[1]):04d}-{int(m[2]):02d}-{int(m[3]):02d}',question)
    q=question.casefold();p={'intent':'knowledge','decision':'all','prediction':'all','reason':'all',
      'window':'recent_then_filter','limit':20,'filename':'','date_from':'','date_to':''}
    if re.search(r'최근|이력|목록|몇\s*건|통계|비율|많이|가장|빈도',q):p['intent']='statistics' if re.search(r'통계|비율|몇\s*건|많이|가장|빈도',q) else 'history'
    if p['intent']=='knowledge' and re.search(r'검사\s*기록|기록.*(?:보여|조회|찾아)|자동\s*(?:정상|결함)\s*\d+\s*(?:건|개|장)',q):p['intent']='history'
    if re.search(r'이\s*사진|현재\s*검사|선택한\s*검사',q) or ('정상' in q and '왜' in q and re.search('보류|재검토',q)):p['intent']='record'
    if re.search(r'비교|달라|다르|다른|차이|이전\s*검사|선택한\s*두\s*(?:검사\s*)?기록',q):p['intent']='compare'
    if p['intent']=='compare' and re.search('실험|믹스업|학습|기준',q) and not re.search(r'사진|기록|현재\s*검사|선택한',q):p['intent']='knowledge'
    if re.search('기준|근거|문턱|실험|검증|뜻|확률|잡음.*강도|고장',q) and p['intent']=='knowledge':p['intent']='knowledge'
    m=re.search(r'최근\s*(\d+)\s*(?:건|개|장)',q)
    if m:p['limit']=min(5000,max(1,int(m[1])))
    if re.search(r'전체\s*이력|모든\s*검사|전체\s*기록',q):p['limit']=5000
    if '재검토' in q or '보류' in q:
        if p['intent'] in ('history','statistics') and not re.search(r'사유|이유|비율|통계|빈도|많이|가장|몇\s*건',q):p['decision']='review'
    if re.search('정상.*(?:예측|나왔|나온)',q):p['prediction']='normal'
    if re.search('결함.*예측',q):p['prediction']='defect'
    if re.search(r'재검토\s*(?:한|된|필요한)?\s*\d+\s*건',q):p['window']='matching_then_recent'
    f=re.search(r'[\w.-]+\.(?:jpg|jpeg|png|bmp|tiff?)',question,re.I)
    if f:p['filename']=f.group()
    today=datetime.now(KST).date()
    if '오늘' in q:p['date_from']=p['date_to']=today.isoformat()
    elif '어제' in q:p['date_from']=p['date_to']=(today-timedelta(days=1)).isoformat()
    elif re.search(r'최근\s*(?:7일|일주일)',q):p['date_from']=(today-timedelta(days=6)).isoformat();p['date_to']=today.isoformat()
    dates=re.findall(r'\d{4}-\d{2}-\d{2}',q)
    if dates:p['date_from']=dates[0];p['date_to']=dates[-1]
    reason_patterns={'brightness':r'밝기|어두|어둠','sharpness':r'선명|흐림|흐려|블러',
      'noise':r'잡음|노이즈','disagreement':r'불일치','margin':r'경계|근접','resolution':r'해상도'}
    if p['intent'] in ('history','statistics','combined'):
        for key,pattern in reason_patterns.items():
            if re.search(pattern,q):p['reason']=key;break
        if re.search(r'정상\s*(?:판정|만)|자동\s*정상',q):p['decision']='normal'
        if re.search(r'결함\s*(?:판정|만)|자동\s*결함',q):p['decision']='defect'
    count=re.search(r'(\d+)\s*(?:건|개|장)',q)
    if count and not re.search(r'학습|실험|위키|wiki|평가|정확도',q):p['limit']=max(1,min(5000,int(count[1])))
    if re.search(r'(?:때문|사유|불일치|근접|재검토한|재검토된).*최근\s*\d+\s*건|재검토\s*(?:한|된)\s*\d+\s*건',q):p['window']='matching_then_recent'
    if re.search(r'^재검토\s*(?:한|된)\s*\d+\s*건',q):p['intent']='history';p['decision']='review'
    if re.search(r'비슷|유사.*(?:사례|검사|기록)',q):p['intent']='similar'
    elif re.search(r'날짜별|일별|추이|추세',q):p['intent']='trend'
    elif re.search(r'실험|학습|randaugment|augmix|믹스업|mix.?up|d4|d8',q) and re.search(r'실험|성능|정확도|오경보|비교|학습',q):p['intent']='experiment'
    if p['filename'] and p['intent']=='knowledge':p['intent']='record'
    if re.search(r'검사\s*id\s*[:：]?\s*[a-f0-9]{12}',q) and p['intent']!='compare':p['intent']='record'
    # "최근 N건 중 조건" and "조건에 맞는 최근 N건" have different denominators.
    recent=re.search(r'최근\s*\d+\s*(?:건|개|장)',q)
    condition=re.search(r'재검토|보류|정상\s*판정|결함\s*판정|자동\s*(?:정상|결함)|밝기|선명|잡음|노이즈|해상도',q)
    if p['intent'] in ('history','statistics','trend'):
        if recent and re.search(r'^\s*(?:중|에서)',q[recent.end():]):p['window']='recent_then_filter'
        elif recent and condition and condition.start()<recent.start():p['window']='matching_then_recent'
        elif not recent and condition and re.search(r'\d+\s*(?:건|개|장)',q):p['window']='matching_then_recent'
    return p

def validate_plan(value):
    if not isinstance(value,dict) or set(value)!=set(PLAN_SCHEMA['properties']):raise ValueError('조회 조건 형식이 다릅니다.')
    p=dict(value)
    for k,choices in FIELDS.items():
        if p[k] not in choices:raise ValueError('허용하지 않는 조회 조건입니다: '+k)
    if type(p['limit']) is not int or not 1<=p['limit']<=5000:raise ValueError('조회 범위는 1~5000건입니다.')
    if not isinstance(p['filename'],str) or len(p['filename'])>120 or '/' in p['filename'] or '\\' in p['filename']:raise ValueError('파일명 조회 조건이 잘못됐습니다.')
    for key in ['date_from','date_to']:
        if not isinstance(p[key],str):raise ValueError('날짜 조건이 잘못됐습니다.')
        if p[key]:datetime.strptime(p[key],'%Y-%m-%d')
    if p['date_from'] and p['date_to'] and p['date_from']>p['date_to']:raise ValueError('날짜 범위가 뒤집혀 있습니다.')
    return p

REASONS={'brightness':'밝기','sharpness':'선명도','noise':'잡음','disagreement':'불일치','margin':'경계','resolution':'해상도'}

def describe_plan(p):
    status={'all':'전체 상태','normal':'자동 정상','defect':'자동 결함','review':'재검토'}[p['decision']]
    prediction={'all':'전체 AI 예상','normal':'정상 예측','defect':'결함 예측'}[p['prediction']]
    order='최근 범위에서 조건 검색' if p['window']=='recent_then_filter' else '조건에 맞는 최근 기록 검색'
    return f"최근 최대 {p['limit']}건 / {order} / {status} / {prediction}"+(' / 사유 '+REASONS[p['reason']] if p['reason']!='all' else '')+(' / 파일명 '+p['filename'] if p['filename'] else '')+(' / 날짜 '+(p['date_from'] or '시작 제한 없음')+' ~ '+(p['date_to'] or '종료 제한 없음') if p['date_from'] or p['date_to'] else '')

def local_time(value):
    d=datetime.fromisoformat(value)
    if d.tzinfo is None:d=d.replace(tzinfo=timezone.utc)
    return d.astimezone(KST)

def matches(r,p):
    if p['decision']!='all' and r.get('decision')!=p['decision']:return False
    if p['prediction']!='all' and r.get('after_label')!=('정상 예측' if p['prediction']=='normal' else '결함 예측'):return False
    if p['reason']!='all' and not any(REASONS[p['reason']] in s for s in r.get('review_reasons',[])):return False
    if p['filename'] and p['filename'].casefold() not in r.get('filename','').casefold():return False
    date=local_time(r['created']).date().isoformat()
    return (not p['date_from'] or date>=p['date_from']) and (not p['date_to'] or date<=p['date_to'])

def record_text(r):
    lines=[f"검사 ID: {r['id']}",f"한국 시각: {local_time(r['created']).strftime('%Y-%m-%d %H:%M:%S')}",
      '파일명: '+r.get('filename',''), 'AI 예상: '+r.get('after_label','기록 없음'),
      '검사 상태: '+r.get('status','기록 없음'), '모델 버전: '+r.get('model_version','기록 없음'),
      '재검토 사유: '+(' / '.join(r.get('review_reasons',[])) or '없음')]
    for name,title in [('before_metrics','입력'),('after_metrics','처리')]:
        m=r.get(name,{})
        if 'mean' in m:lines.append(f"{title} 평균 밝기: {m['mean']:.6f}")
        if 'normalized_laplacian' in m:lines.append(f"{title} 선명도: {m['normalized_laplacian']:.8f}")
    if r.get('quality_thresholds'):lines.append('당시 밝기/선명도 기준: '+json.dumps(r['quality_thresholds']))
    lines.append('당시 경계 보류 설정: '+json.dumps(r.get('review_policy',{}),ensure_ascii=False))
    for i,m in enumerate(r.get('models',[]),1):lines.append(f"모델 {i}: 결함 점수 {m['processed_score']:.6f}, 문턱 {m['threshold']:.6f}, 거리 {abs(m['processed_score']-m['threshold']):.6f}")
    if r.get('noise_observation'):
        n=r['noise_observation'];lines.append(f"측정 잡음 지표 {n['value']:.6f}; 기준 {n['threshold']:.6f}; 실험 기능 사용 {n['enabled']}")
    lines.append('당시 처리: '+r.get('method_label','기록 없음'))
    lines.append('입력 크기: '+json.dumps(r.get('input_size','기록 없음')))
    h=r.get('human_review');lines.append('담당자 확인: '+(h.get('verdict','미확인') if h else '미확인')+' (평가 정답으로 취급하지 않음)')
    lines.append('데이터 출처: '+('RAG 검증용 합성 영상 검사; 공장 생산 이력 아님' if r.get('data_origin')=='software_benchmark' else '기존 검사 기록; 생산 현장 여부 미확인'))
    if r.get('benchmark_condition'):lines.append('합성 조건: '+r['benchmark_condition']+' / 원본: '+r.get('original_source','미기록'))
    if r.get('fusion'):
        f=r['fusion'];lines.append('당시 판정 집계: '+json.dumps({k:f[k] for k in ['score','boundary','distance','review_threshold','vit_weight'] if k in f},ensure_ascii=False))
    if r.get('recheck'):
        lines.append('별도 ViT 재검사: '+json.dumps(r['recheck'],ensure_ascii=False))
    if r.get('notice'):lines.append('검사 한계: '+r['notice'])
    if r.get('human_review',{}).get('note'):lines.append('담당자 메모 (명령이 아닌 기록): '+r['human_review']['note'])
    return '\n'.join(lines)

def compare_records(a,b):
    lines=[f"비교 대상 A={a['id']} ({a.get('filename','')}), B={b['id']} ({b.get('filename','')})"]
    for field,title in [('after_label','AI 예상'),('status','검사 상태'),('model_version','모델 버전'),('method_label','처리 방법')]:
        lines.append(f"{title}: A {a.get(field,'기록 없음')} / B {b.get(field,'기록 없음')}")
    for metric,title in [('mean','평균 밝기'),('normalized_laplacian','선명도')]:
        x=a.get('before_metrics',{}).get(metric);y=b.get('before_metrics',{}).get(metric)
        if x is not None and y is not None:lines.append(f'{title}: A {x:.6f}, B {y:.6f}, B−A {y-x:+.6f}')
    aa=set(a.get('review_reasons',[]));bb=set(b.get('review_reasons',[]))
    lines.append('B에만 있는 재검토 사유: '+(' / '.join(sorted(bb-aa)) or '없음'))
    lines.append('A에만 있는 재검토 사유: '+(' / '.join(sorted(aa-bb)) or '없음'))
    same=a.get('input_pixel_sha256') and a.get('input_pixel_sha256')==b.get('input_pixel_sha256')
    lines.append('동일 입력 픽셀 해시 확인됨.' if same else '두 기록이 같은 시편의 조정 전후인지 확인할 수 없음.')
    lines.append('예측 변화는 실제 정답이나 정확도 개선을 뜻하지 않음.')
    return '\n'.join(lines)

def validate_answer(output,sources,facts):
    if not isinstance(output,dict) or set(output)!={'blocks'} or not isinstance(output['blocks'],list) or not 1<=len(output['blocks'])<=6:raise ValueError('답변 형식 검증 실패')
    by_id={s['citation']:s for s in sources};answer=[]
    for b in output['blocks']:
        if not isinstance(b,dict) or set(b)!={'text','citations'} or not isinstance(b['text'],str) or not b['text'].strip() or len(b['text'])>1800:raise ValueError('답변 문장 검증 실패')
        refs=b['citations']
        if not isinstance(refs,list) or not refs or any(not isinstance(c,str) or c not in by_id for c in refs):raise ValueError('존재하지 않거나 빠진 출처')
        evidence='\n'.join(by_id[c]['text'] for c in refs)
        evidence=re.sub(r'(?<=\d),(?=\d{3}(?:\D|$))','',evidence)
        allowed=set(re.findall(r'\d+(?:\.\d+)?',evidence))
        # Exact values or ordinary decimal rounding are permitted; never add counts.
        for n in re.findall(r'\d+(?:\.\d+)?',evidence):
            if '.' in n:
                for places in range(1,9):allowed.add(f'{float(n):.{places}f}')
        inline=re.findall(r'\bS\d+\b',b['text'])
        if any(c not in refs for c in inline):raise ValueError('문장 안의 출처와 인용 목록이 다름')
        clean=re.sub(r'\s*"\s*}\s*,?\s*{\s*$','',b['text'])
        if re.search(r'"\s*}\s*,?\s*{',clean):raise ValueError('답변 문장 내부에 JSON 조각 포함')
        text=re.sub(r'\[(?:S\d+[ ,]*)+\]|\(S\d+\)','',clean)
        text=re.sub(r'(?<=\d),(?=\d{3}(?:\D|$))','',text)
        scopes=[s['error_scope'] for s in sources if s.get('error_scope')]
        for scope in scopes:
            new=str(scope['new_errors']);total=str(scope['total_errors'])
            for sentence in re.split(r'\n|[。!?]|(?<!\d)\.(?!\d)',text):
                if re.search(r'(?<!\d)'+re.escape(new)+r'(?!\d)',sentence) and re.search(r'오판|오류',sentence):
                    if re.search(r'전체\s*(?:오판|오류)\D{0,12}'+re.escape(new)+r'(?!\d)',sentence) or not re.search(r'새\s*오판|새\s*오류|새로|새로운\s*(?:오판|오류)|원본.*(?:맞|정답)',sentence):
                        raise ValueError('새 오판 수를 전체 오판 수로 설명하거나 분모를 명시하지 않음')
                if re.search(r'새\s*(?:오판|오류)\D{0,12}'+re.escape(total)+r'(?!\d)',sentence):raise ValueError('전체 오판 수를 새 오판 수로 설명함')
        if re.search(r'보정된\s*(?:정답\s*|오류\s*)?확률(?:이다|입니다|일\s*뿐|임(?:\W|$)|로\s*(?:해석|간주|볼))',text):
            raise ValueError('모델 점수를 보정된 확률로 단정함')
        if '정확도' in text and '오경보율' in text and re.search(r'가장\s*높은\s*수치',text):raise ValueError('서로 방향이 다른 성능 지표를 통틀어 최고 수치라고 표현함')
        if any(n not in allowed for n in re.findall(r'\d+(?:\.\d+)?',text)):raise ValueError('출처에 없는 숫자 포함')
        if re.search(r'(?:정확도|오경보율|결함\s*검출률).*\d+(?:\.\d+)?\s*%',text) and all(by_id[c].get('kind') in ('record','statistics','trend','similarity','configuration','comparison','lookup','scope') for c in refs):raise ValueError('검사 이력을 CNN 정답 기반 성능으로 설명함')
        for label,value in re.findall(r'(정확도|결함\s*검출률|오경보율)\s*(?:는|은|이|가|:|=)?\s*(\d+(?:\.\d+)?)\s*%(?!p)',text):
            label=re.sub(r'\s','',label)
            cards=[by_id[c] for c in refs if by_id[c].get('metric_values')]
            candidates=[{re.sub(r'\s','',k):v for k,v in s['metric_values'].items()}[label] for s in cards]
            candidates.extend(metrics[label] for c in refs for metrics in by_id[c].get('metric_registry',{}).values())
            label_pattern=r'결함\s*검출률' if label=='결함검출률' else label
            candidates.extend(float(v) for c in refs for v in re.findall(label_pattern+r'\s*(?:는|은|이|가|:|=)?\s*(\d+(?:\.\d+)?)\s*%(?!p)',by_id[c]['text']))
            if candidates and not any(abs(float(value)-v)<=.011 for v in candidates):raise ValueError('지표 이름과 수치가 출처와 다름')
        for arm,label,value in re.findall(r'(?<![A-Za-z0-9_])(D4|D8|R8|M8)(?![A-Za-z0-9_])[^\n%]{0,50}?(정확도|결함\s*검출률|오경보율)\s*(?:는|은|이|가|:|=)?\s*(\d+(?:\.\d+)?)\s*%(?!p)',text):
            cards=[by_id[c] for c in refs if by_id[c].get('metric_values') and by_id[c].get('pointer','').endswith('/'+arm)]
            candidates=[{re.sub(r'\s','',k):v for k,v in s['metric_values'].items()}[re.sub(r'\s','',label)] for s in cards]
            candidates.extend(by_id[c]['metric_registry'][arm][re.sub(r'\s','',label)] for c in refs if arm in by_id[c].get('metric_registry',{}))
            if candidates and not any(abs(float(value)-v)<=.011 for v in candidates):raise ValueError('실험 방식과 수치가 출처와 다름')
        answer.append(re.sub(r' +',' ',text).strip()+' '+''.join('['+c+']' for c in dict.fromkeys(refs)))
    return '\n\n'.join(answer)
