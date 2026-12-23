"""Train the binary CNN using every local Severstal source across protected splits.

Keeps the previous clean validation and comparison test outside training. Historical
evaluation sets other than those protected splits may become training data. Does
not activate a new GUI release or reuse old review-policy validation as new evidence.
"""
import argparse
import csv
import hashlib
import json
import math
import time
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import torch
from PIL import Image, ImageFilter
from torch import nn
from torchvision.models import ResNet18_Weights, resnet18

from pilot_agent import ROOT, DATA, DEVICE, seed, resized, loader, preprocess, probs, metrics
from experiment_augmentation import augment, load_rows, ALL_CONDITIONS
from experiment_mixup import restrict_partners, mixup_loss
from experiment_review import distortion

OUT = ROOT / 'full_dataset_20261007_v1'
SEEDS = [42, 43, 44]
EPOCHS = 2  # Two traversals of four cached views = eight presentations per source.
ALPHA, MIX_PROBABILITY = .2, .2


def read(path):
    return json.loads(Path(path).read_text(encoding='utf-8'))


def save(name, value):
    (OUT / name).write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding='utf-8')


def sha(path):
    h = hashlib.sha256()
    with Path(path).open('rb') as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b''):
            h.update(chunk)
    return h.hexdigest()


def status(phase, **extra):
    save('progress.json', {'phase': phase, 'updated_utc': datetime.now(timezone.utc).isoformat(), **extra})


def inventory_item(item):
    path, label = item
    with Image.open(path) as im:
        a = np.array(im.convert('L'))
    if a.shape != (256, 1600):
        raise ValueError(f'Unexpected source resolution: {path.name}: {a.shape}')
    return {'image': path.name, 'label': label, 'pixel_sha256': hashlib.sha256(a.tobytes()).hexdigest()}


