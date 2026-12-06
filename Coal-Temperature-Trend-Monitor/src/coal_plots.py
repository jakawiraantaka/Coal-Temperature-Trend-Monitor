"""Static matplotlib figures for the Colab notebook (EDA, ML scores, first-principle model)."""
from __future__ import annotations

import numpy as np
import pandas as pd

from coal_physics import CoalProps, R_GAS, critical_ambient_c, simulate_semenov

SERIES = ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17", "#6a4ce2", "#ec4647"]
MUTED = "#b8b8b8"
TEXT2 = "#666666"


def _style(ax, title: str, xlabel: str, ylabel: str) -> None:
    ax.set_title(title, loc="left", fontsize=12, color="#191919")
    ax.set_xlabel(xlabel, color=TEXT2)
    ax.set_ylabel(ylabel, color=TEXT2)
    ax.grid(axis="y", color="#e6e6e6", linewidth=0.8)
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    for side in ("left", "bottom"):
        ax.spines[side].set_color("#cccccc")
    ax.tick_params(colors=TEXT2)


def plot_eda(trends: pd.DataFrame, highlight: list[str], events: dict | None = None):
    """Temperature of every area over time; highlighted areas in colour, the rest grey."""
    import matplotlib.pyplot as plt
    fig, ax = plt.subplots(figsize=(11, 4.2))
    data = trends.dropna(subset=["timestamp", "temperature_c"])
    for area, part in data.groupby("area", sort=False):
        if area not in highlight:
            ax.plot(part["timestamp"], part["temperature_c"], color=MUTED, linewidth=0.8, alpha=0.8)
    for i, area in enumerate(highlight):
        part = data.loc[data["area"] == area]
        ax.plot(part["timestamp"], part["temperature_c"], color=SERIES[i], linewidth=2, label=area)
        if events and area in events:
            ax.axvline(pd.Timestamp(events[area]), color=SERIES[i], linestyle=":", linewidth=1.2)
    ax.plot([], [], color=MUTED, linewidth=0.8, label="area lain")
    ax.legend(frameon=False, loc="upper left")
    _style(ax, "Suhu batubara per area" + (" (garis titik: awal kejadian simulasi)" if events else ""),
           "Waktu", "Suhu (°C)")
    fig.tight_layout()
    return fig


def plot_ml_scores(ml_table: pd.DataFrame, threshold: float, highlight: list[str]):
    """Isolation Forest anomaly score over time with the threshold learned from the baseline."""
    import matplotlib.pyplot as plt
    fig, ax = plt.subplots(figsize=(11, 4))
    data = ml_table.dropna(subset=["skor_ml"])
    for area, part in data.groupby("area", sort=False):
        if area not in highlight:
            ax.plot(part["timestamp"], part["skor_ml"], color=MUTED, linewidth=0.7, alpha=0.7)
    for i, area in enumerate(highlight):
        part = data.loc[data["area"] == area]
        ax.plot(part["timestamp"], part["skor_ml"], color=SERIES[i], linewidth=2, label=area)
        hot = part.loc[part["anomali_ml_panas"]]
        ax.scatter(hot["timestamp"], hot["skor_ml"], s=46, color=SERIES[i], edgecolor="white", linewidth=1.5, zorder=3)
    ax.axhline(threshold, color="#191919", linestyle="--", linewidth=1)
    ax.text(data["timestamp"].min(), threshold, " ambang (dari baseline)", va="bottom", color=TEXT2, fontsize=9)
    ax.plot([], [], color=MUTED, linewidth=0.7, label="area lain")
    ax.legend(frameon=False, loc="upper left")
    _style(ax, "Skor anomali Isolation Forest (titik = anomali sisi panas)", "Waktu", "Skor anomali (lebih tinggi = lebih janggal)")
    fig.tight_layout()
    return fig


