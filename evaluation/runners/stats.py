"""Statistical comparisons, exact McNemar p-values, and clustered bootstrap CIs per CDT-DOC-016."""

from __future__ import annotations

import math
import random
from typing import Any, Dict, List, Sequence, Tuple


def exact_mcnemar_two_sided(b_improved: int, c_worsened: int) -> Optional[float]:
    """Exact two-sided binomial McNemar test over discordant pairs (n = b + c)."""
    n = b_improved + c_worsened
    if n == 0:
        return 1.0
    k = min(b_improved, c_worsened)
    tail = sum(math.comb(n, i) * (0.5 ** n) for i in range(0, k + 1))
    return min(1.0, round(2.0 * tail, 6))


def clustered_bootstrap_diff_ci(
    pairs_by_cluster: Dict[str, List[Tuple[bool, bool]]],
    *,
    seed: int = 20261213,
    resamples: int = 2000,
) -> Dict[str, Optional[float]]:
    """Cluster-resampled 95% percentile bootstrap interval (in percentage points) over parent replay families."""
    clusters = sorted(pairs_by_cluster.keys())
    if len(clusters) < 2:
        return {"ci_low_pp": None, "ci_high_pp": None}

    rng = random.Random(seed)
    deltas: List[float] = []
    n_clusters = len(clusters)
    for _ in range(resamples):
        sampled_keys = rng.choices(clusters, k=n_clusters)
        tot = 0
        c_a = 0
        c_b = 0
        for key in sampled_keys:
            for base_ok, cand_ok in pairs_by_cluster[key]:
                tot += 1
                if base_ok:
                    c_a += 1
                if cand_ok:
                    c_b += 1
        if tot > 0:
            deltas.append(((c_b - c_a) / tot) * 100.0)

    if not deltas:
        return {"ci_low_pp": None, "ci_high_pp": None}
    deltas.sort()
    lo_idx = max(0, int(0.025 * len(deltas)))
    hi_idx = min(len(deltas) - 1, int(0.975 * len(deltas)))
    return {
        "ci_low_pp": round(deltas[lo_idx], 2),
        "ci_high_pp": round(deltas[hi_idx], 2),
    }


def compute_paired_contrast(
    rows: Sequence[Dict[str, Any]],
    base_key: str,
    target_key: str,
    *,
    seed: int = 20261213,
    resamples: int = 2000,
) -> Dict[str, Any]:
    """Compute paired 2x2 table, useful/harmful reversals, net pp delta, exact McNemar p, and cluster CI."""
    eligible = [
        r for r in rows if not r.get("excluded") and base_key in r and target_key in r
    ]
    n = len(eligible)
    both_correct = 0
    improved = 0
    worsened = 0
    both_incorrect = 0
    by_cluster: Dict[str, List[Tuple[bool, bool]]] = {}

    for r in eligible:
        a = bool(r[base_key]["correct"])
        b = bool(r[target_key]["correct"])
        if a and b:
            both_correct += 1
        elif (not a) and b:
            improved += 1
        elif a and (not b):
            worsened += 1
        else:
            both_incorrect += 1
        fam = str(r.get("replay_family_id") or r["episode_id"])
        by_cluster.setdefault(fam, []).append((a, b))

    if n == 0:
        return {"planned": len(rows), "eligible_pairs": 0}

    base_acc = (both_correct + worsened) / n
    target_acc = (both_correct + improved) / n
    net_pp = (improved - worsened) / n * 100.0
    ci = clustered_bootstrap_diff_ci(by_cluster, seed=seed, resamples=resamples)

    return {
        "contrast": f"{base_key} -> {target_key}",
        "planned": len(rows),
        "eligible_pairs": n,
        "independent_clusters": len(by_cluster),
        "both_correct": both_correct,
        "improved_useful": improved,
        "worsened_harmful": worsened,
        "both_incorrect": both_incorrect,
        "base_accuracy": round(base_acc, 4),
        "target_accuracy": round(target_acc, 4),
        "useful_reversal_rate": round(improved / n, 4),
        "harmful_reversal_rate": round(worsened / n, 4),
        "net_change_pp": round(net_pp, 2),
        "exact_mcnemar_p": exact_mcnemar_two_sided(improved, worsened),
        "cluster_bootstrap_95ci_pp": [ci["ci_low_pp"], ci["ci_high_pp"]],
    }
