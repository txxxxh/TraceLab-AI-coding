import random
from statistics import mean
from .engine import predict


def replay(policy, seed, trace=None):
    rng = random.Random(seed)
    # A job is (id, arrival, duration, deadline, tenant, memory, critical).
    jobs = []
    for tick in range(120):
        for _ in range(rng.randrange(4 if tick % 30 < 10 else 2)):
            duration = rng.randint(1, 9)
            tenant = rng.randrange(3)
            critical = int(rng.random() < .3)
            deadline = tick + duration + rng.randint(2, 9 if critical else 20)
            jobs.append((len(jobs), tick, duration, deadline, tenant, rng.randint(1, 4), critical))
    pending = []
    running = []
    completed = []
    cursor = 0
    for tick in range(150):
        running = [(j, finish) for j, finish in running if finish > tick]
        while cursor < len(jobs) and jobs[cursor][1] == tick:
            pending.append(jobs[cursor])
            cursor += 1
        while pending and len(running) < 4:
            free = 8 - sum(j[5] for j, _ in running)
            candidates = []
            for j in pending:
                ident, arrived, duration, deadline, tenant, memory, critical = j
                if memory > free:
                    continue
                active = sum(job[4] == tenant for job, _ in running)
                features = [(tick-arrived)/30, duration/9, (deadline-tick-duration)/20,
                            critical, memory/4, active/4, free/8, tenant/2]
                candidates.append((predict(policy, features), -ident, j))
            if not candidates:
                break
            score, _, job = max(candidates)
            if score <= 0:
                break
            pending.remove(job)
            finish = tick + job[2]
            running.append((job, finish))
            completed.append((job[0], tick, finish))
    starts = {ident: (start, finish) for ident, start, finish in completed}
    if trace is not None:
        trace.extend((job, starts.get(job[0])) for job in jobs)
    on_time = [int(j[0] in starts and starts[j[0]][1] <= min(j[3], 150)) for j in jobs]
    wait = mean(starts[j[0]][0]-j[1] if j[0] in starts else 150-j[1] for j in jobs)
    critical_rows = [ok for j, ok in zip(jobs, on_time) if j[6]]
    critical = mean(critical_rows) if critical_rows else 1.
    tenant_rows = [[ok for j, ok in zip(jobs, on_time) if j[4] == tenant] for tenant in range(3)]
    fairness = min((mean(rows) for rows in tenant_rows if rows), default=1.)
    throughput = sum(j[0] in starts and starts[j[0]][1] <= 150 for j in jobs)/len(jobs)
    sla = mean(on_time)
    utility = max(0, min(100, 35*sla + 35*critical + 22*fairness + 15*throughput - .4*wait))
    return dict(utility=utility, sla=sla, critical_sla=critical, fairness=fairness,
                throughput=throughput, mean_wait=wait)
