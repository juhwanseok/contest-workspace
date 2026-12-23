"""Fresh re-split/retraining: more old views vs two literature-derived methods.

All arms receive 16 presentations/source and equal optimizer steps. Test3000
never informs checkpoints, thresholds or candidate selection in this experiment.
"""
import argparse
import csv
import json
import time
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

import numpy as np
import requests
import torch
from PIL import Image, ImageDraw, ImageFilter
from torch import nn
from torchvision.models import resnet18

import experiment_full_dataset as full
from experiment_augmentation import ALL_CONDITIONS, augment, load_rows
from experiment_matched_fpr import calibrate, margins
from experiment_review import distortion
from literature_augmentation import literature_view, OPS
from pilot_agent import ROOT, DATA, DEVICE, resized, probs, metrics
from texture_background import background_weight, decode_mask, perturb, test_texture, TEXTURE_TESTS

OUT = ROOT / 'literature_expansion_20261008_v1'
ARMS = {'D4': {'views': 4, 'epochs': 4, 'method': 'existing'},
        'D8': {'views': 8, 'epochs': 2, 'method': 'existing'},
        'R8': {'views': 8, 'epochs': 2, 'method': 'randaugment'},
        'M8': {'views': 8, 'epochs': 2, 'method': 'augmix'}}
read, sha = full.read, full.sha


def save(name, value, folder=OUT):
    (folder / name).write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding='utf-8')


def status(phase, **kw):
    save('progress.json', {'phase': phase, 'utc': datetime.now(timezone.utc).isoformat(), **kw})


def references():
    folder = OUT / 'sources'
    folder.mkdir(exist_ok=True)
    paths = {'augmix_reference.py': 'https://raw.githubusercontent.com/google-research/augmix/master/augment_and_mix.py',
             'augmix_operations_reference.py': 'https://raw.githubusercontent.com/google-research/augmix/master/augmentations.py',
             'augmix_LICENSE': 'https://raw.githubusercontent.com/google-research/augmix/master/LICENSE',
             'randaugment_reference.py': 'https://raw.githubusercontent.com/tensorflow/tpu/master/models/official/efficientnet/autoaugment.py'}
    records = []
    for name, url in paths.items():
        response = requests.get(url, timeout=30)
        response.raise_for_status()
        (folder / name).write_bytes(response.content)
        records.append({'url': url, 'local_reference_only_not_executed': name, 'sha256': sha(folder / name)})
    save('references.json', {'accessed_local_date': '2026-10-08', 'papers': [
        {'title': 'AugMix: A Simple Data Processing Method to Improve Robustness and Uncertainty', 'venue': 'ICLR2020', 'url': 'https://arxiv.org/abs/1912.02781', 'github': 'https://github.com/google-research/augmix'},
        {'title': 'RandAugment: Practical automated data augmentation with a reduced search space', 'url': 'https://arxiv.org/abs/1909.13719', 'github': 'https://github.com/tensorflow/tpu/tree/master/models/official/efficientnet'}], 'code_snapshots': records,
        'adaptations': 'Independent implementation. Grayscale photometric-only operation pool; no spatial transforms/erasing, no color operator. Enhancement factors centered on1. AugMix width3, random depth1..3, alpha1, severity3; no JSD. RandAugment N2 M5/30. Strengths are predeclared project proposals, not published steel-specific optima.'})