def prepare():
    started = time.time()
    OUT.mkdir(exist_ok=True)
    positive = set()
    with (DATA / 'train.csv').open(encoding='utf-8-sig', newline='') as f:
        for row in csv.DictReader(f):
            if row['EncodedPixels'].strip():
                positive.add(row['ImageId'])
    files = sorted((DATA / 'train_images').glob('*.jpg'))
    if len(files) != 12568 or not positive <= {p.name for p in files}:
        raise ValueError('Downloaded source inventory differs from the expected 12,568 images.')
    previous = read(ROOT / 'mixup_pairing/manifest.json')
    protected_names, protected_hashes = {}, {}
    for split, rows in [('validation', previous['validation']), ('test', previous['test'])]:
        for row in rows:
            for target, key in [(protected_names, 'image'), (protected_hashes, 'pixel_sha256')]:
                if row[key] in target and target[row[key]] != split:
                    raise ValueError('Protected validation/test pixel groups overlap.')
                target[row[key]] = split
    status('inventory', source_count=len(files))
    with ThreadPoolExecutor(max_workers=6) as pool:
        records = []
        for i, row in enumerate(pool.map(inventory_item, [(p, int(p.name in positive)) for p in files])):
            named = protected_names.get(row['image'])
            group = protected_hashes.get(row['pixel_sha256'])
            if named and named != group:
                raise ValueError('Protected source contents changed.')
            row['split'] = group or 'train'
            records.append(row)
            if (i + 1) % 2000 == 0:
                print('INVENTORY', i + 1, '/', len(files), flush=True)
    groups = defaultdict(list)
    for row in records:
        groups[row['pixel_sha256']].append(row)
    for members in groups.values():
        if len({r['label'] for r in members}) != 1 or len({r['split'] for r in members}) != 1:
            raise ValueError('Conflicting duplicate labels or cross-split pixel duplicates.')
    for split in ['validation', 'test']:
        actual = {r['image']: r for r in records if r['split'] == split}
        for old in previous[split]:
            if actual[old['image']]['pixel_sha256'] != old['pixel_sha256'] or actual[old['image']]['label'] != old['label']:
                raise ValueError('Protected split labels or source pixels changed.')
    splits = {s: [r for r in records if r['split'] == s] for s in ['train', 'validation', 'test']}
    assert {r['image'] for r in previous['train']} <= {r['image'] for r in splits['train']}
    counts = {s: {'total': len(rows), 'normal': sum(r['label'] == 0 for r in rows),
                  'defect': sum(r['label'] == 1 for r in rows)} for s, rows in splits.items()}
    duplicates = [{'images': [r['image'] for r in members], 'split': members[0]['split']}
                  for members in groups.values() if len(members) > 1]
    save('manifest.json', {**splits, 'source_counts': counts, 'all_downloaded_images': len(records),
                          'pixel_duplicate_groups': duplicates, 'cross_split_pixel_overlap': 0})
    active = read(ROOT / 'desktop/active_model.json')
    for spec in active['models']:
        assert sha(ROOT / spec['path']) == spec['sha256']
    save('baseline_release.json', active)
    script_hash = sha(Path(__file__))
    save('protocol.json', {
        'source': 'Locally downloaded Severstal train_images and unmodified train.csv; NEU is not used.',
        'csv_sha256': sha(DATA / 'train.csv'), 'source_counts': counts, 'all_source_files': len(records),
        'training_items': len(splits['train']) * 4,
        'augmented_views': ['original', 'brightness+contrast', 'blur+brightness', 'noise+brightness+optional JPEG'],
        'augmentation_before_resize': True, 'training_resolution': [800, 128], 'online_flips': ['horizontal', 'vertical'],
        'seeds': SEEDS, 'model': 'ImageNet-pretrained ResNet18; full-layer binary fine tuning',
        'epochs_over_four_views': EPOCHS, 'presentations_per_original_source': 4 * EPOCHS,
        'batch_size': 32, 'optimizer': 'AdamW lr=0.0002, weight_decay=0.0001',
        'schedule': 'Cosine over eight evenly spaced validation checks',
        'mixup': {'pairing': 'defect_only', 'alpha': ALPHA, 'batch_probability': MIX_PROBABILITY,
                  'lambda': 'Beta(alpha,alpha) when batch gate is active',
                  'normal_items': 'self-paired, remain unchanged', 'partners': 'within current batch, same binary label'},
        'selection': 'Highest clean validation macro F1 at .5 among eight checks; then threshold .1:.01:.9 on same validation only. Freeze all three before test.',
        'comparison': 'Previous active three-seed release vs new three-seed majority vote; same protected test and 13 native-resolution synthetic conditions, RNG 150000+source_index.',
        'conditions': ALL_CONDITIONS, 'script_sha256': script_hash, 'device': DEVICE,
        'gpu': torch.cuda.get_device_name(0) if DEVICE == 'cuda' else None,
        'limitations': [
            'Previously evaluated 600 comparison sources are reused: diagnostic comparison, not a new untouched external test.',
            'All other source images, including some historical evaluation/calibration images, now enter training. Historical metrics do not validate this new model.',
            'No batch/production-line identifiers; pixel-hash separation does not guarantee independence of similar production images.',
            'Four augmented views are correlated presentations, not new collected sources.',
            'Same schedule and exposures per source as the small-data model, but approximately proportional additional optimizer updates; this is not compute-matched.',
            'Raw classification evaluation includes every test case; review rejection is not used to inflate accuracy.',
            'Existing review margin needs independent recalibration for the new model. No automatic GUI activation.']})
    n = len(splits['train']) * 4
    cache = np.lib.format.open_memmap(OUT / 'training_images.npy', mode='w+', dtype=np.uint8, shape=(n, 128, 800))
    labels = np.repeat([r['label'] for r in splits['train']], 4).astype(np.int64)
    aug_records = []

    def views(item):
        i, row = item
        with Image.open(DATA / 'train_images' / row['image']) as im:
            a = np.array(im.convert('L'))
        assert hashlib.sha256(a.tobytes()).hexdigest() == row['pixel_sha256']
        arrays, params = [], []
        for v in range(4):
            transformed, detail = augment(a, i, v)
            arrays.append(resized(transformed))
            params.append(detail)
        return i, row, arrays, params

    status('augmentation', training_sources=len(splits['train']), cached_items=n)
    with ThreadPoolExecutor(max_workers=6) as pool:
        for i, row, arrays, params in pool.map(views, enumerate(splits['train'])):
            cache[i * 4:i * 4 + 4] = arrays
            aug_records.extend({'index': i * 4 + v, 'source': row['image'], 'label': row['label'], 'parameters': p}
                               for v, p in enumerate(params))
            if (i + 1) % 1000 == 0:
                print('AUGMENT', i + 1, '/', len(splits['train']), flush=True)
                status('augmentation', prepared_sources=i + 1, training_sources=len(splits['train']))
    cache.flush()
    del cache
    np.save(OUT / 'training_labels.npy', labels)
    save('augmentation_manifest.json', {'records': aug_records})
    save('prepared.json', {'seconds': time.time() - started, 'protocol_sha256': sha(OUT / 'protocol.json'),
                           'cache_shape': [n, 128, 800], 'labels_sha256': sha(OUT / 'training_labels.npy')})
    print('PREPARED', counts, 'views', n, 'seconds', time.time() - started, flush=True)
    return splits


