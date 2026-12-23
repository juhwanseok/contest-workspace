"""Four-view augmentation, matched training compute, fresh source-level test."""
import argparse, csv, hashlib, io, json, random, time
from pathlib import Path
import numpy as np
from PIL import Image, ImageFilter
import torch
from torch import nn
from torchvision.models import resnet18, ResNet18_Weights
from pilot_agent import ROOT, DATA, DEVICE, seed, resized, loader, preprocess, probs, metrics
from benchmark_processing import corrupt, CONDITIONS
from experiment_review import distortion

OUT=ROOT/'augmentation_experiment'
SEEDS=[42,43,44]
EXTRA=['unseen_dark_0.35','unseen_blur_1.5','unseen_jpeg_20','stress_blur_3','stress_dark_blur']
ALL_CONDITIONS=CONDITIONS+EXTRA

def save(name,obj):
    (OUT/name).write_text(json.dumps(obj,ensure_ascii=False,indent=2),encoding='utf-8')

def augment(a,index,view):
    rng=np.random.default_rng(730000+index*4+view)
    info={'seed':730000+index*4+view,'view':view}
    if view==0:return a.copy(),info
    if view==1:
        b=float(rng.uniform(.18,1.25));c=float(rng.uniform(.3,1.1));x=a.astype(np.float32)
        x=((x-x.mean())*c+x.mean())*b;info.update(brightness=b,contrast=c)
    elif view==2:
        radius=float(rng.uniform(.4,2.0));b=float(rng.uniform(.6,1.2))
        x=np.array(Image.fromarray(a).filter(ImageFilter.GaussianBlur(radius))).astype(np.float32)*b
        info.update(blur_radius=radius,brightness=b)
    else:
        b=float(rng.uniform(.25,1.0));sigma=float(rng.uniform(5,20))
        x=a.astype(np.float32)*b+rng.normal(0,sigma,a.shape).astype(np.float32);info.update(brightness=b,noise_sigma=sigma)
    x=np.clip(x,0,255).astype(np.uint8)
    if view==3 and rng.random()<.5:
        q=int(rng.integers(35,91));buf=io.BytesIO();Image.fromarray(x).save(buf,format='JPEG',quality=q);buf.seek(0)
        with Image.open(buf) as im:x=np.array(im.convert('L'))
        info['jpeg_quality']=q
    return x,info

