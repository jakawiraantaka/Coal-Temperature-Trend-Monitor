"""Tests for Coal Trend Monitor. Run with:  pytest -q"""
from __future__ import annotations

import sys
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "tests"))

from coal_ewi import (  # noqa: E402
    AREA_COLUMNS, LayoutError, Settings, build_monitoring_outputs, load_coal_log, parse_number, parse_shift,
)
from coal_report import build_html_report, save_all  # noqa: E402
from sample_workbook import build_demo_workbook, build_minimal_workbook  # noqa: E402

D0 = date(2025, 11, 1)


# --- parsers -----------------------------------------------------------------
@pytest.mark.parametrize("raw, expected, status", [
    (35.5, 35.5, "ok"),
    ("35,5", 35.5, "converted"),
    ("35.5 °C", 35.5, "converted"),
    (" 36 C", 36.0, "converted"),
    ("1.234,5", 1234.5, "converted"),
    ("-", None, "empty"),
    ("", None, "empty"),
    (None, None, "empty"),
    ("35 C?", None, "invalid"),
    ("panas", None, "invalid"),
])
def test_parse_number(raw, expected, status):
    value, st = parse_number(raw)
    assert st == status
    assert value == expected


@pytest.mark.parametrize("raw, label, start, end", [
    ("06:00 - 12:00", "06:00 - 12:00", 6, 12),
    ("6:00 - 12:00", "06:00 - 12:00", 6, 12),
    ("06.00-12.00", "06:00 - 12:00", 6, 12),
    ("18:00 - 00:00", "18:00 - 00:00", 18, 24),
    ("22:00 - 06:00", "22:00 - 06:00", 22, 30),
])
def test_parse_shift(raw, label, start, end):
    assert parse_shift(raw) == (label, start, end)


def test_parse_shift_unknown():
    assert parse_shift("pagi") is None
    assert parse_shift(None) is None


# --- loading -----------------------------------------------------------------
def _rows(n_days: int, area_values=None):
    rows = []
    for d in range(n_days):
        for shift in ("06:00 - 12:00", "12:00 - 18:00"):
            rows.append({"date": D0 + timedelta(days=d), "shift": shift,
                         "temps": {a: 35.0 + (0.3 if shift.startswith("12") else 0) for a in AREA_COLUMNS}})
    return rows


def test_duplicate_shift_gives_no_infinite_rate(tmp_path):
    rows = _rows(3)
    rows.insert(2, {"date": D0 + timedelta(days=1), "shift": "06:00 - 12:00", "temps": {"CY 07": 37.0}})
    path = build_minimal_workbook(tmp_path / "dup.xlsx", rows)
    out = build_monitoring_outputs(path)
    rate = pd.to_numeric(out["temperature_trends"]["rate_c_per_hour"], errors="coerce")
    assert not np.isinf(rate).any()
    assert len(out["log"]) == 6                      # duplicate merged
    assert (out["data_issues"]["kategori"] == "duplikat").sum() == 1
    merged = out["log"].loc[out["log"]["merged_rows"].str.contains(",")]
    assert merged["CY 07__temperature_c"].iloc[0] == pytest.approx(36.0)  # mean of 35.0 and 37.0


def test_overnight_gap_is_18_hours(tmp_path):
    path = build_minimal_workbook(tmp_path / "gap.xlsx", _rows(2))
    trends = build_monitoring_outputs(path)["temperature_trends"]
    cy07 = trends.loc[trends["area"] == "CY 07"].sort_values("timestamp")
    assert list(cy07["elapsed_hours"].dropna()) == [6.0, 18.0, 6.0]


def test_comma_decimal_is_used_and_logged(tmp_path):
    rows = _rows(1)
    rows[0]["temps"]["CY 06"] = "36,4"
    out = build_monitoring_outputs(build_minimal_workbook(tmp_path / "comma.xlsx", rows))
    assert out["log"]["CY 06__temperature_c"].iloc[0] == pytest.approx(36.4)
    assert (out["data_issues"]["kategori"] == "format angka").sum() == 1