def train_one(s, x, y, vx, vy):
    seed(s)
    rng, gate_rng = np.random.default_rng(950000 + s), np.random.default_rng(960000 + s)
    model = resnet18(weights=ResNet18_Weights.DEFAULT)
    model.fc = nn.Linear(model.fc.in_features, 2)
    model.to(DEVICE)
    opt = torch.optim.AdamW(model.parameters(), lr=2e-4, weight_decay=1e-4)
    schedule = torch.optim.lr_scheduler.CosineAnnealingLR(opt, 8)
    total_steps = math.ceil(len(y) / 32) * EPOCHS
    boundaries = np.rint(np.linspace(0, total_steps, 9))[1:].astype(int).tolist()
    best, step, exposures, mixed_batches, eligible, nonself, different = -1., 0, 0, 0, 0, 0, 0
    history, losses, lambdas = [], [], []
    started = time.time()
    for epoch in range(EPOCHS):
        model.train()
        for batch, labels in loader(x, y, True):
            a, labels = preprocess(batch), labels.to(DEVICE)
            active = gate_rng.random() < MIX_PROBABILITY
            lam = float(rng.beta(ALPHA, ALPHA)) if active else 1.
            partner = torch.tensor(restrict_partners(labels.cpu().numpy(), rng.permutation(len(labels)), 'defect_only'), device=DEVICE)
            if active:
                mixed_batches += 1
                eligible += int((labels == 1).sum())
                nonself += int((partner != torch.arange(len(labels), device=DEVICE)).sum())
                different += int((labels != labels[partner]).sum())
                lambdas.append(lam)
            opt.zero_grad(set_to_none=True)
            loss = mixup_loss(model(lam * a + (1 - lam) * a[partner]), labels, partner, lam)
            loss.backward()
            opt.step()
            losses.append(loss.item())
            step += 1
            exposures += len(labels)
            if step in boundaries:
                check = boundaries.index(step) + 1
                pv = probs(model, vx, vy)
                result = metrics(vy, pv, .5)
                history.append({'check': check, 'updates': step, 'training_presentations': exposures,
                                'loss': float(np.mean(losses)), 'validation': result})
                losses = []
                if result['macro_f1'] > best:
                    best = result['macro_f1']
                    state = {k: v.detach().cpu().clone() for k, v in model.state_dict().items()}
                    selected = check
                    torch.save(state, OUT / f'best_in_progress_seed{s}.pth')
                schedule.step()
                status('training', seed=s, check=check, total_checks=8, updates=step, total_updates=total_steps,
                       validation=result, elapsed_seconds=time.time() - started)
                print(f'TRAIN seed={s} check={check}/8 updates={step}/{total_steps} val_acc={result["accuracy"]:.4f} val_F1={result["macro_f1"]:.4f} seconds={time.time()-started:.1f}', flush=True)
                model.train()
    assert step == total_steps and exposures == len(y) * EPOCHS and different == 0
    model.load_state_dict(state)
    pv = probs(model, vx, vy)
    grid = np.linspace(.1, .9, 81)
    threshold = float(grid[np.argmax([metrics(vy, pv, float(t))['macro_f1'] for t in grid])])
    path = OUT / f'model_seed{s}.pth'
    torch.save(state, path)
    np.save(OUT / f'validation_probabilities_seed{s}.npy', pv)
    info = {'seed': s, 'selected_check': selected, 'threshold': threshold, 'history': history,
            'validation_selected_threshold': metrics(vy, pv, threshold), 'model_sha256': sha(path),
            'alpha': ALPHA, 'batch_probability': MIX_PROBABILITY, 'pairing': 'defect_only',
            'total_updates': step, 'total_training_presentations': exposures, 'mixed_batches': mixed_batches,
            'eligible_mixed_defect_items': eligible, 'nonself_mixed_items': nonself, 'cross_class_pairs': different,
            'mixed_item_fraction': eligible / exposures, 'actual_mixed_batch_fraction': mixed_batches / step,
            'active_lambda_mean': float(np.mean(lambdas)), 'seconds': time.time() - started,
            'protocol_sha256': sha(OUT / 'protocol.json')}
    save(f'train_seed{s}.json', info)
    del model
    torch.cuda.empty_cache()
    return info


