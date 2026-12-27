"""Effect of one import on the largest dependency cycle of wger.

Usage: python3 wger_case.py <repos_dir>
Commit 5e22d69b (May 2025) made the error helper import main.dart. The script measures the largest cycle
in each release, removes only that dependency from the graph and measures it again.
"""
import re, sys
from analyze import APPS, build_graph, dart_files, git, graph_stats, read_many, root_at

name, roots = APPS["wger"]; repo = f"{sys.argv[1]}/{name}"
print(f"{'release':8} {'files':>5} {'largest cycle':>14} {'has the import':>15} {'without it':>11}")
for tag in ("1.8.2", "1.8.3", "1.9.0", "1.10.1", "2.0.0", "2.1.2"):
    root = root_at(repo, tag, roots); src = read_many(repo, tag, dart_files(repo, tag, root))
    package = re.search(r"^name:\s*['\"]?(\w+)", git(repo, "show", f"{tag}:pubspec.yaml"), re.M)[1]
    graph = build_graph(src, root, package)[1]; before = graph_stats(graph)[2]["max_scc"]
    edge = next(((h, "lib/main.dart") for h in ("lib/helpers/errors.dart", "lib/helpers/ui.dart") if graph.has_edge(h, "lib/main.dart")), None)
    if edge: graph.remove_edge(*edge)
    print(f"{tag:8} {len(graph):5} {before:14} {'yes' if edge else 'no':>15} {graph_stats(graph)[2]['max_scc'] if edge else '-':>11}")
