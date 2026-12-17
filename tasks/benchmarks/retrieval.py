import random
import math
from statistics import mean
from .engine import predict


def replay(policy, seed, trace=None):
    rng = random.Random(seed)
    quality, coverage, stale, spent = [], [], [], []
    for q in range(64):
        budget = rng.choice([420, 640, 900])
        dense = rng.random() < .5
        docs = []
        for i in range(24):
            topic, source = rng.randrange(4), rng.randrange(9)
            grade = rng.choice([0, 0, 1, 2, 3])
            age, cost = rng.random(), rng.randrange(70, 261)
            lex = grade/3 + rng.gauss(0, .42 if dense else .18)
            sem = grade/3 + rng.gauss(0, .18 if dense else .42)
            outdated = age > .72 and q % 3 != 0
            docs.append((topic, source, grade, age, cost, lex, sem, outdated))
        remaining = budget
        selected = []
        if trace is not None:
            trace.append((budget, docs, selected))
        seen, sources = set(), set()
        gain = bad = 0
        for slot in range(5):
            candidates = []
            for i,(topic, source, grade, age, cost, lex, sem, old) in enumerate(docs):
                if cost <= remaining and source not in sources:
                    features = [lex, sem, age, cost/260, float(dense), float(topic in seen),
                                remaining/budget, float(q % 3 != 0)]
                    candidates.append((predict(policy, features), -i))
            if not candidates:
                break
            score, neg = max(candidates)
            if score <= 0:
                break
            topic, source, grade, age, cost, lex, sem, old = docs[-neg]
            selected.append(-neg)
            remaining -= cost
            sources.add(source)
            bad += old
            if not old and grade:
                gain += (2**grade-1) * (.2 if topic in seen else 1) / math.log2(slot+2)
                seen.add(topic)
        quality.append(gain / 17.9312441815)
        coverage.append(len(seen)/4)
        stale.append(bad)
        spent.append(1-remaining/budget)
    g,c,b,s = map(mean, (quality,coverage,stale,spent))
    return dict(utility=max(0,min(100, 78*g+37*c-18*b-7*s)), gain=g,
                coverage=c, outdated=b, budget_ratio=s)
