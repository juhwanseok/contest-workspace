"""Validation-only recipe screening; freeze one three-seed ensemble before test."""
import csv
import math
import re
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

import numpy as np
import torch
from torch import nn

import experiment_vit as vit
import experiment_literature_expansion as prior
from experiment_augmentation import ALL_CONDITIONS, load_rows
from experiment_mixup import restrict_partners
from experiment_matched_fpr import calibrate, margins
from pilot_agent import ROOT, DEVICE, seed, loader, preprocess, probs, metrics, resized

OUT=ROOT/'vit_tuning_20261008_v1'
OLD=vit.OUT
BASE=vit.BASE
read,sha=vit.read,vit.sha
RECIPES={
    'E8':dict(lr=2e-4,wd=1e-4,epochs=8,warmup=0,clip=None,layer_decay=1.,drop_path=0.,smoothing=0.),
    'L8':dict(lr=5e-5,wd=1e-4,epochs=8,warmup=1,clip=1.,layer_decay=1.,drop_path=0.,smoothing=0.),
    'W8':dict(lr=1e-4,wd=.01,epochs=8,warmup=1,clip=1.,layer_decay=1.,drop_path=0.,smoothing=0.),
    'R8':dict(lr=1e-4,wd=.05,epochs=8,warmup=1,clip=1.,layer_decay=.75,drop_path=.1,smoothing=.05),
}


def save(name,obj,folder=OUT):
    folder.mkdir(parents=True,exist_ok=True)
    vit.json.dump(obj,(folder/name).open('w',encoding='utf-8'),ensure_ascii=False,indent=2)


def status(phase,**kw):
    save('progress.json',dict(phase=phase,utc=datetime.now(timezone.utc).isoformat(),**kw))


def model_for(recipe,initial=False):
    m=vit.SteelViT(False)
    if recipe.get('drop_path',0):
        import timm
        m.backbone=timm.create_model(vit.MODEL,pretrained=False,img_size=(128,800),
            num_classes=0,drop_path_rate=recipe['drop_path'])
    if initial:
        m.load_state_dict(torch.load(OLD/'imagenet_initialization.pth',weights_only=True))
        # Same initialization sequence as the original ViT training path.
        m.fc=nn.Linear(m.fc.in_features,2)
    return m


def optimizer_groups(model,r):
    if r['layer_decay']==1:
        return [dict(params=list(model.parameters()),lr=r['lr'],base_lr=r['lr'],weight_decay=r['wd'])]
    groups={}
    for name,p in model.named_parameters():
        match=re.match(r'backbone\.blocks\.(\d+)\.',name)
        layer=int(match[1])+1 if match else 13 if name.startswith(('fc.','backbone.norm.')) else 0
        no_wd=p.ndim==1 or name.endswith('.bias') or name in ('backbone.pos_embed','backbone.cls_token')
        key=layer,no_wd
        if key not in groups:
            lr=r['lr']*r['layer_decay']**(13-layer)
            groups[key]=dict(params=[],lr=lr,base_lr=lr,weight_decay=0. if no_wd else r['wd'])
        groups[key]['params'].append(p)
    flattened=[id(p) for g in groups.values() for p in g['params']]
    assert len(flattened)==len(set(flattened))==len(list(model.parameters()))
    return list(groups.values())


