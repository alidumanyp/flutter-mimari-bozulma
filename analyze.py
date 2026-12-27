"""Architecture metrics for Flutter apps across releases.

Usage: python3 analyze.py <repos_dir> <out_dir>
Input : bare git clones listed in APPS. Output: selection.csv, system.csv, files.csv
Source is parsed with the tree-sitter Dart grammar (syntax level, no type resolution).

Raw graph       : node = hand-written library under lib/ (part files merged), edge = import/export directive.
                  This is what import-graph tools such as lakos report.
Effective graph : libraries that only re-export ("barrel" files) are not nodes. An edge exists when a library
                  imports a declaring library directly, or uses a name that reaches it through a barrel.
"""
import csv, datetime as dt, functools, math, posixpath, re, subprocess, sys
from collections import defaultdict
import lizard, networkx as nx, tree_sitter, tree_sitter_dart

APPS = {  # name: (bare repo dir, lib root)
    "LocalSend": ("localsend_localsend.git", ["app/lib", "lib"]),
    "Saber": ("saber-notes_saber.git", ["lib"]),
    "Thunder": ("thunder-app_thunder.git", ["lib"]),
    "wger": ("wger-project_flutter.git", ["lib"]),
    "Hacki": ("Livinglist_Hacki.git", ["lib"]),
}
N_RELEASES = 8
CUTOFF = dt.date(2026, 12, 24)   # later tags are ignored so that the release selection stays the same
MIN_FILES = 50          # first release must already be a real app
BULK = 0.30             # commits touching >30% of files (reformat/mass rename) are not counted as churn
GEN = re.compile(r"\.(g|freezed|gr|config|mocks|gen|mapper|pb|pbenum|pbjson|drift|steps)\.dart$|"
                 r"(^|/)(gen|generated|l10n|i18n|generated_plugin_registrant)(/|\.dart$)|_localizations")
PRE = re.compile(r"alpha|beta|rc|test|ios|fdroid|dev|nightly|-\d+$", re.I)
URI = re.compile(r"""['"]([^'"]+)['"]""")
GENPART = re.compile(r"\.(g|gr|freezed|config)\.dart$")   # generated parts: only their declared names are read
DART = tree_sitter.Language(tree_sitter_dart.language())
PARSER = tree_sitter.Parser(DART)
IDENT = tree_sitter.Query(DART, "[(identifier) (type_identifier)] @i")


def git(repo, *a):
    return subprocess.run(["git", "-C", repo, "-c", "core.quotepath=off", *a], check=True,
                          capture_output=True).stdout.decode("utf-8", "replace")


def dart_files(repo, tag, root):
    return [p for p in git(repo, "ls-tree", "-r", "--name-only", tag, "--", root).splitlines()
            if p.endswith(".dart") and not GEN.search(p)]


def read_many(repo, tag, paths):
    p = subprocess.run(["git", "-C", repo, "cat-file", "--batch"], check=True, capture_output=True,
                       input="".join(f"{tag}:{x}\n" for x in paths).encode()).stdout
    out, i = {}, 0
    for x in paths:
        j = p.index(b"\n", i); size = int(p[i:j].split()[2])
        out[x] = p[j + 1:j + 1 + size].decode("utf-8", "replace"); i = j + 1 + size + 1
    return out


def text_of(n): return n.text.decode("utf-8", "replace")


def idents(n): return [text_of(c) for c in n.children if c.type in ("identifier", "type_identifier")]


