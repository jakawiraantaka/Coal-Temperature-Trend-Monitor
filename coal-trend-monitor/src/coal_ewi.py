"""Coal Trend Monitor: read, check and summarise CFSPP Palu-3 coal management logs.

The module reads the raw `LOG` sheet, reports every data problem it finds, and
calculates descriptive and statistical temperature trends per area.

Important: "Tinjau" (review) flags are statistical. They compare each area with
its own baseline period. They are NOT approved safety alarm limits and do not
replace an operating procedure. A calibrated M-EWI score needs validated
moisture data, approved thresholds and verified incident labels.
"""
from __future__ import annotations

import math
import re
from dataclasses import asdict, dataclass
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from openpyxl import load_workbook
from openpyxl.utils import get_column_letter

# ---------------------------------------------------------------------------
# Workbook layout (1-based Excel column numbers in the LOG sheet)
# ---------------------------------------------------------------------------
AREA_COLUMNS: dict[str, dict[str, int]] = {
    "Tongkang (Unloading)": {"status": 7, "temperature": 8},
    "Transfer Tower #2": {"status": 9, "temperature": 10},
    "CY 08": {"status": 11, "temperature": 12, "pile_height": 13},
    "CY 07": {"status": 14, "temperature": 15, "pile_height": 16},
    "CY 06": {"status": 17, "temperature": 18, "pile_height": 19},
    "CY 05": {"status": 20, "temperature": 21, "pile_height": 22},
    "CY 04": {"status": 23, "temperature": 24, "pile_height": 25},
    "CY 03": {"status": 26, "temperature": 27, "pile_height": 28},
    "CY 02 (Coal Shed)": {"status": 29, "temperature": 30, "pile_height": 31},
    "CY 01 (Coal Shed)": {"status": 32, "temperature": 33, "pile_height": 34},
    "Crusher House": {"status": 35, "temperature": 36},
}

# Header words used to check that each area block has not shifted. Ordered from
# most to least specific; matching ignores spaces, case and punctuation.
AREA_HEADER_ALIASES: dict[str, list[str]] = {
    "Tongkang (Unloading)": ["TONGKANG", "UNLOADING"],
    "Transfer Tower #2": ["TRANSFERTOWER2", "TT2", "TRANSFERTOWER"],
    "CY 08": ["CY08", "CY8"],
    "CY 07": ["CY07", "CY7"],
    "CY 06": ["CY06", "CY6"],
    "CY 05": ["CY05", "CY5"],
    "CY 04": ["CY04", "CY4"],
    "CY 03": ["CY03", "CY3"],
    "CY 02 (Coal Shed)": ["CY02", "CY2"],
    "CY 01 (Coal Shed)": ["CY01", "CY1"],
    "Crusher House": ["CRUSHERHOUSE", "CRUSHER"],
}

DATE_COL, SHIFT_COL, WEATHER_COL, RAIN_FROM_COL, RAIN_TO_COL = 2, 3, 4, 5, 6
BUNKER_COLS = {"bunker_sensor_1_percent": 37, "bunker_sensor_2_percent": 38}
REMARKS_COL = 82
HEADER_ROWS = range(1, 5)
FIRST_DATA_ROW = 5

ACTIVITY_COLUMNS = {
    "coal_shifting_newer_to_older": 76,
    "top_coal_push_toward_shed": 77,
    "coal_shed_extraction": 78,
    "coal_crusher": 79,
    "coal_feeder": 80,
    "transfer_tower": 81,
}
ACTIVITY_LABELS = {
    "coal_shifting_newer_to_older": "coal shifting",
    "top_coal_push_toward_shed": "push ke shed",
    "coal_shed_extraction": "ekstraksi shed",
    "coal_crusher": "crusher",
    "coal_feeder": "feeder",
    "transfer_tower": "transfer tower",
}

STATUS_LABELS = {"K": "Kering", "L": "Lembab", "B": "Basah"}

# Physical plausibility only (catches typos such as 355 instead of 35.5).
# These are not safety limits.
PLAUSIBLE_RANGE = {"temperature_c": (0.0, 300.0), "pile_height_m": (0.0, 30.0)}

BLANK_MARKERS = {"-", "--", "–", "—", "n/a", "na", "nil", "x", "off", "kosong", "tidak ada", "tdk ada"}
FALSE_MARKERS = {"", "0", "-", "no", "n", "tidak", "tdk", "false", "x", "off"}

MONTHS_ID = ["Jan", "Feb", "Mar", "Apr", "Mei", "Jun", "Jul", "Agu", "Sep", "Okt", "Nov", "Des"]


@dataclass
class Settings:
    """Analysis settings. All are statistical or data-handling choices."""

    gap_hours: float = 24.0             # readings further apart than this are marked "jeda panjang"
    baseline_readings: int = 28         # first N valid readings per area form its baseline (2 weeks x 2 shifts)
    min_baseline_readings: int = 8      # fewer than this: no statistical limits for the area
    ewma_alpha: float = 0.3             # weight of the newest reading in the EWMA (0-1)
    sigma: float = 3.0                  # width of the baseline limits in standard deviations
    recent_days: int = 7                # window for "kelengkapan terbaru"
    min_completeness_pct: float = 80.0  # below this the area gets "Cek data"
    review_lookback: int = 2            # statistical flags in the last N readings trigger "Tinjau"
    strict_layout: bool = True          # stop when the column layout looks shifted
    min_std_c: float = 0.1              # floor for baseline std (thermometer resolution)