def test_invalid_and_out_of_range_are_reported(tmp_path):
    rows = _rows(1)
    rows[0]["temps"]["CY 05"] = "35 C?"
    rows[1]["temps"]["CY 04"] = 355
    out = build_monitoring_outputs(build_minimal_workbook(tmp_path / "bad.xlsx", rows))
    cats = out["data_issues"]["kategori"].tolist()
    assert "angka tidak terbaca" in cats and "di luar rentang wajar" in cats
    assert pd.isna(out["log"]["CY 04__temperature_c"].iloc[1])


def test_unknown_shift_is_reported_not_dropped_silently(tmp_path):
    rows = _rows(1)
    rows[1]["shift"] = "siang"
    out = build_monitoring_outputs(build_minimal_workbook(tmp_path / "shift.xlsx", rows))
    issues = out["data_issues"]
    assert ((issues["kategori"] == "shift") & (issues["tingkat"] == "peringatan")).sum() == 1
    assert out["log"]["timestamp"].isna().sum() == 1


def test_shifted_header_stops_processing(tmp_path):
    rows = _rows(3)
    path = build_minimal_workbook(tmp_path / "shifted.xlsx", rows)
    from openpyxl import load_workbook
    wb = load_workbook(path)
    wb["LOG"].insert_cols(10)                         # someone inserts a column in the middle
    wb.save(path)
    with pytest.raises(LayoutError):
        load_coal_log(path)


def test_value_pattern_detects_shift_without_header(tmp_path):
    rows = _rows(3)
    for r in rows:   # put pile heights (around 7 m) where CY 07 temperature should be
        r["temps"]["CY 07"] = 7.0
    path = build_minimal_workbook(tmp_path / "noheader.xlsx", rows, header=False)
    with pytest.raises(LayoutError):
        load_coal_log(path)
    log, issues = load_coal_log(path, Settings(strict_layout=False))
    assert (issues["tingkat"] == "error").any()


# --- trends and status ---------------------------------------------------------
def test_demo_flags_warming_area_and_incomplete_area(tmp_path):
    out = build_monitoring_outputs(build_demo_workbook(tmp_path / "demo.xlsx"))
    board = out["area_status"].set_index("area")
    assert board.loc["CY 07", "status_tinjau"] == "Tinjau"
    assert board.loc["CY 03", "status_tinjau"] == "Cek data"
    assert board.loc["Tongkang (Unloading)", "status_tinjau"] == "Normal"
    assert out["area_status"]["status_tinjau"].iloc[0] == "Tinjau"     # most urgent first
    assert "bukan ambang bahaya" in out["narrative"]


def test_no_baseline_means_no_flags(tmp_path):
    out = build_monitoring_outputs(build_minimal_workbook(tmp_path / "short.xlsx", _rows(2)))
    assert not out["temperature_trends"]["above_ucl"].any()
    assert (out["area_status"]["status_tinjau"] == "Cek data").all()


def test_report_and_excel_are_written(tmp_path):
    out = build_monitoring_outputs(build_demo_workbook(tmp_path / "demo.xlsx"))
    paths = save_all(out, tmp_path / "output")
    html = paths["report"].read_text(encoding="utf-8")
    assert "Papan status area" in html and "<svg" in html and "http" not in html.split("<main>")[0]
    sheets = pd.ExcelFile(paths["excel"]).sheet_names
    assert {"Ringkasan", "Status area", "Masalah data", "Tren suhu"} <= set(sheets)
    assert build_html_report(out).count("class='bcard'") == len(AREA_COLUMNS)


# --- notebook ------------------------------------------------------------------
def test_notebook_is_in_sync_with_src():
    """M-EWI_Colab.ipynb must be regenerated after editing src/ (python tools/build_notebook.py)."""
    sys.path.insert(0, str(ROOT / "tools"))
    import build_notebook
    assert (ROOT / "M-EWI_Colab.ipynb").read_text(encoding="utf-8") == build_notebook.render()


def test_notebook_program_cell_runs_standalone(tmp_path):
    import json
    nb = json.loads((ROOT / "M-EWI_Colab.ipynb").read_text(encoding="utf-8"))
    program = "".join(nb["cells"][2]["source"])
    ns: dict = {}
    exec(compile(program, "program_cell", "exec"), ns)
    path = ns["build_demo_workbook"](tmp_path / "demo.xlsx")
    out = ns["build_monitoring_outputs"](path)
    paths = ns["save_all"](out, tmp_path / "out")
    assert paths["report"].exists() and paths["excel"].exists()
