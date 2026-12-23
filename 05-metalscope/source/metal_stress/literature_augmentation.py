"""Photometric adaptations of AugMix and RandAugment for binary steel inspection.

References: Hendrycks et al., ICLR2020 (arXiv:1912.02781), and Cubuk et al.,
arXiv:1909.13719. Independent implementation of their composition rules.
Operations and enhancement magnitudes are restricted for grayscale small defects;
this is not the original benchmark recipe. AugMix consistency/JSD loss is absent.
"""
import numpy as np
from PIL import Image, ImageEnhance, ImageOps

OPS = ('autocontrast', 'equalize', 'brightness', 'contrast', 'sharpness')


def operation(image, name, magnitude, rng):
    if name == 'autocontrast':
        return ImageOps.autocontrast(image), {'operation': name}
    if name == 'equalize':
        return ImageOps.equalize(image), {'operation': name}
    factor = 1. + (.9 * magnitude) * (-1 if rng.random() < .5 else 1)
    enhancer = {'brightness': ImageEnhance.Brightness, 'contrast': ImageEnhance.Contrast,
                'sharpness': ImageEnhance.Sharpness}[name]
    return enhancer(image).enhance(factor), {'operation': name, 'factor': float(factor)}


def literature_view(image, index, view, method):
    rng = np.random.default_rng(4202600 + index * 8 + view)
    original = Image.fromarray(image)
    if method == 'randaugment':
        # N=2 and M=5/30 are predeclared weak project parameters, not steel optima.
        x, chain = original.copy(), []
        for _ in range(2):
            x, detail = operation(x, str(rng.choice(OPS)), 5 / 30, rng)
            chain.append(detail)
        return np.array(x), {'method': method, 'N': 2, 'M': 5, 'M_scale': 30, 'chain': chain}
    if method != 'augmix':
        raise ValueError(method)
    # Paper/reference width3, random depth1..3, alpha1 and severity3 retained.
    weights = rng.dirichlet(np.ones(3)).astype(np.float32)
    mixing = float(rng.beta(1, 1))
    mixed = np.zeros(image.shape, dtype=np.float32)
    chains = []
    for weight in weights:
        x, chain = original.copy(), []
        for _ in range(int(rng.integers(1, 4))):
            # Signed enhancement about1 differs from reference factor .1+1.8*level/10.
            x, detail = operation(x, str(rng.choice(OPS)), float(rng.uniform(.1, 3)) / 10, rng)
            chain.append(detail)
        mixed += weight * np.asarray(x, dtype=np.float32)
        chains.append(chain)
    out = np.clip(np.rint((1 - mixing) * image.astype(np.float32) + mixing * mixed), 0, 255).astype(np.uint8)
    return out, {'method': method, 'severity': 3, 'alpha': 1., 'width': 3,
                 'mixing': mixing, 'weights': weights.tolist(), 'chains': chains, 'jsd_loss': False}
