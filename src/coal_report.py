"""Self-contained HTML report and Excel export for Coal Trend Monitor.

The HTML file has no external dependencies (no internet, no Plotly), so it
opens on a phone and can be shared as a single file.
"""
from __future__ import annotations

import html
import math
from datetime import datetime
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from openpyxl.styles import Alignment

from coal_ewi import ACTIVITY_LABELS, fmt_date, fmt_num, settings_table

HEAT_RAMP = ["#FFF4E6", "#FFE0B8", "#FFC078", "#FF922B", "#E8590C", "#B23A06"]
BLUE, ORANGE, GRAY, RED = "#257de0", "#f47230", "#8a8a85", "#d63a3b"

CSS = """
*{box-sizing:border-box}body{margin:0;font-family:-apple-system,Segoe UI,Roboto,Helvetica,Arial,sans-serif;color:#1f1f1e;background:#f7f6f3;line-height:1.55}
main{max-width:1080px;margin:0 auto;padding:20px 16px 48px}h1{font-size:22px;font-weight:600;margin:0 0 4px}h2{font-size:18px;font-weight:600;margin:32px 0 10px}
.muted{color:#6b6a66;font-size:13px}.card{background:#fff;border:1px solid #e6e4de;border-radius:12px;padding:14px 16px}
.summary{font-size:15px;background:#fff;border-left:4px solid #257de0;padding:12px 16px;border-radius:0}
.kpis{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:10px;margin-top:14px}.kpi{background:#efeee9;border-radius:8px;padding:10px 14px}.kpi b{display:block;font-size:24px;font-weight:600}
table{border-collapse:collapse;width:100%;font-size:13px}th{text-align:left;font-weight:600;color:#55544f;border-bottom:1px solid #d9d7d0;padding:7px 8px;white-space:nowrap}td{border-bottom:1px solid #eeece6;padding:7px 8px;vertical-align:top}
.scroll{overflow-x:auto;-webkit-overflow-scrolling:touch}.pill{display:inline-block;font-size:12px;padding:1px 8px;border-radius:6px;white-space:nowrap;font-weight:600}
.p-tinjau{background:#fff1d6;color:#8a5300}.p-cek{background:#e9e8e3;color:#4d4c48}.p-normal{background:#e3f4e6;color:#1f6b2c}
.up{color:#b8590b;font-weight:600}.down{color:#1f62b3}.num{text-align:right;white-space:nowrap;font-variant-numeric:tabular-nums}
.heat td{padding:0;border:2px solid #fff;text-align:center;font-size:10.5px;min-width:30px;height:24px;font-variant-numeric:tabular-nums}.heat th{font-size:11px;padding:3px 2px;text-align:center}.heat th.area,.heat td.area{text-align:left;white-space:nowrap;padding-right:8px;font-size:12px;border:0}
.na{background:repeating-linear-gradient(45deg,#fff,#fff 3px,#eceae4 3px,#eceae4 5px)}
.multiples{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,470px),1fr));gap:12px}.multiples .card{padding:10px 12px}.mh{display:flex;justify-content:space-between;gap:8px;align-items:baseline;margin-bottom:2px}
.legend{display:flex;flex-wrap:wrap;gap:14px;font-size:12px;color:#55544f;margin:6px 0 10px}.legend span{display:inline-flex;align-items:center;gap:5px}
details{margin-top:10px}summary{cursor:pointer;font-weight:600;font-size:14px}.lvl-error{color:#b42323;font-weight:600}.lvl-peringatan{color:#8a5300;font-weight:600}
.note{font-size:12.5px;color:#6b6a66}svg text{font-family:inherit}
.bcards{display:none}.bcard{background:#fff;border:1px solid #e6e4de;border-radius:12px;padding:10px 12px;margin-bottom:8px;font-size:13.5px}
.bcard .top{display:flex;justify-content:space-between;align-items:baseline;gap:8px}.bcard .big{font-size:20px;font-weight:600}
@media (max-width:700px){.btable{display:none}.bcards{display:block}}
"""