class LayoutError(ValueError):
    """Raised when the LOG sheet columns do not look like the expected layout."""


# ---------------------------------------------------------------------------
# Small parsers
# ---------------------------------------------------------------------------
def parse_number(value: Any) -> tuple[float | None, str]:
    """Parse a cell into a float.

    Returns (number, status) where status is one of
    "empty", "ok", "converted" (fixed formatting such as "35,5" or "35 °C")
    or "invalid" (text that could not be read as a number).
    """
    if value is None:
        return None, "empty"
    if isinstance(value, bool):
        return None, "invalid"
    if isinstance(value, (int, float, np.integer, np.floating)):
        if isinstance(value, float) and math.isnan(value):
            return None, "empty"
        return float(value), "ok"
    if isinstance(value, (datetime, date)):
        return None, "invalid"

    raw = str(value).replace(" ", " ").strip()
    if raw == "" or raw.lower() in BLANK_MARKERS:
        return None, "empty"

    text = raw.replace("°C", "").replace("ºC", "").replace("°", "").replace("º", "")
    text = re.sub(r"(?i)\s*(deg|c|m|%)\s*$", "", text).strip()
    text = text.replace(" ", "")
    if re.fullmatch(r"[+-]?\d{1,3}(\.\d{3})+,\d+", text):      # 1.234,5
        text = text.replace(".", "").replace(",", ".")
    elif re.fullmatch(r"[+-]?\d+,\d+", text):                   # 35,5
        text = text.replace(",", ".")
    try:
        number = float(text)
    except ValueError:
        return None, "invalid"
    if math.isnan(number) or math.isinf(number):
        return None, "invalid"
    return number, "converted"


def parse_shift(value: Any) -> tuple[str, float, float] | None:
    """Read a shift such as "06:00 - 12:00", "6.00-12.00" or "18:00 - 00:00".

    Returns (canonical label, start hour, end hour) or None when no time is found.
    The end hour may be above 24 for shifts that cross midnight.
    """
    if value is None:
        return None
    if isinstance(value, datetime):
        value = value.time()
    if hasattr(value, "hour") and hasattr(value, "minute") and not isinstance(value, date):
        start = value.hour + value.minute / 60
        return _shift_label(start, start + 6), start, start + 6
    times = re.findall(r"(\d{1,2})\s*[:.]\s*(\d{2})", str(value))
    if not times:
        return None
    sh, sm = int(times[0][0]), int(times[0][1])
    if sh > 24 or sm > 59:
        return None
    start = sh + sm / 60
    if len(times) > 1:
        eh, em = int(times[1][0]), int(times[1][1])
        if eh > 24 or em > 59:
            return None
        end = eh + em / 60
        if end <= start:
            end += 24
    else:
        end = start + 6
    return _shift_label(start, end), start, end


def _shift_label(start: float, end: float) -> str:
    def fmt(h: float) -> str:
        h = h % 24
        return f"{int(h):02d}:{int(round((h - int(h)) * 60)):02d}"
    return f"{fmt(start)} - {fmt(end)}"


def parse_date(value: Any) -> date | None:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, str) and value.strip():
        parsed = pd.to_datetime(value.strip(), dayfirst=True, errors="coerce")
        if pd.notna(parsed):
            return parsed.date()
    return None


def is_active(value: Any) -> bool:
    if value is None:
        return False
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return value != 0 and not (isinstance(value, float) and math.isnan(value))
    return str(value).strip().lower() not in FALSE_MARKERS


def _normalize(text: Any) -> str:
    return re.sub(r"[^A-Z0-9]", "", str(text or "").upper())


def fmt_num(x: Any, digits: int = 1) -> str:
    """Indonesian decimal comma: 35.5 -> '35,5'."""
    return f"{float(x):.{digits}f}".replace(".", ",")


def fmt_date(d: Any) -> str:
    d = pd.Timestamp(d)
    return f"{d.day} {MONTHS_ID[d.month - 1]} {d.year}"


def _col(col: int, label: str = "") -> str:
    return f"{get_column_letter(col)} ({label})" if label else get_column_letter(col)


def _issue(level: str, category: str, row: Any, column: str, value: Any, note: str) -> dict[str, Any]:
    return {"tingkat": level, "kategori": category, "baris": row, "kolom": column,
            "nilai": None if value is None else str(value), "keterangan": note}


# ---------------------------------------------------------------------------
# Loading
# ---------------------------------------------------------------------------
def _cell(row: tuple, col: int) -> Any:
    return row[col - 1] if len(row) >= col else None


