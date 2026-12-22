import random
from statistics import mean
from .engine import predict


def ranks(values):
    order = sorted(range(len(values)), key=values.__getitem__)
    result = [0.] * len(values)
    for value in set(values):
        group = [i for i, index in enumerate(order) if values[index] == value]
        for i in group:
            result[order[i]] = (group[0] + group[-1]) / 2
    return result


def replay(policy, seed, trace=None):
    rng = random.Random(seed)
    held = set()
    nav = high = 1.
    drawdown = 0.
    history = [0.] * 24
    ics, turns, pnl = [], [], []
    for day in range(60):
        regime = (day // 15 + seed) % 3 - 1
        scores, returns = [], []
        for i in range(24):
            trend, cheap, flow, risk = (rng.uniform(-1, 1) for _ in range(4))
            history[i] = .65 * history[i] + .35 * trend
            flow = flow if rng.random() > .15 else 0
            signal = (regime * history[i] * 2 + .55 * cheap + .6 * flow
                      - .8 * max(0, risk) + .45 * cheap * trend)
            returns.append(.004 * signal + rng.gauss(0, .009 + risk * .003))
            scores.append(predict(policy, [history[i], cheap, flow, risk, regime,
                                            float(i in held), trend, i % 4 / 3]))
        if trace is not None:
            trace.append((scores, returns))
        a, b = ranks(scores), ranks(returns)
        cov = sum((x-11.5)*(y-11.5) for x,y in zip(a,b))
        denom = (sum((x-11.5)**2 for x in a)*1150)**.5
        ics.append(cov / denom if denom else 0.)
        picks = {max(range(g, 24, 4), key=scores.__getitem__) for g in range(4)}
        turn = len(picks - held) / 4
        held = picks
        net = mean(returns[i] for i in picks) - mean(returns) - .002 * turn
        nav *= 1 + net
        high = max(nav, high)
        drawdown = max(drawdown, 1 - nav/high)
        turns.append(turn)
        pnl.append(net)
    ic, bp = mean(ics), mean(pnl)*10000
    utility = max(0, min(100, 28 + 160*ic + 1.5*bp - 170*drawdown - 8*mean(turns)))
    return dict(utility=utility, rank_ic=ic, excess_bp=bp, turnover=mean(turns), max_drawdown=drawdown)