def make_split():
    OUT.mkdir(exist_ok=True)
    assert read(ROOT / 'full_dataset_20261007_v1/verification.json')['status'] == 'PASS'
    old = read(ROOT / 'full_dataset_20261007_v1/manifest.json')
    inventory = sorted(old['train'] + old['validation'] + old['test'], key=lambda r: r['image'])
    annotations, classes = defaultdict(list), defaultdict(set)
    with (DATA / 'train.csv').open(encoding='utf-8-sig', newline='') as f:
        for r in csv.DictReader(f):
            if r['EncodedPixels'].strip():
                annotations[r['ImageId']].append(r['EncodedPixels'])
                classes[r['ImageId']].add(int(r['ClassId']))
    assert len(inventory) == len({r['image'] for r in inventory}) == len({r['pixel_sha256'] for r in inventory}) == 12568
    rng = np.random.default_rng(20261008)
    splits = {s: [] for s in ['train', 'validation', 'calibration', 'test']}
    for label in [0, 1]:
        rows = [dict(r) for r in inventory if r['label'] == label]
        rng.shuffle(rows)
        for i, r in enumerate(rows):
            split = 'validation' if i < 300 else 'calibration' if i < 600 else 'test' if i < 2100 else 'train'
            assert bool(classes[r['image']]) == bool(label)
            r.update(split=split, defect_classes=sorted(classes[r['image']]),
                     annotation_run_pixels=sum(int(np.fromstring(x, sep=' ', dtype=np.int64)[1::2].sum()) for x in annotations[r['image']]))
            splits[split].append(r)
    for s in splits:
        splits[s].sort(key=lambda r: r['image'])
    counts = {s: {'total': len(rows), 'normal': sum(r['label'] == 0 for r in rows),
        'defect': sum(r['label'] == 1 for r in rows),
        'defect_class_images': {str(c): sum(c in r['defect_classes'] for r in rows) for c in range(1, 5)}} for s, rows in splits.items()}
    assert [len(splits[s]) for s in splits] == [8368, 600, 600, 3000]
    save('manifest.json', {**splits, 'source_counts': counts, 'split_seed': 20261008})
    references()
    save('protocol.json', {
        'date': '2026-10-08', 'arms': ARMS, 'source_counts': counts, 'source_total': 12568,
        'source_manifest_sha256': sha(OUT / 'manifest.json'), 'csv_sha256': sha(DATA / 'train.csv'),
        'seeds': [42, 43, 44], 'model': 'ImageNet pretrained ResNet18, full-layer binary fine-tuning; all12 freshly trained. No previous steel checkpoint loaded.',
        'training_resolution': [800, 128], 'augmentation_native_resolution': [1600, 256],
        'presentations_per_model': 133888, 'updates_per_model': 4184, 'checks': 8,
        'optimizer': 'AdamW lr2e-4 wd1e-4, batch32, cosine8, horizontal/vertical flips',
        'mixup': {'alpha': .2, 'batch_probability': .2, 'pairing': 'defect_only'},
        'cached_inputs': {'D4': 33472, 'D8': 66944, 'R8': 66944, 'M8': 66944},
        'original_views': 'One unchanged original per source in every cache. First4 views byte-identical across all4 arms.',
        'additional_views': 'D8 adds4 independently sampled old photometric views; R8/M8 replace those4 with respective new methods. All8-view arms have identical source/label ordering and training randomness.',
        'texture': 'All arms retain D weak texture: p.25 per nonoriginal view, strength1..3 gray, scale4..10 nativepx, normal TRAIN donors only, annotation union+16px guard+16px feather. Texture RNG/donors identical across8-view arms.',
        'literature_operations': OPS, 'literature_parameters': read(OUT / 'references.json')['adaptations'],
        'selection': 'Clean validation600 selects checkpoint by macroF1 at.5, then clean per-model threshold .1:.01:.9. Separate calibration600 for pooled13-condition normal FPR5% and2%.',
        'candidate_selection': 'Before test choose highest pooled13 calibration recall at5% among D4/D8/R8/M8, tie calibration clean accuracy then fixed arm order.',
        'primary': 'Compare 13-condition classifier-only accuracy/recall/FPR at common5% calibration target; paired original-image stratified bootstrap2000 with95% pointwise CIs. Compare D8 vs D4 for extra old views; R8/M8 vs D8 for composition.',
        'test': {'originals': 3000, 'normal': 1500, 'defect': 1500, 'base_conditions': ALL_CONDITIONS,
                 'extra_texture': TEXTURE_TESTS, 'seed': '480000+sourceindex', 'access': 'No test inference until ALL12 weights/thresholds and calibration selection frozen. Same test grid for all arms; label-independent transforms.'},
        'gui_sha256': sha(ROOT / 'desktop/active_model.json'),
        'scripts': {n: sha(ROOT / n) for n in ['experiment_literature_expansion.py', 'literature_augmentation.py', 'experiment_full_dataset.py', 'texture_background.py', 'experiment_augmentation.py', 'experiment_matched_fpr.py']},
        'limits': ['More cached inputs are correlated views of8368 original sources, not additional collected steel images.',
                   'New split but same previously studied dataset; not a pristine external factory test. No production-batch IDs available.',
                   'Prior models trained on many new-test images. They are excluded from this comparison and all arms start again from ImageNet.',
                   'Histograms/sharpness may obscure subtle defects. No spatial crop does not guarantee label visibility.',
                   'Texture uses training labels/masks and may introduce shortcuts. No mask or annotation overlay is CNN input.',
                   'Photometric AugMix/RandAugment adaptations are not full paper reproductions. No calibrated-probability or machinery-fault diagnosis claim.',
                   'Calibration target is empirical mean across13 transformations of300 normal originals; not a condition/future FPR guarantee.',
                   '16presentations/source equal across arms; this increases compute vs prior8presentations study. Different split/compute prevents direct causal comparison with old94.69%.',
                   'Balanced test does not match actual factory prevalence. No runtime correction/review or automatic GUI deployment.']})
    for arm, spec in ARMS.items():
        folder = OUT / arm
        folder.mkdir(exist_ok=True)
        save('protocol.json', {'arm': arm, **spec, 'root_protocol_sha256': sha(OUT / 'protocol.json')}, folder)
    print('SPLIT FROZEN', json.dumps(counts), flush=True)