def check_layout(header_rows: list[tuple]) -> list[dict[str, Any]]:
    """Compare the header text with the expected area columns."""
    issues = []
    max_col = max(AREA_COLUMNS[a].get("pile_height", AREA_COLUMNS[a]["temperature"]) for a in AREA_COLUMNS) + 4
    cells: dict[int, str] = {}
    for row in header_rows:
        for col in range(1, max_col + 1):
            text = _normalize(_cell(row, col))
            if text:
                cells[col] = cells.get(col, "") + "|" + text
    for area, cols in AREA_COLUMNS.items():
        first, last = cols["status"], max(cols.values())
        found_col = None
        for alias in AREA_HEADER_ALIASES[area]:
            hits = [c for c, txt in sorted(cells.items()) if re.search(rf"{alias}(?!\d)", txt)]
            if hits:
                found_col = hits[0]
                break
        if found_col is None:
            issues.append(_issue("info", "tata letak", "header", _col(first), None,
                                 f"Judul untuk '{area}' tidak ditemukan; posisi kolom tidak bisa diverifikasi dari judul."))
        elif first < found_col <= last:
            issues.append(_issue("peringatan", "tata letak", "header", _col(found_col), None,
                                 f"Judul '{area}' mulai di kolom {get_column_letter(found_col)}, bukan {get_column_letter(first)}. "
                                 "Periksa apakah ada kolom yang bergeser."))
        elif found_col != first:
            issues.append(_issue("error", "tata letak", "header", _col(found_col), None,
                                 f"Judul '{area}' ada di kolom {get_column_letter(found_col)}, "
                                 f"padahal program membaca kolom {get_column_letter(first)}-{get_column_letter(last)}. "
                                 "Kemungkinan ada kolom yang disisipkan atau dihapus."))
    return issues


def _check_value_patterns(df: pd.DataFrame, invalid_counts: dict[str, int]) -> list[dict[str, Any]]:
    """Catch shifted columns from the data itself (independent of header text)."""
    issues = []
    for area, cols in AREA_COLUMNS.items():
        for kind, low, high in (("temperature_c", 15, 150), ("pile_height_m", 0, 30)):
            name = f"{area}__{kind}"
            if name not in df or (kind == "pile_height_m" and "pile_height" not in cols):
                continue
            col_no = cols["temperature" if kind == "temperature_c" else "pile_height"]
            values = pd.to_numeric(df[name], errors="coerce").dropna()
            n_invalid = invalid_counts.get(name, 0)
            if len(values) + n_invalid >= 5 and n_invalid > len(values):
                issues.append(_issue("error", "tata letak", "data", _col(col_no, area), None,
                                     f"Sebagian besar isi kolom {kind} {area} berupa teks ({n_invalid} sel). "
                                     "Kemungkinan kolom bergeser."))
            elif len(values) >= 5 and not low <= values.median() <= high:
                issues.append(_issue("error", "tata letak", "data", _col(col_no, area), None,
                                     f"Median kolom {kind} {area} = {values.median():.1f}, tidak tampak seperti "
                                     f"{'suhu (°C)' if kind == 'temperature_c' else 'tinggi tumpukan (m)'}. "
                                     "Kemungkinan kolom bergeser."))
    return issues


