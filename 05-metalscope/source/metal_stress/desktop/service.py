"""Inspection service, independent from UI and local LLM."""
from pathlib import Path
from datetime import datetime,timezone
import hashlib,json,sqlite3,sys,time,uuid
from contextlib import contextmanager
import numpy as np
from PIL import Image

ROOT=Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path: sys.path.insert(0,str(ROOT))
from processing_core import choose,process,features,FEATURES
from desktop.review import assess
from desktop.quality_guard import noise_observation,apply_noise_guard

NAMES={'identity':'입력 유지','gamma_0.5':'감마 보정 0.5','gamma_0.7':'감마 보정 0.7','percentile':'백분위 대비 정규화',
       'clahe':'국소 대비 개선','bilateral':'양방향 필터','median3':'중간값 필터','unsharp':'선명화'}
LABELS={0:'정상 예측',1:'결함 예측'}
DEFAULT_DATA=ROOT/'desktop_data'

def atomic_text(path,text):
    """Replace one result file without exposing a partially written JSON document."""
    path=Path(path);temporary=path.with_name('.'+path.name+'.'+uuid.uuid4().hex+'.tmp')
    try:
        temporary.write_text(text,encoding='utf-8');temporary.replace(path)
    finally:temporary.unlink(missing_ok=True)

class Store:
    def __init__(self,base=DEFAULT_DATA):
        self.base=Path(base); self.base.mkdir(parents=True,exist_ok=True); self.db=self.base/'history.sqlite3'
        with self.connect() as conn:
            conn.execute('CREATE TABLE IF NOT EXISTS inspections (id TEXT PRIMARY KEY, created TEXT, filename TEXT, result TEXT NOT NULL)')
    @contextmanager
    def connect(self):
        conn=sqlite3.connect(self.db,timeout=15)
        try:
            with conn:yield conn
        finally:conn.close()
    def save(self,result):
        text=json.dumps(result,ensure_ascii=False,indent=2,allow_nan=False)
        path=Path(result['artifact_dir'])/'inspection.json'
        previous=path.read_text(encoding='utf-8') if path.exists() else None
        written=False
        try:
            with self.connect() as conn:
                conn.execute('INSERT OR REPLACE INTO inspections VALUES (?,?,?,?)',(result['id'],result['created'],result['filename'],text))
                atomic_text(path,text);written=True
        except BaseException:
            if written:
                if previous is None:path.unlink(missing_ok=True)
                else:atomic_text(path,previous)
            raise
    def recent(self,limit=100):
        with self.connect() as conn: return [json.loads(r[0]) for r in conn.execute('SELECT result FROM inspections ORDER BY created DESC LIMIT ?',(limit,))]
    def search_inspections(self, query='', status='all', limit=500):
        conditions, values = [], []
        if query.strip():
            conditions.append('(instr(casefold(filename), ?) > 0 OR instr(casefold(id), ?) > 0)')
            values.extend([query.strip().casefold()] * 2)
        if status in {'normal', 'defect', 'review', 'pending'}:
            conditions.append("json_extract(result, '$.decision') = ?")
            values.append('review' if status == 'pending' else status)
            if status == 'pending':
                conditions.append("coalesce(json_extract(result, '$.human_review.verdict'), 'pending') = 'pending'")
        elif status != 'all':
            raise ValueError('지원하지 않는 검사 상태입니다.')
        where = ' WHERE ' + ' AND '.join(conditions) if conditions else ''
        with self.connect() as conn:
            conn.create_function('casefold', 1, str.casefold, deterministic=True)
            total = conn.execute('SELECT count(*) FROM inspections' + where, values).fetchone()[0]
            rows = conn.execute('SELECT result FROM inspections' + where
                                + ' ORDER BY created DESC, id DESC LIMIT ?', [*values, limit]).fetchall()
        return [json.loads(row[0]) for row in rows], total
    def get(self,id):
        with self.connect() as conn: row=conn.execute('SELECT result FROM inspections WHERE id=?',(id,)).fetchone()
        return json.loads(row[0]) if row else None

