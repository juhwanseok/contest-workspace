"""Weak real-metal texture perturbation, with optional training-only protection.

Inference corruption has no mask or label argument. This is a project-specific
augmentation inspired by texture-bias research, not a paper reproduction.
"""
import cv2
import numpy as np

cv2.setNumThreads(1)
GUARD_RADIUS = 16
FEATHER_DISTANCE = 16


def decode_mask(rles, shape=(256, 1600)):
    flat = np.zeros(int(np.prod(shape)), dtype=bool)
    for rle in rles:
        values = np.fromstring(rle, sep=' ', dtype=np.int64)
        if len(values) % 2:
            raise ValueError('Invalid annotation run pairs')
        for start, length in values.reshape(-1, 2):
            if start < 1 or length < 1 or start - 1 + length > len(flat):
                raise ValueError('Annotation outside source image')
            flat[start - 1:start - 1 + length] = True
    return flat.reshape(shape, order='F')


def background_weight(mask):
    if not np.any(mask):
        return np.ones(mask.shape, dtype=np.float32)
    protected = cv2.dilate(mask.astype(np.uint8), np.ones((GUARD_RADIUS * 2 + 1,) * 2, dtype=np.uint8))
    distance = cv2.distanceTransform(1 - protected, cv2.DIST_L2, cv2.DIST_MASK_PRECISE)
    weight = np.clip(distance / FEATHER_DISTANCE, 0, 1)
    # Smoothstep with zero first derivative at both ends.
    return weight * weight * (3 - 2 * weight)


def perturb(image, donor, weight, rng, scale, strength):
    """Add zero-mean donor high-pass structure; preserve all zero-weight pixels."""
    if image.shape != donor.shape or image.shape != weight.shape:
        raise ValueError('Texture and mask resolutions must match')
    x = donor.astype(np.float32)
    x = x - cv2.GaussianBlur(x, (0, 0), scale, borderType=cv2.BORDER_REFLECT_101)
    if rng.random() < .5:
        x = np.fliplr(x)
    if rng.random() < .5:
        x = np.flipud(x)
    x = x.copy()
    sd = float(x.std())
    residual = np.zeros_like(x) if sd < .5 else np.clip((x - x.mean()) / sd, -3, 3)
    delta = residual * float(strength) * weight
    result = np.clip(np.rint(image.astype(np.float32) + delta), 0, 255).astype(np.uint8)
    assert np.array_equal(result[weight == 0], image[weight == 0])
    return result, {'scale_native_pixels': float(scale), 'target_strength_gray': float(strength),
                    'donor_residual_std': sd,
                    'actual_mean_abs_change': float(np.abs(result.astype(float) - image).mean()),
                    'changed_pixel_fraction': float((result != image).mean())}


def training_texture(image, donor, mask, index, view):
    """Keep original view intact; perturb half the other views deterministically."""
    rng = np.random.default_rng(1100700 + index * 4 + view)
    if view == 0 or rng.random() >= .5:
        return image.copy(), {'active': False}
    weight = background_weight(mask)
    output, info = perturb(image, donor, weight, rng, rng.uniform(4, 10), rng.uniform(2, 6))
    assert np.array_equal(output[mask], image[mask])
    return output, {'active': True, **info, 'protected_annotation_pixels': int(mask.sum()),
                    'zero_change_protected_fraction': float((weight == 0).mean())}


TEXTURE_TESTS = {
    'texture_fine_6': {'scale': 1.5, 'strength': 6, 'brightness': 1.},
    'texture_coarse_10': {'scale': 16., 'strength': 10, 'brightness': 1.},
    'texture_dark_coarse_10': {'scale': 16., 'strength': 10, 'brightness': .35},
}


def test_texture(image, donor, index, condition):
    """Label-independent whole-image stress transform. Never accepts GT masks."""
    spec = TEXTURE_TESTS[condition]
    rng = np.random.default_rng(2100700 + index)
    x = np.clip(image.astype(float) * spec['brightness'], 0, 255).astype(np.uint8)
    return perturb(x, donor, np.ones(image.shape, dtype=np.float32), rng,
                   spec['scale'], spec['strength'])[0]
