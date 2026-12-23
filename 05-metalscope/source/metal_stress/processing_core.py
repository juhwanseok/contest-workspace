"""Reference-free image processing. Functions only receive the observed image."""
import cv2
import numpy as np

METHODS=['identity','gamma_0.5','gamma_0.7','percentile','clahe','bilateral','median3','unsharp']
FEATURES=['mean','std','p10','p90','dark_fraction','saturated_fraction','normalized_laplacian','diagonal_residual']

def features(image):
    x=image.astype(np.float32)
    lap=x[1:-1,:-2]+x[1:-1,2:]+x[:-2,1:-1]+x[2:,1:-1]-4*x[1:-1,1:-1]
    residual=x[:-1,:-1]-x[1:,:-1]-x[:-1,1:]+x[1:,1:]
    p10,p90=np.percentile(x,[10,90])
    return np.array([x.mean(),x.std(),p10,p90,(x<20).mean(),(x>=250).mean(),lap.var()/(x.var()+1e-6),
                     np.median(np.abs(residual))/(2*.67449)],dtype=np.float32)

def process(image,method):
    if method=='identity': return image.copy()
    if method.startswith('gamma_'):
        exponent=float(method.split('_')[1]); lut=np.round((np.arange(256)/255.)**exponent*255).astype(np.uint8)
        return cv2.LUT(image,lut)
    if method=='percentile':
        low,high=np.percentile(image,[1,99])
        if high-low<1: return image.copy()
        return np.clip((image.astype(np.float32)-low)*(255/(high-low)),0,255).astype(np.uint8)
    if method=='clahe': return cv2.createCLAHE(clipLimit=2.,tileGridSize=(8,8)).apply(image)
    if method=='bilateral': return cv2.bilateralFilter(image,5,25,3)
    if method=='median3': return cv2.medianBlur(image,3)
    if method=='unsharp':
        base=cv2.GaussianBlur(image,(0,0),1.)
        return cv2.addWeighted(image,1.8,base,-.8,0)
    raise ValueError(method)

def choose(image,policy):
    f=features(image); node=0; nodes=policy['nodes']
    while nodes[node]['left']!=-1:
        n=nodes[node]; node=n['left'] if f[n['feature']]<=n['threshold'] else n['right']
    rewards=np.asarray(nodes[node]['rewards'])
    action=int(np.argmax(rewards)); gain=float(rewards[action]-rewards[0])
    if gain<policy['minimum_expected_gain']: action=0
    return METHODS[action],{'features':dict(zip(FEATURES,map(float,f))), 'leaf':node,
      'estimated_validation_reward_gain':gain,'selected_method':METHODS[action]}
