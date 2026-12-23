"""Portable review-risk model; input-only features, no true label/reference access."""
import numpy as np
from processing_core import FEATURES

RISK_FEATURES=['input_'+k for k in FEATURES]+['processed_'+k for k in FEATURES]+[
 'input_score_1','input_score_2','input_score_3','processed_score_1','processed_score_2','processed_score_3',
 'score_change_1','score_change_2','score_change_3','processed_vote_disagreement','processing_used']

def risk_features(before,after,scores,method):
    p=np.array([s['input_score'] for s in scores]); q=np.array([s['processed_score'] for s in scores])
    votes=[s['processed_prediction'] for s in scores]
    return np.array([before[k] for k in FEATURES]+[after[k] for k in FEATURES]+p.tolist()+q.tolist()+np.abs(q-p).tolist()+[float(len(set(votes))>1),float(method!='identity')],dtype=float)

def risk_score(vector,config):
    values=[]
    for tree in config['trees']:
        i=0
        while tree['left'][i]!=-1:
            i=tree['left'][i] if vector[tree['feature'][i]]<=tree['threshold'][i] else tree['right'][i]
        values.append(tree['risk'][i])
    return float(np.mean(values))
