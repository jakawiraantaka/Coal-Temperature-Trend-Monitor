"""Build a synthetic Coal Management workbook with the same LOG layout.

Used by the tests and for trying the notebook without operational data.
All values are simulated.
"""
from __future__ import annotations

import math
import random
from datetime import date, timedelta
from pathlib import Path

from openpyxl import Workbook

import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from coal_ewi import ACTIVITY_COLUMNS, AREA_COLUMNS, BUNKER_COLS  # noqa: E402

SHIFTS = ["06:00 - 12:00", "12:00 - 18:00"]
DEMO_START = date(2025, 10, 1)
DEMO_DAYS = 45


def demo_events(days: int = DEMO_DAYS, start: date = DEMO_START) -> dict:
    """Ground truth of the simulated workbook: area -> date when injected self-heating starts."""
    return {"CY 07": start + timedelta(days=days - 7), "CY 08": start + timedelta(days=days - 5)}


def write_header(ws) -> None:
    ws.cell(1, 1, "LOG COAL MANAGEMENT CFSPP PALU-3")
    ws.cell(3, 2, "Tanggal")
    ws.cell(3, 3, "Shift")
    ws.cell(3, 4, "Cuaca")
    ws.cell(3, 5, "Hujan dari")
    ws.cell(3, 6, "Hujan sampai")
    for area, cols in AREA_COLUMNS.items():
        ws.cell(3, cols["status"], area)
        ws.cell(4, cols["status"], "Status")
        ws.cell(4, cols["temperature"], "Temp (°C)")
        if "pile_height" in cols:
            ws.cell(4, cols["pile_height"], "Tinggi (m)")
    ws.cell(3, BUNKER_COLS["bunker_sensor_1_percent"], "#1 (%)")
    ws.cell(3, BUNKER_COLS["bunker_sensor_2_percent"], "#2 (%)")
    for name, col in ACTIVITY_COLUMNS.items():
        ws.cell(3, col, name)
    ws.cell(3, 82, "Remarks")


def build_demo_workbook(path: str | Path, days: int = DEMO_DAYS, seed: int = 7) -> Path:
    """Realistic demo: CY 07 warms up near the end, CY 03 has gaps, rain, typos, duplicates."""
    rng = random.Random(seed)
    wb = Workbook()
    wb.active.title = "Dashboard"
    ws = wb.create_sheet("LOG")
    write_header(ws)
    start = DEMO_START
    base = {a: 33 + (i % 5) * 0.6 for i, a in enumerate(AREA_COLUMNS)}
    row = 5
    rain_days = {12, 26, 40}
    skipped_days = {20, 21, 22}
    for d in range(days):
        if d in skipped_days:
            continue
        day = start + timedelta(days=d)
        for s_i, shift in enumerate(SHIFTS):
            ws.cell(row, 2, day)
            ws.cell(row, 3, "6:00 - 12:00" if (d == 5 and s_i == 0) else shift)
            rain = d in rain_days and s_i == 1
            ws.cell(row, 4, "Hujan" if rain else "Cerah")
            if rain:
                ws.cell(row, 5, "13:30")
                ws.cell(row, 6, "15:00")
            for a_i, (area, cols) in enumerate(AREA_COLUMNS.items()):
                t = base[area] + 0.8 * math.sin((d * 2 + s_i) / 5 + a_i) + rng.gauss(0, 0.35) + 0.6 * s_i
                if area == "CY 07" and d >= days - 7:
                    t += (d - (days - 7)) * 0.9 + 0.4 * s_i
                if area == "CY 08" and d >= days - 5:
                    t += (d - (days - 5)) * 0.35
                if d in rain_days or (d - 1) in rain_days:
                    t -= 1.5 if area.startswith("Tongkang") else 0.6
                status = "L" if (area == "CY 07" and d >= days - 7) else rng.choice("KKKKL")
                ws.cell(row, cols["status"], status)
                if area == "CY 03" and d >= days - 7 and rng.random() < 0.6:
                    pass  # missing readings
                elif d == 8 and s_i == 0 and area == "CY 05":
                    ws.cell(row, cols["temperature"], "35 C?")
                elif d in (3, 15) and area in ("CY 06", "CY 04"):
                    ws.cell(row, cols["temperature"], f"{t:.1f}".replace(".", ","))
                elif d == 30 and s_i == 1 and area == "CY 02 (Coal Shed)":
                    ws.cell(row, cols["temperature"], round(t * 10, 0))  # typo: 341 instead of 34.1
                else:
                    ws.cell(row, cols["temperature"], round(t, 1))
                if "pile_height" in cols:
                    ws.cell(row, cols["pile_height"], round(6 + a_i * 0.3 + rng.random(), 1))
            ws.cell(row, BUNKER_COLS["bunker_sensor_1_percent"], round(60 + rng.random() * 20, 1))
            ws.cell(row, BUNKER_COLS["bunker_sensor_2_percent"], 0 if d % 9 == 0 else round(55 + rng.random() * 20, 1))
            if d == days - 2 and s_i == 0:
                ws.cell(row, ACTIVITY_COLUMNS["coal_shifting_newer_to_older"], "Ya")
            row += 1
            if d == 17 and s_i == 1:  # duplicate entry of the same shift
                ws.cell(row, 2, day)
                ws.cell(row, 3, shift)
                for area, cols in AREA_COLUMNS.items():
                    ws.cell(row, cols["temperature"], round(base[area] + 0.3, 1))
                row += 1
    path = Path(path)
    wb.save(path)
    return path


def build_minimal_workbook(path: str | Path, rows: list[dict], header: bool = True) -> Path:
    """Small workbook for unit tests. Each dict: date, shift, temps {area: value}."""
    wb = Workbook()
    ws = wb.active
    ws.title = "LOG"
    if header:
        write_header(ws)
    for i, r in enumerate(rows):
        excel_row = 5 + i
        ws.cell(excel_row, 2, r.get("date"))
        ws.cell(excel_row, 3, r.get("shift"))
        for area, value in r.get("temps", {}).items():
            ws.cell(excel_row, AREA_COLUMNS[area]["temperature"], value)
        if r.get("full", True):
            for area, cols in AREA_COLUMNS.items():
                ws.cell(excel_row, cols["status"], "K")
                if "pile_height" in cols:
                    ws.cell(excel_row, cols["pile_height"], 7.0)
        for col, value in r.get("cells", {}).items():
            ws.cell(excel_row, col, value)
    path = Path(path)
    wb.save(path)
    return path


if __name__ == "__main__":
    out = build_demo_workbook(Path(sys.argv[1] if len(sys.argv) > 1 else "demo_coal_management.xlsx"))
    print("Workbook simulasi dibuat:", out)