def load_coal_log(file_path: str | Path, settings: Settings | None = None) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Read the LOG sheet. Returns (log_df, issues_df).

    log_df has one row per date and shift (duplicates merged). issues_df lists
    every data problem found, with the Excel row and column to check.
    """
    settings = settings or Settings()
    workbook = load_workbook(file_path, data_only=True, read_only=True)
    if "LOG" not in workbook.sheetnames:
        workbook.close()
        raise ValueError(f"Sheet 'LOG' tidak ditemukan. Sheet yang ada: {', '.join(workbook.sheetnames)}")
    ws = workbook["LOG"]

    issues: list[dict[str, Any]] = []
    header_rows: list[tuple] = []
    records: list[dict[str, Any]] = []
    invalid_counts: dict[str, int] = {}

    for row_number, row in enumerate(ws.iter_rows(min_row=1, values_only=True), start=1):
        if row_number in HEADER_ROWS:
            header_rows.append(row)
            continue
        if row_number < FIRST_DATA_ROW:
            continue
        day = parse_date(_cell(row, DATE_COL))
        if day is None:
            has_temperature = any(parse_number(_cell(row, c["temperature"]))[0] is not None
                                  for c in AREA_COLUMNS.values())
            if has_temperature:
                issues.append(_issue("peringatan", "tanggal", row_number, _col(DATE_COL, "Tanggal"),
                                     _cell(row, DATE_COL), "Baris berisi suhu tetapi tanggalnya tidak terbaca; baris dilewati."))
            continue

        raw_shift = _cell(row, SHIFT_COL)
        shift = parse_shift(raw_shift)
        if shift is None:
            issues.append(_issue("peringatan", "shift", row_number, _col(SHIFT_COL, "Shift"), raw_shift,
                                 "Jam shift tidak dikenali; baris tidak dipakai untuk tren."))
            label, timestamp = (str(raw_shift).strip() if raw_shift is not None else None), pd.NaT
        else:
            label, start, end = shift
            timestamp = datetime.combine(day, datetime.min.time()) + timedelta(hours=(start + end) / 2)
            if raw_shift is not None and str(raw_shift).strip() != label:
                issues.append(_issue("info", "shift", row_number, _col(SHIFT_COL, "Shift"), raw_shift,
                                     f"Ditulis berbeda; dibaca sebagai '{label}'."))

        rec: dict[str, Any] = {
            "source_row": row_number,
            "merged_rows": str(row_number),
            "date": day,
            "shift": label,
            "timestamp": timestamp,
            "weather": _cell(row, WEATHER_COL),
            "rain_from": _cell(row, RAIN_FROM_COL),
            "rain_to": _cell(row, RAIN_TO_COL),
            "remarks": _cell(row, REMARKS_COL),
        }

        def read_number(name: str, col: int, label_: str, kind: str | None = None) -> None:
            value, status = parse_number(_cell(row, col))
            if status == "converted":
                issues.append(_issue("info", "format angka", row_number, _col(col, label_), _cell(row, col),
                                     f"Dikonversi menjadi {value:g}."))
            elif status == "invalid":
                invalid_counts[name] = invalid_counts.get(name, 0) + 1
                issues.append(_issue("peringatan", "angka tidak terbaca", row_number, _col(col, label_), _cell(row, col),
                                     "Bukan angka; dianggap kosong. Periksa catatan sumber."))
            if value is not None and kind in PLAUSIBLE_RANGE:
                low, high = PLAUSIBLE_RANGE[kind]
                if not low <= value <= high:
                    issues.append(_issue("peringatan", "di luar rentang wajar", row_number, _col(col, label_), value,
                                         f"Di luar rentang fisik {low:g}-{high:g}; kemungkinan salah ketik. Tidak dipakai."))
                    value = None
            rec[name] = value

        for name, col in BUNKER_COLS.items():
            read_number(name, col, name)
        for activity, col in ACTIVITY_COLUMNS.items():
            rec[activity] = _cell(row, col)
        for area, cols in AREA_COLUMNS.items():
            rec[f"{area}__status"] = _cell(row, cols["status"])
            read_number(f"{area}__temperature_c", cols["temperature"], f"{area} suhu", "temperature_c")
            if "pile_height" in cols:
                read_number(f"{area}__pile_height_m", cols["pile_height"], f"{area} tinggi", "pile_height_m")
            else:
                rec[f"{area}__pile_height_m"] = None
        records.append(rec)
    workbook.close()

    if not records:
        raise ValueError("Tidak ditemukan baris bertanggal pada sheet 'LOG' (data diharapkan mulai baris 5).")

    df = pd.DataFrame.from_records(records)
    issues = check_layout(header_rows) + _check_value_patterns(df, invalid_counts) + issues
    layout_errors = [i for i in issues if i["tingkat"] == "error"]
    if layout_errors and settings.strict_layout:
        detail = "\n".join(f"- {i['keterangan']}" for i in layout_errors)
        raise LayoutError("Tata letak sheet LOG tampak berubah, proses dihentikan agar data tidak terbaca keliru:\n"
                          f"{detail}\nSesuaikan AREA_COLUMNS di coal_ewi.py, atau set strict_layout=False bila yakin.")

    df["date"] = pd.to_datetime(df["date"])
    df["timestamp"] = pd.to_datetime(df["timestamp"])
    df, dup_issues = _merge_duplicates(df)
    issues.extend(dup_issues)

    df["rain"] = df.apply(_rain_flag, axis=1)
    df = df.sort_values(["timestamp", "date", "source_row"], kind="stable", na_position="last").reset_index(drop=True)
    issues_df = pd.DataFrame(issues, columns=["tingkat", "kategori", "baris", "kolom", "nilai", "keterangan"])
    return df, issues_df


def _rain_flag(row: pd.Series) -> bool:
    if is_active(row.get("rain_from")) or is_active(row.get("rain_to")):
        return True
    weather = str(row.get("weather") or "").lower()
    return any(word in weather for word in ("hujan", "rain", "gerimis"))


def _merge_duplicates(df: pd.DataFrame) -> tuple[pd.DataFrame, list[dict[str, Any]]]:
    """Merge rows with the same date and shift: numbers averaged, text takes the first value."""
    issues: list[dict[str, Any]] = []
    key = df["date"].dt.strftime("%Y-%m-%d") + "|" + df["shift"].fillna("(kosong)")
    dup_mask = key.duplicated(keep=False) & df["timestamp"].notna()
    if not dup_mask.any():
        return df, issues

    numeric_cols = [c for c in df.columns if c.endswith(("__temperature_c", "__pile_height_m")) or c in BUNKER_COLS]
    keep = df.loc[~dup_mask]
    merged_rows = []
    for _, group in df.loc[dup_mask].groupby(key[dup_mask], sort=False):
        merged = group.iloc[0].copy()
        for col in df.columns:
            if col in numeric_cols:
                values = pd.to_numeric(group[col], errors="coerce").dropna()
                merged[col] = values.mean() if len(values) else np.nan
            elif col not in ("source_row", "merged_rows"):
                non_null = group[col].dropna()
                if len(non_null):
                    merged[col] = non_null.iloc[0]
        rows = ", ".join(str(r) for r in group["source_row"])
        merged["source_row"] = int(group["source_row"].min())
        merged["merged_rows"] = rows
        merged_rows.append(merged)
        conflicts = [c.split("__")[0] for c in numeric_cols if c.endswith("__temperature_c")
                     and pd.to_numeric(group[c], errors="coerce").dropna().nunique() > 1]
        note = "Catatan ganda untuk tanggal dan shift yang sama; digabung (angka dirata-rata)."
        if conflicts:
            note += " Suhu berbeda di: " + ", ".join(conflicts[:5]) + ("…" if len(conflicts) > 5 else "") + "."
        issues.append(_issue("peringatan", "duplikat", rows, _col(DATE_COL, "Tanggal") + " + " + _col(SHIFT_COL, "Shift"),
                             f"{fmt_date(group['date'].iloc[0])} {group['shift'].iloc[0]}", note))
    out = pd.concat([keep, pd.DataFrame(merged_rows)], ignore_index=True)
    out["date"] = pd.to_datetime(out["date"])
    out["timestamp"] = pd.to_datetime(out["timestamp"])
    return out, issues


# ---------------------------------------------------------------------------
# Trends
# ---------------------------------------------------------------------------
def to_temperature_long(log_df: pd.DataFrame) -> pd.DataFrame:
    """One row per record and area, keeping missing readings."""
    context_cols = ["source_row", "merged_rows", "date", "shift", "timestamp", "weather", "rain",
                    *BUNKER_COLS.keys(), *ACTIVITY_COLUMNS.keys()]
    frames = []
    for area in AREA_COLUMNS:
        subset = log_df[context_cols].copy()
        subset["area"] = area
        subset["coal_status_code"] = log_df[f"{area}__status"].astype("string").str.strip().str.upper()
        subset["temperature_c"] = pd.to_numeric(log_df[f"{area}__temperature_c"], errors="coerce")
        subset["pile_height_m"] = pd.to_numeric(log_df[f"{area}__pile_height_m"], errors="coerce")
        frames.append(subset)
    long_df = pd.concat(frames, ignore_index=True)
    long_df["coal_status"] = long_df["coal_status_code"].map(STATUS_LABELS)
    long_df["activities"] = long_df.apply(
        lambda r: ", ".join(ACTIVITY_LABELS[a] for a in ACTIVITY_COLUMNS if is_active(r[a])), axis=1)
    order = {a: i for i, a in enumerate(AREA_COLUMNS)}
    long_df["_area_order"] = long_df["area"].map(order)
    long_df = long_df.sort_values(["_area_order", "timestamp"], kind="stable").drop(columns="_area_order")
    return long_df.reset_index(drop=True)


def add_temperature_trends(long_df: pd.DataFrame, settings: Settings | None = None) -> pd.DataFrame:
    """Add change, rate, gap flag, EWMA, baseline limits and review flags per area."""
    s = settings or Settings()
    out = long_df.copy()
    new_cols = ["previous_temperature_c", "elapsed_hours", "delta_temperature_c", "rate_c_per_hour", "ewma_c",
                "baseline_mean_c", "baseline_std_c", "ucl_c", "ewma_ucl_c"]
    for col in new_cols:
        out[col] = np.nan
    for col in ["gap_flag", "above_ucl", "ewma_above_ucl", "in_baseline"]:
        out[col] = False

    valid = out["temperature_c"].notna() & out["timestamp"].notna()
    for area, part in out.loc[valid].groupby("area", sort=False):
        part = part.sort_values("timestamp", kind="stable")
        temp = part["temperature_c"].astype(float)
        prev = temp.shift(1)
        elapsed = (part["timestamp"] - part["timestamp"].shift(1)).dt.total_seconds() / 3600
        delta = temp - prev
        rate = delta / elapsed.where(elapsed > 0)
        ewma = temp.ewm(alpha=s.ewma_alpha, adjust=False).mean()

        base = temp.iloc[: s.baseline_readings]
        idx = part.index
        out.loc[idx, "previous_temperature_c"] = prev.values
        out.loc[idx, "elapsed_hours"] = elapsed.values
        out.loc[idx, "delta_temperature_c"] = delta.values
        out.loc[idx, "rate_c_per_hour"] = rate.values
        out.loc[idx, "ewma_c"] = ewma.values
        out.loc[idx, "gap_flag"] = (elapsed > s.gap_hours).fillna(False).values
        out.loc[idx[: len(base)], "in_baseline"] = True
        if len(base) >= s.min_baseline_readings:
            mean = float(base.mean())
            std = max(float(base.std(ddof=1)), s.min_std_c)
            ucl = mean + s.sigma * std
            ewma_ucl = mean + s.sigma * std * math.sqrt(s.ewma_alpha / (2 - s.ewma_alpha))
            out.loc[idx, "baseline_mean_c"] = mean
            out.loc[idx, "baseline_std_c"] = std
            out.loc[idx, "ucl_c"] = ucl
            out.loc[idx, "ewma_ucl_c"] = ewma_ucl
            out.loc[idx, "above_ucl"] = (temp > ucl).values
            out.loc[idx, "ewma_above_ucl"] = (ewma > ewma_ucl).values
    for col in ["gap_flag", "above_ucl", "ewma_above_ucl", "in_baseline"]:
        out[col] = out[col].astype(bool)
    return out


# ---------------------------------------------------------------------------
# Summaries
# ---------------------------------------------------------------------------
def area_status_board(trends: pd.DataFrame, log_df: pd.DataFrame, s: Settings) -> pd.DataFrame:
    """One row per area: latest value, trend, completeness and review status with reasons."""
    latest_ts = log_df["timestamp"].max()
    latest_date = log_df["date"].max()
    recent_start = latest_date - pd.Timedelta(days=s.recent_days - 1)
    recent_records = int((log_df["date"] >= recent_start).sum())
    rows = []
    for area in AREA_COLUMNS:
        part = trends.loc[trends["area"] == area]
        valid = part.loc[part["temperature_c"].notna() & part["timestamp"].notna()].sort_values("timestamp")
        total_completeness = 100 * part["temperature_c"].notna().sum() / len(log_df) if len(log_df) else 0
        recent = part.loc[part["date"] >= recent_start]
        recent_completeness = 100 * recent["temperature_c"].notna().sum() / recent_records if recent_records else 0
        row: dict[str, Any] = {
            "area": area, "status_tinjau": "Normal", "alasan": "",
            "suhu_terakhir_c": np.nan, "waktu_terakhir": pd.NaT, "shift_terakhir": None,
            "perubahan_c": np.nan, "rentang_jam": np.nan, "tren": "tidak dihitung",
            "status_batubara": None, "tinggi_tumpukan_m": np.nan, "baseline_mean_c": np.nan, "batas_atas_c": np.nan,
            "kelengkapan_terbaru_pct": round(recent_completeness, 1),
            "kelengkapan_total_pct": round(total_completeness, 1), "_sort": 0.0,
        }
        reasons, data_reasons = [], []
        if valid.empty:
            data_reasons.append("belum ada data suhu")
        else:
            last = valid.iloc[-1]
            row.update({
                "suhu_terakhir_c": last["temperature_c"], "waktu_terakhir": last["timestamp"],
                "shift_terakhir": last["shift"], "status_batubara": last["coal_status"],
                "tinggi_tumpukan_m": last["pile_height_m"], "baseline_mean_c": last["baseline_mean_c"],
                "batas_atas_c": last["ucl_c"], "_sort": float(last["temperature_c"]),
            })
            same_shift = valid.loc[(valid["shift"] == last["shift"]) & (valid["timestamp"] < last["timestamp"])]
            if len(same_shift):
                ref = same_shift.iloc[-1]
                change = float(last["temperature_c"] - ref["temperature_c"])
                hours = (last["timestamp"] - ref["timestamp"]).total_seconds() / 3600
                row["perubahan_c"], row["rentang_jam"] = round(change, 2), round(hours, 1)
                std = last["baseline_std_c"]
                if pd.notna(std):
                    row["tren"] = "naik" if change > std else "turun" if change < -std else "stabil"
                    if hours > s.gap_hours + 24:
                        row["tren"] += " (pembanding lama)"
            tail = valid.tail(s.review_lookback)
            hot = tail.loc[tail["above_ucl"]]
            if len(hot):
                worst = hot.loc[hot["temperature_c"].idxmax()]
                reasons.append(f"suhu {fmt_num(worst['temperature_c'])} °C di atas batas baseline {fmt_num(worst['ucl_c'])} °C")
            if tail["ewma_above_ucl"].any():
                reasons.append("rata-rata bergerak (EWMA) di atas batas baseline: kenaikan bertahap")
            if reasons and row["tren"].startswith("naik"):
                reasons.append(f"naik {fmt_num(row['perubahan_c'])} °C dibanding shift yang sama {row['rentang_jam']:.0f} jam sebelumnya")
            if reasons and row["status_batubara"] in ("Lembab", "Basah"):
                reasons.append(f"status {row['status_batubara']}")
            if pd.isna(last["baseline_mean_c"]):
                data_reasons.append(f"baseline belum cukup (< {s.min_baseline_readings} pengukuran)")
            stale_hours = (latest_ts - last["timestamp"]).total_seconds() / 3600 if pd.notna(latest_ts) else 0
            if stale_hours > s.gap_hours:
                data_reasons.append(f"data terakhir {stale_hours:.0f} jam sebelum catatan terbaru")
        if recent_completeness < s.min_completeness_pct:
            data_reasons.append(f"kelengkapan {s.recent_days} hari terakhir {recent_completeness:.0f}%")

        if reasons:
            row["status_tinjau"], row["alasan"] = "Tinjau", "; ".join(reasons + data_reasons)
            row["_sort"] += 1000
        elif data_reasons:
            row["status_tinjau"], row["alasan"] = "Cek data", "; ".join(data_reasons)
            row["_sort"] += 500
        else:
            row["alasan"] = {"naik": "naik, masih dalam batas baseline", "turun": "turun"}.get(
                row["tren"].split(" ")[0], "dalam batas variasi baseline")
            context = _recent_context(valid)
            if context:
                row["alasan"] += f" ({context})"
        rows.append(row)
    board = pd.DataFrame(rows).sort_values("_sort", ascending=False, kind="stable").drop(columns="_sort")
    return board.reset_index(drop=True)


def _recent_context(valid: pd.DataFrame) -> str:
    """Mention rain or activities in the last two readings, to explain drops."""
    tail = valid.tail(2)
    notes = []
    if tail["rain"].any():
        notes.append("setelah hujan")
    acts = [a for a in tail["activities"] if a]
    if acts:
        notes.append("aktivitas: " + acts[-1])
    return "; ".join(notes)


def daily_max_table(trends: pd.DataFrame) -> pd.DataFrame:
    data = trends.dropna(subset=["temperature_c"])
    table = data.pivot_table(index="area", columns="date", values="temperature_c", aggfunc="max")
    all_dates = pd.date_range(trends["date"].min(), trends["date"].max(), freq="D")
    table = table.reindex(index=list(AREA_COLUMNS), columns=all_dates)
    return table


def data_quality_report(log_df: pd.DataFrame, trends: pd.DataFrame, issues: pd.DataFrame,
                        board: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Overall summary and per-area coverage. IQR/limit flags are review prompts, not alarms."""
    def count(category: str) -> int:
        return int((issues["kategori"] == category).sum()) if len(issues) else 0

    rate = pd.to_numeric(trends["rate_c_per_hour"], errors="coerce")
    shift_counts = log_df["shift"].fillna("(kosong)").value_counts()
    summary = pd.DataFrame([
        {"metrik": "Jumlah catatan (setelah duplikat digabung)", "nilai": len(log_df)},
        {"metrik": "Rentang tanggal", "nilai": f"{fmt_date(log_df['date'].min())} – {fmt_date(log_df['date'].max())}"},
        {"metrik": "Hari unik", "nilai": int(log_df["date"].dt.date.nunique())},
        {"metrik": "Hari tanpa catatan dalam rentang", "nilai": int(
            len(pd.date_range(log_df["date"].min(), log_df["date"].max())) - log_df["date"].dt.date.nunique())},
        {"metrik": "Catatan per shift", "nilai": ", ".join(f"{k}: {v}" for k, v in shift_counts.items())},
        {"metrik": "Duplikat tanggal-shift yang digabung", "nilai": count("duplikat")},
        {"metrik": "Shift tidak dikenali", "nilai": int((issues["kategori"].eq("shift") & issues["tingkat"].ne("info")).sum()) if len(issues) else 0},
        {"metrik": "Angka dikonversi (koma desimal, satuan)", "nilai": count("format angka")},
        {"metrik": "Angka tidak terbaca", "nilai": count("angka tidak terbaca")},
        {"metrik": "Angka di luar rentang wajar", "nilai": count("di luar rentang wajar")},
        {"metrik": "Pengukuran setelah jeda panjang", "nilai": int(trends["gap_flag"].sum())},
        {"metrik": "Laju tak hingga (harus 0)", "nilai": int(np.isinf(rate).sum())},
        {"metrik": "Sensor bunker #1 kosong / nol", "nilai": f"{int(log_df['bunker_sensor_1_percent'].isna().sum())} / {int((log_df['bunker_sensor_1_percent'] == 0).sum())}"},
        {"metrik": "Sensor bunker #2 kosong / nol", "nilai": f"{int(log_df['bunker_sensor_2_percent'].isna().sum())} / {int((log_df['bunker_sensor_2_percent'] == 0).sum())}"},
        {"metrik": "Pemeriksaan tata letak", "nilai": "ada masalah" if (issues["tingkat"] == "error").any() else "lolos"},
    ])
    area_rows = []
    for area in AREA_COLUMNS:
        part = trends.loc[trends["area"] == area]
        vals = part["temperature_c"].dropna().astype(float)
        if len(vals):
            q1, q3 = vals.quantile(0.25), vals.quantile(0.75)
            iqr = q3 - q1
            outliers = int(((vals < q1 - 1.5 * iqr) | (vals > q3 + 1.5 * iqr)).sum())
        else:
            outliers = 0
        b = board.loc[board["area"] == area].iloc[0]
        area_issues = issues.loc[issues["kolom"].astype(str).str.contains(re.escape(area), na=False)] if len(issues) else issues
        area_rows.append({
            "area": area,
            "suhu_tersedia": int(vals.size),
            "suhu_kosong": int(len(part) - vals.size),
            "kelengkapan_total_pct": b["kelengkapan_total_pct"],
            "kelengkapan_terbaru_pct": b["kelengkapan_terbaru_pct"],
            "suhu_min_c": vals.min() if len(vals) else np.nan,
            "suhu_median_c": vals.median() if len(vals) else np.nan,
            "suhu_maks_c": vals.max() if len(vals) else np.nan,
            "baseline_mean_c": b["baseline_mean_c"],
            "batas_atas_baseline_c": b["batas_atas_c"],
            "kandidat_outlier_iqr": outliers,
            "pengukuran_setelah_jeda": int(part["gap_flag"].sum()),
            "sel_bermasalah": int(len(area_issues)),
            "tinggi_tumpukan_tersedia": int(part["pile_height_m"].notna().sum()),
        })
    return summary, pd.DataFrame(area_rows)


