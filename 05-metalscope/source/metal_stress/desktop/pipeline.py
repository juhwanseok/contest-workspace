"""File/folder inspection pipeline using the same engine and Gemma agent as the UI."""
import argparse
from contextlib import contextmanager
from datetime import datetime, timezone
import hashlib
from html import escape
import json
import os
from pathlib import Path
import time
from urllib.parse import quote
import uuid

from service import Engine, Store, ROOT, DEFAULT_DATA

EXTENSIONS={'.png','.jpg','.jpeg','.bmp','.tif','.tiff'}
INSPECTION_REPORT_MARKER='<meta name="metalscope-report" content="inspection-only">'
STAGES={'input':'입력 확인','quality':'영상 품질 분석','inspection':'결함 검사·보류 판단',
        'agent':'Gemma 설명·도구 호출','export':'결과 저장'}


def now():
    return datetime.now(timezone.utc).isoformat()

def list_models():
    from local_agent import list_models as available_models
    return available_models()

def run_agent(engine, path, model, progress):
    from local_agent import run_agent as explain_inspection
    return explain_inspection(engine, path, model, progress)


def save_json(path, value):
    temp=path.with_suffix(path.suffix+'.tmp')
    temp.write_text(json.dumps(value,ensure_ascii=False,indent=2),encoding='utf-8')
    temp.replace(path)


def local_link(path,base):
    try:return quote(os.path.relpath(path,base).replace('\\','/'))
    except ValueError:return Path(path).resolve().as_uri()


class ObservedEngine:
    """One immutable input per item, with cached tool results and stage logging."""
    def __init__(self,engine,pipeline,item,path):
        self.engine=engine; self.store=engine.store; self.pipeline=pipeline
        self.item=item; self.path=path; self.analysis=None; self.result=None

    def analyze(self,path):
        if self.analysis is None:
            with self.pipeline.stage(self.item,'quality'):
                self.analysis=self.engine.analyze(self.path)
        return self.analysis

    def inspect(self,path,mode='adaptive',progress=lambda s:None):
        self.analyze(path)
        if self.result is None:
            with self.pipeline.stage(self.item,'inspection'):
                self.result=self.engine.inspect(self.path,mode,progress)
        return self.result


