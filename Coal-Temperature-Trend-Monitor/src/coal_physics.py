"""First-principle model of coal stockpile self-heating (spontaneous combustion).

Physics used
------------
1. Heat generation by low-temperature coal oxidation, Arrhenius form:
       q(T) = q_cal * exp[-E/R * (1/T - 1/T_cal)]                [W/m3]
2. Frank-Kamenetskii (FK) steady-state criterion for a slab of half-thickness r:
       delta = E * r^2 * q(Ta) / (lambda * R * Ta^2)
   Self-heating runs away (supercritical) when delta > delta_c (0.878 for a slab).
3. Semenov lumped energy balance for the hottest zone of a pile of height H
   (ground treated as adiabatic, top surface cooled by ambient air):
       rho*cp * dT/dt = q(T) - beta*lambda/H^2 * (T - Ta),  beta = pi^2/4
4. Arrhenius extrapolation of an observed heating rate (same idea as the
   adiabatic "time to maximum rate", TMRad, used for runaway reactions):
       dT/dt(T) = r_obs * exp[E/R * (1/T_obs - 1/T)]
   integrated to give the time needed to reach a target temperature.

Calibration
-----------
q_cal is calibrated so that a 1 m3 cube of coal is exactly critical at the
critical self-ignition temperature measured by Wang et al. (2019) with
wire-mesh-basket tests on low-rank coal:  T_CSIT = 81.5 - 12.73*log10(V).
Thermal properties (rho, cp, lambda) are the "original/wet" values from the
same paper. The activation energy is a user setting (default 100 kJ/mol).

Limits
------
Conduction-only, homogeneous pile, no moisture evaporation/condensation, no
wind-driven air flow, no oxygen depletion. Results are order-of-magnitude
estimates for prioritising inspections, NOT approved alarm limits.
"""
from __future__ import annotations

import math
from dataclasses import asdict, dataclass

import numpy as np
import pandas as pd

R_GAS = 8.314            # J/(mol K)
DELTA_C_SLAB = 0.878     # FK critical value, infinite slab
DELTA_C_CUBE = 2.52      # FK critical value, cube (r = half side)
BETA_SLAB = math.pi ** 2 / 4


@dataclass
class CoalProps:
    """Physical properties and assumptions of the first-principle model."""

    density_kg_m3: float = 1300.0          # Wang et al. 2019, original (wet) low-rank coal
    cp_j_kgk: float = 2720.0               # Wang et al. 2019
    conductivity_w_mk: float = 0.21        # Wang et al. 2019
    activation_energy_kj_mol: float = 100.0  # assumption (typical apparent E of low-rank coal oxidation)
    calib_volume_m3: float = 1.0           # basket volume used for calibration
    ambient_c: float = 30.0                # tropical ambient (Palu, Central Sulawesi)
    target_c: float = 60.0                 # illustrative action temperature, NOT an official limit
    rate_window_days: int = 7              # days used to estimate the observed heating rate
    min_t_stat: float = 2.0                # slope must exceed ~2 standard errors to count as heating
    default_pile_height_m: float = 6.0     # used when an area has no pile height recorded

    @property
    def E(self) -> float:
        return self.activation_energy_kj_mol * 1e3

    @property
    def rho_cp(self) -> float:
        return self.density_kg_m3 * self.cp_j_kgk


def csit_correlation_c(volume_m3: float | np.ndarray) -> float | np.ndarray:
    """Critical self-ignition temperature (deg C) vs pile volume, Wang et al. (2019) Eq. 1.1."""
    return 81.5 - 12.73 * np.log10(volume_m3)


def _calibration(p: CoalProps) -> tuple[float, float]:
    """Return (T_cal in K, q_cal in W/m3) from the FK cube criterion at the CSIT of the basket."""
    t_cal = float(csit_correlation_c(p.calib_volume_m3)) + 273.15
    r = p.calib_volume_m3 ** (1 / 3) / 2
    q_cal = DELTA_C_CUBE * p.conductivity_w_mk * R_GAS * t_cal ** 2 / (p.E * r ** 2)
    return t_cal, q_cal