def load_native(rows):
    def one(r):
        with Image.open(DATA / 'train_images' / r['image']) as im:
            a = np.array(im.convert('L'))
        import hashlib
        assert a.shape == (256, 1600) and hashlib.sha256(a.tobytes()).hexdigest() == r['pixel_sha256']
        return a
    with ThreadPoolExecutor(max_workers=6) as pool:
        return np.stack(list(pool.map(one, rows)))


def donor_number(index, view, count):
    return int(np.random.default_rng(1300700 + index * 8 + view).integers(count))


def texture_params(index, view):
    rng = np.random.default_rng(1100700 + index * 8 + view)
    return rng, view != 0 and rng.random() < .25


def make_views(a, mask, bank, index):
    outputs = {arm: [] for arm in ARMS}
    details = []
    weight = background_weight(mask)
    for v in range(8):
        if v < 4:
            native, p = augment(a, index, v)
        else:
            av = [1, 2, 3, 1][v - 4]
            native, p = augment(a, index + 1000000 + (v - 4) * 12568, av)
        rng, active = texture_params(index, v)
        di = donor_number(index, v, len(bank)) if active else None
        # Capture RNG state after gate; same residual orientation and strength for every arm.
        state = rng.bit_generator.state
        variants = {'existing': (native, p)}
        if v >= 4:
            for method in ['randaugment', 'augmix']:
                variants[method] = literature_view(a, index, v, method)
        for arm, spec in ARMS.items():
            if v >= spec['views']:
                continue
            method = spec['method'] if v >= 4 else 'existing'
            native, p = variants[method]
            if active:
                trng = np.random.default_rng()
                trng.bit_generator.state = state
                image, tex = perturb(native, bank[di], weight, trng, trng.uniform(4, 10), trng.uniform(1, 3))
                assert np.array_equal(image[mask], native[mask])
            else:
                image, tex = native, None
            outputs[arm].append(resized(image))
            details.append({'arm': arm, 'index': index * spec['views'] + v, 'source_index': index,
                            'view': v, 'method': method, 'parameters': p, 'texture_active': active,
                            'texture_donor_index': di, 'texture': tex})
    return outputs, details


