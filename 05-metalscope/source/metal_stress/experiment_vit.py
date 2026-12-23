"""Matched-data DeiT-Tiny vs existing D4 ResNet18, no GUI deployment."""
import csv
import json
import time
from datetime import datetime, timezone

import numpy as np
import timm
import torch
from torch import nn

import experiment_full_dataset as full
import experiment_literature_expansion as prior
from experiment_augmentation import ALL_CONDITIONS, load_rows
from experiment_matched_fpr import calibrate, margins
from pilot_agent import ROOT, DEVICE, metrics

OUT = ROOT / 'vit_comparison_20261008_v1'
BASE = prior.OUT
MODEL = 'deit_tiny_patch16_224.fb_in1k'
SEEDS = [42, 43, 44]
read, sha = full.read, full.sha


def save(name, obj):
    (OUT / name).write_text(json.dumps(obj, ensure_ascii=False, indent=2), encoding='utf-8')


class SteelViT(nn.Module):
    def __init__(self, pretrained=False):
        super().__init__()
        self.backbone = timm.create_model(MODEL, pretrained=pretrained,
            img_size=(128, 800), num_classes=0)
        self.fc = nn.Linear(self.backbone.num_features, 2)

    def forward(self, x):
        # BF16 mixed precision on RTX4090; return FP32 logits for the shared loss.
        with torch.autocast(device_type=DEVICE, dtype=torch.bfloat16, enabled=DEVICE == 'cuda'):
            y = self.fc(self.backbone(x))
        return y.float()


def factory(weights=None):
    model = SteelViT(False)
    if weights is not None:
        model.load_state_dict(torch.load(OUT / 'imagenet_initialization.pth', weights_only=True))
    return model