class Engine:
    def __init__(self,store=None,noise_guard=False,release_path=None):
        self.store=store or Store()
        self.noise_guard_enabled=bool(noise_guard)
        self.release=json.loads((Path(release_path) if release_path else ROOT/'desktop/active_model.json').read_text(encoding='utf-8'))
        self.fusion_config=self.release.get('fusion')
        self.recheck_model=None
        self.review_profile='5'
        self.specs=self.release['models']; self.version=self.release['version']; self.model_label=self.release['label']
        policy_path=self.artifact_path(self.release['policy_path']); self.policy_hash=hashlib.sha256(policy_path.read_bytes()).hexdigest()
        if self.policy_hash!=self.release['policy_sha256']:raise ValueError('검사 정책 파일이 배포 기록과 다릅니다.')
        self.policy=json.loads(policy_path.read_text(encoding='utf-8'))
        self.models=None
        self.quality_limits=self.release['quality_thresholds']
        self.review_policy=self.release['review_policy']
        margin=self.review_policy['normal_margin']
        if not isinstance(margin,(int,float)) or not np.isfinite(margin) or not 0<=margin<=1:
            raise ValueError('검토 보류 기준이 올바르지 않습니다.')
    def artifact_path(self,relative):
        path=(ROOT/relative).resolve()
        if not path.is_relative_to(ROOT.resolve()):raise ValueError('잘못된 모델 파일 경로입니다.')
        return path
    def read(self,path):
        with Image.open(path) as im:
            if im.width*im.height>20_000_000 or min(im.size)<3: raise ValueError('3픽셀 이상, 2천만 픽셀 이하 이미지를 선택하세요.')
            return np.array(im.convert('L'))
    def analyze(self,path):
        a=self.read(path); method,evidence=choose(a,self.policy)
        return {'width':int(a.shape[1]),'height':int(a.shape[0]),'recommended_method':method,'recommended_label':NAMES[method],
          'metrics':evidence['features'],'validated_resolution':a.shape==(256,1600),
          'model_version':self.version,'policy_note':self.release['policy_note'],
          'quality_thresholds':{'mean':self.quality_limits[0],'normalized_laplacian':self.quality_limits[1]},
          'review_policy':self.review_policy,
          'noise_observation':noise_observation(a,self.noise_guard_enabled),
          'note':'측정값만으로 오류 원인이나 개선 성공을 확정할 수 없습니다.'}
    def load_models(self,progress):
        if self.models is not None: return
        progress('검사 모델을 불러오는 중입니다.')
        from pilot_agent import DEVICE
        self.device=DEVICE
        self.models=[self.load_model(spec) for spec in self.specs]

    def load_model(self,spec):
        import torch
        from torch import nn
        from torchvision.models import resnet18
        path=self.artifact_path(spec['path'])
        if hashlib.sha256(path.read_bytes()).hexdigest()!=spec['sha256']:raise ValueError('검사 모델 파일이 배포 기록과 다릅니다.')
        if spec.get('architecture')=='ViT':
            from experiment_vit_tuning import model_for,RECIPES
            model=model_for(RECIPES['R8'])
        else:
            model=resnet18(weights=None); model.fc=nn.Linear(model.fc.in_features,2)
        model.load_state_dict(torch.load(path,map_location='cpu',weights_only=True))
        return model.to(self.device).eval()

    def recheck(self, assessment, image, progress):
        if not assessment['review_required']:
            return
        from pilot_agent import probs
        from desktop.fusion import SCORE_RANGE_REASON, apply_recheck
        spec=self.release['recheck_model']
        rule=self.fusion_config.get('selective_recheck')
        if rule and SCORE_RANGE_REASON not in assessment['review_reasons']:
            return
        progress('검토 대상으로 분류되어 별도 ViT 모델로 재검사합니다.')
        try:
            if self.recheck_model is None:
                self.recheck_model=self.load_model(spec)
            score=float(probs(self.recheck_model,[image],np.zeros(1,dtype=int))[0])
            apply_recheck(assessment,spec,score,rule=rule)
        except (RuntimeError, OSError, ValueError) as exc:
            apply_recheck(assessment,spec,error=str(exc)[:300])
    def inspect(self,path,mode='adaptive',progress=lambda text:None):
        start=time.perf_counter(); path=Path(path).resolve(); a=self.read(path); recommended,evidence=choose(a,self.policy)
        method='identity' if mode=='baseline' else recommended
        processed=process(a,method); self.load_models(progress)
        from pilot_agent import resized,probs
        single=bool(self.fusion_config and self.fusion_config.get('mode')=='cnn_single')
        progress('단일 CNN으로 1차 검사합니다.' if single else '입력 영상과 처리 영상을 각각 검사합니다.')
        original_view=resized(a)
        views=[original_view] if single and method=='identity' else [original_view,resized(processed)]
        scores=[]
        for model,spec in zip(self.models,self.specs):
            p=probs(model,views,np.zeros(len(views),dtype=int))
            scores.append({'seed':spec['seed'],'threshold':spec['threshold'],'input_score':float(p[0]),'processed_score':float(p[-1]),
              'input_prediction':int(p[0]>=spec['threshold']),'processed_prediction':int(p[-1]>=spec['threshold']),
              'architecture':spec.get('architecture','CNN')})
        before=int(sum(s['input_prediction'] for s in scores)>=2); after=int(sum(s['processed_prediction'] for s in scores)>=2)
        after_metrics=dict(zip(FEATURES,map(float,features(processed))))
        if self.fusion_config:
            from desktop.fusion import assess_fusion
            assessment=assess_fusion(scores,a.shape,self.fusion_config,self.review_profile)
            after=before=int(assessment['fusion']['predicted_defect'])
        else:
            assessment=assess(scores,evidence['features'],after_metrics,a.shape,self.quality_limits,self.review_policy)
        assessment=apply_noise_guard(assessment,noise_observation(a,self.noise_guard_enabled))
        if single:
            self.recheck(assessment,views[-1],progress)
        id=uuid.uuid4().hex[:12]; folder=self.store.base/'runs'/id; folder.mkdir(parents=True,exist_ok=False)
        Image.fromarray(a).save(folder/'input.png'); Image.fromarray(processed).save(folder/'processed.png')
        result={'id':id,'created':datetime.now(timezone.utc).isoformat(),'filename':path.name,'source_path':str(path),
          'artifact_dir':str(folder.resolve()),'mode':mode,'method':method,'method_label':NAMES[method],
          'before_label':LABELS[before],'after_label':LABELS[after],'before_metrics':evidence['features'],
          'after_metrics':after_metrics,'models':scores,'quality_thresholds':self.quality_limits,
          'model_version':self.version,'model_label':self.model_label,'training_recipe':self.release['training'],
          'model_artifacts':self.specs,'policy_note':self.release['policy_note'],
          'input_pixel_sha256':hashlib.sha256(a.tobytes()).hexdigest(),
          'input_size':[int(a.shape[1]),int(a.shape[0])],
          **assessment,'elapsed_seconds':time.perf_counter()-start,
          'policy_sha256':self.policy_hash,'llm_status':'not_used','agent_text':'','tool_trace':[],
          'notice':'정답이 없는 실제 입력에서는 정확도 향상 여부를 확정하지 않습니다. 예측 일치도 정답을 보장하지 않습니다.'}
        self.store.save(result); return result