def esc(x: Any) -> str:
    if x is None or (isinstance(x, float) and math.isnan(x)) or x is pd.NaT:
        return ""
    return html.escape(str(x))


def _num(x: Any, digits: int = 1, suffix: str = "") -> str:
    if x is None or pd.isna(x):
        return "–"
    return fmt_num(x, digits) + suffix


def _pill(status: str) -> str:
    cls = {"Tinjau": "p-tinjau", "Cek data": "p-cek"}.get(status, "p-normal")
    return f'<span class="pill {cls}">{esc(status)}</span>'


def _arrow(tren: str) -> str:
    if tren.startswith("naik"):
        return f'<span class="up">↑ {esc(tren)}</span>'
    if tren.startswith("turun"):
        return f'<span class="down">↓ {esc(tren)}</span>'
    if tren.startswith("stabil"):
        return f"→ {esc(tren)}"
    return f'<span class="muted">{esc(tren)}</span>'


# ---------------------------------------------------------------------------
def status_table(board: pd.DataFrame) -> str:
    rows = []
    for r in board.itertuples():
        when = f"{fmt_date(r.waktu_terakhir)}<br><span class='muted'>{esc(r.shift_terakhir)}</span>" if pd.notna(r.waktu_terakhir) else "–"
        change = (f"{'+' if r.perubahan_c > 0 else ''}{_num(r.perubahan_c)} °C"
                  f"<br><span class='muted'>vs {r.rentang_jam:.0f} jam lalu</span>") if pd.notna(r.perubahan_c) else "–"
        rows.append(
            f"<tr><td><b>{esc(r.area)}</b><br>{_pill(r.status_tinjau)}</td>"
            f"<td class='num'><b>{_num(r.suhu_terakhir_c, suffix=' °C')}</b><br><span class='muted'>batas {_num(r.batas_atas_c)}</span></td>"
            f"<td>{_arrow(r.tren)}</td><td class='num'>{change}</td>"
            f"<td class='num'>{_num(r.kelengkapan_terbaru_pct, 0, '%')}</td>"
            f"<td>{esc(r.status_batubara) or '–'}</td><td>{when}</td><td>{esc(r.alasan)}</td></tr>")
    head = ("<tr><th>Area</th><th class='num'>Suhu terakhir</th><th>Tren</th><th class='num'>Perubahan*</th>"
            "<th class='num'>Lengkap 7 hari</th><th>Status batubara</th><th>Waktu</th><th>Catatan</th></tr>")
    cards = []
    for r in board.itertuples():
        change = (f"{'+' if r.perubahan_c > 0 else ''}{_num(r.perubahan_c)} °C vs {r.rentang_jam:.0f} jam lalu"
                  if pd.notna(r.perubahan_c) else "")
        when = f"{fmt_date(r.waktu_terakhir)}, {esc(r.shift_terakhir)}" if pd.notna(r.waktu_terakhir) else "belum ada data"
        cards.append(
            f"<div class='bcard'><div class='top'><b>{esc(r.area)}</b>{_pill(r.status_tinjau)}</div>"
            f"<div class='top'><span class='big'>{_num(r.suhu_terakhir_c, suffix=' °C')}</span><span>{_arrow(r.tren)}</span></div>"
            f"<div class='muted'>batas baseline {_num(r.batas_atas_c)} · {change} · lengkap {_num(r.kelengkapan_terbaru_pct, 0, '%')}"
            f"{' · ' + esc(r.status_batubara) if r.status_batubara else ''}</div>"
            f"<div>{esc(r.alasan)}</div><div class='muted'>{when}</div></div>")
    return (f"<div class='card scroll btable'><table>{head}{''.join(rows)}</table></div>"
            f"<div class='bcards'>{''.join(cards)}</div>")