def main():
    started = time.time()
    OUT.mkdir(exist_ok=True)
    assert read(BASE / 'completed.json')['gui_unchanged']
    if not (OUT / 'protocol.json').exists():
        manifest = read(BASE / 'manifest.json')
        groups = [set(r['pixel_sha256'] for r in manifest[s]) for s in ['train','validation','calibration','test']]
        assert all(not a & b for i,a in enumerate(groups) for b in groups[i+1:])
        save('manifest.json', manifest)
        model = SteelViT(True)
        torch.save(model.state_dict(), OUT / 'imagenet_initialization.pth')
        parameters = sum(p.numel() for p in model.parameters())
        del model
        save('protocol.json', {
            'created_utc': datetime.now(timezone.utc).isoformat(),
            'model': MODEL, 'parameters': parameters, 'timm_version': timm.__version__,
            'source': 'Severstal only, normal vs any annotated defect; NEU unused',
            'source_counts': manifest['source_counts'], 'seeds': SEEDS,
            'manifest_sha256': sha(OUT / 'manifest.json'),
            'training_cache': str(BASE / 'D4/training_images.npy'),
            'training_labels_sha256': sha(BASE / 'D4/training_labels.npy'),
            'cache_provenance_sha256': sha(BASE / 'D4/prepared.json'),
            'baseline': 'D4 three-seed ResNet18 ensemble from literature_expansion_20261008_v1',
            'baseline_frozen_sha256': sha(BASE / 'frozen.json'),
            'initialization_sha256': sha(OUT / 'imagenet_initialization.pth'),
            'input_size_hw': [128,800], 'patch_size':16, 'patch_tokens':400,
            'position_embedding': 'timm resamples pretrained 14x14 grid to8x50, no square resize/crop',
            'normalization': 'ImageNet RGB mean/std, gray replicated3channels, same as CNN',
            'augmentation': 'Exact D4 cached4views/source incl weak background texture; online H/V flips',
            'mixup': {'pairing':'defect_only','alpha':.2,'batch_probability':.2},
            'training': {'epochs':4,'updates':4184,'presentations':133888,'batch_size':32,
                'optimizer':'AdamW lr2e-4 weight_decay1e-4, cosine8 validation checks; full-layer fine-tuning',
                'precision':'BF16 autocast forward, FP32 parameters/logits'},
            'selection': 'Highest clean validation600 macroF1 at.5, then threshold.1:.01:.9 on same validation; no test selection',
            'calibration': 'Separate600 originals, pooled13condition normal FPR targets5% and2%, raw also reported',
            'test': {'originals':3000,'normal':1500,'defect':1500,'conditions':ALL_CONDITIONS,
                'transforms':'Identical prior.transformed, native resolution before800x128; seed480000+sourceindex'},
            'gui_sha256':sha(ROOT/'desktop/active_model.json'),
            'scripts': {n:sha(ROOT/n) for n in ['experiment_vit.py','experiment_full_dataset.py','experiment_literature_expansion.py']},
            'references':['https://huggingface.co/timm/deit_tiny_patch16_224.fb_in1k','https://github.com/facebookresearch/deit','https://arxiv.org/abs/2012.12877'],
            'limits':['Shared data/exposures/optimizer, not parameter count, FLOPs or precision matched.',
                'DeiT uses patch projection convolution but feature backbone is transformer, not CNN.',
                'Single fixed learning recipe is not a tuned ViT optimum or complete architecture benchmark.',
                'Previously studied balanced dataset, no independent factory batch validation.',
                '39000 transformed test inputs are correlated views of3000originals.',
                'CNN historical evidence already observed; protocol predeclared before this ViT test, not pristine blind research.',
                'No review exclusion, no LLM, no automatic model deployment.']})
    protocol=read(OUT/'protocol.json')
    assert sha(OUT/'manifest.json')==protocol['manifest_sha256']
    assert sha(BASE/'frozen.json')==protocol['baseline_frozen_sha256']
    for name,digest in protocol['scripts'].items():
        assert sha(ROOT/name)==digest
    if (OUT/'completed.json').exists():
        print('ALREADY COMPLETE',flush=True)
        return
    full.OUT, full.EPOCHS, full.resnet18 = OUT, 4, factory
    prior.OUT, prior.resnet18 = OUT, factory
    prior.status = lambda phase, **kw: save('progress.json', {'phase':phase, **kw})
    save('texture_donors.json', read(BASE/'texture_donors.json'))
    manifest=read(OUT/'manifest.json')
    x=np.load(BASE/'D4/training_images.npy',mmap_mode='r')
    y=np.load(BASE/'D4/training_labels.npy')
    assert x.shape==(33472,128,800)
    vx,vy=load_rows(manifest['validation'])
    infos=[]
    for s in SEEDS:
        path=OUT/f'train_seed{s}.json'
        if path.exists():
            info=read(path)
            assert info['model_sha256']==sha(OUT/f'model_seed{s}.pth')
            assert info['protocol_sha256']==sha(OUT/'protocol.json')
        else:
            print('BEGIN VIT TRAIN',s,flush=True)
            info=full.train_one(s,x,y,vx,vy)
        assert info['total_updates']==4184 and info['total_training_presentations']==133888
        infos.append(info)
    save('training.json',{'models':infos})
    specs=[{'seed':i['seed'],'threshold':i['threshold'],'sha256':i['model_sha256'],
        'path':str((OUT/f'model_seed{i["seed"]}.pth').relative_to(ROOT))} for i in infos]
    if (OUT/'frozen.json').exists():
        frozen=read(OUT/'frozen.json')
        assert frozen['arms']=={'V4':specs}
    else:
        cal=prior.infer_grid(manifest['calibration'],ALL_CONDITIONS,{'V4':specs},'calibration')
        scores=margins(np.stack([cal[f'V4_{c}_probabilities'] for c in ALL_CONDITIONS],axis=1),specs)
        offsets={'raw':0.,'fpr5':calibrate(scores[:,cal['truth']==0],.05),'fpr2':calibrate(scores[:,cal['truth']==0],.02)}
        frozen={'arms':{'V4':specs},'policies':offsets,'selection_used_test':False,
            'protocol_sha256':sha(OUT/'protocol.json'),'frozen_utc':datetime.now(timezone.utc).isoformat()}
        save('frozen.json',frozen)
    digest=sha(OUT/'frozen.json')
    test=prior.infer_grid(manifest['test'],ALL_CONDITIONS,{'V4':specs},'test')
    cnn=np.load(BASE/'test_probabilities.npz',allow_pickle=False)
    truth=test['truth']
    assert np.array_equal(truth,cnn['truth'])
    cnnf=read(BASE/'frozen.json')
    scores={a:margins(np.stack([data[f'{a}_{c}_probabilities'] for c in ALL_CONDITIONS],axis=1),sp)
        for a,data,sp in [('V4',test,specs),('D4',cnn,cnnf['arms']['D4'])]}
    summary,records,votes={},[],{}
    for policy in ['raw','fpr5','fpr2']:
        for arm in scores:
            offset=frozen['policies'][policy] if arm=='V4' else cnnf['policies']['D4'][policy]
            votes[arm+'_'+policy]=scores[arm]>=offset
            for c,v in zip(ALL_CONDITIONS,votes[arm+'_'+policy]):
                records.append({'arm':arm,'policy':policy,'condition':c,**metrics(truth,v,.5)})
        summary[policy]={}
        for group,indexes in [('clean',[0]),('base13',list(range(13)))]:
            summary[policy][group]={a:metrics(np.tile(truth,len(indexes)),votes[a+'_'+policy][indexes].flatten(),.5) for a in scores}
            summary[policy][group]['ViT_minus_CNN']=prior.paired(votes['D4_'+policy][indexes],votes['V4_'+policy][indexes],truth)
    save('summary.json',summary)
    save('metrics.json',{'records':records})
    np.savez_compressed(OUT/'test_decisions.npz',truth=truth,**votes)
    with (OUT/'performance.csv').open('w',newline='',encoding='utf-8-sig') as f:
        writer=csv.DictWriter(f,fieldnames=list(records[0])); writer.writeheader(); writer.writerows(records)
    assert sha(OUT/'frozen.json')==digest
    assert sha(ROOT/'desktop/active_model.json')==protocol['gui_sha256']
    save('completed.json',{'completed_utc':datetime.now(timezone.utc).isoformat(),'seconds':time.time()-started,
        'gui_unchanged':True,'frozen_sha256':digest,'test_probabilities_sha256':sha(OUT/'test_probabilities.npz')})
    print('FINAL',json.dumps(summary['fpr5'],ensure_ascii=False),flush=True)


if __name__=='__main__':
    main()
