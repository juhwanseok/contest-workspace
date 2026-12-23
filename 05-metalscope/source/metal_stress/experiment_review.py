"""V2 processing harm/review validation. Select on dev, calibrate on 300 NEW sources,
evaluate once on 600 NEW sources with 8 known + 3 unseen corruptions.
"""
import copy,csv,hashlib,io,json,time
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
import numpy as np
from PIL import Image,ImageFilter
import torch
from torch import nn
from torchvision.models import resnet18
from sklearn.ensemble import RandomForestClassifier
from pilot_agent import ROOT,DATA,DEVICE,resized,probs
from processing_core import METHODS,FEATURES,choose,process,features
from benchmark_processing import corrupt,CONDITIONS
from risk_core import RISK_FEATURES,risk_features,risk_score

OUT=ROOT/'review_experiment'; OUT.mkdir(exist_ok=True)
NOVEL=['unseen_dark_0.35','unseen_blur_1.5','unseen_jpeg_20']
def save(name,value):(OUT/name).write_text(json.dumps(value,indent=2),encoding='utf-8')
def distortion(a,condition,i):
    if condition=='unseen_dark_0.35':return np.clip(a.astype(float)*.35,0,255).astype(np.uint8)
    if condition=='unseen_blur_1.5':return np.array(Image.fromarray(a).filter(ImageFilter.GaussianBlur(1.5)))
    if condition=='unseen_jpeg_20':
        b=io.BytesIO(); Image.fromarray(a).save(b,format='JPEG',quality=20); b.seek(0)
        with Image.open(b) as im:return np.array(im.convert('L'))
    return corrupt(a,condition,i)

def prepare():
    prev=json.loads((ROOT/'agent_pilot/manifest.json').read_text())['records']+json.loads((ROOT/'agent_pilot/confirmation.json').read_text())['records']+json.loads((ROOT/'software_pilot/manifest.json').read_text())['records']
    used={r['image'] for r in prev}; hashes={r['pixel_sha256'] for r in prev}; pos=set()
    with (DATA/'train.csv').open(newline='',encoding='utf-8-sig') as f:
        for r in csv.DictReader(f):
            if r['EncodedPixels'].strip():pos.add(r['ImageId'])
    rng=np.random.default_rng(20261002); rows=[]; images=[]
    for label in [0,1]:
        files=[p for p in sorted((DATA/'train_images').glob('*.jpg')) if p.name not in used and int(p.name in pos)==label]; rng.shuffle(files); count=0
        for p in files:
            with Image.open(p) as im:a=np.array(im.convert('L'))
            h=hashlib.sha256(a.tobytes()).hexdigest()
            if h in hashes:continue
            hashes.add(h); rows.append({'image':p.name,'pixel_sha256':h,'label':label,'split':'cal' if count<150 else 'test'}); images.append(a); count+=1
            if count==450:break
        assert count==450
    save('manifest.json',{'records':rows});return rows,images

def majority(p,thresholds):return (p>=thresholds[:,None]).sum(axis=0)>=2