def heatmap(daily: pd.DataFrame, days: int) -> str:
    table = daily.iloc[:, -days:] if days else daily
    values = table.to_numpy(dtype=float)
    finite = values[np.isfinite(values)]
    if not finite.size:
        return "<p class='muted'>Belum ada data suhu.</p>"
    lo, hi = float(np.floor(finite.min())), float(np.ceil(finite.max()))
    span = max(hi - lo, 1.0)

    def color(v: float) -> tuple[str, str]:
        i = min(len(HEAT_RAMP) - 1, int((v - lo) / span * len(HEAT_RAMP)))
        return HEAT_RAMP[i], "#fff" if i >= 4 else "#1f1f1e"

    head = "<tr><th class='area'></th>" + "".join(
        f"<th>{d.day}<br><span class='muted' style='font-size:10px'>{fmt_date(d).split()[1]}</span></th>" for d in table.columns) + "</tr>"
    body = []
    for area, row in table.iterrows():
        cells = []
        for d, v in row.items():
            if pd.isna(v):
                cells.append(f"<td class='na' title='{esc(area)}, {fmt_date(d)}: tidak ada data'></td>")
            else:
                bg, fg = color(v)
                cells.append(f"<td style='background:{bg};color:{fg}' title='{esc(area)}, {fmt_date(d)}: {fmt_num(v)} °C'>{v:.0f}</td>")
        body.append(f"<tr><td class='area'>{esc(area)}</td>{''.join(cells)}</tr>")
    scale = "".join(f"<span style='display:inline-block;width:22px;height:10px;background:{c}'></span>" for c in HEAT_RAMP)
    legend = (f"<div class='legend'><span>{fmt_num(lo, 0)} °C {scale} {fmt_num(hi, 0)} °C</span>"
              "<span><span class='na' style='display:inline-block;width:16px;height:12px;border:1px solid #ddd'></span>tidak ada data</span></div>")
    return f"{legend}<div class='card scroll'><table class='heat'>{head}{''.join(body)}</table></div>"


