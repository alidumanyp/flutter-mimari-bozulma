"""Answer the three research questions from the result files.

Usage: python3 stats.py <results_dir>      reads system.csv and files.csv, writes rq2.csv

S1: does the architecture erode over releases?          Spearman correlation with time, exact permutation test
S2: do files in dependency cycles change more often?    Mann-Whitney test and Cliff's delta per release interval
S3: is that only an effect of file size?                size-controlled (partial) Spearman, size-stratified delta
"""
import itertools, sys
import numpy as np, pandas as pd
from scipy import stats

MIN_CHANGED = 20     # an interval is used only if at least this many files changed in it
LARGE = 0.474        # threshold for a large Cliff's delta (Romano et al., 2006)


def spearman_exact(y):
    """Spearman correlation of y with its order, and the two-sided exact permutation p-value."""
    n = len(y); x = np.arange(n) - (n - 1) / 2; r = stats.rankdata(y); r = r - r.mean()
    scale = np.sqrt((x ** 2).sum() * (r ** 2).sum())
    if scale == 0: return np.nan, np.nan
    rho = (x * r).sum() / scale
    perm = np.array(list(itertools.permutations(r))) @ x / scale
    return rho, (np.abs(perm) >= abs(rho) - 1e-9).mean()


def partial_spearman(x, y, z):
    """Spearman correlation of x and y with the rank of z held constant."""
    x, y, z = (stats.rankdata(v) for v in (x, y, z))
    rest = lambda v: v - np.polyval(np.polyfit(z, v, 1), z)
    return np.corrcoef(rest(x), rest(y))[0, 1]


def cliff(a, b):
    return 2 * stats.mannwhitneyu(a, b).statistic / (len(a) * len(b)) - 1


def stratified_cliff(g, groups=3):
    """Cliff's delta inside equal-sized file size groups, weighted by group size."""
    rank = g.nloc.rank(method="first").astype(int) - 1      # whole numbers, so that no file moves between groups by rounding
    g = g.assign(size_group=rank * groups // len(g)); d, w = [], []
    for _, h in g.groupby("size_group"):
        a, b = h[h.in_cycle == 1].commits, h[h.in_cycle == 0].commits
        if min(len(a), len(b)) >= 3: d.append(cliff(a, b)); w.append(len(h))
    return np.average(d, weights=w) if d else np.nan


def adjusted(p, method):
    """Number of p-values below 0.05 after a correction for multiple tests."""
    p = np.sort(p); n = len(p)
    if method == "holm": q = np.maximum.accumulate(p * (n - np.arange(n)))
    else: q = np.minimum.accumulate((p * n / np.arange(1, n + 1))[::-1])[::-1]
    return int((q < .05).sum())


def main(out):
    system = pd.read_csv(f"{out}/system.csv"); files = pd.read_csv(f"{out}/files.csv")

    print("S1. Change over releases: first -> last value, Spearman rho with time, exact p")
    for app, g in system.groupby("app", sort=False):
        print(f"  {app} ({len(g)} releases)")
        for m in ("cyc_ratio", "max_scc", "prop_cost", "avg_dep", "avg_ccn"):
            rho, p = spearman_exact(g[m].to_numpy())
            print(f"    {m:10} {g[m].iloc[0]:8.3f} -> {g[m].iloc[-1]:8.3f}   rho={rho:+.2f}  p={p:.4f}")

    groups = [(k, g) for k, g in files.groupby(["app", "idx"], sort=False) if (g.commits > 0).sum() >= MIN_CHANGED]
    print(f"\nS2. Files in cycles against the others: {len(groups)} intervals, {sum(len(g) for _, g in groups)} file observations")
    rows = []
    for (app, idx), g in groups:
        a, b = g[g.in_cycle == 1].commits, g[g.in_cycle == 0].commits
        rows.append(dict(app=app, idx=idx, in_cycle=len(a), others=len(b), delta=cliff(a, b), stratified=stratified_cliff(g),
                         p=stats.mannwhitneyu(a, b).pvalue))
    t = pd.DataFrame(rows); print(t.round(4).to_string(index=False))
    print(f"  delta > 0: {(t.delta > 0).sum()}   p < 0.05: {(t.p < .05).sum()}   Benjamini-Hochberg: {adjusted(t.p, 'bh')}   "
          f"Holm: {adjusted(t.p, 'holm')}   large effect: {(t.delta >= LARGE).sum()}")
    print(f"  median delta: {t.delta.median():.2f}   within similar file sizes: {t.stratified.median():.2f}")
    finer = [np.nanmedian([stratified_cliff(g, k) for _, g in groups]) for k in (4, 5)]
    print(f"  with 4 or 5 instead of 3 size groups: {finer[0]:.2f}, {finer[1]:.2f}")
    print("  median delta per app:", t.groupby("app", sort=False).delta.median().round(2).to_dict())

    print("\nS3. Median Spearman correlation with the number of commits, before and after file size is held constant")
    rows = []
    for (app, idx), g in groups:
        for m in ("nloc", "wmc", "max_ccn", "fan_in", "fan_out", "reach", "scc_size"):
            if g[m].nunique() < 2: continue
            rows.append(dict(app=app, idx=idx, metric=m, rho=stats.spearmanr(g[m], g.commits).statistic,
                             partial=partial_spearman(g[m], g.commits, g.nloc) if m != "nloc" else np.nan))
    r = pd.DataFrame(rows); r.to_csv(f"{out}/rq2.csv", index=False)
    for m, g in r.groupby("metric", sort=False):
        print(f"  {m:9} {g.rho.median():+.2f}" + ("" if m == "nloc" else
              f"   size held constant {g.partial.median():+.2f}   positive in {(g.partial > 0).sum()}/{len(g)}"))


if __name__ == "__main__":
    main(sys.argv[1])
