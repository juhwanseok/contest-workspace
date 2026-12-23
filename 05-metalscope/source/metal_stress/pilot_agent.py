"""Severstal feasibility experiment; deterministic policy, not an LLM/physical test.
Predeclared: balanced 3600 images, split 2400/600/600, 3 training seeds,
8 epochs, validation-selected weights and decision threshold. Reference-free
quality gate calibrated only on clean validation images (2.5% per tail).
Darkness action: simulated illumination restoration to 0.8x. Persistent blur
action: re-acquisition leaves blur unchanged; second gate then holds the item.
Clean reacquisition is reported separately as an optimistic upper bound.
"""
from pathlib import Path
import copy, csv, hashlib, json, random, time
from collections import Counter
import numpy as np
from PIL import Image, ImageFilter
import torch
from torch import nn
from torch.utils.data import Dataset, DataLoader
from torchvision.models import resnet18, ResNet18_Weights

ROOT=Path(__file__).resolve().parent
DATA=ROOT/'data'/'severstal'; OUT=ROOT/'agent_pilot'; OUT.mkdir(exist_ok=True)
SEEDS=[42,43,44]; EPOCHS=8; W,H=800,128
torch.set_num_threads(6); torch.backends.cudnn.benchmark=False; torch.backends.cudnn.deterministic=True
DEVICE='cuda' if torch.cuda.is_available() else 'cpu'
MEAN=torch.tensor([.485,.456,.406],device=DEVICE)[None,:,None,None]
STD=torch.tensor([.229,.224,.225],device=DEVICE)[None,:,None,None]
CONDITIONS=[('clean',1.,0.,0.),('dark_0.5',.5,0.,0.),('dark_0.2',.2,0.,0.),
 ('blur_1',1.,1.,0.),('blur_2',1.,2.,0.),('blur_4',1.,4.,0.),
 ('dark_blur',.2,2.,0.),('noise_15',1.,0.,15.)]

def seed(s):
    random.seed(s); np.random.seed(s); torch.manual_seed(s); torch.cuda.manual_seed_all(s)

def dump(path,obj): path.write_text(json.dumps(obj,indent=2),encoding='utf-8')

def prepare():
    positives=set()
    with (DATA/'train.csv').open(newline='',encoding='utf-8-sig') as f:
        for r in csv.DictReader(f):
            if r['EncodedPixels'].strip(): positives.add(r['ImageId'])
    files=sorted((DATA/'train_images').glob('*.jpg')); rng=np.random.default_rng(20260922)
    seen=set(); records=[]; images=[]; duplicates=0
    for label in [0,1]:
        pool=[p for p in files if int(p.name in positives)==label]; rng.shuffle(pool); n=0
        for p in pool:
            with Image.open(p) as im: a=np.asarray(im.convert('L')).copy()
            digest=hashlib.sha256(a.tobytes()).hexdigest()
            if digest in seen: duplicates+=1; continue
            seen.add(digest)
            split='train' if n<1200 else ('val' if n<1500 else 'test')
            records.append({'image':p.name,'label':label,'split':split,'pixel_sha256':digest}); images.append(a)
            n+=1
            if n==1800: break
        assert n==1800
    dump(OUT/'manifest.json',{'records':records,'duplicates_skipped':duplicates})
    return records,images

def alter(a,brightness=1.,blur=0.,noise=0.,index=0):
    if blur: a=np.asarray(Image.fromarray(a).filter(ImageFilter.GaussianBlur(blur)))
    x=a.astype(np.float32)*brightness
    if noise: x+=np.random.default_rng(10000+index).normal(0,noise,x.shape).astype(np.float32)
    return np.clip(x,0,255).astype(np.uint8)

def resized(a): return np.asarray(Image.fromarray(a).resize((W,H),Image.Resampling.BILINEAR)).copy()

def quality(a):
    # Native-resolution metric, normalized by contrast to reduce brightness coupling.
    x=a.astype(np.float32); lap=x[1:-1,:-2]+x[1:-1,2:]+x[:-2,1:-1]+x[2:,1:-1]-4*x[1:-1,1:-1]
    return [float(x.mean()),float(lap.var()/(x.var()+1e-6))]

