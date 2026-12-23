"""Software-only pilot. No pristine reference, label, or corruption ID enters corrections/policy."""
import csv, hashlib, json, time
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
import numpy as np
from PIL import Image, ImageFilter
import torch
from torch import nn
from torchvision.models import resnet18
from sklearn.tree import DecisionTreeRegressor
import cv2
from pilot_agent import ROOT,DATA,DEVICE,resized,probs,metrics
from processing_core import METHODS,FEATURES,features,process,choose

OUT=ROOT/'software_pilot'; OUT.mkdir(exist_ok=True); cv2.setNumThreads(1)
CONDITIONS=['clean','dark_0.5','dark_0.2','contrast_0.3','blur_1','blur_2','noise_15','dark_noise']

def save(name,obj): (OUT/name).write_text(json.dumps(obj,indent=2),encoding='utf-8')

def prepare():
    previous=json.loads((ROOT/'agent_pilot/manifest.json').read_text())['records']+json.loads((ROOT/'agent_pilot/confirmation.json').read_text())['records']
    used={r['image'] for r in previous}; hashes={r['pixel_sha256'] for r in previous}
    pos=set()
    with (DATA/'train.csv').open(newline='',encoding='utf-8-sig') as f:
        for r in csv.DictReader(f):
            if r['EncodedPixels'].strip(): pos.add(r['ImageId'])
    rng=np.random.default_rng(20261001); records=[]; images=[]
    for label in [0,1]:
        pool=[p for p in sorted((DATA/'train_images').glob('*.jpg')) if p.name not in used and int(p.name in pos)==label]; rng.shuffle(pool); n=0
        for p in pool:
            with Image.open(p) as im: a=np.array(im.convert('L'))
            h=hashlib.sha256(a.tobytes()).hexdigest()
            if h in hashes: continue
            hashes.add(h); records.append({'image':p.name,'label':label,'pixel_sha256':h,'split':'dev' if n<150 else 'test'}); images.append(a); n+=1
            if n==300: break
        assert n==300
    save('manifest.json',{'records':records}); return records,images

def corrupt(a,condition,index):
    if condition=='clean': return a.copy()
    if condition.startswith('blur_'): return np.array(Image.fromarray(a).filter(ImageFilter.GaussianBlur(float(condition.split('_')[1]))))
    x=a.astype(np.float32)
    if condition.startswith('dark_') and condition!='dark_noise': x*=float(condition.split('_')[1])
    if condition=='contrast_0.3': x=(x-x.mean())*.3+x.mean()
    if condition in ('noise_15','dark_noise'):
        if condition=='dark_noise': x*=.3
        x+=np.random.default_rng(80000+index).normal(0,15 if condition=='noise_15' else 10,x.shape)
    return np.clip(x,0,255).astype(np.uint8)

def infer_all(models,arrays,labels): return np.array([probs(m,arrays,labels) for m in models])

