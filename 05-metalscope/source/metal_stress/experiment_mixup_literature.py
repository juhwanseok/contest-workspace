"""Literature-defined candidates, new tuning sources, untouched final test."""
import csv,hashlib,json,shutil,time
import numpy as np
from PIL import Image,ImageFilter
import torch
from torch import nn
from torchvision.models import resnet18
import experiment_mixup as mix
from pilot_agent import ROOT,DATA,DEVICE,resized,probs,metrics
from experiment_augmentation import load_rows,ALL_CONDITIONS
from experiment_review import distortion

OUT=ROOT/'mixup_literature';BASE=ROOT/'augmentation_experiment'
CANDIDATES=[{'id':'a01_p1','alpha':.1,'probability':1.,'source':'Zhang et al. 2018, section 3.1'},
 {'id':'a02_p1','alpha':.2,'probability':1.,'source':'Zhang et al. 2018, Table 1; previous trained control'},
 {'id':'a04_p1','alpha':.4,'probability':1.,'source':'Zhang et al. 2018, Table 1'},
 {'id':'a02_p02','alpha':.2,'probability':.2,'source':'Pugazhendi et al. 2026, section 3.3.2; adapted to batch-level application'}]
def save(name,obj):(OUT/name).write_text(json.dumps(obj,ensure_ascii=False,indent=2),encoding='utf-8')

def prepare():
    OUT.mkdir(exist_ok=True);base=json.loads((BASE/'manifest.json').read_text())
    old=sum([json.loads((ROOT/p).read_text())['records'] for p in ['agent_pilot/manifest.json','agent_pilot/confirmation.json','software_pilot/manifest.json','review_experiment/manifest.json']],[])+base['test']+json.loads((ROOT/'mixup_experiment/manifest.json').read_text())['test']
    names={r['image'] for r in old};hashes={r['pixel_sha256'] for r in old};positive=set();rows=[];rng=np.random.default_rng(20261005)
    with (DATA/'train.csv').open(newline='',encoding='utf-8-sig') as f:
        for r in csv.DictReader(f):
            if r['EncodedPixels'].strip():positive.add(r['ImageId'])
    for label in [0,1]:
        paths=[p for p in sorted((DATA/'train_images').glob('*.jpg')) if p.name not in names and int(p.name in positive)==label];rng.shuffle(paths);count=0
        for p in paths:
            with Image.open(p) as im:a=np.array(im.convert('L'))
            digest=hashlib.sha256(a.tobytes()).hexdigest()
            if digest in hashes:continue
            hashes.add(digest);rows.append({'image':p.name,'pixel_sha256':digest,'label':label,'split':'tuning' if count<150 else 'test'});count+=1
            if count==450:break
        assert count==450
    assert len(old)==6900
    for k in ['image','pixel_sha256']:
        assert not ({r[k] for r in old}&{r[k] for r in rows});assert len({r[k] for r in rows})==900
    save('manifest.json',{'train':base['train'],'validation':base['validation'],'records':rows,'excluded_prior_sources':6900,'overlap':0})
    save('protocol.json',{'candidates':CANDIDATES,'seeds':[42,43,44],'conditions':ALL_CONDITIONS,
      'sources':{'checkpoint_validation':600,'new_hyperparameter_tuning':300,'new_final_test':600},
      'fixed_training':'Same 9600 augmented items, 2 epochs, 600 updates, clean-validation checkpoint and threshold selection as previous runs. All seeds trained for each candidate. a02_p1 reuses exact previous artifacts.',
      'selection':'On new tuning sources: require clean ensemble accuracy >= augmentation-only minus 1pp and average FPR <= augmentation-only plus 1pp; among eligible MixUp candidates maximize 13-condition mean accuracy, break ties lower alpha then lower probability. If none eligible report no recommended setting; best average remains diagnostic only.',
      'test_lock':'Only selected candidate and augmentation-only control evaluated on new final test; selection.json written before first final-test inference.',
      'success_rule':'Final mean accuracy gain >=0.5pp, clean accuracy drop <=1pp and FPR increase <=1pp vs augmentation-only. No automatic app replacement.',
      'references':[{'title':'mixup: Beyond Empirical Risk Minimization','authors':'Zhang, Cisse, Dauphin, Lopez-Paz','venue':'ICLR 2018','url':'https://arxiv.org/pdf/1710.09412','location':'sections 2 and 3.1, Table 1','evidence':'Beta(alpha,alpha); ImageNet alpha .1-.4; ResNet .2, ResNeXt .4. Not a steel-specific optimum.'},
      {'title':'Comparative analysis of YOLO architectures for automated casting defect detection in industrial quality control','authors':'Pugazhendi et al.','venue':'Discover Mechanical Engineering 5, 131 (2026)','doi':'10.1007/s44245-026-00308-6','url':'https://link.springer.com/article/10.1007/s44245-026-00308-6','location':'section 3.3.2','evidence':'alpha=.2, p=.2; casting YOLO detection, not Severstal ResNet binary classification. Probability adapted here to whole batches; not a full reproduction.'}]})
    return base['validation'],rows