def build_narrative(board: pd.DataFrame, log_df: pd.DataFrame, issues: pd.DataFrame, s: Settings) -> str:
    """Plain-language summary built from fixed templates (traceable to the tables)."""
    last = log_df.loc[log_df["timestamp"].notna()].sort_values("timestamp").iloc[-1]
    parts = [f"Data terakhir: {fmt_date(last['date'])}, shift {last['shift']}."]
    review = board.loc[board["status_tinjau"] == "Tinjau"]
    check = board.loc[board["status_tinjau"] == "Cek data"]
    n = len(board)
    if len(review):
        items = [f"{r.area} ({r.alasan.split(';')[0]})" for r in review.itertuples()]
        parts.append(f"{len(review)} dari {n} area perlu ditinjau: " + "; ".join(items) + ".")
    else:
        parts.append(f"Tidak ada area yang melewati batas baseline-nya pada {s.review_lookback} pengukuran terakhir.")
    if len(check):
        items = [f"{r.area} ({r.alasan.split(';')[0]})" for r in check.itertuples()]
        parts.append(f"{len(check)} area perlu pengecekan data: " + "; ".join(items) + ".")
    rising = board.loc[(board["status_tinjau"] == "Normal") & board["tren"].str.startswith("naik")]
    if len(rising):
        parts.append("Naik tetapi masih dalam batas: " + ", ".join(rising["area"]) + ".")
    recent_start = log_df["date"].max() - pd.Timedelta(days=s.recent_days - 1)
    rain_days = sorted(log_df.loc[log_df["rain"] & (log_df["date"] >= recent_start), "date"].dt.normalize().unique())
    if rain_days:
        parts.append(f"Hujan tercatat ({s.recent_days} hari terakhir): " + ", ".join(fmt_date(d) for d in rain_days) + ".")
    if len(issues):
        warn = issues.loc[issues["tingkat"].isin(["error", "peringatan"])]
        if len(warn):
            counts = warn["kategori"].value_counts()
            parts.append("Masalah data: " + ", ".join(f"{v} {k}" for k, v in counts.items()) + " (lihat bagian Mutu data).")
    parts.append("Tanda 'Tinjau' bersifat statistik terhadap baseline tiap area, bukan ambang bahaya resmi.")
    return " ".join(parts)


