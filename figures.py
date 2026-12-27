"""Draw the report figures and the README image from the result files.

Usage: python3 figures.py <repos_dir> <results_dir> <figure_dir>      (needs Graphviz: sfdp)
"""
import os, posixpath, re, subprocess, sys
import matplotlib; matplotlib.use("Agg")
import matplotlib.pyplot as plt, networkx as nx, numpy as np, pandas as pd
from analyze import APPS, GENPART, build_graph, dart_files, git, read_many, root_at
from sensitivity import cliff

repos, res, fig = sys.argv[1:4]; os.makedirs(fig, exist_ok=True)
plt.rcParams.update({"font.family": "serif", "font.serif": ["Liberation Serif", "Times New Roman", "DejaVu Serif"], "font.size": 8, "axes.spines.top": False,
                     "axes.spines.right": False, "axes.linewidth": .6, "xtick.major.width": .6, "ytick.major.width": .6, "pdf.fonttype": 42})
COL = {"LocalSend": "#101c1d", "Saber": "#3d5a80", "Thunder": "#0b8288", "wger": "#9a6a00", "Hacki": "#7c8c8d"}
MARK = {"LocalSend": "o", "Saber": "s", "Thunder": "^", "wger": "D", "Hacki": "v"}
INK, GREY, HOT = "#222222", "#c4c4c4", "#e59a00"


def cycles():
    s = pd.read_csv(f"{res}/system.csv", parse_dates=["date"]); f, ax = plt.subplots(figsize=(3.45, 2.35))
    for a, g in s.groupby("app", sort=False):
        ax.plot(g.date, g.cyc_ratio * 100, color=COL[a], marker=MARK[a], ms=3.6, lw=1.2, clip_on=False)
    dy = {"LocalSend": 1.8, "Thunder": -2.2}
    for a, g in s.groupby("app", sort=False):
        ax.annotate(a, (pd.Timestamp("2027-01-20"), g.cyc_ratio.iloc[-1] * 100 + dy.get(a, 0)), color=COL[a], va="center", annotation_clip=False)
    ax.set(ylim=(0, 75), xlim=(pd.Timestamp("2021-10-01"), pd.Timestamp("2027-01-10")), ylabel="Döngüdeki dosya oranı (%)")
    ax.grid(axis="y", lw=.4, color="#e2e2e2"); ax.set_axisbelow(True); f.savefig(f"{fig}/donguler.pdf", bbox_inches="tight", pad_inches=.02); plt.close(f)


def effects():
    d = pd.read_csv(f"{res}/files.csv"); f, ax = plt.subplots(figsize=(3.45, 1.75)); names = list(APPS)
    for k, a in enumerate(names):
        v = []
        for _, g in d[d.app == a].groupby("idx"):
            if (g.commits > 0).sum() >= 20: v.append(cliff(g[g.in_cycle == 1].commits, g[g.in_cycle == 0].commits))
        y = len(names) - 1 - k; ax.plot(v, [y] * len(v), MARK[a], color=COL[a], ms=4, alpha=.75, mew=0)
        ax.plot([np.median(v)] * 2, [y - .3, y + .3], color=INK, lw=1.4)
    ax.axvline(0, color=INK, lw=.7); ax.set(yticks=range(len(names)), yticklabels=names[::-1], xlim=(-.3, 1), ylim=(-.6, len(names) - .4))
    ax.xaxis.set_major_formatter(lambda x, _: f"{x:.1f}".replace(".", ",").replace("-", "−")); ax.set_xlabel("Cliff deltası"); ax.tick_params(axis="y", length=0)
    ax.grid(axis="x", lw=.4, color="#e2e2e2"); ax.set_axisbelow(True); f.savefig(f"{fig}/etki.pdf", bbox_inches="tight", pad_inches=.02); plt.close(f)


def graph(app, tag):
    d, roots = APPS[app]; repo = f"{repos}/{d}"; root = root_at(repo, tag, roots); src = read_many(repo, tag, dart_files(repo, tag, root))
    gen = [p for p in git(repo, "ls-tree", "-r", "--name-only", tag, "--", root).splitlines() if GENPART.search(p)]
    pkg = re.search(r"^name:\s*['\"]?(\w+)", git(repo, "show", f"{tag}:{posixpath.join(posixpath.dirname(root), 'pubspec.yaml')}"), re.M)[1]
    return build_graph(src, root, pkg, read_many(repo, tag, gen) if gen else {})[1]


def wger_layout():
    A, B = graph("wger", "1.8.2"), graph("wger", "1.9.0"); U = nx.compose(A, B); idx = {n: i for i, n in enumerate(sorted(U))}
    dot = "graph{overlap=prism;K=.7;repulsiveforce=1.6;node[shape=point,width=.12];" + "".join(f"{idx[a]}--{idx[b]};" for a, b in U.edges) + "}"
    out = subprocess.run(["sfdp", "-Tplain"], input=dot, capture_output=True, text=True, check=True).stdout
    P = {int(l.split()[1]): tuple(map(float, l.split()[2:4])) for l in out.splitlines() if l.startswith("node")}
    return A, B, idx, P