def main():
    begin=time.time(); old=json.loads((ROOT/'software_pilot/policy.json').read_text()); past=np.load(ROOT/'software_pilot/predictions.npz')
    protocol=json.loads((ROOT/'software_pilot/protocol.json').read_text()); thresholds=np.array(protocol['thresholds']); y=past['dev_truth']
    ff=past['dev_features']; pp=past['dev_probs']; policies=[]; sweep=[]
    # Select conservative processing strength only from previous development sources.
    for margin in [.02,.05,.10,.15]:
        policy=copy.deepcopy(old);policy['minimum_expected_gain']=margin; actions=[]
        for condition_f in ff:
            aa=[]
            for f in condition_f:
                node=0
                while policy['nodes'][node]['left']!=-1:
                    t=policy['nodes'][node];node=t['left'] if f[t['feature']]<=t['threshold'] else t['right']
                reward=policy['nodes'][node]['rewards'];j=int(np.argmax(reward));aa.append(j if reward[j]-reward[0]>=margin else 0)
            actions.append(aa)
        actions=np.array(actions); pred=np.array([majority(np.stack([pp[c,actions[c],m,np.arange(len(y))] for m in range(3)]),thresholds) for c in range(8)])
        raw=np.array([majority(pp[c,0],thresholds) for c in range(8)]); correct=pred==y; harm=(raw==y)&(pred!=y)
        score=float(correct.mean()-.5*harm.mean()); clean_drop=float((raw[0]==y).mean()-correct[0].mean())
        sweep.append({'margin':margin,'accuracy':float(correct.mean()),'harm_fraction':float(harm.mean()),'clean_drop':clean_drop,'objective':score})
        policies.append((score if clean_drop<=.005 else -1,policy,actions))
    selected_index=max(range(len(policies)),key=lambda i:policies[i][0]); _,policy,dev_actions=policies[selected_index]
    rejected=False
    if sweep[selected_index]['accuracy']<sweep[0]['accuracy']-.005:
        rejected=True;_,policy,dev_actions=policies[0]
    save('processing_selection.json',{'sweep':sweep,'selected_margin':policy['minimum_expected_gain'],'conservative_candidate_rejected':rejected,
      'rule':'maximize accuracy - 0.5*harm; clean drop <=0.5pp; reject change if dev total accuracy drops >0.5pp and retain existing policy',
      'amendment':'Conservative candidate was rejected using development metrics only before test evaluation. Initial run stopped during calibration; test predictions not inspected.'})
    save('processing_policy_candidate.json',policy)
    devrows=json.loads((ROOT/'software_pilot/manifest.json').read_text())['records']; devrows=[(i,r) for i,r in enumerate(devrows) if r['split']=='dev']; vectors=[]; wrong=[]
    devimages=[]
    for _,row in devrows:
        with Image.open(DATA/'train_images'/row['image']) as im:devimages.append(np.array(im.convert('L')))
    for ci,condition in enumerate(CONDITIONS):
        for j,(original_i,row) in enumerate(devrows):
            a=devimages[j]
            observed=corrupt(a,condition,original_i); method=METHODS[dev_actions[ci,j]]; transformed=process(observed,method)
            before=dict(zip(FEATURES,ff[ci,j]));after=dict(zip(FEATURES,features(transformed)))
            scores=[{'input_score':float(pp[ci,0,m,j]),'processed_score':float(pp[ci,dev_actions[ci,j],m,j]),'processed_prediction':int(pp[ci,dev_actions[ci,j],m,j]>=thresholds[m])} for m in range(3)]
            vectors.append(risk_features(before,after,scores,method));wrong.append(int(sum(s['processed_prediction'] for s in scores)>=2)!=row['label'])
        print('risk fit features',condition,flush=True)
    rf=RandomForestClassifier(n_estimators=120,max_depth=6,min_samples_leaf=25,max_features=.8,random_state=42,n_jobs=6)
    rf.fit(vectors,wrong); trees=[]
    for estimator in rf.estimators_:
        t=estimator.tree_; values=t.value[:,0,:]; risk=values[:,1]/np.maximum(values.sum(axis=1),1e-10)
        trees.append({'left':t.children_left.tolist(),'right':t.children_right.tolist(),'feature':t.feature.tolist(),'threshold':t.threshold.tolist(),'risk':risk.tolist()})
    config={'version':'review-v2','features':RISK_FEATURES,'trees':trees,'processing_margin':policy['minimum_expected_gain'],
      'score_meaning':'Uncalibrated model error risk score; not a correctness probability','calibration_target':'maximize auto coverage with observed auto error <=5%, auto defect misses/all defects <=2%; minimum coverage 30%'}
    for vector in np.array(vectors)[::43]:assert abs(risk_score(vector,config)-rf.predict_proba(vector[None])[0,1])<1e-7
    save('risk_candidate.json',config);rows,images=prepare(); models=[]
    for seed in [42,43,44]:
        m=resnet18(weights=None);m.fc=nn.Linear(m.fc.in_features,2);m.load_state_dict(torch.load(ROOT/f'agent_pilot/model_seed{seed}.pth',map_location='cpu',weights_only=True));models.append(m.to(DEVICE).eval())
    limits=json.loads((ROOT/'agent_pilot/protocol.json').read_text())['quality_thresholds']
    results={'selected_margin':policy['minimum_expected_gain'],'calibration':None,'test':[]}; arrays={}; risk_threshold=None
    save('protocol.json',{'new_cal_sources':300,'new_test_sources':600,'known_conditions':CONDITIONS,'novel_conditions':NOVEL,
      'processing_sweep':sweep,'risk_training_sources':300,'calibration_constraints':config['calibration_target'],
      'test_before_deployment':'Candidate must not increase escaped total errors or escaped defects vs old rules on aggregate known or novel, and must improve coverage at least 2pp or reduce escaped errors at least 0.5pp. Processing accuracy must not drop >0.5pp.'})
    for split in ['cal','test']:
        ids=[i for i,r in enumerate(rows) if r['split']==split]; truth=np.array([rows[i]['label'] for i in ids]); conditions=CONDITIONS if split=='cal' else CONDITIONS+NOVEL; records=[]
        for condition in conditions:
            observed=[distortion(images[i],condition,i+60000) for i in ids]
            methods=[choose(a,policy)[0] for a in observed];oldmethods=[choose(a,old)[0] for a in observed]
            transformed=[process(a,m) for a,m in zip(observed,methods)]
            rawprobs=np.array([probs(m,[resized(a) for a in observed],truth) for m in models]); newprobs=np.array([probs(m,[resized(a) for a in transformed],truth) for m in models])
            if methods==oldmethods:oldprobs=newprobs.copy()
            else:
                oldtransformed=[process(a,m) for a,m in zip(observed,oldmethods)]
                oldprobs=np.array([probs(m,[resized(a) for a in oldtransformed],truth) for m in models])
            beforef=np.array([features(a) for a in observed]);afterf=np.array([features(a) for a in transformed]);oldafter=np.array([features(process(a,m)) for a,m in zip(observed,oldmethods)])
            vectors=[]
            for j in range(len(truth)):
                scores=[{'input_score':rawprobs[m,j],'processed_score':newprobs[m,j],'processed_prediction':int(newprobs[m,j]>=thresholds[m])} for m in range(3)]
                vectors.append(risk_features(dict(zip(FEATURES,beforef[j])),dict(zip(FEATURES,afterf[j])),scores,methods[j]))
            risks=rf.predict_proba(vectors)[:,1]
            rawvotes=rawprobs>=thresholds[:,None];oldvotes=oldprobs>=thresholds[:,None]
            oldhold=(rawvotes!=oldvotes).any(axis=0)|(oldvotes.min(axis=0)!=oldvotes.max(axis=0))|(beforef[:,6]<limits[1])|(oldafter[:,0]<limits[0])
            force=(beforef[:,1]<1)|(afterf[:,0]<limits[0])
            records.append({'condition':condition,'truth':truth,'raw_pred':majority(rawprobs,thresholds),'old_pred':majority(oldprobs,thresholds),'pred':majority(newprobs,thresholds),'oldhold':oldhold,'force':force,'risk':risks})
            for key,val in records[-1].items():
                if key!='condition':arrays[f'{split}_{condition}_{key}']=val
            print(split,condition,'inference completed',flush=True)
        if split=='cal':
            rr=np.concatenate([x['risk'] for x in records]);tt=np.tile(truth,len(conditions));pred=np.concatenate([x['pred'] for x in records]);force=np.concatenate([x['force'] for x in records]); candidates=[]
            for threshold in np.linspace(.005,.995,199):
                auto=(rr<=threshold)&~force;coverage=float(auto.mean()); error=float((pred[auto]!=tt[auto]).mean()) if auto.any() else 1
                misses=float(((tt==1)&~pred&auto).sum()/max((tt==1).sum(),1))
                candidates.append({'threshold':float(threshold),'coverage':coverage,'auto_error':error,'miss_rate':misses})
            feasible=[c for c in candidates if c['coverage']>=.3 and c['auto_error']<=.05 and c['miss_rate']<=.02]
            chosen=max(feasible,key=lambda c:c['coverage']) if feasible else None
            risk_threshold=chosen['threshold'] if chosen else .005; config['threshold']=risk_threshold;config['calibration_feasible']=bool(chosen)
            save('risk_candidate.json',config);save('calibration.json',{'chosen':chosen,'sweep':candidates});results['calibration']=chosen
            print('CALIBRATED',chosen,flush=True)
        for record in records:
            t=record['truth']; riskhold=(record['risk']>risk_threshold)|record['force'];row={'condition':record['condition'],'split':split,'unfiltered_old_accuracy':float((record['old_pred']==t).mean()),'unfiltered_new_accuracy':float((record['pred']==t).mean())}
            for name,hold,pred in [('old',record['oldhold'],record['old_pred']),('candidate',riskhold,record['pred'])]:
                auto=~hold;wrong=(pred!=t)&auto;miss=(t==1)&~pred&auto
                row[name]={'coverage':float(auto.mean()),'auto_accuracy':float((pred[auto]==t[auto]).mean()) if auto.any() else None,'escaped_error_rate':float(wrong.mean()),'escaped_defect_rate':float(miss.sum()/max((t==1).sum(),1)),'held':int(hold.sum()),'wrong_passed':int(wrong.sum()),'defects_passed_as_normal':int(miss.sum())}
            if split=='test':results['test'].append(row)
        save('metrics.json',results);np.savez_compressed(OUT/'predictions.npz',**arrays)
    results['elapsed_seconds']=time.time()-begin;save('metrics.json',results);print('DONE',results['elapsed_seconds'],flush=True)

if __name__=='__main__':main()
