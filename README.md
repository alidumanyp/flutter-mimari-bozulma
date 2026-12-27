# Architecture erosion in open-source Flutter apps

Code and data for the course project "Açık Kaynaklı Flutter Uygulamalarında Mimari Bozulmanın Yazılım Metrikleri ile İncelenmesi"
(YZM 5261, Manisa Celal Bayar University, 2026). 38 releases of LocalSend, Saber, Thunder, wger and Hacki are measured.

## Questions
- **S1** Does the architecture erode over releases?
- **S2** Do files in dependency cycles change more often than other files?
- **S3** Is that relation only an effect of file size?

## Quick check
The measured data is in `results/`, so the statistics in the report can be reproduced in a few seconds without downloading any app.
Needs Python 3.9 or newer.

```bash
python3 -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install numpy pandas scipy
python stats.py results
```

## Full run
Needs Python 3.10 or newer, Git and, for the figures, Graphviz (`sfdp`). The five repositories take about 2 GB. The analysis takes one to two minutes, `sensitivity.py` a few minutes.

```bash
pip install -r requirements.txt
mkdir repos
git clone --bare https://github.com/localsend/localsend.git   repos/localsend_localsend.git
git clone --bare https://github.com/saber-notes/saber.git     repos/saber-notes_saber.git
git clone --bare https://github.com/thunder-app/thunder.git   repos/thunder-app_thunder.git
git clone --bare https://github.com/wger-project/flutter.git  repos/wger-project_flutter.git
git clone --bare https://github.com/Livinglist/Hacki.git      repos/Livinglist_Hacki.git

python3 analyze.py repos results          # system.csv, files.csv, selection.csv
python3 stats.py results                  # S1, S2, S3
python3 wger_case.py repos                # effect of a single import in wger
python3 sensitivity.py repos results      # same questions under other analysis choices
python3 checks.py repos results           # measurements against separate, simpler code
python3 figures.py repos results figures  # report figures
```

## Results
| File | Content |
|---|---|
| `results/selection.csv` | Releases used, with the number of commits to the next one |
| `results/system.csv` | One row per release. `raw_*` columns use the raw graph, the others the effective graph |
| `results/files.csv` | One row per file and release: metrics at that release, commits and changed lines until the next one |
| `results/rq2.csv` | Spearman correlations per release interval, plain and with file size held constant |
| `results/sensitivity.csv` | Main results under seven analysis choices |
| `results/audit_sample.csv` | 40 random dependencies resolved through barrel files, checked by reading the source |

## Method
- **Releases:** from the first stable tag with at least 50 hand-written Dart files to the last one, eight equally spaced dates are
  mapped to the latest stable tag on that date. Duplicates are dropped. Tags after 2026-12-24 are ignored.
- **Nodes:** hand-written Dart files under `lib`. Generated code and translations are left out, `part` files are merged into their library.
- **Raw graph:** every import and export directive is an edge.
- **Effective graph:** files that only re-export others (barrel files) are not nodes. A dependency that passes through one goes to the
  file that declares the name really used.
- **Change frequency:** commits that touch a file until the next selected release. Renames are followed. Merge commits and commits that
  touch more than 30% of the files are left out.
- **Intervals:** used only if at least 20 files changed (31 of 33).

## Limits
- There is no type resolution, so two unrelated declarations with the same name can be confused.
- Code that a project moved to a separate package is not measured.
- The results show relations, not causes.