def score_candidates(rows,specifications,phase='tuning'):
    y=np.array([r['label'] for r in rows]);xx=[]
    for c in ALL_CONDITIONS:
        for i,r in enumerate(rows):
            with Image.open(DATA/'train_images'/r['image']) as im:a=np.array(im.convert('L'))
            if c=='stress_blur_3':a=np.array(Image.fromarray(a).filter(ImageFilter.GaussianBlur(3)))
            elif c=='stress_dark_blur':a=np.clip(np.array(Image.fromarray(a).filter(ImageFilter.GaussianBlur(1.5))).astype(float)*.35,0,255).astype(np.uint8)
            else:a=distortion(a,c,150000+i)
            xx.append(resized(a))
    results={};arrays={'truth':y}
    for name,folder,infos in specifications:
        pp=[]
        for info in infos:
            m=resnet18(weights=None);m.fc=nn.Linear(m.fc.in_features,2);m.load_state_dict(torch.load(folder/f'model_seed{info["seed"]}.pth',map_location='cpu',weights_only=True));m.to(DEVICE).eval()
            pp.append(probs(m,xx,np.tile(y,13)).reshape(13,len(y)));del m
        pp=np.array(pp);thresholds=np.array([i['threshold'] for i in infos]);vote=(pp>=thresholds[:,None,None]).sum(axis=0)>=2
        arrays[name+'_probabilities']=pp;arrays[name+'_vote']=vote
        results[name]={'accuracy':float((vote==y).mean()),'clean_accuracy':float((vote[0]==y).mean()),'false_positive_rate':float(vote[:,y==0].mean()),'recall':float(vote[:,y==1].mean())}
        print(phase.upper(),name,results[name],flush=True)
    np.savez_compressed(OUT/f'{phase}_predictions.npz',**arrays);save(f'{phase}_metrics.json',results);return results

def main():
    started=time.time();val,rows=prepare();x=np.load(BASE/'training_images.npy',mmap_mode='r');y=np.load(BASE/'training_labels.npy');vx,vy=load_rows(val)
    specs=[('augmentation',BASE,json.loads((BASE/'training.json').read_text())['models'])]
    for c in CANDIDATES:
        folder=ROOT/'mixup_experiment' if c['id']=='a02_p1' else OUT/c['id'];folder.mkdir(exist_ok=True)
        if c['id']=='a02_p1':infos=json.loads((folder/'training.json').read_text())['models']
        else:
            mix.OUT=folder;print('TRAIN CANDIDATE',c,flush=True)
            infos=[mix.train(s,x,y,vx,vy,c['alpha'],c['probability']) for s in [42,43,44]]
            (folder/'training.json').write_text(json.dumps({'models':infos},indent=2),encoding='utf-8')
        specs.append((c['id'],folder,infos))
    scores=score_candidates([r for r in rows if r['split']=='tuning'],specs);control=scores['augmentation']
    eligible=[c for c in CANDIDATES if scores[c['id']]['clean_accuracy']>=control['clean_accuracy']-.01 and scores[c['id']]['false_positive_rate']<=control['false_positive_rate']+.01]
    chosen=max(eligible or CANDIDATES,key=lambda c:(scores[c['id']]['accuracy'],-c['alpha'],-c['probability']))
    save('selection.json',{'selected':chosen,'eligible':bool(eligible),'eligible_ids':[c['id'] for c in eligible],'tuning_metrics':scores})
    print('LOCKED SELECTION',chosen,flush=True)
    _,folder,infos=next(s for s in specs if s[0]==chosen['id'])
    for s in [42,43,44]:shutil.copy2(folder/f'model_seed{s}.pth',OUT/f'model_seed{s}.pth')
    save('training.json',{'models':infos});mix.OUT=OUT;mix.evaluate(infos,[r for r in rows if r['split']=='test'])
    save('completed.json',{'seconds':time.time()-started});print('DONE',time.time()-started,flush=True)

if __name__=='__main__':main()