def prepare_caches():
    if (OUT / 'prepared.json').exists():
        return
    manifest = read(OUT / 'manifest.json')
    rows = manifest['train']
    native = load_native(rows)
    normal_ids = np.flatnonzero(np.array([r['label'] for r in rows]) == 0)
    bank = native[normal_ids]
    assert len(bank) == 3802
    save('texture_donors.json', {'records': [rows[i] for i in normal_ids.tolist()]})
    annotations = defaultdict(list)
    with (DATA / 'train.csv').open(encoding='utf-8-sig', newline='') as f:
        for row in csv.DictReader(f):
            if row['EncodedPixels'].strip():
                annotations[row['ImageId']].append(row['EncodedPixels'])
    caches = {arm: np.lib.format.open_memmap(OUT / arm / 'training_images.npy', mode='w+', dtype=np.uint8,
                shape=(len(rows) * spec['views'], 128, 800)) for arm, spec in ARMS.items()}
    manifests = {arm: (OUT / arm / 'augmentation.jsonl').open('w', encoding='utf-8') for arm in ARMS}
    totals = {arm: Counter() for arm in ARMS}
    def one(i):
        return i, make_views(native[i], decode_mask(annotations[rows[i]['image']]), bank, i)
    status('augmentation', training_originals=len(rows))
    with ThreadPoolExecutor(max_workers=6) as pool:
        for i, (outputs, details) in pool.map(one, range(len(rows))):
            for arm, values in outputs.items():
                n = ARMS[arm]['views']
                caches[arm][i * n:(i + 1) * n] = values
            for record in details:
                arm = record['arm']
                record.update(source=rows[i]['image'], label=rows[i]['label'],
                              donor=rows[normal_ids[record['texture_donor_index']]]['image'] if record['texture_active'] else None)
                manifests[arm].write(json.dumps(record, ensure_ascii=False) + '\n')
                totals[arm]['inputs'] += 1
                totals[arm]['texture_inputs'] += int(record['texture_active'])
                totals[arm]['literature_inputs'] += int(record['method'] != 'existing')
            if (i + 1) % 500 == 0:
                print('CACHE', i + 1, '/', len(rows), flush=True)
                status('augmentation', prepared_sources=i + 1, training_originals=len(rows))
    for arm, spec in ARMS.items():
        caches[arm].flush()
        manifests[arm].close()
        np.save(OUT / arm / 'training_labels.npy', np.repeat([r['label'] for r in rows], spec['views']).astype(np.int64))
        save('prepared.json', {'counts': dict(totals[arm]), 'original_sources': len(rows),
            'root_protocol_sha256': sha(OUT / 'protocol.json'), 'augmentation_manifest_sha256': sha(OUT / arm / 'augmentation.jsonl'),
            'labels_sha256': sha(OUT / arm / 'training_labels.npy'), 'annotation_pixels_changed_by_texture': 0}, OUT / arm)
    del caches, native, bank
    save('prepared.json', {'arms': {a: dict(c) for a, c in totals.items()}})
    preview()


def preview():
    rows = read(OUT / 'manifest.json')['train']
    chosen = [next(i for i, r in enumerate(rows) if r['label'] == 0),
              next(i for i, r in enumerate(rows) if r['label'] == 1),
              min((i for i, r in enumerate(rows) if r['label'] == 1), key=lambda i: rows[i]['annotation_run_pixels'])]
    canvas = Image.new('RGB', (3200, len(chosen) * 172 + 32), 'white')
    draw = ImageDraw.Draw(canvas)
    draw.text((12, 8), 'Original / Extra old augmentation / Photometric RandAugment / Photometric AugMix -- actual CNN input, no overlays', fill='black')
    caches = {a: np.load(OUT / a / 'training_images.npy', mmap_mode='r') for a in ['D8', 'R8', 'M8']}
    for r, i in enumerate(chosen):
        yy = 32 + r * 172
        for col, (arm, view) in enumerate([('D8', 0), ('D8', 5), ('R8', 5), ('M8', 5)]):
            draw.text((col * 800 + 8, yy + 4), f'{rows[i]["image"]} label={rows[i]["label"]} classes={rows[i]["defect_classes"]} {arm} view{view}', fill='black')
            canvas.paste(Image.fromarray(caches[arm][i * 8 + view]).convert('RGB'), (col * 800, yy + 28))
    canvas.save(OUT / 'augmentation_preview.png')


def train_all():
    manifest = read(OUT / 'manifest.json')
    vx, vy = load_rows(manifest['validation'])
    arms = {}
    for arm, spec in ARMS.items():
        folder = OUT / arm
        full.OUT, full.EPOCHS = folder, spec['epochs']
        x, y = np.load(folder / 'training_images.npy', mmap_mode='r'), np.load(folder / 'training_labels.npy')
        infos = []
        for s in [42, 43, 44]:
            status('training', arm=arm, seed=s)
            path = folder / f'train_seed{s}.json'
            if path.exists():
                info = read(path)
                assert info['model_sha256'] == sha(folder / f'model_seed{s}.pth')
                assert info['protocol_sha256'] == sha(folder / 'protocol.json')
            else:
                print('BEGIN TRAIN', arm, s, flush=True)
                info = full.train_one(s, x, y, vx, vy)
            assert info['total_updates'] == 4184 and info['total_training_presentations'] == 133888 and info['cross_class_pairs'] == 0
            infos.append(info)
        save('training.json', {'models': infos}, folder)
        arms[arm] = [{'seed': i['seed'], 'threshold': i['threshold'], 'sha256': i['model_sha256'],
                      'path': str((folder / f'model_seed{i["seed"]}.pth').relative_to(ROOT))} for i in infos]
    return arms