def train(arm,s,x,y,vx,vy):
    folder=OUT/arm
    folder.mkdir(exist_ok=True)
    path=folder/f'train_seed{s}.json'
    if path.exists():
        info=read(path)
        assert sha(folder/f'model_seed{s}.pth')==info['model_sha256']
        assert info['protocol_sha256']==sha(OUT/'protocol.json')
        return info
    r=RECIPES[arm]
    seed(s)
    rng,gate=np.random.default_rng(950000+s),np.random.default_rng(960000+s)
    m=model_for(r,True).to(DEVICE)
    opt=torch.optim.AdamW(optimizer_groups(m,r))
    total=math.ceil(len(y)/32)*r['epochs']
    warm=math.ceil(len(y)/32)*r['warmup']
    best=-1.;step=0;exposures=0;history=[];start=time.time()
    mixed=eligible=nonself=cross=0
    lams=[]
    for ep in range(r['epochs']):
        m.train();losses=[]
        for a,b in loader(x,y,True):
            t=step+1
            factor=t/max(warm,1) if t<=warm else .5*(1+math.cos(math.pi*(t-warm)/max(total-warm,1)))
            for g in opt.param_groups:g['lr']=g['base_lr']*factor
            a,b=preprocess(a),b.to(DEVICE)
            active=gate.random()<.2
            lam=float(rng.beta(.2,.2)) if active else 1.
            partner=torch.tensor(restrict_partners(b.cpu().numpy(),rng.permutation(len(b)),'defect_only'),device=DEVICE)
            if active:
                mixed+=1;eligible+=int((b==1).sum());nonself+=int((partner!=torch.arange(len(b),device=DEVICE)).sum())
                cross+=int((b!=b[partner]).sum());lams.append(lam)
            opt.zero_grad(set_to_none=True)
            logits=m(lam*a+(1-lam)*a[partner])
            loss=lam*nn.functional.cross_entropy(logits,b,label_smoothing=r['smoothing'])+(1-lam)*nn.functional.cross_entropy(logits,b[partner],label_smoothing=r['smoothing'])
            assert torch.isfinite(loss)
            loss.backward()
            if r['clip'] is not None:nn.utils.clip_grad_norm_(m.parameters(),r['clip'])
            opt.step();step+=1;exposures+=len(b);losses.append(float(loss.item()))
        pv=probs(m,vx,vy);result=metrics(vy,pv,.5)
        history.append(dict(epoch=ep+1,updates=step,loss=float(np.mean(losses)),validation=result))
        if result['macro_f1']>best:
            best=result['macro_f1'];chosen=ep+1
            state={k:v.detach().cpu().clone() for k,v in m.state_dict().items()}
            torch.save(state,folder/f'best_in_progress_seed{s}.pth')
        status('training',arm=arm,seed=s,epoch=ep+1,total_epochs=r['epochs'],validation=result,seconds=time.time()-start)
        print('TRAIN',arm,s,ep+1,'/',r['epochs'],'acc',round(result['accuracy'],4),'seconds',round(time.time()-start,1),flush=True)
    assert step==total and exposures==len(y)*r['epochs'] and cross==0
    m.load_state_dict(state);pv=probs(m,vx,vy)
    thresholds=np.linspace(.1,.9,81)
    threshold=float(thresholds[np.argmax([metrics(vy,pv,float(t))['macro_f1'] for t in thresholds])])
    modelpath=folder/f'model_seed{s}.pth';torch.save(state,modelpath)
    np.save(folder/f'validation_probabilities_seed{s}.npy',pv)
    info=dict(seed=s,recipe=r,selected_epoch=chosen,threshold=threshold,history=history,model_sha256=sha(modelpath),
        protocol_sha256=sha(OUT/'protocol.json'),total_updates=step,total_presentations=exposures,
        mixed_batches=mixed,eligible_mixed_items=eligible,nonself_mixed_items=nonself,cross_class_pairs=cross,
        actual_mixed_batch_fraction=mixed/step,active_lambda_mean=float(np.mean(lams)),seconds=time.time()-start)
    save(f'train_seed{s}.json',info,folder)
    del m;torch.cuda.empty_cache()
    return info


def validation_grid(manifest):
    path=OUT/'validation_grid.npy'
    if path.exists():return np.load(path,mmap_mode='r')
    native=prior.load_native(manifest['validation'])
    grid=np.lib.format.open_memmap(path,mode='w+',dtype=np.uint8,shape=(13,600,128,800))
    for j,c in enumerate(ALL_CONDITIONS):
        with ThreadPoolExecutor(max_workers=6) as pool:
            grid[j]=np.stack(list(pool.map(lambda t:resized(prior.transformed(t[1],t[0],c,None)),enumerate(native))))
    grid.flush()
    return grid


def screen(arm,info,grid,truth):
    folder=OUT/arm;folder.mkdir(exist_ok=True)
    path=folder/'screen.json'
    if path.exists():return read(path)
    m=model_for(RECIPES.get(arm,{}))
    modelpath=OLD/'model_seed42.pth' if arm=='B4' else folder/'model_seed42.pth'
    assert sha(modelpath)==info['model_sha256']
    m.load_state_dict(torch.load(modelpath,weights_only=True));m.to(DEVICE).eval()
    pp=np.stack([probs(m,g,truth) for g in grid])
    score=pp.astype(float)-info['threshold'];offset=calibrate(score[:,truth==0],.05)
    result=dict(arm=arm,checkpoint_sha256=sha(modelpath),offset=offset,
        overall=metrics(np.tile(truth,13),(score>=offset).flatten(),.5),
        clean=metrics(truth,score[0]>=offset,.5))
    np.save(folder/'screen_probabilities.npy',pp)
    save('screen.json',result,folder)
    print('SCREEN',arm,result['overall'],flush=True)
    del m;torch.cuda.empty_cache()
    return result