def main():
    start=time.time(); records,images=prepare()
    original=json.loads((ROOT/'agent_pilot/metrics.json').read_text())['models']; models=[]
    thresholds=np.array([m['threshold'] for m in original])
    for spec in original:
        m=resnet18(weights=None); m.fc=nn.Linear(m.fc.in_features,2)
        m.load_state_dict(torch.load(ROOT/f'agent_pilot/model_seed{spec["seed"]}.pth',map_location='cpu',weights_only=True)); m.to(DEVICE); models.append(m)
    protocol={'methods':METHODS,'features':FEATURES,'conditions':CONDITIONS,'seeds':[m['seed'] for m in original],
      'new_dev_images':300,'new_test_images':300,'balanced_classes':True,'selector':'depth-3 multi-output regression tree; min leaf 80; rewards mean correctness of 3 frozen models minus .005 for processing',
      'minimum_expected_gain':.02,'thresholds':thresholds.tolist(),'no_abstention_in_main_metrics':True,
      'no_reference_access':'process(image, method) and choose(image, policy) have no original, truth, or corruption ID argument',
      'test_locked':'Policy and fixed best method frozen from dev before any test inference; 8 corruption conditions weighted equally.'}
    save('protocol.json',protocol)
    result={'protocol':protocol,'splits':{}}; probabilities={}; selection=None
    for split in ['dev','test']:
        ids=[i for i,r in enumerate(records) if r['split']==split]; y=np.array([records[i]['label'] for i in ids]); all_p=[]; all_f=[]; elapsed={}
        for condition in CONDITIONS:
            observed=[corrupt(images[i],condition,i) for i in ids]
            ff=np.array([features(a) for a in observed]); all_f.append(ff)
            method_p=[]
            for method in METHODS:
                then=time.time()
                with ThreadPoolExecutor(max_workers=6) as pool:
                    xx=list(pool.map(lambda a:resized(process(a,method)),observed))
                elapsed[f'{condition}/{method}']=(time.time()-then)/len(xx)
                pp=infer_all(models,xx,y); method_p.append(pp)
            # condition, method, model, image
            all_p.append(np.array(method_p))
            print(f'{split}: {condition} all {len(METHODS)} methods complete',flush=True)
        pp=np.array(all_p); ff=np.array(all_f); correct=(pp>=thresholds[None,None,:,None])==y[None,None,None,:]
        probabilities[f'{split}_probs']=pp; probabilities[f'{split}_truth']=y; probabilities[f'{split}_features']=ff
        if split=='dev':
            rewards=correct.mean(axis=2).transpose(0,2,1).reshape(-1,len(METHODS)).astype(float)
            rewards[:,1:]-=.005
            tree=DecisionTreeRegressor(max_depth=3,min_samples_leaf=80,random_state=42)
            tree.fit(ff.reshape(-1,len(FEATURES)),rewards)
            t=tree.tree_; policy={'methods':METHODS,'features':FEATURES,'minimum_expected_gain':.02,'nodes':[
                {'left':int(t.children_left[i]),'right':int(t.children_right[i]),'feature':int(t.feature[i]),'threshold':float(t.threshold[i]),'rewards':t.value[i].reshape(-1).tolist()} for i in range(t.node_count)]}
            global_best=int(np.argmax(correct.mean(axis=(0,2,3))))
            condition_best=[int(np.argmax(c.mean(axis=(1,2)))) for c in correct]
            policy['global_fixed_method']=METHODS[global_best]; policy['condition_best_dev_only']={c:METHODS[j] for c,j in zip(CONDITIONS,condition_best)}
            save('policy.json',policy); selection=policy
            # Check serialization/traversal against the fitted tree without relying on test data.
            for f in ff.reshape(-1,len(FEATURES))[::17]:
                node=0
                while policy['nodes'][node]['left']!=-1:
                    q=policy['nodes'][node]; node=q['left'] if f[q['feature']]<=q['threshold'] else q['right']
                assert np.allclose(policy['nodes'][node]['rewards'],tree.predict(f[None])[0])
        rows=[]; choices=[]
        for ci,condition in enumerate(CONDITIONS):
            actions=np.array([METHODS.index(choose(corrupt(images[i],condition,i),selection)[0]) for i in ids]); choices.append(actions)
            selected=np.stack([pp[ci,actions,mi,np.arange(len(y))] for mi in range(3)])
            method_rows={}
            for j,method in enumerate(METHODS): method_rows[method]=[metrics(y,pp[ci,j,mi],thresholds[mi]) for mi in range(3)]
            adaptive=[metrics(y,selected[mi],thresholds[mi]) for mi in range(3)]
            before=(pp[ci,0]>=thresholds[:,None])==y; after=(selected>=thresholds[:,None])==y
            difference=(after.astype(float)-before.astype(float)).mean(axis=0)
            indices=np.random.default_rng(42).integers(0,len(y),(2000,len(y)))
            rows.append({'condition':condition,'methods':method_rows,'adaptive':adaptive,'selection_counts':{m:int((actions==j).sum()) for j,m in enumerate(METHODS)},
              'corrected_count_mean':float((~before&after).sum(axis=1).mean()),'harmed_count_mean':float((before&~after).sum(axis=1).mean()),
              'accuracy_gain_ci95':np.quantile(difference[indices].mean(axis=1),[.025,.975]).tolist(),
              'prediction_disagreement_rate':float(((selected>=thresholds[:,None])!=(pp[ci,0]>=thresholds[:,None])).mean())})
            probabilities[f'{split}_{condition}_adaptive']=selected
        probabilities[f'{split}_actions']=np.array(choices)
        result['splits'][split]={'conditions':rows,'processing_seconds_per_image':elapsed}
        save('metrics.json',result); np.savez_compressed(OUT/'predictions.npz',**probabilities)
        print(f'{split} evaluation saved; policy {selection["global_fixed_method"]}',flush=True)
    result['elapsed_seconds']=time.time()-start; save('metrics.json',result); print('DONE',result['elapsed_seconds'],flush=True)

if __name__=='__main__': main()
