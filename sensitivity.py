"""Repeat the RQ2/RQ3 results under different analysis choices.

Usage: python3 sensitivity.py <repos_dir> <out_dir>
"""
import contextlib, io, os, sys, tempfile
import numpy as np, pandas as pd
from scipy import stats as st
import analyze


def partial_spearman(x, y, z):
    x, y, z = (st.rankdata(v) for v in (x, y, z))
    res = lambda u: u - np.polyval(np.polyfit(z, u, 1), z)
    return np.corrcoef(res(x), res(y))[0, 1]


def cliff(a, b): return 2 * st.mannwhitneyu(a, b).statistic / (len(a) * len(b)) - 1


def summarize(files, outcome="commits"):
    d, p, fo, cc = [], [], [], []
    for _, g in files.groupby(["app", "idx"]):
        if (g.commits > 0).sum() < 20: continue
        a, b = g[g.in_cycle == 1][outcome], g[g.in_cycle == 0][outcome]
        if min(len(a), len(b)) >= 5:
            d.append(cliff(a, b)); p.append(st.mannwhitneyu(a, b).pvalue)
        fo.append(partial_spearman(g.fan_out, g[outcome], g.nloc)); cc.append(partial_spearman(g.wmc, g[outcome], g.nloc))
    return dict(intervals=len(d), cyclic_more=sum(x > 0 for x in d), p_below_05=sum(x < .05 for x in p),
                cliff_median=np.median(d), fan_out_partial=np.median(fo), fan_out_positive=sum(x > 0 for x in fo), complexity_partial=np.median(cc))


def run(repos, raw=False, **settings):
    old = {k: getattr(analyze, k) for k in settings}; build = analyze.build_graph
    for k, v in settings.items(): setattr(analyze, k, v)
    if raw: analyze.build_graph = lambda *a, **k: (lambda r, f, o: (r, r, o))(*build(*a, **k))
    try:
        with tempfile.TemporaryDirectory() as t, contextlib.redirect_stdout(io.StringIO()):
            analyze.main(repos, t); return pd.read_csv(os.path.join(t, "files.csv"))
    finally:
        analyze.build_graph = build
        for k, v in old.items(): setattr(analyze, k, v)


if __name__ == "__main__":
    repos, out = sys.argv[1:3]; rows = []
    base = run(repos)
    rows.append(dict(variant="main analysis", **summarize(base)))
    rows.append(dict(variant="outcome: changed lines", **summarize(base, "churn")))
    rows.append(dict(variant="raw import graph", **summarize(run(repos, raw=True))))
    rows.append(dict(variant="bulk commit limit 10%", **summarize(run(repos, BULK=.10))))
    rows.append(dict(variant="no bulk commit limit", **summarize(run(repos, BULK=9))))
    rows.append(dict(variant="5 dates per app", **summarize(run(repos, N_RELEASES=5))))
    rows.append(dict(variant="12 dates per app", **summarize(run(repos, N_RELEASES=12))))
    t = pd.DataFrame(rows).round(4); t.to_csv(f"{out}/sensitivity.csv", index=False); print(t.to_string())