def predict(specs, xx, truth):
    result = []
    for spec in specs:
        path = ROOT / spec['path']
        assert sha(path) == spec['sha256']
        model = resnet18(weights=None)
        model.fc = nn.Linear(model.fc.in_features, 2)
        model.load_state_dict(torch.load(path, map_location='cpu', weights_only=True))
        model.to(DEVICE).eval()
        result.append(probs(model, xx, truth))
        del model
        torch.cuda.empty_cache()
    pp = np.array(result)
    threshold = np.array([s['threshold'] for s in specs])
    return pp, (pp >= threshold[:, None]).sum(axis=0) >= 2


def evaluate(infos, test):
    status('evaluation', condition_count=len(ALL_CONDITIONS), test_sources=len(test))
    frozen = read(OUT / 'frozen.json')
    assert frozen['protocol_sha256'] == sha(OUT / 'protocol.json')
    old = read(OUT / 'baseline_release.json')['models']
    new = [{'seed': s['seed'], 'threshold': s['threshold'], 'sha256': s['model_sha256'],
            'path': str((OUT / f'model_seed{s["seed"]}.pth').relative_to(ROOT))} for s in infos]
    native = []
    for row in test:
        with Image.open(DATA / 'train_images' / row['image']) as im:
            a = np.array(im.convert('L'))
        assert hashlib.sha256(a.tobytes()).hexdigest() == row['pixel_sha256']
        native.append(a)
    truth = np.array([r['label'] for r in test])
    predictions = {'truth': truth}
    results = []
    for c in ALL_CONDITIONS:
        def transformed(item):
            i, a = item
            if c == 'stress_blur_3':
                b = np.array(Image.fromarray(a).filter(ImageFilter.GaussianBlur(3)))
            elif c == 'stress_dark_blur':
                b = np.clip(np.array(Image.fromarray(a).filter(ImageFilter.GaussianBlur(1.5))).astype(float) * .35, 0, 255).astype(np.uint8)
            else:
                b = distortion(a, c, 150000 + i)
            return resized(b)
        with ThreadPoolExecutor(max_workers=6) as pool:
            xx = list(pool.map(transformed, enumerate(native)))
        row = {'condition': c}
        for name, specs in [('previous', old), ('full', new)]:
            pp, vote = predict(specs, xx, truth)
            predictions[f'{name}_{c}_probabilities'] = pp
            predictions[f'{name}_{c}_vote'] = vote
            row[name] = {'ensemble': metrics(truth, vote, .5),
                         'individual': [metrics(truth, p, s['threshold']) for p, s in zip(pp, specs)]}
        results.append(row)
        save('metrics.json', {'conditions': results})
        print('TEST', c, 'previous', row['previous']['ensemble'], 'full', row['full']['ensemble'], flush=True)
    np.savez_compressed(OUT / 'test_predictions.npz', **predictions)
    summary = {}
    for name in ['previous', 'full']:
        votes = np.stack([predictions[f'{name}_{c}_vote'] for c in ALL_CONDITIONS])
        summary[name] = {'aggregate': metrics(np.tile(truth, len(ALL_CONDITIONS)), votes.flatten(), .5),
                         'clean': metrics(truth, votes[0], .5),
                         'worst_condition_accuracy': min(r[name]['ensemble']['accuracy'] for r in results)}
    delta = np.stack([predictions[f'full_{c}_vote'] == truth for c in ALL_CONDITIONS]).astype(float) - np.stack([predictions[f'previous_{c}_vote'] == truth for c in ALL_CONDITIONS])
    rng = np.random.default_rng(20261007)
    boots = []
    for _ in range(2000):
        ix = np.concatenate([rng.choice(np.flatnonzero(truth == y), (truth == y).sum(), replace=True) for y in [0, 1]])
        boots.append(delta[:, ix].mean())
    summary['paired_source_accuracy_delta'] = {'mean': float(delta.mean()), 'pointwise_95pct_ci': np.quantile(boots, [.025, .975]).tolist(), 'bootstrap_samples': 2000}
    save('summary.json', summary)
    with (OUT / 'performance.csv').open('w', encoding='utf-8-sig', newline='') as f:
        w = csv.writer(f)
        w.writerow(['condition', 'model', 'n', 'accuracy', 'defect_recall', 'false_positive_rate', 'macro_f1', 'tp', 'tn', 'fp', 'fn'])
        for row in results:
            for name in ['previous', 'full']:
                m = row[name]['ensemble']
                w.writerow([row['condition'], name] + [m[k] for k in ['n', 'accuracy', 'defect_recall', 'false_positive_rate', 'macro_f1', 'tp', 'tn', 'fp', 'fn']])
    return summary