def area_svg(part: pd.DataFrame, start: pd.Timestamp, end: pd.Timestamp, rain_days: set, w: int = 520, h: int = 170) -> str:
    """Small multiple: temperature, EWMA, baseline limit, flags, gaps, rain and activities."""
    ml, mr, mt, mb = 38, 8, 8, 22
    pw, ph = w - ml - mr, h - mt - mb
    data = part.loc[(part["timestamp"] >= start) & part["temperature_c"].notna()].sort_values("timestamp")
    if data.empty:
        return f"<svg viewBox='0 0 {w} {h}' width='100%'><text x='{w/2}' y='{h/2}' text-anchor='middle' fill='{GRAY}' font-size='12'>Tidak ada data suhu pada periode ini</text></svg>"
    ys = pd.concat([data["temperature_c"], data["ewma_c"], data["ucl_c"], data["ewma_ucl_c"]]).dropna().astype(float)
    y0, y1 = math.floor(ys.min() - 0.5), math.ceil(ys.max() + 0.5)
    t0, t1 = start.value, end.value

    def X(t: pd.Timestamp) -> float:
        return ml + (pd.Timestamp(t).value - t0) / max(t1 - t0, 1) * pw

    def Y(v: float) -> float:
        return mt + (1 - (v - y0) / max(y1 - y0, 1e-9)) * ph

    out = [f"<svg viewBox='0 0 {w} {h}' width='100%' role='img'>"]
    day = pd.Timedelta(days=1)
    for d in sorted(rain_days):
        d = pd.Timestamp(d)
        if start <= d <= end:
            out.append(f"<rect x='{X(d):.1f}' y='{mt}' width='{max(X(d + day) - X(d), 1):.1f}' height='{ph}' fill='#dbe9fb'/>")
    step = max(1, round((y1 - y0) / 4))
    for v in range(int(y0), int(y1) + 1, step):
        out.append(f"<line x1='{ml}' x2='{w - mr}' y1='{Y(v):.1f}' y2='{Y(v):.1f}' stroke='#ecebe6'/>"
                   f"<text x='{ml - 5}' y='{Y(v) + 4:.1f}' text-anchor='end' font-size='10.5' fill='{GRAY}'>{v}</text>")
    n_days = max(1, (end - start).days)
    tick_every = max(1, round(n_days / 6))
    for i in range(0, n_days + 1, tick_every):
        d = (start + pd.Timedelta(days=i)).normalize()
        if X(d + day / 2) > w - mr - 16:
            continue
        out.append(f"<text x='{X(d + day / 2):.1f}' y='{h - 6}' text-anchor='middle' font-size='10.5' fill='{GRAY}'>{d.day} {fmt_date(d).split()[1]}</text>")
    ucl = data["ucl_c"].dropna()
    if len(ucl):
        out.append(f"<line x1='{ml}' x2='{w - mr}' y1='{Y(ucl.iloc[-1]):.1f}' y2='{Y(ucl.iloc[-1]):.1f}' stroke='{GRAY}' stroke-width='1.3' stroke-dasharray='2 3'/>")
    eucl = data["ewma_ucl_c"].dropna()
    if len(eucl):
        out.append(f"<line x1='{ml}' x2='{w - mr}' y1='{Y(eucl.iloc[-1]):.1f}' y2='{Y(eucl.iloc[-1]):.1f}' stroke='{ORANGE}' stroke-opacity='0.7' stroke-width='1' stroke-dasharray='1 3'/>")
    path, ewma_path = [], []
    for i, r in enumerate(data.itertuples()):
        cmd = "M" if i == 0 or r.gap_flag else "L"
        path.append(f"{cmd}{X(r.timestamp):.1f},{Y(r.temperature_c):.1f}")
        if pd.notna(r.ewma_c):
            ewma_path.append(f"{cmd}{X(r.timestamp):.1f},{Y(r.ewma_c):.1f}")
    out.append(f"<path d='{' '.join(ewma_path)}' fill='none' stroke='{ORANGE}' stroke-width='1.6' stroke-dasharray='5 3'/>")
    out.append(f"<path d='{' '.join(path)}' fill='none' stroke='{BLUE}' stroke-width='1.8' stroke-linejoin='round'/>")
    for r in data.itertuples():
        x, y = X(r.timestamp), Y(r.temperature_c)
        tip = f"{fmt_date(r.timestamp)} {r.shift}: {fmt_num(r.temperature_c)} °C"
        if r.above_ucl:
            out.append(f"<rect x='{x - 4.5:.1f}' y='{y - 4.5:.1f}' width='9' height='9' fill='{RED}' transform='rotate(45 {x:.1f} {y:.1f})'><title>{esc(tip)} (di atas batas baseline)</title></rect>")
        elif r.gap_flag:
            out.append(f"<circle cx='{x:.1f}' cy='{y:.1f}' r='4.2' fill='#fff' stroke='{GRAY}' stroke-width='1.6'><title>{esc(tip)} (setelah jeda {r.elapsed_hours:.0f} jam)</title></circle>")
        else:
            out.append(f"<circle cx='{x:.1f}' cy='{y:.1f}' r='2.4' fill='{BLUE}'><title>{esc(tip)}</title></circle>")
        if r.activities:
            out.append(f"<path d='M{x - 4:.1f},{mt + ph:.1f} L{x + 4:.1f},{mt + ph:.1f} L{x:.1f},{mt + ph - 7:.1f} Z' fill='#6a4ce2'><title>{esc(fmt_date(r.timestamp))}: {esc(r.activities)}</title></path>")
    out.append("</svg>")
    return "".join(out)


