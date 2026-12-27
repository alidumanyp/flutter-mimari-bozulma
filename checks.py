"""Check the measurements with separate, simpler code.

Usage: python3 checks.py <repos_dir> <results_dir>
1. Raw graph: import/export directives are read again with regular expressions instead of the syntax tree.
2. Commit counts: compared with plain `git log --name-only` for files that keep their path between two releases and have no
   part files. Git's rename detection and the analysis can still disagree, so small differences are expected.
"""
import collections, posixpath, re, sys
import networkx as nx, pandas as pd
from analyze import APPS, BULK, GEN, dart_files, git, read_many, root_at

DIRECTIVE = re.compile(r"^\s*(import|export|part)\s+([^;]+);", re.M)


def raw_graph(repo, tag, roots):
    root = root_at(repo, tag, roots); src = read_many(repo, tag, dart_files(repo, tag, root)); base = posixpath.dirname(root)
    package = re.search(r"^name:\s*['\"]?(\w+)", git(repo, "show", f"{tag}:{posixpath.join(base, 'pubspec.yaml')}"), re.M)[1]
    links, owner = [], {}
    for path, code in src.items():
        code = re.sub(r"/\*.*?\*/", "", code, flags=re.S)
        for kind, body in DIRECTIVE.findall(code):
            if re.match(r"of\b", body): continue
            for uri in re.findall(r"""['"]([^'"]+)['"]""", body):
                if uri.startswith(f"package:{package}/"): target = posixpath.join(root, uri.split("/", 1)[1])
                elif ":" in uri: continue
                else: target = posixpath.normpath(posixpath.join(posixpath.dirname(path), uri))
                if target not in src: continue
                if kind == "part": owner[target] = path
                else: links.append((path, target))
    g = nx.DiGraph(); g.add_nodes_from(p for p in src if p not in owner)
    for a, b in links:
        a, b = owner.get(a, a), owner.get(b, b)
        if a != b: g.add_edge(a, b)
    return g, set(owner.values())


repos, res = sys.argv[1:3]
system = pd.read_csv(f"{res}/system.csv"); files = pd.read_csv(f"{res}/files.csv"); same = 0
for r in system.itertuples():
    name, roots = APPS[r.app]; g, _ = raw_graph(f"{repos}/{name}", r.tag, roots)
    cycles = [c for c in nx.strongly_connected_components(g) if len(c) > 1]
    found = (g.number_of_edges(), sum(map(len, cycles)), max(map(len, cycles), default=0))
    if found == (r.raw_edges, r.raw_cyc_files, r.raw_max_scc): same += 1
    else: print("  different:", r.app, r.tag, found, (r.raw_edges, r.raw_cyc_files, r.raw_max_scc))
print(f"raw graph: same edges and cycles in {same} of {len(system)} releases")

diff = []
for app, s in system.groupby("app", sort=False):
    name, roots = APPS[app]; repo = f"{repos}/{name}"; tags = list(s.tag)
    for i, (a, b) in enumerate(zip(tags, tags[1:])):
        part = files[(files.app == app) & (files.idx == i)]; count = collections.Counter()
        log = git(repo, "log", "--no-merges", "--name-only", "--format=%x01", f"{a}..{b}", "--", *roots)
        everything = set(dart_files(repo, a, root_at(repo, a, roots)))
        kept = everything & set(dart_files(repo, b, root_at(repo, b, roots))); with_parts = raw_graph(repo, a, roots)[1]
        for block in log.split("\x01")[1:]:
            changed = {l for l in block.splitlines() if l.endswith(".dart") and not GEN.search(l)}
            if len(changed) <= BULK * len(everything): count.update(changed)
        diff += [abs(count[f] - n) for f, n in zip(part.file, part.commits) if f in kept - with_parts]
d = pd.Series(diff)
print(f"commit counts: {len(d)} files, identical {(d == 0).sum()} ({(d == 0).mean():.1%}), largest difference {d.max()}")