@functools.lru_cache(maxsize=None)
def parse(code):
    """one file -> directives, declared names, extension members, used names (bare / after a dot), has code"""
    root = PARSER.parse(code.encode()).root_node
    dirs, names, ext, has_code = [], set(), {}, False
    for i, n in enumerate(root.children):
        t = n.type
        if t in ("import_or_export", "part_directive"):
            src = text_of(n); kind = "part" if t == "part_directive" else re.match(r"\s*(?:@\w+\s*)*(import|export|\w+)", src)[1]
            show = re.findall(r"\bshow\s+([\w\s,]+?)(?=\bhide\b|;)", src); hide = re.findall(r"\bhide\s+([\w\s,]+?)(?=\bshow\b|;)", src)
            split = lambda x: frozenset(w for g in x for w in re.findall(r"\w+", g))
            dirs.append((kind, tuple(URI.findall(src)), split(show) if show else None, split(hide), bool(re.search(r"\bas\s+\w+", src))))
        elif t in ("comment", "documentation_comment", "part_of_directive", "library_name", ";", "annotation"):
            continue
        else:
            has_code = True
            if t in ("class_definition", "enum_declaration", "mixin_declaration", "extension_type_declaration",
                     "function_signature", "getter_signature", "setter_signature"):
                f = n.child_by_field_name("name"); x = [text_of(f)] if f else idents(n)[-1:] if t.endswith("signature") else idents(n)[:1]
                if t == "class_definition" and not x: x = re.findall(r"\bclass\s+(\w+)", text_of(n))[:1]
                names.update(x)
            elif t == "type_alias":
                x = idents(n); names.update(x[:1] if any(c.type == "=" for c in n.children) else x[-1:])
            elif t in ("static_final_declaration_list", "initialized_identifier_list"):
                names.update(y for c in n.children for y in idents(c)[:1])
            elif t == "extension_declaration":
                f = n.child_by_field_name("name"); body = n.child_by_field_name("body"); mem = set()
                for m in (body.children if body else []):
                    stack = [m]
                    while stack:
                        k = stack.pop(); g = k.child_by_field_name("name")
                        if k.type.endswith("signature") and g: mem.add(text_of(g))
                        elif k.type in ("method_signature", "declaration"): stack += k.children
                if f: ext[text_of(f)] = frozenset(mem)
    bare, dotted = set(), set()
    for n in tree_sitter.QueryCursor(IDENT).captures(root).get("i", []):
        q = n.parent
        if q.type in ("import_specification", "library_export", "combinator", "label", "part_directive"): continue
        (dotted if "assignable_selector" in q.type or "cascade" in q.type else bare).add(text_of(n))
        if q.type in ("qualified", "type_identifier") or (n.prev_sibling is not None and n.prev_sibling.type == "."): dotted.add(text_of(n))
    return dirs, frozenset(names), ext, frozenset(bare), frozenset(dotted), has_code


def build_graph(src, root, pkg, generated=None):
    """returns raw graph, effective graph, {part file: owner library}"""
    generated = generated or {}
    def resolve(base, uri):
        if uri.startswith(f"package:{pkg}/"): return posixpath.normpath(f"{root}/{uri.split('/', 1)[1]}")
        if ":" in uri: return None
        return posixpath.normpath(posixpath.join(posixpath.dirname(base), uri))
    P = {f: parse(s) for f, s in src.items()}
    owner, gen_owner = {}, {}
    for f, p in P.items():
        for kind, uris, *_ in p[0]:
            if kind == "part":
                for u in uris:
                    t = resolve(f, u)
                    if t in src: owner[t] = f
                    elif t in generated: gen_owner[t] = f
    nodes = [f for f in src if f not in owner]
    names, ext, bare, dotted, code = {}, {}, {}, {}, {}
    for f in nodes:
        q = [P[f]] + [P[x] for x, o in owner.items() if o == f]
        names[f] = set().union(*(x[1] for x in q)); ext[f] = {k: v for x in q for k, v in x[2].items()}
        bare[f] = set().union(*(x[3] for x in q)); dotted[f] = set().union(*(x[4] for x in q)); code[f] = any(x[5] for x in q)
    for g, f in gen_owner.items():
        if f in names: names[f] |= parse(generated[g])[1]
    R = nx.DiGraph(); R.add_nodes_from(nodes); imports, exports = [], defaultdict(list)
    for f in nodes:
        for kind, uris, show, hide, pre in P[f][0]:
            for u in uris:
                t = resolve(f, u)
                if kind == "part" or t not in names or t == f: continue
                R.add_edge(f, t)
                if kind == "export": exports[f].append((t, show, hide))
                else: imports.append((f, t, show, hide, pre))
    ok = lambda n, show, hide: (show is None or n in show) and n not in hide
    ns = {f: {n: f for n in names[f] | set(ext[f]) if not n.startswith("_")} for f in nodes}   # exported namespace: name -> declaring library
    changed = True
    while changed:
        changed = False
        for f, xs in exports.items():
            for t, show, hide in xs:
                for n, d in list(ns[t].items()):
                    if n not in ns[f] and ok(n, show, hide): ns[f][n] = d; changed = True
    F = nx.DiGraph(); F.add_nodes_from(f for f in nodes if code[f])
    for a, b, show, hide, pre in imports:
        if not code[a]: continue
        if code[b]: F.add_edge(a, b)
        for n, d in ns[b].items():
            if d in (a, b) or not ok(n, show, hide) or n in names[a]: continue
            if n in bare[a] or (pre and n in dotted[a]) or (n in ext[d] and ext[d][n] & dotted[a]): F.add_edge(a, d)
    return R, F, owner