# ---------------------------------------------------------------------------
# Entry points
# ---------------------------------------------------------------------------
def build_monitoring_outputs(file_path: str | Path, settings: Settings | None = None) -> dict[str, Any]:
    """Load the workbook and return every table used by the report."""
    s = settings or Settings()
    log_df, issues = load_coal_log(file_path, s)
    trends = add_temperature_trends(to_temperature_long(log_df), s)
    board = area_status_board(trends, log_df, s)
    overall, by_area = data_quality_report(log_df, trends, issues, board)
    return {
        "settings": s,
        "source_name": Path(file_path).name,
        "log": log_df,
        "temperature_trends": trends,
        "area_status": board,
        "daily_max": daily_max_table(trends),
        "quality_overall": overall,
        "quality_by_area": by_area,
        "data_issues": issues,
        "narrative": build_narrative(board, log_df, issues, s),
    }


def settings_table(s: Settings) -> pd.DataFrame:
    return pd.DataFrame([{"pengaturan": k, "nilai": v} for k, v in asdict(s).items()])


def download_google_sheet(url_or_id: str, dest: str | Path = "/content/coal_management.xlsx") -> Path:
    """Download a Google Sheet (or an .xlsx stored in Drive) as .xlsx, in Google Colab.

    Asks for Google sign-in once per Colab session. Google calculates the
    formulas during export, so values match what you see in Google Sheets.
    """
    match = re.search(r"/d/([a-zA-Z0-9_-]+)", url_or_id)
    file_id = match.group(1) if match else url_or_id.strip()
    if not re.fullmatch(r"[a-zA-Z0-9_-]{20,}", file_id):
        raise ValueError("Link Google Sheets tidak dikenali. Salin link lengkap dari address bar.")

    from google.colab import auth  # type: ignore
    import google.auth  # type: ignore
    from google.auth.transport.requests import AuthorizedSession  # type: ignore

    auth.authenticate_user()
    creds, _ = google.auth.default(scopes=["https://www.googleapis.com/auth/drive.readonly"])
    session = AuthorizedSession(creds)
    xlsx_mime = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    base = f"https://www.googleapis.com/drive/v3/files/{file_id}"
    resp = session.get(f"{base}/export", params={"mimeType": xlsx_mime, "supportsAllDrives": "true"})
    if resp.status_code in (400, 403) and "xport" in resp.text:   # file is already an .xlsx in Drive
        resp = session.get(base, params={"alt": "media", "supportsAllDrives": "true"})
    if resp.status_code == 404:
        raise PermissionError("File tidak ditemukan atau akun Google ini tidak punya akses. Periksa link dan izin berbagi.")
    if resp.status_code == 403:
        raise PermissionError("Akun Google ini tidak punya izin membaca file tersebut (403).")
    resp.raise_for_status()
    dest = Path(dest)
    dest.write_bytes(resp.content)
    return dest


def plot_temperature_trends(long_df: pd.DataFrame, area: str | None = None):
    """Interactive Plotly chart for exploring in Colab (optional; the report does not need Plotly)."""
    import plotly.express as px

    data = long_df.dropna(subset=["timestamp", "temperature_c"]).copy()
    if area:
        data = data.loc[data["area"] == area]
    if data.empty:
        raise ValueError("Tidak ada data suhu yang dapat digambarkan untuk pilihan ini.")
    fig = px.line(
        data, x="timestamp", y="temperature_c", color="area", markers=True,
        title="Tren suhu batubara per area",
        labels={"timestamp": "Waktu tengah shift", "temperature_c": "Suhu (°C)", "area": "Area"},
        hover_data=["shift", "coal_status", "pile_height_m", "activities", "source_row"],
    )
    fig.update_layout(hovermode="x unified")
    return fig
