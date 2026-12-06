"""Tests for the first-principle (coal_physics) and ML (coal_ml) models. Run with:  pytest -q"""
from __future__ import annotations

import math
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "tests"))

from coal_ewi import build_monitoring_outputs  # noqa: E402
from coal_ml import FEATURES, build_model_outputs  # noqa: E402
from coal_physics import (  # noqa: E402
    DELTA_C_CUBE, CoalProps, arrhenius_days_to_target, critical_ambient_c, critical_height_m, csit_correlation_c,
    fk_delta, heat_generation_w_m3, simulate_semenov, time_to_reach_days,
)
from coal_report import save_all  # noqa: E402
from sample_workbook import build_demo_workbook, demo_events  # noqa: E402

P = CoalProps()


# --- first-principle model -----------------------------------------------------
def test_calibration_reproduces_basket_csit():
    """A 1 m3 cube must be exactly critical at the measured CSIT (81.5 deg C)."""
    t_csit = float(csit_correlation_c(1.0))
    assert t_csit == pytest.approx(81.5)
    # cube: r = 0.5 m, delta_c = 2.52
    delta = fk_delta(t_csit, 0.5, P)
    assert delta == pytest.approx(DELTA_C_CUBE, rel=1e-9)


def test_heat_generation_increases_with_temperature():
    q = heat_generation_w_m3(np.array([20, 40, 60, 80]), P)
    assert np.all(np.diff(q) > 0)


def test_bigger_piles_have_lower_critical_temperature():
    temps = [critical_ambient_c(h, P) for h in (1, 2, 4, 8)]
    assert all(a > b for a, b in zip(temps, temps[1:]))


def test_critical_height_and_temperature_are_consistent():
    h = critical_height_m(30.0, P)
    assert critical_ambient_c(h, P) == pytest.approx(30.0, abs=0.05)


def test_semenov_subcritical_stays_near_ambient_and_supercritical_runs_away():
    small = simulate_semenov(35.0, 1.0, P, days=3650)
    assert small["suhu_c"].iloc[-1] < 40
    big = simulate_semenov(45.0, 10.0, P, days=3650)
    assert time_to_reach_days(big, 60.0) < math.inf


def test_arrhenius_time_to_target():
    assert arrhenius_days_to_target(40, 0.0, 60, P) == math.inf
    assert arrhenius_days_to_target(65, 1.0, 60, P) == 0.0
    days = arrhenius_days_to_target(40, 1.0, 60, P)
    assert 0 < days < 20          # faster than linear (20 days) because of Arrhenius acceleration
    assert arrhenius_days_to_target(40, 2.0, 60, P) == pytest.approx(days / 2, rel=1e-6)


# --- ML model and integration ----------------------------------------------------
@pytest.fixture(scope="module")
def demo(tmp_path_factory):
    path = build_demo_workbook(tmp_path_factory.mktemp("d") / "demo.xlsx")
    outputs = build_monitoring_outputs(path)
    models = build_model_outputs(outputs, events=demo_events())
    return outputs, models


def test_features_are_finite_for_scored_rows(demo):
    _, models = demo
    scored = models["ml_table"].loc[models["ml_table"]["skor_ml"].notna()]
    assert len(scored) > 300
    assert np.isfinite(scored[FEATURES].to_numpy()).all()


def test_ml_is_reproducible(demo):
    outputs, models = demo
    again = build_model_outputs(outputs, events=demo_events())
    pd.testing.assert_series_equal(models["ml_table"]["skor_ml"], again["ml_table"]["skor_ml"])


def test_injected_heating_is_top_priority(demo):
    _, models = demo
    top = models["integrated"].loc[models["integrated"]["prioritas_terpadu"].str.startswith("1"), "area"]
    assert "CY 07" in set(top)
    phys = models["physics"].set_index("area")
    assert phys.loc["CY 07", "kategori_fisika"] == "Kritis"


def test_both_events_detected_and_ml_has_fewer_false_alarms(demo):
    _, models = demo
    ev = models["evaluation"].set_index("detektor")
    assert (ev["kejadian_terdeteksi"] == "2/2").all()
    assert ev.iloc[1]["alarm_palsu"] <= ev.iloc[0]["alarm_palsu"]


def test_report_with_models(demo, tmp_path):
    outputs, models = demo
    paths = save_all(outputs, tmp_path, models=models)
    html = paths["report"].read_text(encoding="utf-8")
    assert "Model ML dan first-principle" in html
    sheets = pd.ExcelFile(paths["excel"]).sheet_names
    assert {"Prioritas terpadu", "Model fisika", "Skor ML", "Evaluasi detektor"} <= set(sheets)