class Images(Dataset):
    def __init__(self,x,y,train=False): self.x=x; self.y=y; self.train=train
    def __len__(self): return len(self.y)
    def __getitem__(self,i):
        a=self.x[i]
        if self.train:
            if random.random()<.5: a=np.fliplr(a)
            if random.random()<.5: a=np.flipud(a)
        return torch.from_numpy(a.copy())[None],int(self.y[i])

def loader(x,y,train=False): return DataLoader(Images(x,y,train),batch_size=32,shuffle=train,num_workers=0)
def preprocess(x): return (x.to(DEVICE,dtype=torch.float32).expand(-1,3,-1,-1)/255-MEAN)/STD

@torch.inference_mode()
def probs(model,x,y):
    model.eval(); result=[]
    for a,_ in loader(x,y): result.append(model(preprocess(a)).softmax(1)[:,1].cpu().numpy())
    return np.concatenate(result)

def metrics(y,p,threshold):
    pred=p>=threshold; tp=int(((y==1)&pred).sum()); tn=int(((y==0)&~pred).sum())
    fp=int(((y==0)&pred).sum()); fn=int(((y==1)&~pred).sum())
    return {'n':len(y),'accuracy':float((pred==y).mean()) if len(y) else None,
      'defect_recall':tp/max(tp+fn,1),'false_positive_rate':fp/max(tn+fp,1),
      'macro_f1':.5*(2*tp/max(2*tp+fp+fn,1)+2*tn/max(2*tn+fp+fn,1)),
      'tp':tp,'tn':tn,'fp':fp,'fn':fn}

def train_model(s,train_x,train_y,val_x,val_y):
    seed(s); model=resnet18(weights=ResNet18_Weights.DEFAULT); model.fc=nn.Linear(model.fc.in_features,2); model.to(DEVICE)
    opt=torch.optim.AdamW(model.parameters(),lr=2e-4,weight_decay=1e-4)
    sched=torch.optim.lr_scheduler.CosineAnnealingLR(opt,EPOCHS); best=-1; history=[]
    for ep in range(EPOCHS):
        model.train(); losses=[]
        for x,y in loader(train_x,train_y,True):
            opt.zero_grad(set_to_none=True); loss=nn.functional.cross_entropy(model(preprocess(x)),y.to(DEVICE))
            loss.backward(); opt.step(); losses.append(loss.item())
        sched.step(); pv=probs(model,val_x,val_y)
        m=metrics(val_y,pv,.5); history.append({'epoch':ep+1,'loss':float(np.mean(losses)),'val':m})
        if m['macro_f1']>best:
            best=m['macro_f1']; state={k:v.detach().cpu().clone() for k,v in model.state_dict().items()}; selected=ep+1
        print(f'Seed {s} epoch {ep+1}/{EPOCHS}: validation accuracy {m["accuracy"]:.3f}',flush=True)
    model.load_state_dict(state); pv=probs(model,val_x,val_y)
    candidates=np.linspace(.1,.9,81)
    scores=[metrics(val_y,pv,float(t))['macro_f1'] for t in candidates]
    threshold=float(candidates[int(np.argmax(scores))])
    torch.save(state,OUT/f'model_seed{s}.pth')
    return model,{'seed':s,'selected_epoch':selected,'threshold':threshold,'history':history}

def gate(q,limits): return (q[:,0]<limits[0])|(q[:,1]<limits[1])