def public_result(result):
    output={k:result[k] for k in ['id','method','method_label','before_label','after_label','before_metrics','after_metrics','status','review_reasons','notice']}
    output.update({k:result.get(k,'이전 버전 기록') for k in ['model_version','model_label','policy_note']})
    for key in ['models','quality_thresholds','review_required','decision','base_decision','noise_observation','recommended_action','minimum_score_margin','review_policy','fusion','recheck']:
        if key in result:output[key]=result[key]
    return output

def inspect_batch(engine,paths,progress=lambda text:None,cancelled=lambda:False):
    completed=[]; errors=[]; last=None
    for i,path in enumerate(paths):
        if cancelled():break
        progress(f'폴더 검사 {i+1}/{len(paths)} · {Path(path).name}')
        try:
            last=engine.inspect(path,'adaptive',progress); completed.append(last['id'])
        except Exception as exc:errors.append({'file':str(path),'error':str(exc)})
    batch={'id':uuid.uuid4().hex[:12],'completed_ids':completed,'errors':errors,'cancelled':cancelled(),'total':len(paths)}
    folder=engine.store.base/'batches'; folder.mkdir(exist_ok=True)
    (folder/f'{batch["id"]}.json').write_text(json.dumps(batch,ensure_ascii=False,indent=2),encoding='utf-8')
    return {'batch':batch,'last':last}