def heat_generation_w_m3(temp_c: float | np.ndarray, p: CoalProps) -> float | np.ndarray:
    """Volumetric heat release of coal oxidation (Arrhenius), W/m3."""
    t_cal, q_cal = _calibration(p)
    t_k = np.asarray(temp_c, dtype=float) + 273.15
    return q_cal * np.exp(-p.E / R_GAS * (1 / t_k - 1 / t_cal))


def fk_delta(ambient_c: float, half_thickness_m: float, p: CoalProps) -> float:
    """Frank-Kamenetskii parameter delta for a slab."""
    ta = ambient_c + 273.15
    q = float(heat_generation_w_m3(ambient_c, p))
    return p.E * half_thickness_m ** 2 * q / (p.conductivity_w_mk * R_GAS * ta ** 2)


def critical_ambient_c(pile_height_m: float, p: CoalProps) -> float:
    """Ambient temperature above which a pile of this height self-heats to runaway (FK slab, r = H)."""
    lo, hi = -40.0, 300.0
    f = lambda t: fk_delta(t, pile_height_m, p) - DELTA_C_SLAB  # noqa: E731
    if f(lo) > 0:
        return lo
    if f(hi) < 0:
        return hi
    for _ in range(80):  # bisection, monotone in this range
        mid = (lo + hi) / 2
        lo, hi = (mid, hi) if f(mid) < 0 else (lo, mid)
    return (lo + hi) / 2


def critical_height_m(ambient_c: float, p: CoalProps) -> float:
    """Largest pile height that stays subcritical at this ambient temperature (FK slab, r = H)."""
    ta = ambient_c + 273.15
    q = float(heat_generation_w_m3(ambient_c, p))
    return math.sqrt(DELTA_C_SLAB * p.conductivity_w_mk * R_GAS * ta ** 2 / (p.E * q))


def simulate_semenov(start_c: float, pile_height_m: float, p: CoalProps,
                     days: float = 365.0, dt_hours: float = 1.0) -> pd.DataFrame:
    """Integrate the Semenov lumped energy balance (explicit RK4). Stops at 200 deg C."""
    h_v = BETA_SLAB * p.conductivity_w_mk / pile_height_m ** 2       # W/(m3 K)
    dt = dt_hours * 3600.0

    def dTdt(t_c: float) -> float:
        return (float(heat_generation_w_m3(t_c, p)) - h_v * (t_c - p.ambient_c)) / p.rho_cp

    n = int(days * 24 / dt_hours)
    times, temps = [0.0], [start_c]
    t_c = start_c
    for i in range(1, n + 1):
        k1 = dTdt(t_c)
        k2 = dTdt(t_c + dt * k1 / 2)
        k3 = dTdt(t_c + dt * k2 / 2)
        k4 = dTdt(t_c + dt * k3)
        t_c += dt * (k1 + 2 * k2 + 2 * k3 + k4) / 6
        times.append(i * dt_hours / 24)
        temps.append(t_c)
        if t_c > 200:          # runaway: stop, the lumped model is no longer meaningful
            break
    return pd.DataFrame({"hari": times, "suhu_c": temps})


def time_to_reach_days(sim: pd.DataFrame, target_c: float) -> float:
    hit = sim.loc[sim["suhu_c"] >= target_c]
    return float(hit["hari"].iloc[0]) if len(hit) else math.inf


def arrhenius_days_to_target(temp_now_c: float, rate_c_per_day: float, target_c: float, p: CoalProps) -> float:
    """Days to reach target if the observed heating rate accelerates with Arrhenius kinetics.

    Conservative (short) because heat losses, which grow only linearly with
    temperature, are assumed to scale like the generation term.
    """
    if not np.isfinite(rate_c_per_day) or rate_c_per_day <= 0:
        return math.inf
    if temp_now_c >= target_c:
        return 0.0
    temps = np.linspace(temp_now_c, target_c, 400)
    t_now, t_k = temp_now_c + 273.15, temps + 273.15
    rates = rate_c_per_day * np.exp(p.E / R_GAS * (1 / t_now - 1 / t_k))
    return float(np.trapezoid(1 / rates, temps)) if hasattr(np, "trapezoid") else float(np.trapz(1 / rates, temps))