def graph_stats(G):
    scc = [c for c in nx.strongly_connected_components(G) if len(c) > 1]
    size = {v: len(c) for c in scc for v in c}
    reach = {v: len(nx.descendants(G, v)) + 1 for v in G}
    N, E, ccd = len(G), G.number_of_edges(), sum(reach.values())
    return size, reach, dict(edges=E, avg_dep=E / N, acd=ccd / N, nccd=ccd / ((N + 1) * math.log2(N + 1) - N),
        prop_cost=ccd / N ** 2, n_scc=len(scc), cyc_files=len(size), cyc_ratio=len(size) / N, max_scc=max(size.values(), default=0))


def root_at(repo, tag, roots):
    return next(r for r in roots if git(repo, "ls-tree", "-r", "--name-only", tag, "--", f"{r}/main.dart").strip())


def pick_releases(repo, roots):
    tags = []
    for l in git(repo, "for-each-ref", "--sort=creatordate",
                 "--format=%(refname:short) %(creatordate:short) %(*objectname)%(objectname)", "refs/tags").splitlines():
        t = l.split()[0]
        if PRE.search(t): continue
        d = git(repo, "log", "-1", "--format=%cs", t).strip()
        if dt.date.fromisoformat(d) > CUTOFF: continue
        if len(dart_files(repo, t, root_at(repo, t, roots))) >= MIN_FILES: tags.append((dt.date.fromisoformat(d), t))
    tags.sort()
    a, b = tags[0][0], tags[-1][0]; chosen = []
    for k in range(N_RELEASES):   # last stable tag on or before 8 equally spaced dates
        lim = a + (b - a) * k / (N_RELEASES - 1)
        c = [x for x in tags if x[0] <= lim][-1]
        if c not in chosen: chosen.append(c)
    return chosen


def churn(repo, t0, t1, roots, files):
    """commits and changed lines per file of t0 in (t0, t1]; renames followed."""
    log = git(repo, "log", "--reverse", "--topo-order", "--no-merges", "-M", "--numstat", "-z", "--format=%x01%H", f"{t0}..{t1}", "--", *roots)
    cur = {f: f for f in files}; com = defaultdict(int); lines = defaultdict(int); n = bulk = 0
    for block in log.split("\x01")[1:]:
        parts = block.split("\0"); i = 1; ch = []
        while i < len(parts):
            m = re.match(r"\s*(\d+|-)\t(\d+|-)\t(.*)$", parts[i], re.S)
            if not m: i += 1; continue
            k = sum(int(x) for x in m.groups()[:2] if x != "-")
            if m[3] == "": ch.append((parts[i + 1], parts[i + 2], k)); i += 3
            else: ch.append((m[3], m[3], k)); i += 1
        ch = [c for c in ch if c[1].endswith(".dart") and not GEN.search(c[1])]
        if not ch: continue
        n += 1; is_bulk = len(ch) > BULK * len(files); bulk += is_bulk
        for old, new, k in ch:
            o = cur.pop(old, None) if old != new else cur.get(old)
            if o is None: continue
            cur[new] = o
            if not is_bulk: com[o] += 1; lines[o] += k
    return com, lines, n, bulk