def small_multiples(trends: pd.DataFrame, board: pd.DataFrame, log_df: pd.DataFrame, days: int) -> str:
    end = log_df["date"].max() + pd.Timedelta(days=1)
    start = max(log_df["date"].min(), end - pd.Timedelta(days=days))
    rain_days = set(log_df.loc[log_df["rain"], "date"].dt.normalize())
    cards = []
    for r in board.itertuples():
        part = trends.loc[trends["area"] == r.area]
        cards.append(f"<div class='card'><div class='mh'><b>{esc(r.area)}</b>{_pill(r.status_tinjau)}</div>"
                     f"{area_svg(part, start, end, rain_days)}</div>")
    legend = (f"<div class='legend'><span><svg width='18' height='8'><line x1='0' x2='18' y1='4' y2='4' stroke='{BLUE}' stroke-width='2'/></svg>Suhu</span>"
              f"<span><svg width='18' height='8'><line x1='0' x2='18' y1='4' y2='4' stroke='{ORANGE}' stroke-width='2' stroke-dasharray='5 3'/></svg>EWMA (rata-rata bergerak)</span>"
              f"<span><svg width='18' height='8'><line x1='0' x2='18' y1='4' y2='4' stroke='{GRAY}' stroke-width='1.5' stroke-dasharray='2 3'/></svg>Batas atas baseline</span>"
              f"<span><svg width='18' height='8'><line x1='0' x2='18' y1='4' y2='4' stroke='{ORANGE}' stroke-width='1.2' stroke-dasharray='1 3'/></svg>Batas EWMA</span>"
              f"<span><svg width='12' height='12'><rect x='2' y='2' width='8' height='8' fill='{RED}' transform='rotate(45 6 6)'/></svg>Di atas batas</span>"
              f"<span><svg width='12' height='12'><circle cx='6' cy='6' r='4' fill='#fff' stroke='{GRAY}' stroke-width='1.5'/></svg>Setelah jeda panjang (garis diputus)</span>"
              "<span><span style='width:14px;height:12px;background:#dbe9fb;display:inline-block'></span>Hari hujan</span>"
              "<span><svg width='12' height='10'><path d='M2,10 L10,10 L6,3 Z' fill='#6a4ce2'/></svg>Aktivitas (shifting, crusher, …)</span></div>")
    return f"{legend}<div class='multiples'>{''.join(cards)}</div>"


def df_table(df: pd.DataFrame, num_cols: tuple[str, ...] = ()) -> str:
    head = "".join(f"<th>{esc(c)}</th>" for c in df.columns)
    rows = []
    for _, r in df.iterrows():
        cells = []
        for c in df.columns:
            v = r[c]
            if c in num_cols and isinstance(v, (int, float, np.floating)) and not pd.isna(v) and math.isinf(v):
                cells.append("<td class='num'>tidak naik</td>")
            elif c in num_cols and isinstance(v, (int, float, np.floating)) and not pd.isna(v):
                cells.append(f"<td class='num'>{fmt_num(v) if isinstance(v, (float, np.floating)) and not float(v).is_integer() else int(v)}</td>")
            elif c == "tingkat":
                cells.append(f"<td class='lvl-{esc(v)}'>{esc(v)}</td>")
            else:
                cells.append(f"<td>{esc(v)}</td>")
        rows.append("<tr>" + "".join(cells) + "</tr>")
    return f"<div class='card scroll'><table><tr>{head}</tr>{''.join(rows)}</table></div>"


def model_section(models: dict[str, Any] | None) -> str:
    """HTML section for the ML and first-principle results (empty when models is None)."""
    if not models:
        return ""
    integ = models["integrated"].drop(columns=["alasan_spc"])
    phys = models["physics"]
    p = models["props"]
    parts = [
        "<h2>Model ML dan first-principle</h2>",
        "<p class='note'><b>Prioritas terpadu</b> menggabungkan tiga pendekatan: statistik (3σ + EWMA), "
        "machine learning (Isolation Forest, dilatih pada periode baseline) dan model fisika self-heating "
        f"(Frank-Kamenetskii + ekstrapolasi Arrhenius ke {fmt_num(p.target_c, 0)} °C).</p>",
        df_table(integ, ("skor_ml_maks", "estimasi_hari_ke_target", "suhu_terakhir_c")),
        f"<details><summary>Detail model fisika per area</summary>{df_table(phys, tuple(c for c in phys.columns if c not in ('area', 'tumpukan', 'kategori_fisika')))}</details>",
    ]
    if models.get("evaluation") is not None:
        ev = models["evaluation"]
        parts.append("<details open><summary>Evaluasi detektor terhadap kejadian yang diketahui (data simulasi)</summary>"
                     f"{df_table(ev, tuple(c for c in ev.columns if c not in ('detektor', 'kejadian_terdeteksi')))}</details>")
    parts.append("<p class='note'>Hasil model fisika adalah estimasi orde besaran (konduksi saja, tumpukan homogen) untuk "
                 "memprioritaskan inspeksi, bukan ambang bahaya resmi.</p>")
    return "".join(parts)


