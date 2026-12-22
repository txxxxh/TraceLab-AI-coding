import random
from .engine import predict


def replay(policy, seed, trace=None):
    rng = random.Random(seed)
    bins = [0, 0, 12]
    inbound = [0] * 94
    forecast = 10.
    lost = demand = waste = orders = volume = holding = overflow = 0
    for day in range(90):
        arrivals = inbound[day]
        overflow += max(0, sum(bins)+arrivals-48)
        bins[2] += min(arrivals, 48-sum(bins))
        promo = int(day % 14 in (5, 6, 7))
        lag = rng.choice([1, 2, 3])
        shock = rng.random() < .08
        actual = max(0, round(rng.gauss(8+6*promo+3*(day//30)+9*shock, 3)))
        features = [sum(bins)/20, bins[0]/20, inbound[day+1]/20,
                    inbound[day+2]/20, forecast/20, lag/3, promo, (day%14)/14]
        qty = min(30, max(0, round(20*predict(policy, features))))
        inbound[day+lag] += qty
        if trace is not None:
            trace.append((lag, qty, actual))
        orders += int(qty > 0)
        volume += qty
        demand += actual
        left = actual
        for age in range(3):
            used = min(left, bins[age])
            bins[age] -= used
            left -= used
        lost += left
        waste += bins[0]
        bins = [bins[1], bins[2], 0]
        holding += sum(bins)
        forecast = .7*forecast + .3*actual
    tail = sum(bins)+sum(inbound[90:])
    cost = (6*lost + 2*waste + 3*overflow + .12*holding + 4*orders + tail)/demand
    fill = 1-lost/demand
    return dict(utility=max(0,min(100, 138-52*cost-160*max(0,.94-fill))),
                fill=fill, unit_cost=cost, expired=waste, overflow=overflow,
                committed=volume, terminal=tail)