def transformed(a, i, condition, bank):
    if condition in TEXTURE_TESTS:
        return test_texture(a, bank[donor_number(i, 9, len(bank))], i, condition)
    if condition == 'stress_blur_3':
        return np.array(Image.fromarray(a).filter(ImageFilter.GaussianBlur(3)))
    if condition == 'stress_dark_blur':
        return np.clip(np.array(Image.fromarray(a).filter(ImageFilter.GaussianBlur(1.5))).astype(float) * .35, 0, 255).astype(np.uint8)
    return distortion(a, condition, 480000 + i)


def infer_grid(rows, conditions, arms, phase):
    path = OUT / f'{phase}_probabilities.npz'
    if path.exists():
        with np.load(path, allow_pickle=False) as z:
            return {k: z[k] for k in z.files}
    native = load_native(rows)
    truth = np.array([r['label'] for r in rows])
    donors = read(OUT / 'texture_donors.json')['records']
    bank = load_native(donors) if any(c in TEXTURE_TESTS for c in conditions) else None
    models = {}
    for arm, specs in arms.items():
        models[arm] = []
        for spec in specs:
            assert sha(ROOT / spec['path']) == spec['sha256']
            m = resnet18(weights=None)
            m.fc = nn.Linear(m.fc.in_features, 2)
            m.load_state_dict(torch.load(ROOT / spec['path'], map_location='cpu', weights_only=True))
            models[arm].append(m.to(DEVICE).eval())
    values = {'truth': truth}
    for c in conditions:
        status(phase + '_inference', condition=c, sources=len(rows))
        with ThreadPoolExecutor(max_workers=6) as pool:
            xx = list(pool.map(lambda item: resized(transformed(item[1], item[0], c, bank)), enumerate(native)))
        for arm in arms:
            values[f'{arm}_{c}_probabilities'] = np.stack([probs(m, xx, truth) for m in models[arm]])
        print('INFER', phase, c, len(rows), flush=True)
    np.savez_compressed(path, **values)
    del models, native, bank
    torch.cuda.empty_cache()
    return values


def calibrate_all(arms):
    if (OUT / 'frozen.json').exists():
        frozen = read(OUT / 'frozen.json')
        assert frozen['arms'] == arms
        return frozen
    data = infer_grid(read(OUT / 'manifest.json')['calibration'], ALL_CONDITIONS, arms, 'calibration')
    y = data['truth']
    policies, validation = {}, {}
    for arm, specs in arms.items():
        scores = margins(np.stack([data[f'{arm}_{c}_probabilities'] for c in ALL_CONDITIONS], axis=1), specs)
        policies[arm] = {'raw': 0., 'fpr5': calibrate(scores[:, y == 0], .05), 'fpr2': calibrate(scores[:, y == 0], .02)}
        validation[arm] = {}
        for policy, offset in policies[arm].items():
            vote = scores >= offset
            validation[arm][policy] = {'overall': metrics(np.tile(y, 13), vote.flatten(), .5),
                                      'clean': metrics(y, vote[0], .5), 'offset': offset}
    selected = max(ARMS, key=lambda a: (validation[a]['fpr5']['overall']['defect_recall'], validation[a]['fpr5']['clean']['accuracy'], -list(ARMS).index(a)))
    save('calibration.json', {'policies': policies, 'validation': validation, 'selected_arm': selected})
    frozen = {'frozen_at_utc': datetime.now(timezone.utc).isoformat(), 'arms': arms, 'policies': policies,
              'selected_arm': selected, 'selection_used_test': False, 'protocol_sha256': sha(OUT / 'protocol.json'),
              'manifest_sha256': sha(OUT / 'manifest.json'), 'calibration_sha256': sha(OUT / 'calibration.json'),
              'calibration_scores_sha256': sha(OUT / 'calibration_probabilities.npz')}
    save('frozen.json', frozen)
    print('ALL MODELS AND CALIBRATION FROZEN', selected, flush=True)
    return frozen