def build_html_report(outputs: dict[str, Any], heatmap_days: int = 28, chart_days: int = 30,
                      models: dict[str, Any] | None = None) -> str:
    board, log_df, trends = outputs["area_status"], outputs["log"], outputs["temperature_trends"]
    issues, s = outputs["data_issues"], outputs["settings"]
    counts = board["status_tinjau"].value_counts()
    serious = issues.loc[issues["tingkat"].isin(["error", "peringatan"])] if len(issues) else issues
    info = issues.loc[issues["tingkat"] == "info"] if len(issues) else issues
    generated = datetime.now().strftime("%d-%m-%Y %H:%M")
    kpis = (f"<div class='kpis'><div class='kpi'>Perlu ditinjau<b>{counts.get('Tinjau', 0)}</b></div>"
            f"<div class='kpi'>Cek data<b>{counts.get('Cek data', 0)}</b></div>"
            f"<div class='kpi'>Normal<b>{counts.get('Normal', 0)}</b></div>"
            f"<div class='kpi'>Masalah data<b>{len(serious)}</b></div></div>")
    by_area = outputs["quality_by_area"]
    area_num_cols = tuple(c for c in by_area.columns if c != "area")
    parts = [
        f"<!DOCTYPE html><html lang='id'><head><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'>"
        f"<title>Laporan tren suhu batubara – {esc(fmt_date(log_df['date'].max()))}</title><style>{CSS}</style></head><body><main>",
        f"<h1>Laporan tren suhu batubara</h1><div class='muted'>Sumber: {esc(outputs['source_name'])} · "
        f"data {esc(fmt_date(log_df['date'].min()))} – {esc(fmt_date(log_df['date'].max()))} · dibuat {generated}</div>",
        f"<h2>Ringkasan</h2><div class='summary'>{esc(outputs['narrative'])}</div>{kpis}",
        f"<h2>Papan status area</h2>{status_table(board)}"
        f"<p class='note'>* Perubahan dibanding pengukuran shift yang sama sebelumnya (biasanya kemarin), supaya beda pagi dan siang tidak terbaca sebagai tren. "
        f"'Naik' atau 'turun' berarti perubahannya lebih besar dari 1 simpangan baku baseline area itu.</p>",
        model_section(models),
        f"<h2>Peta suhu harian maksimum ({min(heatmap_days, outputs['daily_max'].shape[1])} hari terakhir)</h2>"
        f"{heatmap(outputs['daily_max'], heatmap_days)}",
        f"<h2>Grafik per area ({chart_days} hari terakhir)</h2>{small_multiples(trends, board, log_df, chart_days)}",
        "<h2>Mutu data</h2>",
        df_table(outputs["quality_overall"]),
        f"<details open><summary>Masalah yang perlu dicek di workbook ({len(serious)})</summary>"
        + (df_table(serious) if len(serious) else "<p class='muted'>Tidak ada.</p>") + "</details>",
        f"<details><summary>Catatan otomatis: format yang sudah diperbaiki ({len(info)})</summary>"
        + (df_table(info) if len(info) else "<p class='muted'>Tidak ada.</p>") + "</details>",
        f"<details><summary>Kelengkapan dan statistik per area</summary>{df_table(by_area, area_num_cols)}</details>",
        "<h2>Cara membaca dan batasan</h2><div class='card note' style='font-size:13.5px'>"
        f"<p><b>Baseline</b>: {s.baseline_readings} pengukuran pertama tiap area. <b>Batas atas baseline</b> = rata-rata + {fmt_num(s.sigma, 0)} × simpangan baku. "
        f"<b>EWMA</b> memberi bobot {fmt_num(s.ewma_alpha)} pada pengukuran terbaru; garisnya menangkap kenaikan pelan yang tidak terlihat dari satu titik.</p>"
        f"<p><b>Tinjau</b>: ada suhu atau EWMA di atas batas baseline dalam {s.review_lookback} pengukuran terakhir. "
        f"<b>Cek data</b>: kelengkapan {s.recent_days} hari terakhir di bawah {fmt_num(s.min_completeness_pct, 0)}%, data terlambat, atau baseline belum cukup.</p>"
        f"<p><b>Jeda panjang</b>: dua pengukuran berselang lebih dari {fmt_num(s.gap_hours, 0)} jam; lajunya tidak sebanding dengan laju antar-shift.</p>"
        "<p><b>Batasan</b>: semua tanda bersifat statistik terhadap riwayat area itu sendiri. Ini bukan ambang bahaya resmi, bukan skor M-EWI, "
        "dan tidak menggantikan prosedur operasi. Kolom #1 (%) dan #2 (%) belum dipakai karena jenis instrumennya belum dikonfirmasi.</p></div>",
        f"<details><summary>Pengaturan analisis</summary>{df_table(settings_table(s))}</details>",
        "</main></body></html>",
    ]
    return "".join(parts)