def spec(arm,info):
    folder=OLD if arm=='B4' else OUT/arm
    return dict(seed=info['seed'],threshold=info['threshold'],sha256=info['model_sha256'],
        path=str((folder/f'model_seed{info["seed"]}.pth').relative_to(ROOT)))


def main():
    start=time.time();OUT.mkdir(exist_ok=True)
    manifest=read(OLD/'manifest.json')
    if not (OUT/'protocol.json').exists():
        save('manifest.json',manifest)
        save('protocol.json',dict(created_utc=datetime.now(timezone.utc).isoformat(),model=vit.MODEL,
            recipes=RECIPES,incumbent='B4 existing 4epoch ViT',screen_seed=42,final_seeds=[42,43,44],
            source_counts=manifest['source_counts'],manifest_sha256=sha(OUT/'manifest.json'),
            baseline_sha256=sha(OLD/'frozen.json'),cnn_sha256=sha(BASE/'frozen.json'),
            initialization_sha256=sha(OLD/'imagenet_initialization.pth'),
            training_data='Identical D4 cache33472views from8368originals, gray3channels,800x128, flips, defect-onlyMixup alpha.2 p.2',
            optimizer='AdamW batch32; per-update cosine, optional one cached epoch warmup; BF16 forward',
            selection='8 clean validation600 epoch checks per recipe; best macroF1 at.5; clean threshold.1:.01:.9. Screen5 recipes incl B4 on SAME validation600 x13conditions; normal pooledFPR5%, maximize recall then clean accuracy then fixed B4,E8,L8,W8,R8 order. Final calibration600 excluded from candidate selection.',
            final='Selected recipe seed42 reused, train43/44 fresh fromImageNet; 3model median probability minus clean thresholds. Freeze calibration raw/fpr5/fpr2 then test3000x13.',
            test_access='Only chosen ensemble tested; all candidates not tested. Existing B4/CNN test evidence already observed, therefore reused diagnostic test, not unseen external validation.',
            lr_groups_R8='Embed0,blocks1..12,norm+head13; lr*0.75^(13-layer). No decay on1D/bias/pos/cls forR8; other recipes retain baseline all-parameter WD.',
            gui_sha256=sha(ROOT/'desktop/active_model.json'),
            scripts={n:sha(ROOT/n) for n in ['experiment_vit_tuning.py','experiment_vit.py','experiment_literature_expansion.py']},
            references=['https://github.com/facebookresearch/deit/blob/main/main.py','https://github.com/huggingface/pytorch-image-models/blob/main/timm/optim/_param_groups.py'],
            limits=['Recipe values are project search choices, not published steel-specific optimal values.',
                'Multiple parameters vary in some recipes; no isolated causal attribution for each parameter.',
                'One seed screening and reused validation can overfit model selection; final three seeds are not independent datasets.',
                '8 cached epochs double exposures vs prior4: training compute is not matched.',
                'Epoch means traversal of4cachedviews, not one exposure per original.',
                'No factory batch IDs/external test, synthetic corruptions and balanced test.',
                'No review exclusion, LLM or GUI replacement.']))
    protocol=read(OUT/'protocol.json')
    for n,h in protocol['scripts'].items():assert sha(ROOT/n)==h
    assert sha(OUT/'manifest.json')==protocol['manifest_sha256']
    assert sha(OLD/'frozen.json')==protocol['baseline_sha256']
    assert sha(BASE/'frozen.json')==protocol['cnn_sha256']
    assert sha(OLD/'imagenet_initialization.pth')==protocol['initialization_sha256']
    if (OUT/'completed.json').exists():print('ALREADY COMPLETE');return
    x=np.load(BASE/'D4/training_images.npy',mmap_mode='r');y=np.load(BASE/'D4/training_labels.npy')
    assert np.array_equal(y,np.repeat([r['label'] for r in manifest['train']],4))
    vx,vy=load_rows(manifest['validation'])
    grid=validation_grid(manifest)
    if (OUT/'selection.json').exists():selection=read(OUT/'selection.json')
    else:
        scores={'B4':screen('B4',read(OLD/'train_seed42.json'),grid,vy)}
        for arm in RECIPES:
            info=train(arm,42,x,y,vx,vy)
            scores[arm]=screen(arm,info,grid,vy)
        order=list(scores)
        chosen=max(order,key=lambda a:(scores[a]['overall']['defect_recall'],scores[a]['clean']['accuracy'],-order.index(a)))
        selection=dict(selected=chosen,scores=scores,selection_used_test=False,selection_used_calibration=False,
            frozen_utc=datetime.now(timezone.utc).isoformat(),protocol_sha256=sha(OUT/'protocol.json'))
        save('selection.json',selection)
        print('SELECTED',chosen,flush=True)
    arm=selection['selected']
    infos=[read(OLD/f'train_seed{s}.json') if arm=='B4' else train(arm,s,x,y,vx,vy) for s in [42,43,44]]
    save('training.json',dict(selected=arm,models=infos))
    specs=[spec(arm,i) for i in infos]
    prior.OUT=OUT
    prior.status=status
    prior.resnet18=lambda weights=None:model_for(RECIPES.get(arm,{}))
    save('texture_donors.json',read(BASE/'texture_donors.json'))
    if (OUT/'frozen.json').exists():
        frozen=read(OUT/'frozen.json');assert frozen['arms']=={'TUNED':specs}
    else:
        cal=prior.infer_grid(manifest['calibration'],ALL_CONDITIONS,{'TUNED':specs},'calibration')
        scores=margins(np.stack([cal[f'TUNED_{c}_probabilities'] for c in ALL_CONDITIONS],1),specs)
        offsets=dict(raw=0.,fpr5=calibrate(scores[:,cal['truth']==0],.05),fpr2=calibrate(scores[:,cal['truth']==0],.02))
        frozen=dict(arms={'TUNED':specs},policies=offsets,selected=arm,
            selection_sha256=sha(OUT/'selection.json'),protocol_sha256=sha(OUT/'protocol.json'),
            frozen_utc=datetime.now(timezone.utc).isoformat(),selection_used_test=False)
        save('frozen.json',frozen)
    fh=sha(OUT/'frozen.json')
    data=prior.infer_grid(manifest['test'],ALL_CONDITIONS,{'TUNED':specs},'test')
    old=np.load(OLD/'test_probabilities.npz');cnn=np.load(BASE/'test_probabilities.npz');truth=data['truth']
    assert np.array_equal(truth,old['truth']) and np.array_equal(truth,cnn['truth'])
    oldf=read(OLD/'frozen.json');cnnf=read(BASE/'frozen.json')
    scores={a:margins(np.stack([d[f'{key}_{c}_probabilities'] for c in ALL_CONDITIONS],1),sp)
        for a,key,d,sp in [('TUNED','TUNED',data,specs),('B4','V4',old,oldf['arms']['V4']),('CNN','D4',cnn,cnnf['arms']['D4'])]}
    policies={'TUNED':frozen['policies'],'B4':oldf['policies'],'CNN':cnnf['policies']['D4']}
    summary,records,votes={ },[],{}
    for p in ['raw','fpr5','fpr2']:
        for a in scores:
            vv=scores[a]>=policies[a][p];votes[a+'_'+p]=vv
            for c,v in zip(ALL_CONDITIONS,vv):records.append(dict(arm=a,policy=p,condition=c,**metrics(truth,v,.5)))
        summary[p]={}
        for group,ids in [('clean',[0]),('base13',list(range(13)))]:
            summary[p][group]={a:metrics(np.tile(truth,len(ids)),votes[a+'_'+p][ids].flatten(),.5) for a in scores}
            summary[p][group]['comparisons']={f'TUNED_minus_{a}':prior.paired(votes[a+'_'+p][ids],votes['TUNED_'+p][ids],truth) for a in ['B4','CNN']}
    save('summary.json',summary);save('metrics.json',dict(records=records));np.savez_compressed(OUT/'test_decisions.npz',truth=truth,**votes)
    with (OUT/'performance.csv').open('w',newline='',encoding='utf-8-sig') as f:
        w=csv.DictWriter(f,fieldnames=list(records[0]));w.writeheader();w.writerows(records)
    assert sha(OUT/'frozen.json')==fh
    assert sha(ROOT/'desktop/active_model.json')==protocol['gui_sha256']
    save('completed.json',dict(completed_utc=datetime.now(timezone.utc).isoformat(),selected=arm,gui_unchanged=True,
        seconds=time.time()-start,frozen_sha256=fh,test_probabilities_sha256=sha(OUT/'test_probabilities.npz')))
    status('complete',selected=arm)
    print('FINAL',vit.json.dumps(summary['fpr5'],ensure_ascii=False),flush=True)


if __name__=='__main__':main()