def paired(a, b, y):
    rng = np.random.default_rng(20261008)
    ni = rng.choice(np.flatnonzero(y == 0), (2000, int((y == 0).sum())))
    pi = rng.choice(np.flatnonzero(y == 1), (2000, int((y == 1).sum())))
    result = {}
    for name, indexes, ids in [('accuracy', np.concatenate([ni, pi], 1), np.arange(len(y))),
                              ('defect_recall', pi, np.flatnonzero(y == 1)), ('false_positive_rate', ni, np.flatnonzero(y == 0))]:
        diff = ((b == y).astype(float) - (a == y)).mean(0) if name == 'accuracy' else (b.astype(float) - a).mean(0)
        result[name] = {'delta': float(diff[ids].mean()), 'pointwise_95pct_ci': np.quantile(diff[indexes].mean(1), [.025, .975]).tolist()}
    return result


def evaluate(frozen):
    conditions = ALL_CONDITIONS + list(TEXTURE_TESTS)
    frozen_hash = sha(OUT / 'frozen.json')
    data = infer_grid(read(OUT / 'manifest.json')['test'], conditions, frozen['arms'], 'test')
    y = data['truth']
    records, votes, summary = [], {}, {}
    for arm in ARMS:
        score = margins(np.stack([data[f'{arm}_{c}_probabilities'] for c in conditions], axis=1), frozen['arms'][arm])
        for policy, offset in frozen['policies'][arm].items():
            vv = score >= offset
            votes[arm + '_' + policy] = vv
            for c, v in zip(conditions, vv):
                records.append({'arm': arm, 'policy': policy, 'condition': c, **metrics(y, v, .5)})
    for group, indexes in [('clean', [0]), ('base13', list(range(13))), ('texture3', list(range(13, 16)))]:
        summary[group] = {}
        for policy in ['raw', 'fpr5', 'fpr2']:
            summary[group][policy] = {arm: metrics(np.tile(y, len(indexes)), votes[arm + '_' + policy][indexes].flatten(), .5) for arm in ARMS}
            summary[group][policy]['comparisons'] = {f'{b}_minus_{a}': paired(votes[a + '_' + policy][indexes], votes[b + '_' + policy][indexes], y)
                for a, b in [('D4', 'D8'), ('D8', 'R8'), ('D8', 'M8')]}
    summary['selected_arm_before_test'] = frozen['selected_arm']
    save('summary.json', summary)
    save('metrics.json', {'conditions': conditions, 'records': records})
    np.savez_compressed(OUT / 'test_decisions.npz', truth=y, **votes)
    with (OUT / 'performance.csv').open('w', newline='', encoding='utf-8-sig') as f:
        writer = csv.DictWriter(f, fieldnames=list(records[0]))
        writer.writeheader()
        writer.writerows(records)
    assert frozen_hash == sha(OUT / 'frozen.json')
    assert sha(ROOT / 'desktop/active_model.json') == read(OUT / 'protocol.json')['gui_sha256']
    save('completed.json', {'completed_at_utc': datetime.now(timezone.utc).isoformat(), 'frozen_sha256': frozen_hash,
                           'test_scores_sha256': sha(OUT / 'test_probabilities.npz'), 'gui_unchanged': True})
    print('FINAL', json.dumps(summary['base13']['fpr5'], ensure_ascii=False), flush=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--resume', action='store_true')
    args = parser.parse_args()
    if not (OUT / 'protocol.json').exists():
        make_split()
    else:
        assert args.resume, 'Existing experiment requires --resume'
    protocol = read(OUT / 'protocol.json')
    for name, digest in protocol['scripts'].items():
        assert sha(ROOT / name) == digest
    if (OUT / 'completed.json').exists():
        print('ALREADY COMPLETE', flush=True)
        return
    prepare_caches()
    arms = train_all()
    frozen = calibrate_all(arms)
    evaluate(frozen)
    status('complete', selected_arm=frozen['selected_arm'])


if __name__ == '__main__':
    main()
