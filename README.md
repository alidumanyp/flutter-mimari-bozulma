# Architecture erosion in open-source Flutter apps

Do dependency cycles build up as an app grows, and do the files caught in them change more often?
This project measures 38 releases of five open-source Flutter apps to find out.

![Dependency graph of wger before and after one added import](figures/readme.png)

*Each dot is a Dart file, each line a dependency, and the largest cycle is amber. Between these two releases of wger, one new
import (`errors.dart` → `main.dart`) pulled 41 files into a single cycle. Without it, the largest cycle in 1.9.0 is still 6 files.*

## Findings

1. **Cycles grew in all five apps.** The share of files in cycles was higher in the last release than in the first,
   but only LocalSend shows a significant trend (ρ = 1.00, p = 0.003). Thunder rose to 66% and came back to 30%.
2. **Files in cycles change more often.** This holds in 30 of 31 release intervals (median Cliff's delta 0.48).
3. **File size explains only part of it.** Among files of similar size the median delta is still 0.28.

| App | Releases | Dart files | Files in cycles | Largest cycle |
|---|:-:|:-:|:-:|:-:|
| [LocalSend](https://github.com/localsend/localsend) | 6 | 75 → 196 | 15% → 31% | 11 → 51 |
| [Saber](https://github.com/saber-notes/saber) | 8 | 50 → 136 | 50% → 66% | 14 → 87 |
| [Thunder](https://github.com/thunder-app/thunder) | 8 | 60 → 542 | 17% → 30% | 10 → 139 |
| [wger](https://github.com/wger-project/flutter) | 8 | 93 → 374 | 12% → 21% | 7 → 50 |
| [Hacki](https://github.com/Livinglist/Hacki) | 8 | 52 → 212 | 15% → 43% | 5 → 66 |

Values are from the first and the last release measured.

## Reproduce the statistics

The measured data is in `results/`, so this takes a few seconds and downloads no app. Needs Python 3.9 or newer.

```bash
python3 -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install numpy pandas scipy
python stats.py results
```

## Run the full analysis

Needs Python 3.10 or newer, Git and, for the figures, Graphviz (`sfdp`). The five repositories take about 2 GB.
The analysis takes one to two minutes, `sensitivity.py` a few minutes.

```bash
pip install -r requirements.txt
mkdir repos
git clone --bare https://github.com/localsend/localsend.git   repos/localsend_localsend.git
git clone --bare https://github.com/saber-notes/saber.git     repos/saber-notes_saber.git
git clone --bare https://github.com/thunder-app/thunder.git   repos/thunder-app_thunder.git
git clone --bare https://github.com/wger-project/flutter.git  repos/wger-project_flutter.git
git clone --bare https://github.com/Livinglist/Hacki.git      repos/Livinglist_Hacki.git

python3 analyze.py repos results          # system.csv, files.csv, selection.csv
python3 stats.py results                  # findings 1 to 3
python3 wger_case.py repos                # effect of the single import in wger
python3 sensitivity.py repos results      # same questions under other analysis choices
python3 checks.py repos results           # measurements against separate, simpler code
python3 figures.py repos results figures  # report figures and the image above
```

## Method

- **Releases:** from the first stable tag with at least 50 hand-written Dart files to the last one, eight equally spaced
  dates are mapped to the latest stable tag on that date. Duplicates are dropped. Tags after 2026-12-24 are ignored.
- **Files:** hand-written Dart files under `lib`. Generated code and translations are left out, `part` files are merged
  into their library.
- **Dependencies:** files that only re-export others (barrel files) are skipped, and the dependency goes to the file that
  declares the name really used. Counting every import and export instead makes cycles look larger (Thunder 59%, not 30%).
- **Change frequency:** commits that touch a file until the next selected release. Renames are followed. Merge commits and
  commits that touch more than 30% of the files are left out.
- **Intervals:** used only if at least 20 files changed (31 of 33).

## Data

| File | Content |
|---|---|
| `results/selection.csv` | Releases used, with the number of commits to the next one |
| `results/system.csv` | One row per release. `raw_*` columns count every import and export |
| `results/files.csv` | One row per file and release: metrics, then commits and changed lines until the next one |
| `results/rq2.csv` | Spearman correlations per release interval, plain and with file size held constant |
| `results/sensitivity.csv` | Main results under seven analysis choices |
| `results/audit_sample.csv` | 40 random dependencies resolved through barrel files, checked by reading the source |

## Limits

- Five apps, not chosen at random. The results show relations, not causes.
- There is no type resolution, so two unrelated declarations with the same name can be confused.
- Code that a project moved to a separate package is not measured.

## About

Ali Duman and Samet Bayram. Course project for YZM 5261, Manisa Celal Bayar University, 2026:
"Açık Kaynaklı Flutter Uygulamalarında Mimari Bozulmanın Yazılım Metrikleri ile İncelenmesi".
