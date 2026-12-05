# Data sources

`fetch` reads `source:` in `experiment.yaml`, writes the files to `experiments/<name>/data/raw/` (git-ignored) with a `manifest.json` of their sha256 hashes, then calls `data_loader.load_raw()` and records the hash of the loaded table. Every later run re-hashes the data; if it changed, the judge refuses to score.

| `type` | Keys | Package (`deps` prints it) | Status |
|---|---|---|---|
| `local` | `path:` a file or a folder (copied into `data/raw/`) | none | tested |
| `url` | `url:` direct link; `.zip` files are extracted | none | tested |
| `openml` | `id:` (e.g. `31`) or `name:` | `openml` | tested |
| `huggingface` | `id: owner/name`, `config:` (or null), `split:` (default `train`) | `datasets` | tested |
| `uci` | `id:` (e.g. `2`) | `ucimlrepo` | wired, not run end to end |
| `kaggle` | `competition:` or `dataset: owner/name` | `kaggle` | wired, not run end to end |

All types accept `file:`, the file in `data/raw/` that `load_raw()` reads when there are several.

Readable formats: `.csv`, `.tsv`, `.parquet`, `.feather`, `.json`, `.jsonl`, `.xlsx`/`.xls` (needs `openpyxl`), `.txt` (read as CSV), and gzipped CSV/TSV. Anything else: read it yourself in `data_loader.py`.

## Notes per source
- **local:** `path` may be absolute or start with `~`. The file is copied, so later edits to the original do not reach the experiment (re-run `fetch` before `split`, never after `lock`).
- **url:** the file name comes from the URL path (`data.csv` if there is none). Pages that need a login or a cookie banner will not work; ask the user to download the file and use `local`.
- **openml:** the dataset's default target is printed as `Source suggests target column`. The OpenML cache is kept inside `data/raw/`.
- **huggingface:** saved as parquet (CSV if parquet support is missing). Gated datasets need the user's own login (`huggingface-cli login`); never write a token into the workspace.
- **uci:** features and targets are joined into one table; the first target column is suggested. Untested: if it fails, report the error and offer `url` or `local` instead.
- **kaggle:** needs the `kaggle` command on PATH and the user's API token in `~/.kaggle/kaggle.json` (kaggle.com -> Settings -> API). Competitions also require accepting the rules on the website first. Downloads are unzipped. Untested: if it fails, ask the user to download the files and use `local`.

## Problems
| Symptom | Do |
|---|---|
| `Several data files in data/raw/ (...)` | set `source.file`, or join them in `data_loader.py` |
| `No data files in ... Run fetch first` | run `fetch`; check `source.path` |
| `Don't know how to read <file>` | read it in `data_loader.py` with the right pandas call |
| CSV parses into one column or garbled text | in `data_loader.py`: `pd.read_csv(path, sep=";")` or `encoding="latin-1"` |
| `This needs the optional package 'X'. Install it with: uv add X` | run that `uv add`, then retry |
| Data too large for memory | load only the needed columns or a documented sample in `data_loader.py`, and say so in the decision log |
