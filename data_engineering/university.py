# /// script
# requires-python = ">=3.12"
# dependencies = ["numpy==2.5.5", "pandas==3.1.1", "scikit-learn==1.9.1"]
# ///
"""Build the public IPEDS dashboard with `uv run data_engineering/university.py`."""

import json
from pathlib import Path
from urllib.request import urlopen
from zipfile import ZipFile

import numpy as np
import pandas as pd
from sklearn.linear_model import Ridge
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

ROOT = Path(__file__).resolve().parent
CACHE = ROOT / "data/raw/ipeds"
OUTPUT = ROOT.parent / "frontend/src/app/university/data.json"
START, END = 2012, 2023
TEST_YEARS, HORIZON = 2, 5


def survey(name, columns):
    """Use the revised file when NCES supplies both releases in an archive."""
    path = CACHE / f"{name}.zip"
    if not path.exists():
        CACHE.mkdir(parents=True, exist_ok=True)
        with urlopen(f"https://nces.ed.gov/ipeds/datacenter/data/{name}.zip", timeout=120) as r:
            content = r.read()
        path.with_suffix(".tmp").write_bytes(content)
        with ZipFile(path.with_suffix(".tmp")) as z:
            if z.testzip() is not None:
                raise ValueError(f"Damaged archive for {name}")
        path.with_suffix(".tmp").replace(path)
    with ZipFile(path) as z:
        files = {file.lower(): file for file in z.namelist()}
        key = name.lower()
        member = files.get(f"{key}_rv.csv") or files[f"{key}.csv"]
        with z.open(member) as csv:
            return pd.read_csv(csv, encoding="utf-8-sig", usecols=["UNITID", *columns])


def counts(name, category, codes, value="HRTOTLT"):
    rows = survey(name, [category, value])
    selected = rows[rows[category].isin(codes)]
    # Pivot rejects duplicate campus/category rows. Blank or negative codes are missing.
    table = selected.pivot(index="UNITID", columns=category, values=value)
    return table.where(table >= 0)


def load_panel():
    directory = survey(f"HD{END}", ["INSTNM", "STABBR", "SECTOR"])
    public = directory[directory.SECTOR == 1].set_index("UNITID").sort_values("INSTNM")
    years = []
    for year in range(START, END + 1):
        students = counts(f"EF{year}A", "EFALEVEL", [1], "EFTOTLT")[1]
        faculty = counts(f"S{year}_IS", "SISCAT", [100])[100]
        employees = counts(f"S{year}_OC", "STAFFCAT", [2100, 2210])
        # Remove all instructional positions, including instructors without faculty status.
        staff = employees[2100] - employees[2210]
        frame = pd.concat([students, faculty, staff], axis=1).reindex(public.index)
        years.append(frame.to_numpy(dtype=float))
    panel = np.stack(years, axis=1)
    complete = np.isfinite(panel).all(axis=(1, 2)) & (panel > 0).all(axis=(1, 2))
    if not complete.any():
        raise ValueError("No complete campus histories. Check survey codes.")
    return public[complete], panel[complete], len(public)


def features(history):
    # Each row is one campus. Only counts known at the forecast origin enter features.
    logs = np.log(history[:, -4:])
    growth = np.diff(logs, axis=1).clip(-0.25, 0.25)
    return np.column_stack([logs[:, -1], growth.reshape(len(history), -1)])


def forecast(history, steps):
    """Pooled multi-output ridge regression predicts annual log growth."""
    x, y = [], []
    for t in range(4, history.shape[1]):
        x.append(features(history[:, :t]))
        change = np.log(history[:, t] / history[:, t - 1])
        y.append(change.clip(-0.25, 0.25))
    model = make_pipeline(StandardScaler(), Ridge(alpha=100))
    model.fit(np.vstack(x), np.vstack(y))
    for _ in range(steps):
        growth = model.predict(features(history)).clip(-0.25, 0.25)
        prediction = history[:, -1] * np.exp(growth)
        history = np.concatenate([history, prediction[:, None, :]], axis=1)
    return np.maximum(1, np.rint(history[:, -steps:])).astype(int)


def build():
    schools, panel, total = load_panel()
    train, actual = panel[:, :-TEST_YEARS], panel[:, -TEST_YEARS:]
    test = forecast(train, TEST_YEARS)

    def wape(predicted):
        errors = np.abs(predicted - actual).sum(axis=(0, 1))
        return (100 * errors / actual.sum(axis=(0, 1))).round(3).tolist()

    scores = {"model": wape(test), "baseline": wape(train[:, -1:])}
    future = forecast(panel, HORIZON)
    campuses = [
        {
            "id": int(school.Index),
            "name": school.INSTNM,
            "state": school.STABBR,
            "history": panel[i].astype(int).tolist(),
            "forecast": future[i].tolist(),
            "test": test[i].tolist(),
        }
        for i, school in enumerate(schools.itertuples())
    ]
    result = {"start": START, "eligible": total, "scores": scores, "campuses": campuses}
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text(json.dumps(result, separators=(",", ":"), allow_nan=False) + "\n", "utf-8")
    print(f"{len(schools)} of {total} institutions, {panel.shape[0] * panel.shape[1]} campus-years")
    print(f"Test WAPE (%) for students, faculty, staff, {END - TEST_YEARS + 1}-{END}", scores)


if __name__ == "__main__":
    build()