def prepare():
    OUT.mkdir(exist_ok=True); (OUT/'examples').mkdir(exist_ok=True)
    original=json.loads((ROOT/'agent_pilot/manifest.json').read_text())['records']
    train=[r for r in original if r['split']=='train']; val=[r for r in original if r['split']=='val']
    history=original+sum([json.loads((ROOT/p).read_text())['records'] for p in ['agent_pilot/confirmation.json','software_pilot/manifest.json','review_experiment/manifest.json']],[])
    used={r['image'] for r in history}; hashes={r['pixel_sha256'] for r in history}
    positive=set()
    with (DATA/'train.csv').open(newline='',encoding='utf-8-sig') as f:
        for r in csv.DictReader(f):
            if r['EncodedPixels'].strip():positive.add(r['ImageId'])
    rng=np.random.default_rng(20261003); test=[]
    for label in [0,1]:
        paths=[p for p in sorted((DATA/'train_images').glob('*.jpg')) if p.name not in used and int(p.name in positive)==label];rng.shuffle(paths);count=0
        for p in paths:
            with Image.open(p) as im:a=np.array(im.convert('L'))
            digest=hashlib.sha256(a.tobytes()).hexdigest()
            if digest in hashes:continue
            hashes.add(digest);test.append({'image':p.name,'label':label,'pixel_sha256':digest,'split':'test'});count+=1
            if count==300:break
        assert count==300
    for key in ['image','pixel_sha256']:
        assert not ({r[key] for r in history}&{r[key] for r in test})
    save('manifest.json',{'train':train,'validation':val,'test':test,'prior_source_count':len(history),'test_overlaps_prior_sources':0})
    protocol={'seeds':SEEDS,'source_counts':{'train':2400,'validation':600,'fresh_test':600},'augmented_training_items':9600,
      'views':['original','brightness+contrast','blur+brightness','noise+brightness+optional JPEG'],
      'training_resolution':[800,128],'augmentation_before_resize':True,'label_preservation':'No crop or cutout; transforms may obscure small defects, which is a limitation.',
      'control':'Existing ImageNet ResNet18 models with horizontal and vertical flips only; same seeds, train/val sources, initialization, optimizer, LR schedule, batch size, total training exposures, validation selection and threshold selection.',
      'compute':'Control: 2400 x 8 epochs; augmented: 9600 x 2 epochs. Both 19200 exposures and 600 optimizer updates per seed. Validate and step cosine scheduler every 75 updates (2400 examples).',
      'optimizer':'AdamW lr=0.0002 weight_decay=0.0001; cosine T_max=8; batch=32',
      'selection':'Best clean-validation macro F1 at threshold .5; after checkpoint selection maximize clean-validation macro F1 over thresholds .1 to .9 step .01.',
      'evaluation_conditions':ALL_CONDITIONS,'test_locked':'No test inference until all three models and thresholds are frozen. Test is excluded from all previous experiments by filename and decoded pixel hash.',
      'primary':'Equal-weight 13-condition accuracy of three-model majority vote, no processing and no review holdout. Report clean accuracy, defect recall and false positive rate separately.',
      'success_rule':'Primary ensemble accuracy improves at least 2 percentage points and clean accuracy drops at most 1 percentage point; report paired source bootstrap CI, all seeds, and condition-level regressions.',
      'limits':['Balanced normal/defect subset; not factory prevalence','Same source dataset; no factory batch identifiers','Augmented views are not independent collected sources','Existing processing selector and risk gate are not recalibrated for new model; no automatic production replacement']}
    save('protocol.json',protocol)
    cache=np.lib.format.open_memmap(OUT/'training_images.npy',mode='w+',dtype=np.uint8,shape=(9600,128,800)); records=[]; yy=[]
    for i,r in enumerate(train):
        with Image.open(DATA/'train_images'/r['image']) as im:a=np.array(im.convert('L'))
        assert hashlib.sha256(a.tobytes()).hexdigest()==r['pixel_sha256']
        for view in range(4):
            transformed,params=augment(a,i,view);idx=i*4+view;cache[idx]=resized(transformed);yy.append(r['label'])
            records.append({'index':idx,'source':r['image'],'label':r['label'],'parameters':params})
            if i in [0,1200]:Image.fromarray(transformed).save(OUT/'examples'/f'label{r["label"]}_view{view}.png')
        if (i+1)%400==0:print('Prepared augmented sources',i+1,flush=True)
    cache.flush();np.save(OUT/'training_labels.npy',np.array(yy));save('augmentation_manifest.json',{'records':records})
    return train,val,test

def load_rows(rows):
    xx=[]
    for r in rows:
        with Image.open(DATA/'train_images'/r['image']) as im:xx.append(resized(np.array(im.convert('L'))))
    return xx,np.array([r['label'] for r in rows])