class Pipeline:
    def __init__(self,output,model=None,llm='none',store=None,progress=print,on_event=None,cancelled=lambda:False,noise_guard=False,review_profile='5',release_path=None):
        if llm not in {'all','review','none'}:raise ValueError('잘못된 LLM 실행 범위입니다.')
        if llm!='none' and model is None:
            from local_agent import DEFAULT_MODEL
            model=DEFAULT_MODEL
        run_id=datetime.now().strftime('%Y%m%d-%H%M%S')+'-'+uuid.uuid4().hex[:8]
        self.folder=Path(output).resolve()/run_id
        self.folder.mkdir(parents=True,exist_ok=False)
        self.model=model; self.llm=llm; self.store=store; self.progress=progress
        self.on_event=on_event; self.cancelled=cancelled
        self.noise_guard=bool(noise_guard)
        if review_profile not in {'5','10'}:raise ValueError('지원하지 않는 재검토 설정입니다.')
        self.review_profile=review_profile
        self.release_path=release_path
        self.state={'id':run_id,'created':now(),'status':'running','model':model,'llm_scope':llm,
                    'items':[],'preflight':{},'output_dir':str(self.folder),'noise_guard_enabled':self.noise_guard,'review_profile':review_profile}
        self.persist()

    def persist(self):
        save_json(self.folder/'run.json',self.state)

    def event(self,item,stage,status,**extra):
        row={'time':now(),'item':item['index'] if item else None,'stage':stage,'status':status,**extra}
        with (self.folder/'events.jsonl').open('a',encoding='utf-8') as stream:
            stream.write(json.dumps(row,ensure_ascii=False)+'\n')
        self.progress(f"[{item['index']+1 if item else '-'}] {STAGES.get(stage,stage)} · {status}")
        if self.on_event:self.on_event(row)

    @contextmanager
    def stage(self,item,name):
        start=time.perf_counter()
        record={'status':'running','started':now()}; item['stages'][name]=record
        self.event(item,name,'running'); self.persist()
        try:
            yield record
        except BaseException as exc:
            record.update(status='interrupted' if isinstance(exc,KeyboardInterrupt) else 'failed',error=str(exc)); raise
        else:
            if record['status']=='running':record['status']='completed'
        finally:
            record['seconds']=round(time.perf_counter()-start,3)
            self.event(item,name,record['status'],seconds=record['seconds'],error=record.get('error'))
            self.persist()

    def run(self,source,recursive=False):
        source=Path(source).resolve(); self.state['input']=str(source);self.state['recursive']=bool(recursive)
        try:
            if source.is_file():
                paths=[source]
            elif source.is_dir():
                # Exclude run directories, not the entire output parent: the user
                # may legitimately put outputs underneath the input directory.
                runs=[p for p in self.folder.parent.iterdir() if p.is_dir() and (p/'run.json').is_file()]
                storage=Path(self.store.base if self.store else DEFAULT_DATA).resolve()
                if storage!=source and storage.is_relative_to(source):runs.append(storage)
                paths=sorted(p for p in (source.rglob('*') if recursive else source.iterdir())
                             if p.is_file() and p.suffix.lower() in EXTENSIONS
                             and not any(p.resolve().is_relative_to(r.resolve()) for r in runs))
            else:raise ValueError('입력 파일 또는 폴더가 없습니다.')
            if not paths:raise ValueError('검사할 이미지가 없습니다.')
            self.state['items']=[{'index':i,'source':str(p),'filename':p.name,'status':'pending','stages':{}} for i,p in enumerate(paths)]
            self.persist()
            self.event(None,'preflight','running')
            engine=Engine(self.store,release_path=self.release_path) if self.release_path else Engine(self.store)
            engine.noise_guard_enabled=self.noise_guard
            engine.review_profile=self.review_profile
            engine.load_models(self.progress)
            llm_error=None
            if self.llm!='none':
                try:
                    if self.model not in list_models():raise ValueError(f'{self.model} 모델이 Ollama에 설치되어 있지 않습니다.')
                except Exception as exc:llm_error=str(exc)
            self.state['preflight']={'model_version':engine.version,'review_policy':engine.review_policy,
                                     'release':engine.release,'noise_guard_enabled':self.noise_guard,'llm_available':None if self.llm=='none' else not bool(llm_error),
                                     'llm_error':llm_error}
            self.event(None,'preflight','completed_with_warning' if llm_error else 'completed')
            self.persist()
            for item in self.state['items']:
                if self.cancelled():break
                self.run_item(engine,item,llm_error)
            failed=sum(i['status']=='failed' for i in self.state['items'])
            warning=sum(i['status']=='completed_with_warning' for i in self.state['items'])
            pending=any(i['status']=='pending' for i in self.state['items'])
            self.state['status']='cancelled' if pending else (('failed' if failed==len(self.state['items']) else 'partial_failure') if failed else ('completed_with_warnings' if warning else 'completed'))
        except KeyboardInterrupt:
            self.state['status']='interrupted'
            for item in self.state['items']:
                if item['status']=='running':item['status']='interrupted'
        except Exception as exc:
            self.state.update(status='failed',error=str(exc))
            self.event(None,'pipeline','failed',error=str(exc))
        finally:
            self.state['finished']=now(); self.persist(); self.report()
        return self.state

    def run_item(self,engine,item,llm_error):
        item['status']='running'; started=time.perf_counter()
        try:
            with self.stage(item,'input'):
                original=Path(item['source'])
                if original.suffix.lower() not in EXTENSIONS:raise ValueError('지원하지 않는 이미지 형식입니다.')
                # Snapshot prevents a changed input from differing between analysis and inference.
                content=original.read_bytes()
                snapshot=self.folder/'inputs'/f"{item['index']:05d}{original.suffix.lower()}"
                snapshot.parent.mkdir(exist_ok=True); snapshot.write_bytes(content)
                item['input_sha256']=hashlib.sha256(content).hexdigest()
                item['snapshot']=str(snapshot)
                engine.read(snapshot)
            observed=ObservedEngine(engine,self,item,snapshot)
            result=observed.inspect(snapshot,progress=self.progress)
            use_llm=self.llm=='all' or (self.llm=='review' and result['review_required'])
            if use_llm:
                with self.stage(item,'agent') as stage:
                    if llm_error:
                        result.update(llm_status='fallback',llm_model=self.model,llm_error=llm_error,
                                      agent_text='LLM 연결 확인에 실패했습니다. 검사 결과와 보류 근거는 저장했습니다. '+result['notice'])
                    else:result=run_agent(observed,snapshot,self.model,self.progress)
                    if result['llm_status']!='connected':
                        stage.update(status='warning',error=result.get('llm_error','LLM 설명 실패'))
            else:
                item['stages']['agent']={'status':'skipped','reason':'LLM 미사용 설정' if self.llm=='none' else '자동 판정 사례: 검토 대상에만 LLM 사용'}
                if self.llm!='none':self.event(item,'agent','skipped')
            with self.stage(item,'export'):
                result.update(filename=item['filename'],pipeline_id=self.state['id'],
                              pipeline_source_path=item['source'],input_sha256=item['input_sha256'])
                # Keep source_path pointing at the inspected snapshot so history re-runs the same pixels.
                engine.store.save(result)
                item.update(inspection_id=result['id'],result=result,
                            status='completed_with_warning' if result['llm_status']=='fallback' else 'completed')
        except Exception as exc:
            item.update(status='failed',error=str(exc))
            self.event(item,'item','failed',error=str(exc))
        finally:
            item['seconds']=round(time.perf_counter()-started,3); self.persist()

    def report(self):
        show_explanations=self.llm!='none'
        counts={k:0 for k in ['normal','defect','review','failed','pending','interrupted','llm_warnings']}
        cards=[]
        for item in self.state['items']:
            r=item.get('result')
            if not r:
                counts[item['status'] if item['status'] in counts else 'failed']+=1
                cards.append(f"<article><h2>{escape(item['filename'])}</h2><p>{escape(item['status'])}</p><p>{escape(item.get('error','미완료'))}</p></article>")
                continue
            counts[r['decision']]+=1
            if r['llm_status']=='fallback':counts['llm_warnings']+=1
            image=Path(r['artifact_dir'])/'input.png'
            image_link=local_link(image,self.folder)
            result_link=local_link(Path(r['artifact_dir'])/'inspection.json',self.folder)
            reasons=' / '.join(r['review_reasons']) or '현재 보류 기준에 해당하지 않음'
            explanation=(f"<p><b>LLM:</b> {escape(r['llm_status'])}</p><p class='explanation'>"
                         f"{escape(r.get('agent_text') or '설명 없음')}</p>" if show_explanations else '')
            cards.append(f'''<article><h2>{escape(item['filename'])}</h2>
<p class="{escape(r['decision'])}">{escape(r['status'])}</p>
<p><b>AI 예상:</b> {escape(r.get('after_label','기록 없음'))}</p>
<img src="{image_link}" alt="검사 입력"><p><b>근거:</b> {escape(reasons)}</p>
<p><b>다음 조치:</b> {escape(r['recommended_action'])}</p>
{explanation}
<a href="{result_link}">검사 상세 JSON</a></article>''')
        summary={'run_id':self.state['id'],'status':self.state['status'],'counts':counts,
                 'total':len(self.state['items']),'model':self.model,'finished':self.state.get('finished')}
        save_json(self.folder/'summary.json',summary)
        warning_text=f" · LLM 경고 {counts['llm_warnings']}" if show_explanations else ''
        report_marker='' if show_explanations else INSPECTION_REPORT_MARKER
        html=f'''<!doctype html><html lang="ko"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">{report_marker}
<title>MetalScope 실행 결과</title><style>
body{{font:16px/1.6 "Malgun Gothic",sans-serif;background:#f3f6fa;color:#17283c;max-width:1080px;margin:auto;padding:32px}}
article,header{{background:white;padding:24px;border:1px solid #dce4ed;border-radius:12px;margin:18px 0}}
img{{width:100%;max-height:220px;object-fit:contain;background:#eef1f4}}h1,h2{{margin:0 0 12px}}
.normal{{color:#087960}}.defect{{color:#a12c2c}}.review{{color:#956013}}.explanation{{white-space:pre-wrap}}a{{color:#087f83}}</style>
<header><h1>MetalScope · 실행 결과</h1><p>{escape(self.state['id'])} · {escape(self.state['status'])}</p>
<p>입력 → 품질 분석 → 결함 검사·보류 판단 → 기록 저장</p>
<p>자동 정상 {counts['normal']} · 자동 결함 {counts['defect']} · 검토 필요 {counts['review']} · 실패 {counts['failed']}{warning_text}</p>
<p>이 숫자는 처리 결과 집계이며 정확도가 아닙니다. 보류 사례는 미해결 상태입니다.</p>
<p>{escape(self.state.get('error',''))}</p><a href="run.json">전체 실행 기록</a> · <a href="events.jsonl">단계별 로그</a></header>
{''.join(cards)}</html>'''
        (self.folder/'report.html').write_text(html,encoding='utf-8')


