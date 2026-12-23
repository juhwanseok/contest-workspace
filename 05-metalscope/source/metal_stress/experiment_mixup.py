"""Fixed MixUp alpha=.2, compute-matched augmentation control, fresh test."""
import csv,hashlib,json,time
import numpy as np
from PIL import Image,ImageFilter
import torch
from torch import nn
from torchvision.models import resnet18,ResNet18_Weights
from pilot_agent import ROOT,DATA,DEVICE,seed,loader,preprocess,probs,metrics,resized
from experiment_augmentation import load_rows,ALL_CONDITIONS
from experiment_review import distortion

OUT=ROOT/'mixup_experiment';BASE=ROOT/'augmentation_experiment';ALPHA=.2
def save(name,obj):(OUT/name).write_text(json.dumps(obj,ensure_ascii=False,indent=2),encoding='utf-8')

def mixup_loss(logits,labels,partner,lam):
    return lam*nn.functional.cross_entropy(logits,labels)+(1-lam)*nn.functional.cross_entropy(logits,labels[partner])

def prepare():
    OUT.mkdir(exist_ok=True)
    base=json.loads((BASE/'manifest.json').read_text())
    prior=sum([json.loads((ROOT/p).read_text())['records'] for p in ['agent_pilot/manifest.json','agent_pilot/confirmation.json','software_pilot/manifest.json','review_experiment/manifest.json']],[])+base['test']
    names={r['image'] for r in prior};hashes={r['pixel_sha256'] for r in prior};positive=set();test=[]
    with (DATA/'train.csv').open(newline='',encoding='utf-8-sig') as f:
        for r in csv.DictReader(f):
            if r['EncodedPixels'].strip():positive.add(r['ImageId'])
    rng=np.random.default_rng(20261004)
    for label in [0,1]:
        paths=[p for p in sorted((DATA/'train_images').glob('*.jpg')) if p.name not in names and int(p.name in positive)==label];rng.shuffle(paths);count=0
        for p in paths:
            with Image.open(p) as im:a=np.array(im.convert('L'))
            digest=hashlib.sha256(a.tobytes()).hexdigest()
            if digest in hashes:continue
            hashes.add(digest);test.append({'image':p.name,'label':label,'pixel_sha256':digest});count+=1
            if count==300:break
        assert count==300
    assert len(prior)==6300
    for key in ['image','pixel_sha256']:assert not ({r[key] for r in prior}&{r[key] for r in test})
    save('manifest.json',{'train':base['train'],'validation':base['validation'],'test':test,'excluded_prior_sources':6300,'overlap':0})
    save('protocol.json',{'alpha':ALPHA,'alpha_selection':'Fixed before training and test; no alpha sweep','seeds':[42,43,44],
      'mixup':'Every training batch: one lambda ~ Beta(.2,.2); random permutation within batch; mixed image lambda*x+(1-lambda)*x_partner and weighted cross entropy for both labels. Independent numpy RNG preserves control sampler/flip RNG streams.',
      'training':'Same cached 9600 augmented items from 2400 sources; 2 epochs, 600 optimizer updates, 19200 mixed batch items per seed. Partners reuse current batch; no extra source images.',
      'control':'Existing augmentation-only models; same initialization seeds, optimizer, schedule, selection and thresholds. No additional image processing or review rejection.',
      'selection':'8 clean-validation checks, best macro F1 at .5; threshold selected on same 600 clean validation sources over .1:.01:.9. All three checkpoints frozen before test.',
      'test':'600 new balanced sources, filename/pixel-hash disjoint from all 6300 prior sources; 13 synthetic conditions, repeated by source.',
      'conditions':ALL_CONDITIONS,'success_rule':'Ensemble mean accuracy improves >=0.5pp vs augmentation-only, clean drop <=1pp and mean false-positive-rate increase <=1pp. Report paired source bootstrap and individual seeds; no automatic app replacement.',
      'reference':'https://arxiv.org/abs/1710.09412'})
    return base['validation'],test

def restrict_partners(labels,permutation,pairing):
    if pairing=='random':return permutation
    if pairing not in ('same_class','defect_only'):raise ValueError('Unknown pairing')
    result=np.arange(len(labels))
    for label in ([0,1] if pairing=='same_class' else [1]):
        ids=np.flatnonzero(labels==label)
        result[ids]=permutation[np.isin(permutation,ids)]
    return result

