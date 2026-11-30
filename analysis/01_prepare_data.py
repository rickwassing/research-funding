"""
01_prepare_data.py
==================
Merge the full grant dataset with the manually-labelled sleep-topic file,
then define the training set and the prediction set.

Background
----------
The manual screening was a two-step process:
  1. A keyword list was applied to all 2020–2026 grants.
     Grants that matched NO keyword are confirmed non-sleep (true negatives).
  2. The ~197 grants that DID match at least one keyword were manually reviewed.
     110 were confirmed sleep-related (true positives);
     87 were confirmed non-sleep despite matching a keyword (true negatives).

This means:
  - Training positives : 110 grants in manual-selection.csv with label "yes"
  - Training negatives : ALL other 2020–2026 grants
      → 87 manually-reviewed with label "no"
      → the rest matched no keyword (ruled out automatically)
  - Prediction set     : all 2014–2019 grants (never screened)

Two labelling concepts are kept distinct:
  - Manual_Sleep_Topic : the human label only. "yes"/"no" for grants that were
                         manually reviewed; "na" for grants ruled out by the
                         keyword screen (never manually reviewed).
  - Training_Label     : 1/0 target used by the classifier, derived from
                         Manual_Sleep_Topic ("yes" → 1) and treating every
                         unreviewed grant as a confirmed negative (→ 0).

Using all confirmed negatives dramatically strengthens the classifier.

Inputs  (relative to repo root)
    data/dataset.csv          – all 25,000+ grants
    data/manual-selection.csv – 197 grants with Manual_Sleep_Topic = yes / no

Outputs (written to analysis/)
    analysis/labelled.csv     – confirmed labelled grants for training
    analysis/unlabelled.csv   – 2014–2019 grants to be scored

Run from the repo root:
    python analysis/01_prepare_data.py
"""

import pathlib
import pandas as pd

# ── Paths ──────────────────────────────────────────────────────────────────────
ROOT         = pathlib.Path(__file__).resolve().parent.parent
DATA_DIR     = ROOT / "data"
ANALYSIS_DIR = ROOT / "analysis"

DATASET_CSV    = DATA_DIR / "dataset.csv"
LABELS_CSV     = DATA_DIR / "manual-selection.csv"
LABELLED_OUT   = ANALYSIS_DIR / "labelled.csv"
UNLABELLED_OUT = ANALYSIS_DIR / "unlabelled.csv"

# The manual screening covered grants from these years.
# Every grant from these years that was NOT manually reviewed is a confirmed
# negative (it matched no sleep-related keywords).
SCREENED_YEARS = {2020, 2021, 2022, 2023, 2024, 2025, 2026}


# ── Load data ──────────────────────────────────────────────────────────────────
print("Loading dataset …")
dataset = pd.read_csv(DATASET_CSV, dtype=str)
dataset.columns = dataset.columns.str.strip()
dataset["ID"] = dataset["ID"].str.strip()

# Parse year from the Date column (format: d/m/yyyy)
dataset["Year"] = pd.to_datetime(
    dataset["Date"], dayfirst=True, errors="coerce"
).dt.year.astype("Int64")

print(f"  {len(dataset):,} grants in dataset.csv")
print(f"\n  Year breakdown:")
for yr, cnt in dataset["Year"].value_counts().sort_index().items():
    print(f"    {yr}: {cnt:,}")

print("\nLoading manual labels …")
labels = pd.read_csv(LABELS_CSV, dtype=str)
labels.columns = labels.columns.str.strip()
labels["ID"] = labels["ID"].str.strip()

# Only the corrected column is treated as the human label. The old incorrect
# column (Old_Incorrect_Manual_Sleep_Topic) is loaded but ignored here.
labels["Manual_Sleep_Topic"] = labels["Manual_Sleep_Topic"].str.strip().str.lower()

# Validate: the corrected column must only contain clean yes/no values.
invalid = set(labels["Manual_Sleep_Topic"].dropna().unique()) - {"yes", "no"}
if invalid:
    raise ValueError(
        f"Unexpected values in Manual_Sleep_Topic: {sorted(invalid)}. "
        f"Expected only 'yes' or 'no'."
    )
if labels["ID"].duplicated().any():
    dupes = labels.loc[labels["ID"].duplicated(), "ID"].tolist()
    raise ValueError(f"Duplicate IDs in manual-selection.csv: {dupes}")

n_pos = (labels["Manual_Sleep_Topic"] == "yes").sum()
n_neg_reviewed = (labels["Manual_Sleep_Topic"] == "no").sum()
print(f"  {len(labels):,} manually-reviewed grants  "
      f"({n_pos} sleep / {n_neg_reviewed} not-sleep)")