def wger(A, B, idx, P):
    f, axs = plt.subplots(1, 2, figsize=(7.1, 2.75))
    for ax, G, tag in ((axs[0], A, "1.8.2"), (axs[1], B, "1.9.0")):
        big = max(nx.strongly_connected_components(G), key=len); xy = lambda n: P.get(idx[n], (0, 0))
        for a, b in G.edges:
            hot = a in big and b in big
            ax.plot(*zip(xy(a), xy(b)), color=HOT if hot else "#dedede", lw=.55 if hot else .25, alpha=.55 if hot else .8, zorder=2 if hot else 1)
        n = [v for v in G if v not in big]
        ax.scatter(*zip(*map(xy, n)), s=5, color=GREY, zorder=3, lw=0); ax.scatter(*zip(*map(xy, big)), s=13, color=HOT, zorder=4, lw=0)
        e = ("lib/helpers/errors.dart", "lib/main.dart")
        if G.has_edge(*e):
            ax.annotate("", xy(e[1]), xy(e[0]), arrowprops=dict(arrowstyle="-|>", color=INK, lw=1.3, shrinkA=2, shrinkB=2), zorder=6)
            for v, dx, dy, ha in ((e[0], 30, -13, "left"), (e[1], 26, 15, "left")):
                ax.annotate(v.split("/")[-1], xy(v), (dx, dy), textcoords="offset points", ha=ha, va="center", fontsize=8, color=INK, zorder=7,
                            arrowprops=dict(arrowstyle="-", color=INK, lw=.5), bbox=dict(boxstyle="round,pad=.15", fc="white", ec=INK, lw=.4))
        ax.set_title(f"wger {tag}: en büyük döngü {len(big)} dosya", fontsize=9, pad=3); ax.axis("off"); ax.set_aspect("equal")
    f.subplots_adjust(wspace=.02, left=0, right=1, top=.92, bottom=0); f.savefig(f"{fig}/wger.pdf", bbox_inches="tight", pad_inches=.02); plt.close(f)


def readme(A, B, idx, P):
    ground, line, dot, hot = "#064a50", "#4f8587", "#9fd3d1", "#ffb52e"
    with plt.rc_context({"font.family": "sans-serif", "font.sans-serif": ["Inter", "Helvetica Neue", "Arial", "DejaVu Sans"]}):
        f, axs = plt.subplots(1, 2, figsize=(10, 4.7), facecolor=ground)
        f.subplots_adjust(wspace=.08, left=.05, right=.97, top=.82, bottom=.04)
        for ax, G, tag in ((axs[0], A, "1.8.2"), (axs[1], B, "1.9.0")):
            big = max(nx.strongly_connected_components(G), key=len); xy = lambda n: P[idx[n]]
            for a, b in G.edges:
                h = a in big and b in big
                ax.plot(*zip(xy(a), xy(b)), color=hot if h else line, lw=.9 if h else .4, alpha=.75 if h else .55, zorder=2 if h else 1)
            n = [v for v in G if v not in big and idx[v] in P]          # files without any dependency have no position
            ax.scatter(*zip(*map(xy, n)), s=9, color=dot, zorder=3, lw=0); ax.scatter(*zip(*map(xy, big)), s=30, color=hot, zorder=4, lw=0)
            e = ("lib/helpers/errors.dart", "lib/main.dart")
            if G.has_edge(*e):
                ax.annotate("", xy(e[1]), xy(e[0]), arrowprops=dict(arrowstyle="-|>", color="white", lw=2.2, mutation_scale=16, shrinkA=2, shrinkB=2), zorder=6)
                for v, dx, dy in ((e[0], 92, -58), (e[1], 92, 72)):
                    ax.annotate(v.split("/")[-1], xy(v), (dx, dy), textcoords="offset points", ha="left", va="center", fontsize=10.5, weight="medium",
                                color=ground, zorder=7, bbox=dict(boxstyle="round,pad=.3", fc="white", ec="none"),
                                arrowprops=dict(arrowstyle="-", color="white", lw=.8, shrinkB=3))
            ax.set_title(f"wger {tag}", loc="left", fontsize=11, color=dot, pad=27)
            ax.text(0, 1.02, f"Largest cycle: {len(big)} files", transform=ax.transAxes, fontsize=15, weight="semibold", color="white", va="bottom")
            x, y = zip(*P.values()); box = ax.get_window_extent(); h = (max(y) - min(y)) / 2 + .2; w = h * box.width / box.height
            cx, cy = (min(x) + max(x)) / 2, (min(y) + max(y)) / 2; ax.set(xlim=(cx - w, cx + w), ylim=(cy - h, cy + h)); ax.axis("off")
        f.savefig(f"{fig}/readme.png", dpi=200, facecolor=ground); plt.close(f)


cycles(); effects(); layout = wger_layout(); wger(*layout); readme(*layout)