def main(repos, out):
    sysrows, filerows, sel = [], [], []
    for app, (d, roots) in APPS.items():
        repo = f"{repos}/{d}"; rel = pick_releases(repo, roots)
        for i, (date, tag) in enumerate(rel):
            root = root_at(repo, tag, roots); paths = dart_files(repo, tag, root); src = read_many(repo, tag, paths)
            pub = git(repo, "show", f"{tag}:{posixpath.join(posixpath.dirname(root), 'pubspec.yaml')}")
            pkg = re.search(r"^name:\s*['\"]?(\w+)", pub, re.M)[1]
            gen = [p for p in git(repo, "ls-tree", "-r", "--name-only", tag, "--", root).splitlines() if GENPART.search(p)]
            R, G, owner = build_graph(src, root, pkg, read_many(repo, tag, gen) if gen else {})
            m = defaultdict(lambda: [0, 0, 0, 0]); ccns = []
            for f, s in src.items():
                a = lizard.analyze_file.analyze_source_code(f, s); r = m[owner.get(f, f)]
                r[0] += a.nloc
                for fn in a.function_list:
                    ccns.append(fn.cyclomatic_complexity); r[1] += fn.cyclomatic_complexity
                    r[2] = max(r[2], fn.cyclomatic_complexity); r[3] += 1
            size, reach, st = graph_stats(G); raw = {f"raw_{k}": v for k, v in graph_stats(R)[2].items()}
            N = len(G); nloc = sum(m[v][0] for v in G)
            sysrows.append(dict(app=app, idx=i, tag=tag, date=date, files=N, nloc=nloc, **st, **raw,
                functions=len(ccns), avg_ccn=sum(ccns) / len(ccns), ccn_gt10=sum(c > 10 for c in ccns) / len(ccns),
                nloc_per_file=nloc / N))
            nxt = rel[i + 1] if i + 1 < len(rel) else None
            com, lin, nc, nb = churn(repo, tag, nxt[1], roots, list(src)) if nxt else ({}, {}, "", "")
            sel.append(dict(app=app, idx=i, tag=tag, date=date, commits_to_next=nc, bulk_commits=nb))
            if nxt:
                c2, l2 = defaultdict(int), defaultdict(int)
                for f in src: c2[owner.get(f, f)] += com[f]; l2[owner.get(f, f)] += lin[f]
                for v in G:
                    filerows.append(dict(app=app, idx=i, tag=tag, file=v, nloc=m[v][0], wmc=m[v][1], max_ccn=m[v][2], functions=m[v][3],
                        fan_in=G.in_degree(v), fan_out=G.out_degree(v), reach=reach[v], in_cycle=int(v in size), scc_size=size.get(v, 0),
                        commits=c2[v], churn=l2[v]))
            print(f"{app:9} {tag:9} {date} N={N:3} E={st['edges']:4} cyc={st['cyc_ratio']:.0%} max={st['max_scc']} PC={st['prop_cost']:.0%} | raw cyc={raw['raw_cyc_ratio']:.0%} max={raw['raw_max_scc']} | ccn={sum(ccns)/len(ccns):.2f} commits={nc} bulk={nb}", flush=True)
    for name, rows in (("system", sysrows), ("files", filerows), ("selection", sel)):
        with open(f"{out}/{name}.csv", "w", newline="") as h:
            w = csv.DictWriter(h, rows[0].keys()); w.writeheader(); w.writerows(rows)


if __name__ == "__main__":
    main(*sys.argv[1:3])
