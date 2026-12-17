import json
import math
from statistics import mean


def predict(policy, features):
    value = 0.0
    for i, j, weight, threshold in policy:
        x = 1 if i == -1 else features[i]
        if j >= 0:
            x *= features[j]
        if threshold is not None:
            x = float(x > threshold)
        value += weight * x
    return value


def evaluate(policy, seeds, replay):
    if type(policy) is not list or not 1 <= len(policy) <= 48:
        raise ValueError('expected 1..48 terms')
    for i, j, w, t in policy:
        if any(type(k) is not int or not -1 <= k < 8 for k in (i, j)):
            raise ValueError('feature index')
        for v in ([w] if t is None else [w, t]):
            if type(v) not in (int, float) or not -100 <= v <= 100:
                raise ValueError('coefficient')
    rows = [replay(policy, seed) for seed in seeds]
    out = {k: mean(r[k] for r in rows) for k in rows[0]}
    out['worst'] = min(r['utility'] for r in rows)
    out['benchmark_score'] = round(.7 * out['utility'] + .3 * out['worst'], 4)
    return out