def main():
    parser=argparse.ArgumentParser(description='MetalScope 실행 파이프라인 · 기본 LLM Gemma 4')
    parser.add_argument('input',nargs='?',type=Path,default=ROOT/'desktop/demo',help='이미지 또는 폴더 (생략: 예제 4장)')
    parser.add_argument('--output',type=Path,default=ROOT/'pipeline_runs',help='실행별 결과 폴더의 상위 경로')
    parser.add_argument('--store',type=Path,help='검사 저장 경로 (기본: 기존 앱 이력 공유)')
    parser.add_argument('--llm',choices=['all','review','none'],default='none',help='이미지 설명: 전체/검토 대상만/미사용(기본). 이력 질문은 GUI에서 별도 실행')
    parser.add_argument('--model')
    parser.add_argument('--recursive',action='store_true',help='입력 폴더의 하위 폴더 포함')
    parser.add_argument('--noise-guard',action='store_true',help='실험용 추가 잡음 재검토 기준 사용 (기본 미사용)')
    parser.add_argument('--review-profile',choices=['5','10'],default='5',help='보정 자료에서 정한 재검토 설정 (기본 5). 실제 보류율 보장은 아님')
    args=parser.parse_args()
    pipeline=Pipeline(args.output,args.model,args.llm,Store(args.store) if args.store else None,
                      progress=lambda s:print(s,flush=True),noise_guard=args.noise_guard,review_profile=args.review_profile)
    state=pipeline.run(args.input,args.recursive)
    print(f"\n결과: {pipeline.folder/'report.html'}\n상태: {state['status']}",flush=True)
    return 0 if state['status']=='completed' else (2 if state['status']=='completed_with_warnings' else 1)


if __name__=='__main__':raise SystemExit(main())