def train(s,x,y,vx,vy,alpha=ALPHA,probability=1.,pairing='random'):
    if alpha<=0 or not 0<=probability<=1:raise ValueError('Invalid MixUp alpha or probability')
    seed(s);rng=np.random.default_rng(950000+s);model=resnet18(weights=ResNet18_Weights.DEFAULT);model.fc=nn.Linear(model.fc.in_features,2);model.to(DEVICE)
    opt=torch.optim.AdamW(model.parameters(),lr=2e-4,weight_decay=1e-4);sched=torch.optim.lr_scheduler.CosineAnnealingLR(opt,8)
    best=-1;step=0;history=[];losses=[];lambdas=[];different=0;started=time.time();gate_rng=np.random.default_rng(960000+s);mixed_batches=0;eligible_items=0;nonself_items=0
    for ep in range(2):
        model.train()
        for batch,labels in loader(x,y,True):
            a=preprocess(batch);labels=labels.to(DEVICE);active=probability==1. or gate_rng.random()<probability
            lam=float(rng.beta(alpha,alpha)) if active else 1.;permutation=rng.permutation(len(labels));partner=torch.tensor(restrict_partners(labels.cpu().numpy(),permutation,pairing),device=DEVICE);mixed_batches+=int(active)
            if active:
                eligible_items+=int((labels==1).sum().item()) if pairing=='defect_only' else len(labels)
                nonself_items+=int((partner!=torch.arange(len(labels),device=DEVICE)).sum().item())
            mixed=lam*a+(1-lam)*a[partner];opt.zero_grad(set_to_none=True);loss=mixup_loss(model(mixed),labels,partner,lam);loss.backward();opt.step()
            different+=int((labels!=labels[partner]).sum().item()) if active else 0;lambdas.append(lam);losses.append(loss.item());step+=1
            if step%75==0:
                sched.step();pv=probs(model,vx,vy);m=metrics(vy,pv,.5);check=step//75
                history.append({'check':check,'updates':step,'loss':float(np.mean(losses)),'validation':m});losses=[]
                if m['macro_f1']>best:
                    best=m['macro_f1'];state={k:v.detach().cpu().clone() for k,v in model.state_dict().items()};selected=check
                print(f'MIXUP {s} check {check}/8 val_acc={m["accuracy"]:.4f}',flush=True);model.train()
    assert step==600
    model.load_state_dict(state);pv=probs(model,vx,vy);grid=np.linspace(.1,.9,81);threshold=float(grid[np.argmax([metrics(vy,pv,float(t))['macro_f1'] for t in grid])])
    torch.save(state,OUT/f'model_seed{s}.pth');info={'seed':s,'selected_check':selected,'threshold':threshold,'history':history,'alpha':alpha,'probability':probability,'pairing':pairing,'mixed_batches':mixed_batches,'lambda_mean':float(np.mean(lambdas)),'cross_class_pairs':different,'total_mixed_items':eligible_items,'nonself_mixed_items':nonself_items,'total_training_items':19200,'seconds':time.time()-started}
    save(f'train_seed{s}.json',info);del model;torch.cuda.empty_cache();return info

def evaluate(infos,test):
    controls=json.loads((BASE/'training.json').read_text())['models'];models={};thresholds={}
    for name,specs,folder in [('augmentation',controls,BASE),('mixup',infos,OUT)]:
        thresholds[name]=np.array([s['threshold'] for s in specs]);models[name]=[]
        for spec in specs:
            m=resnet18(weights=None);m.fc=nn.Linear(m.fc.in_features,2);m.load_state_dict(torch.load(folder/f'model_seed{spec["seed"]}.pth',map_location='cpu',weights_only=True));models[name].append(m.to(DEVICE).eval())
    native=[];truth=np.array([r['label'] for r in test])
    for r in test:
        with Image.open(DATA/'train_images'/r['image']) as im:native.append(np.array(im.convert('L')))
    result={'thresholds':{k:v.tolist() for k,v in thresholds.items()},'conditions':[]};predictions={'truth':truth}
    for condition in ALL_CONDITIONS:
        xx=[]
        for i,a in enumerate(native):
            if condition=='stress_blur_3':b=np.array(Image.fromarray(a).filter(ImageFilter.GaussianBlur(3)))
            elif condition=='stress_dark_blur':b=np.clip(np.array(Image.fromarray(a).filter(ImageFilter.GaussianBlur(1.5))).astype(float)*.35,0,255).astype(np.uint8)
            else:b=distortion(a,condition,i+120000)
            xx.append(resized(b))
        row={'condition':condition}
        for name in models:
            pp=np.array([probs(m,xx,truth) for m in models[name]]);vote=(pp>=thresholds[name][:,None]).sum(axis=0)>=2
            row[name]={'ensemble':metrics(truth,vote,.5),'individual':[metrics(truth,p,t) for p,t in zip(pp,thresholds[name])]}
            predictions[f'{name}_{condition}_probabilities']=pp;predictions[f'{name}_{condition}_vote']=vote
        result['conditions'].append(row);save('metrics.json',result);np.savez_compressed(OUT/'predictions.npz',**predictions)
        print('TEST',condition,*[f'{k}={row[k]["ensemble"]["accuracy"]:.4f}' for k in models],flush=True)

def main():
    started=time.time();val,test=prepare();x=np.load(BASE/'training_images.npy',mmap_mode='r');y=np.load(BASE/'training_labels.npy');vx,vy=load_rows(val)
    # Weighted hard-label CE must equal CE against the interpolated soft target.
    logits=torch.tensor([[1.,-1.],[-.5,.7]]);labels=torch.tensor([0,1]);partner=torch.tensor([1,0]);lam=.3
    soft=lam*nn.functional.one_hot(labels,2)+(1-lam)*nn.functional.one_hot(labels[partner],2)
    torch.testing.assert_close(mixup_loss(logits,labels,partner,lam),nn.functional.cross_entropy(logits,soft))
    infos=[train(s,x,y,vx,vy) for s in [42,43,44]];save('training.json',{'models':infos});evaluate(infos,test)
    save('completed.json',{'seconds':time.time()-started,'soft_label_loss_equivalence_test':'passed'});print('DONE',time.time()-started,flush=True)

if __name__=='__main__':main()
