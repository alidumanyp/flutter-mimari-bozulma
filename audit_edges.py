"""Draw a random sample of dependencies resolved through barrel files, with the source line behind each one.

Usage: python3 audit_edges.py <repos_dir> <output.csv>      (the verdict column is filled in by hand)
"""
import csv, posixpath, random, re, sys
from analyze import *

repos, out = sys.argv[1:3]; rng = random.Random(2027); rows = []
for app, tag in (("Thunder", "0.9.0"), ("Hacki", "v3.8.2")):
    d, roots = APPS[app]; repo = f"{repos}/{d}"; root = root_at(repo, tag, roots)
    src = read_many(repo, tag, dart_files(repo, tag, root))
    gen = [p for p in git(repo, "ls-tree", "-r", "--name-only", tag, "--", root).splitlines() if GENPART.search(p)]
    pkg = re.search(r"^name:\s*['\"]?(\w+)", git(repo, "show", f"{tag}:pubspec.yaml"), re.M)[1]
    R, F, owner = build_graph(src, root, pkg, read_many(repo, tag, gen))
    lib = lambda f: [f] + [p for p, o in owner.items() if o == f]
    for a, b in rng.sample(sorted(e for e in F.edges if not R.has_edge(*e)), 20):
        A, B = [parse(src[x]) for x in lib(a)], [parse(src[x]) for x in lib(b)]
        hit = sorted(set().union(*(x[1] for x in B)) & set().union(*(x[3] for x in A)))
        hit = hit or sorted({m for x in B for v in x[2].values() for m in v} & set().union(*(x[4] for x in A)))
        line = next((l.strip() for x in lib(a) for l in src[x].splitlines() if hit and re.search(rf"\b{hit[0]}\b", l)
                     and not l.lstrip().startswith(("import", "export", "//", "*"))), "")
        rows.append(dict(app=app, tag=tag, source=a, target=b, name=hit[0] if hit else "", line=line[:160], verdict=""))
with open(out, "w", newline="") as h:
    w = csv.DictWriter(h, rows[0].keys()); w.writeheader(); w.writerows(rows)