def train_model(s,x,y,vx,vy):
    seed(s); model=resnet18(weights=ResNet18_Weights.DEFAULT);model.fc=nn.Linear(model.fc.in_features,2);model.to(DEVICE)
    opt=torch.optim.AdamW(model.parameters(),lr=2e-4,weight_decay=1e-4);sched=torch.optim.lr_scheduler.CosineAnnealingLR(opt,8)
    best=-1;history=[];step=0;losses=[];started=time.time()
    for ep in range(2):
        model.train()
        for batch,labels in loader(x,y,True):
            opt.zero_grad(set_to_none=True);loss=nn.functional.cross_entropy(model(preprocess(batch)),labels.to(DEVICE));loss.backward();opt.step()
            losses.append(loss.item());step+=1
            if step%75==0:
                sched.step();pv=probs(model,vx,vy);m=metrics(vy,pv,.5);check=step//75
                history.append({'check':check,'updates':step,'training_exposures':step*32,'loss':float(np.mean(losses)),'validation':m});losses=[]
                if m['macro_f1']>best:
                    best=m['macro_f1'];state={k:v.detach().cpu().clone() for k,v in model.state_dict().items()};selected=check
                print(f'AUG seed {s} check {check}/8 val_acc={m["accuracy"]:.4f} val_f1={m["macro_f1"]:.4f} elapsed={time.time()-started:.0f}s',flush=True);model.train()
    assert step==600
    model.load_state_dict(state);pv=probs(model,vx,vy);candidates=np.linspace(.1,.9,81)
    threshold=float(candidates[np.argmax([metrics(vy,pv,float(t))['macro_f1'] for t in candidates])])
    torch.save(state,OUT/f'model_seed{s}.pth'); info={'seed':s,'selected_check':selected,'threshold':threshold,'history':history,'seconds':time.time()-started}
    save(f'train_seed{s}.json',info);del model;torch.cuda.empty_cache();return info

def evaluate(infos,test):
    original=json.loads((ROOT/'agent_pilot/metrics.json').read_text())['models']; models={}
    for name,specs,folder in [('control',original,ROOT/'agent_pilot'),('augmented',infos,OUT)]:
        models[name]=[]
        for spec in specs:
            m=resnet18(weights=None);m.fc=nn.Linear(m.fc.in_features,2);m.load_state_dict(torch.load(folder/f'model_seed{spec["seed"]}.pth',map_location='cpu',weights_only=True));models[name].append(m.to(DEVICE).eval())
    native=[];truth=np.array([r['label'] for r in test])
    for r in test:
        with Image.open(DATA/'train_images'/r['image']) as im:native.append(np.array(im.convert('L')))
    predictions={'truth':truth};result={'thresholds':{'control':[s['threshold'] for s in original],'augmented':[s['threshold'] for s in infos]},'conditions':[]}
    for condition in ALL_CONDITIONS:
        xx=[]
        for i,a in enumerate(native):
            if condition=='stress_blur_3':b=np.array(Image.fromarray(a).filter(ImageFilter.GaussianBlur(3)))
            elif condition=='stress_dark_blur':b=np.clip(np.array(Image.fromarray(a).filter(ImageFilter.GaussianBlur(1.5))).astype(float)*.35,0,255).astype(np.uint8)
            else:b=distortion(a,condition,i+90000)
            xx.append(resized(b))
        row={'condition':condition}
        for name in ['control','augmented']:
            pp=np.array([probs(m,xx,truth) for m in models[name]]);thresholds=np.array(result['thresholds'][name]);vote=(pp>=thresholds[:,None]).sum(axis=0)>=2
            predictions[f'{name}_{condition}_probabilities']=pp;predictions[f'{name}_{condition}_vote']=vote
            row[name]={'ensemble':metrics(truth,vote,.5),'individual':[metrics(truth,p,t) for p,t in zip(pp,thresholds)]}
        result['conditions'].append(row);save('metrics.json',result);np.savez_compressed(OUT/'predictions.npz',**predictions)
        print('TEST',condition,'control',row['control']['ensemble']['accuracy'],'augmented',row['augmented']['ensemble']['accuracy'],flush=True)
    return result

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--resume',action='store_true');args=parser.parse_args();start=time.time()
    if args.resume:
        manifest=json.loads((OUT/'manifest.json').read_text());val=manifest['validation'];test=manifest['test']
    else:_,val,test=prepare()
    x=np.load(OUT/'training_images.npy',mmap_mode='r');y=np.load(OUT/'training_labels.npy');vx,vy=load_rows(val);infos=[]
    for s in SEEDS:
        if args.resume and (OUT/f'train_seed{s}.json').exists():info=json.loads((OUT/f'train_seed{s}.json').read_text())
        else:info=train_model(s,x,y,vx,vy)
        infos.append(info)
    save('training.json',{'models':infos});evaluate(infos,test);save('completed.json',{'seconds':time.time()-start});print('DONE',time.time()-start,flush=True)

if __name__=='__main__':main()
