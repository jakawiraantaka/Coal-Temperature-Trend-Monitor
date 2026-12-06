"""Unsupervised machine learning for coal temperature anomaly detection.

Model: Isolation Forest (Liu, Ting & Zhou, 2008; scikit-learn implementation),
used as *novelty detection*: it is trained only on each area's baseline period
(assumed normal operation) and then scores every later reading. Features are
normalised by each area's own baseline, so one pooled model serves all areas.

The module also combines the statistical flags (coal_ewi), the ML flags and the
first-principle indicators (coal_physics) into one priority board, and
evaluates the detectors against known events when labels are available
(for example the simulated workbook).
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any

import numpy as np
import pandas as pd
from sklearn.ensemble import IsolationForest
from sklearn.metrics import f1_score, precision_score, recall_score

from coal_physics import CoalProps, physics_assessment, props_table

FEATURES = ["z_suhu", "z_ewma", "z_beda_shift_sama", "z_kemiringan", "hujan", "status_basah"]


@dataclass
class MLSettings:
    n_estimators: int = 300
    train_quantile: float = 0.02   # share of baseline readings allowed to score as anomalous
    slope_window: int = 6          # readings used for the local slope feature (about 3 days)
    random_state: int = 42         # fixed seed: results are reproducible
    lookback: int = 2              # ML flags in the last N readings count for the area


def build_features(trends: pd.DataFrame, s: MLSettings | None = None) -> pd.DataFrame:
    """Add baseline-normalised features to the trend table (one row per reading)."""
    s = s or MLSettings()
    out = trends.copy()
    for col in FEATURES:
        out[col] = np.nan
    valid = out["temperature_c"].notna() & out["timestamp"].notna() & out["baseline_mean_c"].notna()
    for _, part in out.loc[valid].groupby("area", sort=False):
        part = part.sort_values("timestamp")
        mean, std = part["baseline_mean_c"].iloc[0], part["baseline_std_c"].iloc[0]
        temp = part["temperature_c"].astype(float)
        prev_same = part.groupby("shift")["temperature_c"].shift(1)
        slope = temp.rolling(s.slope_window, min_periods=3).apply(
            lambda y: np.polyfit(np.arange(len(y)), y, 1)[0], raw=True)
        out.loc[part.index, "z_suhu"] = ((temp - mean) / std).values
        out.loc[part.index, "z_ewma"] = ((part["ewma_c"] - mean) / std).values
        out.loc[part.index, "z_beda_shift_sama"] = ((temp - prev_same) / std).fillna(0).values
        out.loc[part.index, "z_kemiringan"] = (slope / std).fillna(0).values
        out.loc[part.index, "hujan"] = part["rain"].astype(float).values
        out.loc[part.index, "status_basah"] = part["coal_status_code"].isin(["L", "B"]).astype(float).values
    return out


def fit_isolation_forest(features: pd.DataFrame, s: MLSettings | None = None) -> tuple[pd.DataFrame, IsolationForest, float]:
    """Train on baseline readings, score all readings. Returns (table, model, threshold)."""
    s = s or MLSettings()
    out = features.copy()
    usable = out[FEATURES].notna().all(axis=1)
    train = usable & out["in_baseline"]
    out["skor_ml"] = np.nan
    out["anomali_ml"] = False
    out["anomali_ml_panas"] = False
    if train.sum() < 20:
        return out, None, np.nan
    model = IsolationForest(n_estimators=s.n_estimators, random_state=s.random_state, contamination="auto")
    model.fit(out.loc[train, FEATURES].to_numpy())
    # score_samples: higher = more normal. Flip sign so that higher = more anomalous.
    train_scores = -model.score_samples(out.loc[train, FEATURES].to_numpy())
    threshold = float(np.quantile(train_scores, 1 - s.train_quantile))
    scores = -model.score_samples(out.loc[usable, FEATURES].to_numpy())
    out.loc[usable, "skor_ml"] = scores
    out.loc[usable, "anomali_ml"] = scores > threshold
    # Process-safety relevance: only anomalies on the hot side indicate self-heating.
    hot_side = (out["z_suhu"] > 0) | (out["z_kemiringan"] > 0)
    out["anomali_ml_panas"] = out["anomali_ml"] & hot_side
    for col in ("anomali_ml", "anomali_ml_panas"):
        out[col] = out[col].astype(bool)
    return out, model, threshold


def integrated_board(board: pd.DataFrame, ml_table: pd.DataFrame, physics: pd.DataFrame, s: MLSettings) -> pd.DataFrame:
    """Combine statistical, ML and physics indicators into one priority per area."""
    rows = []
    for r in board.itertuples():
        part = ml_table.loc[(ml_table["area"] == r.area) & ml_table["skor_ml"].notna()].sort_values("timestamp")
        tail = part.tail(s.lookback)
        ml_flag = bool(tail["anomali_ml_panas"].any()) if len(tail) else False
        ml_score = float(tail["skor_ml"].max()) if len(tail) else np.nan
        phys = physics.loc[physics["area"] == r.area]
        cat = phys["kategori_fisika"].iloc[0] if len(phys) else "-"
        days = phys["estimasi_hari_ke_target"].iloc[0] if len(phys) else np.inf
        points = (r.status_tinjau == "Tinjau") + ml_flag + {"Kritis": 2, "Waspada": 1}.get(cat, 0)
        if cat == "Kritis" or points >= 3:
            prio = "1 Tindakan segera"
        elif points >= 1:
            prio = "2 Tinjau"
        elif r.status_tinjau == "Cek data":
            prio = "3 Cek data"
        else:
            prio = "4 Normal"
        rows.append({"area": r.area, "prioritas_terpadu": prio, "statistik_spc": r.status_tinjau,
                     "anomali_ml": "ya" if ml_flag else "tidak", "skor_ml_maks": round(ml_score, 3) if np.isfinite(ml_score) else np.nan,
                     "kategori_fisika": cat, "estimasi_hari_ke_target": days,
                     "suhu_terakhir_c": r.suhu_terakhir_c, "alasan_spc": r.alasan})
    return pd.DataFrame(rows).sort_values(["prioritas_terpadu", "estimasi_hari_ke_target"], kind="stable").reset_index(drop=True)


def label_events(ml_table: pd.DataFrame, events: dict[str, Any]) -> pd.Series:
    """True for readings inside a known event: events = {area: onset date}."""
    label = pd.Series(False, index=ml_table.index)
    for area, onset in events.items():
        label |= (ml_table["area"] == area) & (ml_table["date"] >= pd.Timestamp(onset))
    return label


def evaluate_detectors(ml_table: pd.DataFrame, events: dict[str, Any]) -> pd.DataFrame:
    """Precision, recall, F1, false alarms and detection delay of each detector after the baseline."""
    data = ml_table.loc[ml_table["skor_ml"].notna() & ~ml_table["in_baseline"]].copy()
    y = label_events(data, events)
    detectors = {
        "Statistik (3σ + EWMA)": data["above_ucl"] | data["ewma_above_ucl"],
        "ML (Isolation Forest, sisi panas)": data["anomali_ml_panas"],
        "Gabungan (salah satu)": data["above_ucl"] | data["ewma_above_ucl"] | data["anomali_ml_panas"],
    }
    rows = []
    for name, pred in detectors.items():
        delays = []
        for area, onset in events.items():
            hits = data.loc[(data["area"] == area) & pred & y, "timestamp"]
            if len(hits):
                delays.append((hits.min() - pd.Timestamp(onset)).total_seconds() / 3600)
        rows.append({
            "detektor": name,
            "presisi": round(precision_score(y, pred, zero_division=0), 3),
            "recall": round(recall_score(y, pred, zero_division=0), 3),
            "f1": round(f1_score(y, pred, zero_division=0), 3),
            "alarm_palsu": int((pred & ~y).sum()),
            "kejadian_terdeteksi": f"{len(delays)}/{len(events)}",
            "rata2_waktu_deteksi_jam": round(float(np.mean(delays)), 1) if delays else np.nan,
        })
    return pd.DataFrame(rows)


def build_model_outputs(outputs: dict[str, Any], props: CoalProps | None = None,
                        ml_settings: MLSettings | None = None, events: dict[str, Any] | None = None) -> dict[str, Any]:
    """Run the ML and first-principle models on the outputs of coal_ewi.build_monitoring_outputs."""
    props, s = props or CoalProps(), ml_settings or MLSettings()
    features = build_features(outputs["temperature_trends"], s)
    ml_table, model, threshold = fit_isolation_forest(features, s)
    physics = physics_assessment(outputs["temperature_trends"], props)
    result = {
        "ml_table": ml_table, "ml_model": model, "ml_threshold": threshold, "ml_settings": s,
        "physics": physics, "props": props, "props_table": props_table(props),
        "integrated": integrated_board(outputs["area_status"], ml_table, physics, s),
        "evaluation": evaluate_detectors(ml_table, events) if events else None,
    }
    return result


def ml_settings_table(s: MLSettings) -> pd.DataFrame:
    return pd.DataFrame([{"pengaturan": k, "nilai": v} for k, v in asdict(s).items()])