# ── Sanity-check: warn if any labelled IDs were not found in the dataset ───────
missing = set(labels["ID"]) - set(dataset["ID"])
if missing:
    print(f"\n  ⚠️  Warning: {len(missing)} IDs in manual-selection.csv "
          f"were NOT found in dataset.csv:")
    for m in sorted(missing):
        print(f"     {m}")


# ── Merge labels into dataset ──────────────────────────────────────────────────
merged = dataset.merge(
    labels[["ID", "Manual_Sleep_Topic", "Category"]],
    on="ID",
    how="left"
)

# ── Define screening masks ─────────────────────────────────────────────────────
# Screened-year grants that were NOT manually reviewed matched no keyword
# → they are confirmed negatives.
screened_mask = merged["Year"].isin(SCREENED_YEARS)
manually_reviewed_mask = merged["Manual_Sleep_Topic"].isin(["yes", "no"])
unreviewed_in_screen_mask = screened_mask & ~manually_reviewed_mask

# Human-only label: never over-write it. Grants ruled out by the keyword screen
# get "na" (not applicable — they were never manually reviewed).
merged.loc[unreviewed_in_screen_mask, "Manual_Sleep_Topic"] = "na"

# Add a source-of-label column for transparency.
merged["Label_Source"] = "pending"  # 2014–2019: awaiting manual review
merged.loc[manually_reviewed_mask, "Label_Source"] = "manual"
merged.loc[unreviewed_in_screen_mask, "Label_Source"] = "keyword_screen"

# Training target: an integer label for the classifier. "yes" → 1; every other
# screened grant (manually reviewed "no" OR keyword-screen "na") is a confirmed
# negative → 0. Grants outside the screened years have no training label (NaN).
merged["Training_Label"] = pd.NA
merged.loc[merged["Manual_Sleep_Topic"] == "yes", "Training_Label"] = 1
merged.loc[screened_mask & (merged["Training_Label"].isna()), "Training_Label"] = 0

# ── Define training set ────────────────────────────────────────────────────────
labelled = merged[screened_mask].copy()

n_total_pos = (labelled["Manual_Sleep_Topic"] == "yes").sum()
n_manual_no = (labelled["Manual_Sleep_Topic"] == "no").sum()
n_na        = (labelled["Manual_Sleep_Topic"] == "na").sum()
print(f"\nTraining set (years {min(SCREENED_YEARS)}–{max(SCREENED_YEARS)}):")
print(f"  Total grants              : {len(labelled):,}")
print(f"  Sleep (yes)               : {n_total_pos:,}")
print(f"  Reviewed non-sleep (no)   : {n_manual_no:,}")
print(f"  Keyword-screened out (na) : {n_na:,}")
print(f"  Training_Label 1 (pos)    : {int((labelled['Training_Label'] == 1).sum()):,}")
print(f"  Training_Label 0 (neg)    : {int((labelled['Training_Label'] == 0).sum()):,}")

# Sanity: every training row must have an integer training label.
if labelled["Training_Label"].isna().any():
    raise ValueError("Some screened grants are missing a Training_Label.")

# ── Define prediction set ──────────────────────────────────────────────────────
# 2014–2019 grants were never screened — these are the ones we need to score
unscreened = merged[~screened_mask].copy()

# Any manually-labelled grant outside the screened years would end up in the
# prediction set; flag it so it isn't silently treated as unlabelled.
if (unscreened["Manual_Sleep_Topic"].isin(["yes", "no"])).any():
    print("\n  ⚠️  Warning: manually-reviewed grants found in the prediction set:")
    print(unscreened.loc[
        unscreened["Manual_Sleep_Topic"].isin(["yes", "no"]),
        ["ID", "Manual_Sleep_Topic"],
    ].to_string(index=False))

print(f"\nPrediction set (unscreened years):")
print(f"  Total grants to score: {len(unscreened):,}")
year_counts = unscreened["Year"].value_counts().sort_index()
for yr, cnt in year_counts.items():
    print(f"    {yr}: {cnt:,}")


# ── Save ───────────────────────────────────────────────────────────────────────
labelled.to_csv(LABELLED_OUT, index=False)
unscreened.to_csv(UNLABELLED_OUT, index=False)

print(f"\nSaved:")
print(f"  {LABELLED_OUT.relative_to(ROOT)}")
print(f"  {UNLABELLED_OUT.relative_to(ROOT)}")
print("\nDone. ✓  Run 02_generate_embeddings.py next.")