def plot_fk_critical(p: CoalProps, physics: pd.DataFrame):
    """Critical ambient temperature vs pile height (Frank-Kamenetskii), with the plant's piles."""
    import matplotlib.pyplot as plt
    fig, ax = plt.subplots(figsize=(8.5, 4.4))
    heights = np.linspace(0.5, 12, 120)
    crit = [critical_ambient_c(h, p) for h in heights]
    ax.plot(heights, crit, color=SERIES[0], linewidth=2, label="suhu ambien kritis (FK, slab r = H)")
    ax.fill_between(heights, crit, [max(crit) + 5] * len(heights), color=SERIES[0], alpha=0.07, linewidth=0)
    ax.axhline(p.ambient_c, color=TEXT2, linestyle="--", linewidth=1, label=f"ambien {p.ambient_c:g} °C")
    piles = physics.dropna(subset=["tinggi_tumpukan_m"])
    ax.scatter(piles["tinggi_tumpukan_m"], [p.ambient_c] * len(piles), s=60, color=SERIES[1],
               edgecolor="white", linewidth=1.5, zorder=3, label="tumpukan CY (tinggi aktual)")
    ax.text(1.0, max(crit) - 2, "superkritis\n(dapat swabakar)", color=TEXT2, fontsize=9, va="top")
    ax.text(9.0, min(crit) - 4, "subkritis", color=TEXT2, fontsize=9)
    ax.set_ylim(min(crit) - 8, max(crit) + 5)
    ax.legend(frameon=False, loc="upper right")
    _style(ax, "Batas swabakar Frank-Kamenetskii", "Tinggi tumpukan H (m)", "Suhu (°C)")
    fig.tight_layout()
    return fig


def plot_semenov(p: CoalProps, heights=(1.0, 3.0, 6.0, 9.0), start_c: float = 40.0, days: float = 1500):
    """Semenov lumped energy balance: temperature of the hot zone over time for several pile heights."""
    import matplotlib.pyplot as plt
    fig, ax = plt.subplots(figsize=(8.5, 4.2))
    for i, h in enumerate(heights):
        sim = simulate_semenov(start_c, h, p, days=days, dt_hours=6)
        sim = sim.loc[sim["suhu_c"] <= 120]
        ax.plot(sim["hari"], sim["suhu_c"], color=SERIES[i], linewidth=2, label=f"H = {h:g} m")
    ax.axhline(p.target_c, color=TEXT2, linestyle="--", linewidth=1)
    ax.text(0, p.target_c, f" target {p.target_c:g} °C", va="bottom", color=TEXT2, fontsize=9)
    ax.legend(frameon=False, loc="upper left", bbox_to_anchor=(0.0, 0.9))
    _style(ax, f"Simulasi neraca energi Semenov dari {start_c:g} °C (ambien {p.ambient_c:g} °C)",
           "Hari", "Suhu zona panas (°C)")
    fig.tight_layout()
    return fig


def plot_arrhenius_projection(trends: pd.DataFrame, physics: pd.DataFrame, area: str, p: CoalProps):
    """Observed daily maximum of one area and its Arrhenius-accelerated projection to the target."""
    import matplotlib.pyplot as plt
    row = physics.set_index("area").loc[area]
    part = trends.loc[(trends["area"] == area)].dropna(subset=["temperature_c"])
    daily = part.groupby(part["date"].dt.normalize())["temperature_c"].max()
    fig, ax = plt.subplots(figsize=(8.5, 4.2))
    ax.plot(daily.index, daily.values, color=SERIES[0], linewidth=2, marker="o", markersize=4, label="suhu maks harian (data)")
    rate, t0 = row["laju_pemanasan_c_per_hari"], row["suhu_terakhir_c"]
    if np.isfinite(row["estimasi_hari_ke_target"]) and rate > 0:
        temps = np.linspace(t0, p.target_c, 200)
        rates = rate * np.exp(p.E / R_GAS * (1 / (t0 + 273.15) - 1 / (temps + 273.15)))
        days = np.concatenate([[0], np.cumsum(np.diff(temps) / ((rates[1:] + rates[:-1]) / 2))])
        when = daily.index.max() + pd.to_timedelta(days, unit="D")
        ax.plot(when, temps, color=SERIES[1], linewidth=2, linestyle="--", label="proyeksi Arrhenius")
        ax.annotate(f"≈ {row['estimasi_hari_ke_target']:.0f} hari ke {p.target_c:g} °C", (when[-1], temps[-1]),
                    textcoords="offset points", xytext=(-150, 4), color="#191919", fontsize=9)
    ax.axhline(p.target_c, color=TEXT2, linestyle=":", linewidth=1)
    ax.legend(frameon=False, loc="upper left")
    _style(ax, f"{area}: laju {rate:.2f} °C/hari, kategori {row['kategori_fisika']}", "Tanggal", "Suhu (°C)")
    fig.autofmt_xdate()
    fig.tight_layout()
    return fig
