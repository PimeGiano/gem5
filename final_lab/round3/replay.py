"""Compare fixed tie order, LRU and MRU on Round 2.3's fixed demand streams."""

from dataclasses import dataclass

from run import CASES, ROUND
from trace_io import write_csv


@dataclass
class Line:
    key: int
    last: int
    rrpv: int = 2


def simulate(keys, ways, policy):
    groups = [[] for _ in range(256)]
    misses = 0
    for sequence, key in enumerate(keys):
        group = groups[(key >> 1) % 256]
        hit = next((line for line in group if line.key == key), None)
        if hit is not None:
            hit.rrpv = max(0, hit.rrpv - 1)
            hit.last = sequence
            continue
        misses += 1
        inserted = Line(key, sequence)
        if len(group) < ways:
            group.append(inserted)
            continue
        highest = max(line.rrpv for line in group)
        tied = [i for i, line in enumerate(group) if line.rrpv == highest]
        if policy == "tie-mru":
            victim = max(tied, key=lambda i: group[i].last)
        elif policy == "tie-lru":
            victim = min(tied, key=lambda i: group[i].last)
        elif policy == "mru":
            victim = max(range(ways), key=lambda i: group[i].last)
        else:
            victim = tied[0]
        for line in group:
            line.rrpv += 3 - highest
        group[victim] = inserted
    return misses


def main():
    results = []
    reference = ROUND.parent / "round2.3/runs/reference"
    for case in CASES:
        with (reference / f"{case}.hex").open() as source:
            keys = [int(line, 16) for line in source]
        ways = int(case.rsplit("-", 1)[1])
        for policy in ("srrip", "tie-lru", "tie-mru", "mru"):
            misses = simulate(keys, ways, policy)
            results.append({"case": case, "policy": policy, "accesses": len(keys),
                            "misses": misses, "miss_rate": misses / len(keys)})
    path = ROUND / "results"
    path.mkdir(exist_ok=True)
    write_csv(path / "fixed_stream.csv", results)


if __name__ == "__main__":
    main()