def report(summary, infos):
    p = read(OUT / 'protocol.json')
    counts = p['source_counts']
    lines = ['# Severstal 전체 데이터 CNN 학습 결과', '',
             '## 데이터 사용', '',
             '- NEU는 사용하지 않고 Severstal 정상·결함 이진 분류를 학습했다.',
             f'- 확보한 원본 {p["all_source_files"]:,}장 전체를 학습·검증·시험으로 나눴다. 시험 사진을 학습에 섞지 않았다.',
             '| 용도 | 원본 수 | 정상 | 결함 |', '|---|---:|---:|---:|']
    for s, title in [('train', '학습'), ('validation', '검증'), ('test', '비교 시험')]:
        m = counts[s]
        lines.append(f'| {title} | {m["total"]:,} | {m["normal"]:,} | {m["defect"]:,} |')
    lines.extend(['', '## 학습 방법', '',
                  '- ImageNet 사전학습 ResNet18 전체 층을 정상·결함 2개 클래스로 미세조정했다. 추가 기존모델 학습이 아니라 같은 사전학습 초기화에서 다시 학습했다.',
                  f'- 학습 원본 1장당 원본·밝기/대비·흐림/밝기·잡음/밝기/일부 JPEG의 4개 뷰: {p["training_items"]:,}개. 검증·시험에는 학습 증강을 적용하지 않았다.',
                  f'- 4개 뷰 전체를 {EPOCHS}회 학습해 모델마다 {p["training_items"]*EPOCHS:,}번 입력했다. 학습 중 수평/수직 뒤집기와 결함끼리만 MixUp을 적용했다.',
                  '- MixUp α=0.2, 배치 선택 확률 p=0.2. 정상은 자기 자신과 짝지어 변화시키지 않는다. 실제 적용 빈도는 아래 표와 학습 JSON에 기록했다.',
                  '- AdamW, 학습률 0.0002, 배치 32, 검증 8회. 깨끗한 검증 macro F1으로 체크포인트와 판정 문턱을 선택하고 세 모델을 모두 고정한 후 시험했다.',
                  '- 기존 모델과 입력 횟수/원본은 같지만 원본이 늘어 전체 업데이트 수가 늘었다. 동일 계산량 비교는 아니다.', '',
                  '| Seed | 선택 검증 회차 | 판정 문턱 | 업데이트 | 실제 MixUp 배치율 | 전체 입력 중 MixUp 대상 결함 비율 |',
                  '|---|---:|---:|---:|---:|---:|'])
    for m in infos:
        lines.append(f'| {m["seed"]} | {m["selected_check"]} | {m["threshold"]:.2f} | {m["total_updates"]:,} | {m["actual_mixed_batch_fraction"]*100:.2f}% | {m["mixed_item_fraction"]*100:.2f}% |')
    lines.extend(['', '## 같은 시험 사진에서 기존 모델과 비교', '',
                  '- 시험 원본 600장에 같은 13조건을 적용했다. 평균은 7,800개 원본-조건 조합이며 독립 원본은 600장이다.',
                  '- 3개 모델의 다수결을 사용했다. 재검토로 사진을 제외하거나 영상 보정을 적용하지 않은 원시 분류 성능이다.',
                  '- 오경보율=정상 사진 중 결함으로 잘못 예측한 비율. 결함 검출률=결함 사진 중 결함으로 예측한 비율.', '',
                  '| 평가 | 모델 | 정확도 | 결함 검출률 | 오경보율 |', '|---|---|---:|---:|---:|'])
    for scope, title in [('clean', '원본'), ('aggregate', '13조건 평균')]:
        for name, label in [('previous', '기존 2,400장'), ('full', f'전체 학습 {counts["train"]["total"]:,}장')]:
            m = summary[name][scope]
            lines.append(f'| {title} | {label} | {m["accuracy"]*100:.2f}% | {m["defect_recall"]*100:.2f}% | {m["false_positive_rate"]*100:.2f}% |')
    ci = summary['paired_source_accuracy_delta']
    lines.extend(['', f'- 13조건 평균 정확도 차이: {ci["mean"]*100:+.2f}%p. 원본별 짝지은 2,000회 부트스트랩 95% 구간 [{ci["pointwise_95pct_ci"][0]*100:+.2f}, {ci["pointwise_95pct_ci"][1]*100:+.2f}]%p.',
                  '', '## 해석 범위와 적용 상태', '',
                  '- 비교 시험 600장은 이전에도 평가한 자료다. 새 외부 현장 시험의 성능으로 주장하지 않는다.',
                  '- 과거 다른 시험/보정에 썼던 일부 사진이 이번에는 학습으로 들어간다. 새 모델의 근거로 과거 보고서 숫자를 그대로 사용하면 안 된다.',
                  '- 전체 학습 원본의 정상/결함 비율은 데이터셋 비율이다. 비교 시험은 정상·결함 300장씩 균형 표본이다.',
                  '- 파일명과 디코딩 픽셀 해시로 학습·검증·시험 중복을 점검했다. 제조 배치 정보가 없어 유사 시편 간 독립성까지 보장하지 못한다.',
                  '- 증강 영상과 인공 열화 시험은 실제 현장의 다양한 기계 결함을 대체하지 못한다.',
                  '- 새 CNN 체크포인트를 별도로 저장했다. GUI 활성 모델과 재검토 기준은 이번 학습 작업에서 교체하지 않았다. 새 점수 분포에 맞는 재검토 기준은 별도 독립 자료로 검증해야 한다.',
                  '', '## 재현', '',
                  '```powershell', '.venv-stress/Scripts/python.exe metal_stress/experiment_full_dataset.py --resume', '```',
                  '', '- manifest.json: 전체 원본과 분할·정상/결함 라벨·픽셀 해시',
                  '- augmentation_manifest.json: 4개 뷰별 실제 변형 값',
                  '- train_seed42/43/44.json: 학습 이력, 실제 MixUp 빈도, 검증 성능',
                  '- frozen.json: 시험 전 동결한 모델·설정 해시',
                  '- performance.csv, metrics.json, test_predictions.npz: 조건별 성능·확률·판정',
                  '- summary.json: 비교 요약·부트스트랩 구간', ''])
    (OUT / 'report.md').write_text('\n'.join(lines), encoding='utf-8')


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--resume', action='store_true')
    parser.add_argument('--phase', choices=['prepare', 'train', 'evaluate', 'all'], default='all')
    args = parser.parse_args()
    started = time.time()
    if not args.resume and (OUT / 'prepared.json').exists():
        raise ValueError('Prepared experiment exists; use --resume to preserve it.')
    if args.resume and (OUT / 'prepared.json').exists():
        manifest = read(OUT / 'manifest.json')
        assert read(OUT / 'prepared.json')['protocol_sha256'] == sha(OUT / 'protocol.json')
    else:
        manifest = prepare()
    if args.phase == 'prepare':
        return
    x = np.load(OUT / 'training_images.npy', mmap_mode='r')
    y = np.load(OUT / 'training_labels.npy')
    assert len(x) == len(y) == len(manifest['train']) * 4
    assert np.array_equal(y, np.repeat([r['label'] for r in manifest['train']], 4))
    vx, vy = load_rows(manifest['validation'])
    infos = []
    for s in SEEDS:
        path = OUT / f'train_seed{s}.json'
        if args.resume and path.exists():
            info = read(path)
            assert info['protocol_sha256'] == sha(OUT / 'protocol.json')
            assert info['model_sha256'] == sha(OUT / f'model_seed{s}.pth')
        elif args.phase == 'evaluate':
            raise ValueError('Evaluation requested before all training seeds completed.')
        else:
            info = train_one(s, x, y, vx, vy)
        infos.append(info)
    save('training.json', {'models': infos})
    if not (OUT / 'frozen.json').exists():
        save('frozen.json', {'frozen_at_utc': datetime.now(timezone.utc).isoformat(),
                            'protocol_sha256': sha(OUT / 'protocol.json'),
                            'models': [{'seed': m['seed'], 'sha256': m['model_sha256'], 'threshold': m['threshold']} for m in infos]})
    if args.phase == 'train':
        status('trained')
        return
    if args.resume and (OUT / 'completed.json').exists():
        print('ALREADY COMPLETED', read(OUT / 'summary.json'), flush=True)
        return
    summary = evaluate(infos, manifest['test'])
    report(summary, infos)
    save('completed.json', {'seconds_this_invocation': time.time() - started, 'summary': summary,
                            'finished_at_utc': datetime.now(timezone.utc).isoformat()})
    status('complete', summary=summary)
    print('COMPLETE', json.dumps(summary), flush=True)


if __name__ == '__main__':
    main()
