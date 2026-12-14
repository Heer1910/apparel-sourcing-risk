# OTEXA cross-check (validation only)

The first version of this project used manual exports from the US Office of Textiles and Apparel (OTEXA). It was replaced by the
Census API pipeline, and these two scripts are kept as an independent check on it.

| Script | What it does |
|---|---|
| `load_otexa.py` | Tidies OTEXA annual exports (dollars and dozens) for cotton knit shirts (categories 338 and 339) and repairs OTEXA's 2023 column from monthly data |
| `compute_metrics.py` | Share, concentration and unit-value tables from that cleaned file |

Why they are still here: they are how the 2023 error in OTEXA's historical report was found (see `docs/data_quality.md`).

Run from the repository root, with the exports in `data/raw/` (not committed):

```bash
python validation/otexa/load_otexa.py
python validation/otexa/compute_metrics.py
```
