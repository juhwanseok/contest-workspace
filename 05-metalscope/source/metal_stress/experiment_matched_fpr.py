"""Frozen-model comparison at a calibration-set false-positive target."""
import csv
import hashlib
import json
import time
from datetime import datetime, timezone

import numpy as np
from PIL import Image

import experiment_mixup_literature as evaluator
from experiment_augmentation import ALL_CONDITIONS
from pilot_agent import ROOT, DATA

OUT = ROOT / 'matched_fpr_experiment'
TARGET = .05


def read(path):
    return json.loads(path.read_text(encoding='utf-8'))


def save(name, data):
    (OUT / name).write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding='utf-8')


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def margins(probabilities, infos):
    # >= 0 is exactly the original three-model majority vote.
    thresholds = np.array([r['threshold'] for r in infos], dtype=np.float64)
    return np.median(probabilities.astype(np.float64) - thresholds[:, None, None], axis=0)


def calibrate(normal_scores, target=TARGET):
    """Smallest boundary permitting at most floor(target*N) positive decisions.

    A strict step above the (K+1)th largest observation excludes boundary ties.
    This targets the pooled empirical rate, not a population-rate guarantee.
    """
    ordered = np.sort(np.asarray(normal_scores, dtype=np.float64).ravel())[::-1]
    assert len(ordered) and np.isfinite(ordered).all() and 0 <= target < 1
    permitted = int(np.floor(target * len(ordered) + 1e-10))
    threshold = float(np.nextafter(ordered[permitted], np.inf))
    assert int((ordered >= threshold).sum()) <= permitted
    return threshold


def self_check():
    tied = np.array([.9, .8, .8, .1])
    assert (tied >= calibrate(tied, .5)).sum() == 1
    assert (tied >= calibrate(tied, 0)).sum() == 0
    unique = np.arange(100, dtype=float)
    assert (unique >= calibrate(unique)).sum() == 5
    rng = np.random.default_rng(19)
    pp = rng.random((3, 13, 31))
    infos = [{'threshold': t} for t in [.43, .46, .46]]
    pp[:, 0, 0] = [.43, .46, .46]
    assert np.array_equal(margins(pp, infos) >= 0,
                          (pp >= np.array([.43, .46, .46])[:, None, None]).sum(0) >= 2)


def prepare():
    prior = []
    for name in ['agent_pilot/manifest.json', 'agent_pilot/confirmation.json',
                 'software_pilot/manifest.json', 'review_experiment/manifest.json',
                 'mixup_literature/manifest.json']:
        prior.extend(read(ROOT / name)['records'])
    for name in ['augmentation_experiment', 'mixup_experiment', 'mixup_pairing', 'agent_v2_validation']:
        prior.extend(read(ROOT / name / 'manifest.json')['test'])
    names = {r['image'] for r in prior}
    hashes = {r['pixel_sha256'] for r in prior}
    assert len(prior) == len(names) == len(hashes) == 9000
    positive = set()
    with (DATA / 'train.csv').open(newline='', encoding='utf-8-sig') as stream:
        for row in csv.DictReader(stream):
            if row['EncodedPixels'].strip():
                positive.add(row['ImageId'])
    rng = np.random.default_rng(20261008)
    rows = []
    for label in [0, 1]:
        paths = [p for p in sorted((DATA / 'train_images').glob('*.jpg'))
                 if p.name not in names and int(p.name in positive) == label]
        rng.shuffle(paths)
        count = 0
        for path in paths:
            with Image.open(path) as im:
                pixels = np.array(im.convert('L'))
            sha = hashlib.sha256(pixels.tobytes()).hexdigest()
            if sha in hashes:
                continue
            hashes.add(sha)
            rows.append({'image': path.name, 'label': label, 'pixel_sha256': sha,
                         'split': 'calibration' if count < 300 else 'test'})
            count += 1
            if count == 600:
                break
        assert count == 600
    for key in ['image', 'pixel_sha256']:
        assert len({r[key] for r in rows}) == 1200
        assert not ({r[key] for r in prior} & {r[key] for r in rows})
    save('manifest.json', {'records': rows, 'excluded_prior_sources': 9000,
                           'overlap_by_name': 0, 'overlap_by_decoded_pixel_hash': 0})
    return rows


def statistics(vote, truth):
    positive, negative = truth == 1, truth == 0
    return {'accuracy': float((vote == truth).mean()),
            'recall': float(vote[:, positive].mean()),
            'false_positive_rate': float(vote[:, negative].mean()),
            'clean_accuracy': float((vote[0] == truth).mean()),
            'tp': int(vote[:, positive].sum()), 'fn': int((~vote[:, positive]).sum()),
            'fp': int(vote[:, negative].sum()), 'tn': int((~vote[:, negative]).sum())}


def bootstrap(predictions, truth, repeats=10000):
    # Resample original images, retaining all 13 variants together. Class-stratified.
    # CIs are conditional on frozen checkpoints and calibration, not retraining CIs.
    rng = np.random.default_rng(20261009)
    pos = np.flatnonzero(truth == 1)
    neg = np.flatnonzero(truth == 0)
    draws = {name: {'recall': [], 'false_positive_rate': [], 'accuracy': []}
             for name in predictions}
    for _ in range(repeats):
        pi = rng.choice(pos, len(pos), replace=True)
        ni = rng.choice(neg, len(neg), replace=True)
        for name, vote in predictions.items():
            recall = vote[:, pi].mean()
            fpr = vote[:, ni].mean()
            draws[name]['recall'].append(recall)
            draws[name]['false_positive_rate'].append(fpr)
            draws[name]['accuracy'].append((recall + 1 - fpr) / 2)
    ci = {name: {metric: np.quantile(values, [.025, .975]).tolist()
                 for metric, values in metrics.items()} for name, metrics in draws.items()}
    difference = {}
    for mode in ['original', 'calibrated']:
        difference[mode] = {}
        for metric in ['recall', 'false_positive_rate', 'accuracy']:
            delta = np.array(draws['defect_only_' + mode][metric]) - np.array(draws['augmentation_' + mode][metric])
            difference[mode][metric] = np.quantile(delta, [.025, .975]).tolist()
    return {'replicates': repeats, 'unit': 'original image; all conditions kept together; class-stratified paired resampling',
            'intervals': ci, 'defect_only_minus_augmentation': difference,
            'scope': 'Pointwise percentile 95% CIs conditional on fitted checkpoints and frozen calibration thresholds.'}