def observed_heating_rate(part: pd.DataFrame, window_days: int) -> tuple[float, float]:
    """Least-squares slope (deg C/day) of daily maximum temperature over the last window_days.

    Returns (slope, t_statistic). A small t-statistic means the slope is not
    distinguishable from day-to-day noise.
    """
    data = part.dropna(subset=["temperature_c"])
    if data.empty:
        return math.nan, math.nan
    daily = data.groupby(data["date"].dt.normalize())["temperature_c"].max()
    daily = daily.loc[daily.index >= daily.index.max() - pd.Timedelta(days=window_days - 1)]
    if len(daily) < 4:
        return math.nan, math.nan
    x = (daily.index - daily.index[0]).days.to_numpy(dtype=float)
    y = daily.to_numpy(dtype=float)
    slope, intercept = np.polyfit(x, y, 1)
    resid = y - (slope * x + intercept)
    dof = len(x) - 2
    se = math.sqrt(float(resid @ resid) / dof / float(((x - x.mean()) ** 2).sum())) if dof > 0 else math.nan
    t_stat = slope / se if se and se > 0 else (math.inf if slope > 0 else 0.0)
    return float(slope), float(t_stat)


def physics_assessment(trends: pd.DataFrame, p: CoalProps | None = None,
                       critical_days: float = 7.0, warning_days: float = 30.0,
                       min_rate: float = 0.2) -> pd.DataFrame:
    """One row per area with first-principle indicators.

    Kategori: Kritis (target reached or < critical_days away), Waspada (< warning_days),
    Pantau (significant heating but further away), Stabil (no significant heating).
    These day limits are illustrative settings, not approved alarm limits.
    """
    p = p or CoalProps()
    rows = []
    for area, part in trends.groupby("area", sort=False):
        part = part.sort_values("timestamp")
        valid = part.dropna(subset=["temperature_c"])
        if valid.empty:
            continue
        t_last = float(valid["temperature_c"].iloc[-1])
        heights = part["pile_height_m"].dropna()
        is_pile = len(heights) > 0
        height = float(heights.tail(10).median()) if is_pile else math.nan
        rate, t_stat = observed_heating_rate(part, p.rate_window_days)
        heating = np.isfinite(rate) and rate >= min_rate and t_stat >= p.min_t_stat
        days_arr = arrhenius_days_to_target(t_last, rate, p.target_c, p) if heating else math.inf
        if t_last >= p.target_c or days_arr <= critical_days:
            cat = "Kritis"
        elif days_arr <= warning_days:
            cat = "Waspada"
        elif heating:
            cat = "Pantau"
        else:
            cat = "Stabil"
        rows.append({
            "area": area,
            "tumpukan": "ya" if is_pile else "bukan (titik transfer)",
            "suhu_terakhir_c": round(t_last, 1),
            "laju_pemanasan_c_per_hari": round(rate, 2) if np.isfinite(rate) else np.nan,
            "t_stat_laju": round(t_stat, 1) if np.isfinite(t_stat) else np.nan,
            "tinggi_tumpukan_m": round(height, 1) if is_pile else np.nan,
            "suhu_ambien_kritis_fk_c": round(critical_ambient_c(height, p), 1) if is_pile else np.nan,
            "rasio_delta_fk": round(fk_delta(p.ambient_c, height, p) / DELTA_C_SLAB, 2) if is_pile else np.nan,
            "estimasi_hari_ke_target": round(days_arr, 1) if np.isfinite(days_arr) else np.inf,
            "kategori_fisika": cat,
        })
    order = {"Kritis": 0, "Waspada": 1, "Pantau": 2, "Stabil": 3}
    df = pd.DataFrame(rows)
    if df.empty:
        return df
    df["_o"] = df["kategori_fisika"].map(order)
    return df.sort_values(["_o", "estimasi_hari_ke_target"], kind="stable").drop(columns="_o").reset_index(drop=True)


def props_table(p: CoalProps) -> pd.DataFrame:
    t_cal, q_cal = _calibration(p)
    rows = [{"parameter": k, "nilai": v} for k, v in asdict(p).items()]
    rows += [{"parameter": "T_kalibrasi_c (CSIT basket)", "nilai": round(t_cal - 273.15, 2)},
             {"parameter": "q_kalibrasi_w_m3", "nilai": round(q_cal, 3)}]
    return pd.DataFrame(rows)