def save_excel(outputs: dict[str, Any], path: str | Path, models: dict[str, Any] | None = None) -> Path:
    path = Path(path)
    trends = outputs["temperature_trends"].copy()
    keep = ["area", "date", "shift", "timestamp", "temperature_c", "coal_status", "pile_height_m", "previous_temperature_c",
            "elapsed_hours", "delta_temperature_c", "rate_c_per_hour", "gap_flag", "ewma_c", "baseline_mean_c", "ucl_c",
            "ewma_ucl_c", "above_ucl", "ewma_above_ucl", "rain", "activities", "source_row", "merged_rows"]
    daily = outputs["daily_max"].copy()
    daily.columns = [d.strftime("%Y-%m-%d") for d in daily.columns]
    sheets = {
        "Ringkasan": pd.DataFrame({"ringkasan": [outputs["narrative"]]}),
        "Status area": outputs["area_status"],
        "Mutu data": outputs["quality_overall"],
        "Masalah data": outputs["data_issues"],
        "Mutu per area": outputs["quality_by_area"],
        "Suhu harian maks": daily.reset_index(),
        "Tren suhu": trends[keep],
        "Pengaturan": settings_table(outputs["settings"]),
    }
    if models:
        ml_cols = ["area", "timestamp", "temperature_c", "z_suhu", "z_ewma", "z_beda_shift_sama", "z_kemiringan",
                   "hujan", "status_basah", "skor_ml", "anomali_ml", "anomali_ml_panas"]
        sheets["Prioritas terpadu"] = models["integrated"]
        sheets["Model fisika"] = models["physics"]
        sheets["Parameter fisika"] = models["props_table"]
        sheets["Skor ML"] = models["ml_table"].loc[models["ml_table"]["skor_ml"].notna(), ml_cols]
        if models.get("evaluation") is not None:
            sheets["Evaluasi detektor"] = models["evaluation"]
    with pd.ExcelWriter(path, engine="openpyxl") as writer:
        for name, df in sheets.items():
            df.to_excel(writer, sheet_name=name, index=False)
            ws = writer.sheets[name]
            ws.freeze_panes = "A2"
            for i, col in enumerate(df.columns, start=1):
                sample = [str(col)] + [str(v) for v in df[col].head(200)]
                width = min(60 if name in ("Ringkasan", "Masalah data", "Status area") else 28, max(len(x) for x in sample) + 2)
                ws.column_dimensions[ws.cell(1, i).column_letter].width = width
        writer.sheets["Ringkasan"].column_dimensions["A"].width = 140
        writer.sheets["Ringkasan"]["A2"].alignment = Alignment(wrap_text=True, vertical="top")
    return path


def save_all(outputs: dict[str, Any], out_dir: str | Path, heatmap_days: int = 28, chart_days: int = 30,
             models: dict[str, Any] | None = None) -> dict[str, Path]:
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    stamp = pd.Timestamp(outputs["log"]["date"].max()).strftime("%Y-%m-%d")
    report = out_dir / f"laporan_suhu_batubara_{stamp}.html"
    report.write_text(build_html_report(outputs, heatmap_days, chart_days, models), encoding="utf-8")
    excel = save_excel(outputs, out_dir / f"data_suhu_batubara_{stamp}.xlsx", models)
    return {"report": report, "excel": excel}