def main():
    started=time.time(); records,images=prepare()
    ix={s:[i for i,r in enumerate(records) if r['split']==s] for s in ['train','val','test']}
    ys={s:np.array([records[i]['label'] for i in ids]) for s,ids in ix.items()}
    xs={s:[resized(images[i]) for i in ids] for s,ids in ix.items()}
    clean_q={s:np.array([quality(images[i]) for i in ids]) for s,ids in ix.items() if s!='train'}
    limits=np.quantile(clean_q['val'],.025,axis=0)
    cfg={'seeds':SEEDS,'epochs':EPOCHS,'split_counts':{k:len(v) for k,v in ix.items()},'balanced_classes':True,
      'model':'ImageNet ResNet18; full fine tuning; 800x128; horizontal/vertical flips only',
      'quality_metrics':['mean_brightness','laplacian_variance/gray_variance'],
      'quality_thresholds':limits.tolist(),'gate_calibration':'2.5th percentile per metric on clean validation only',
      'conditions':[list(c) for c in CONDITIONS],'persistent_blur_policy':'One recapture; same blur remains. Brightness alert changes brightness factor to .8. Gate again; hold if still flagged.',
      'optimistic_policy':'One ideal clean re-acquisition for flagged items; gate again; hold if still flagged.',
      'limitations':['Synthetic re-acquisition only, no camera or LED tested','No LLM called; validates prerequisite policy only',
       'Balanced subsample does not represent factory prevalence','Split by source image; production batch identifiers unavailable',
       'Three training seeds share one split; not three independent test sets','Source reference image only used by simulator, not available to quality gate']}
    dump(OUT/'protocol.json',cfg)
    print('PROTOCOL',json.dumps(cfg),flush=True)
    tests={}; y=ys['test']
    for name,b,bl,n in CONDITIONS:
        altered=[alter(images[i],b,bl,n,j) for j,i in enumerate(ix['test'])]
        q=np.array([quality(a) for a in altered]); flagged=gate(q,limits); brightness_flag=q[:,0]<limits[0]
        acquired=[alter(images[i],.8 if brightness_flag[j] else b,bl,n,j+5000) for j,i in enumerate(ix['test'])]
        aq=np.array([quality(a) for a in acquired]); hold=flagged&gate(aq,limits)
        tests[name]={'x':[resized(a) for a in altered],'q':q,'flagged':flagged,'acquired_x':[resized(a) for a in acquired],
          'acquired_q':aq,'hold':hold,'brightness_flag':brightness_flag}
    predictions={'truth':y}; results={'config':cfg,'models':[]}
    for s in SEEDS:
        model,info=train_model(s,xs['train'],ys['train'],xs['val'],ys['val']); threshold=info['threshold']
        pc=probs(model,xs['test'],y); info['conditions']=[]
        for name,b,bl,n in CONDITIONS:
            t=tests[name]; p=pc if name=='clean' else probs(model,t['x'],y); pa=probs(model,t['acquired_x'],y)
            flag=t['flagged']; hold=t['hold']; final=np.where(flag,pa,p); auto=~hold
            ideal_hold=flag&gate(clean_q['test'],limits); ideal_p=np.where(flag,pc,p)
            clean_error=(pc>=threshold)!=y; degraded_error=(p>=threshold)!=y
            new_errors=~clean_error&degraded_error
            before=metrics(y,p,threshold); after=metrics(y[auto],final[auto],threshold)
            ideal=metrics(y[~ideal_hold],ideal_p[~ideal_hold],threshold)
            row={'condition':name,'before':before,'recapture_rate':float(flag.mean()),'hold_rate':float(hold.mean()),
              'auto_coverage':float(auto.mean()),'after_auto_only':after,'ideal_after_auto_only':ideal,'ideal_hold_rate':float(ideal_hold.mean()),
              'new_errors_from_corruption':int(new_errors.sum()),'new_error_capture_rate':float(flag[new_errors].mean()) if new_errors.any() else None,
              'missed_defects_per_all_defects_before':before['fn']/int((y==1).sum()),
              'missed_defects_per_all_defects_after':after['fn']/int((y==1).sum()),
              'held_defects':int(((y==1)&hold).sum()),
              'correct_before_but_sent_to_recapture':int((~degraded_error&flag).sum())}
            rng=np.random.default_rng(42); indices=rng.integers(0,len(y),(2000,len(y)))
            delta=((pc>=threshold)==y).astype(float)-((p>=threshold)==y).astype(float)
            row['accuracy_drop_ci95']=np.quantile(delta[indices].mean(1),[.025,.975]).tolist()
            info['conditions'].append(row)
            for key,value in [('prob',p),('final_prob',final),('flag',flag),('hold',hold),('quality',t['q'])]: predictions[f'{s}_{name}_{key}']=value
            print(f'{s} {name}: acc={before["accuracy"]:.3f}, recapture={flag.mean():.3f}, hold={hold.mean():.3f}, auto_acc={after["accuracy"]}',flush=True)
        results['models'].append(info); dump(OUT/'metrics.json',results); np.savez_compressed(OUT/'predictions.npz',**predictions)
        del model
    results['elapsed_seconds']=time.time()-started; dump(OUT/'metrics.json',results)
    print('FINISHED',results['elapsed_seconds'],flush=True)

if __name__=='__main__': main()