def summarize(specs, calibration):
    with np.load(OUT / 'test_predictions.npz') as data:
        truth = data['truth']
        predictions = {}
        results = {}
        for name, _, infos in specs:
            scores = margins(data[name + '_probabilities'], infos)
            assert np.array_equal(scores >= 0, data[name + '_vote'])
            for mode, threshold in [('original', 0.), ('calibrated', calibration[name]['offset'])]:
                key = name + '_' + mode
                vote = scores >= threshold
                predictions[key] = vote
                results[key] = statistics(vote, truth)
                results[key]['conditions'] = [dict(condition=condition, **statistics(vote[i:i+1], truth))
                                               for i, condition in enumerate(ALL_CONDITIONS)]
    save('results.json', results)
    save('bootstrap.json', bootstrap(predictions, truth))
    np.savez_compressed(OUT / 'frozen_decisions.npz', truth=truth, **predictions)
    print('FINAL RESULTS', json.dumps({k: {m: v[m] for m in ['accuracy', 'recall', 'false_positive_rate']}
                                     for k, v in results.items()}), flush=True)


def main():
    self_check()
    OUT.mkdir(exist_ok=True)
    # Fail rather than silently overwrite a completed, already-observed test.
    assert not (OUT / 'completed.json').exists(), 'Experiment already completed'
    started = time.time()
    active = ROOT / 'desktop/active_model.json'
    active_before = digest(active)
    rows = prepare()
    specs = []
    artifacts = {}
    for name, folder in [('augmentation', ROOT / 'augmentation_experiment'),
                         ('defect_only', ROOT / 'mixup_pairing/defect_only')]:
        infos = read(folder / 'training.json')['models']
        specs.append((name, folder, infos))
        artifacts[name] = [{'seed': info['seed'], 'base_threshold': info['threshold'],
                            'path': str((folder / f'model_seed{info["seed"]}.pth').relative_to(ROOT)),
                            'sha256': digest(folder / f'model_seed{info["seed"]}.pth')} for info in infos]
    save('protocol.json', {
        'created_at': datetime.now(timezone.utc).isoformat(),
        'primary': 'Compare recall and measured FPR on fresh test sources after targeting pooled 5% FPR on independent calibration sources.',
        'target_calibration_fpr': TARGET, 'conditions': ALL_CONDITIONS,
        'source_counts': {'calibration': 600, 'test': 600, 'normal_per_split': 300, 'defect_per_split': 300},
        'score': 'median over seeds of (defect probability - original model threshold); offset 0 exactly reproduces majority vote.',
        'threshold': 'One scalar offset per ensemble, shared by every condition. Smallest representable value strictly above the (floor(.05*N)+1)th largest normal calibration score. >= decides defect; ties conservatively excluded.',
        'weighting': 'Each of the 13 synthetic conditions equally weighted; target applies to pooled normal variants, not separately to every condition.',
        'freeze': 'calibration.json written before any test inference. No retuning using test outcomes.',
        'inference': 'No runtime image correction or agent review gates; classifier-only comparison. Checkpoints reused without retraining.',
        'decision': 'Report paired recall and FPR differences and CIs; no automatic deployment. Calibration matching does not guarantee equal or <=5% test/population FPR.',
        'artifacts': artifacts, 'active_config_sha256': active_before})
    evaluator.OUT = OUT
    evaluator.score_candidates([r for r in rows if r['split'] == 'calibration'], specs, phase='calibration')
    calibration = {}
    with np.load(OUT / 'calibration_predictions.npz') as data:
        truth = data['truth']
        for name, _, infos in specs:
            scores = margins(data[name + '_probabilities'], infos)
            assert np.array_equal(scores >= 0, data[name + '_vote'])
            offset = calibrate(scores[:, truth == 0])
            calibration[name] = {'offset': offset,
                                 'effective_thresholds': [r['threshold'] + offset for r in infos],
                                 'original_metrics': statistics(scores >= 0, truth),
                                 'calibrated_metrics': statistics(scores >= offset, truth)}
    save('calibration.json', {'frozen_at': datetime.now(timezone.utc).isoformat(), 'models': calibration})
    frozen_sha = digest(OUT / 'calibration.json')
    print('FROZEN CALIBRATION', json.dumps(calibration), flush=True)
    evaluator.score_candidates([r for r in rows if r['split'] == 'test'], specs, phase='test')
    assert digest(OUT / 'calibration.json') == frozen_sha
    summarize(specs, calibration)
    assert digest(active) == active_before
    save('completed.json', {'seconds': time.time() - started,
                            'completed_at': datetime.now(timezone.utc).isoformat(),
                            'calibration_sha256': frozen_sha, 'active_config_unchanged': True})
    print('DONE', time.time() - started, flush=True)


if __name__ == '__main__':
    main()
