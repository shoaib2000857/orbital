"""Collision probability and avoidance-manoeuvre planning.

Pc uses the standard short-encounter (Foster) model: at TCA the relative motion is assumed
rectilinear, the combined position covariance is projected onto the encounter (B-) plane
perpendicular to the relative velocity, and the 2-D Gaussian is integrated over the combined
hard-body disc. The integral is done with Gauss-Legendre quadrature in polar coordinates and
validated against a closed form and against Monte Carlo.

Two cautions come with every number:

* **Dilution.** A low Pc can mean the objects are well separated, or only that their positions
  are so uncertain the probability mass is spread thin. Scaling the covariance by k² and taking
  the maximum over k (Alfano 2005) separates the two: if the actual covariance (k = 1) is larger
  than the worst-case one, the event is in the *dilution region* and its Pc is not reassuring.
* **Long encounters.** The rectilinear model needs the pair to cross the combined uncertainty
  region in a small fraction of an orbit. Slow encounters are flagged rather than trusted.

Manoeuvres: an along-track Δv applied τ seconds before TCA displaces the satellite at TCA by
(Clohessy-Wiltshire)  radial δx = 2Δv/n (1 - cos nτ),  along-track δy = Δv/n (4 sin nτ - 3nτ).
The sweep over Δv is linear and fast; every candidate burn is then *verified*: the post-burn orbit
is propagated with the full model, the original TCA is re-assessed, and the new orbit is
re-screened against the whole catalog so the burn cannot trade one conjunction for another.
"""
from __future__ import annotations

import numpy as np

from .astro import MU, j2_rates, propagate, rtn_basis, rv2coe
from .catalog import COVARIANCE, RADIUS_M

_GL_X, _GL_W = np.polynomial.legendre.leggauss(48)
LONG_ENCOUNTER_FRAC = 0.05          # crossing time over orbital period above which Foster is flagged


def covariance_rtn(kind: str, t_s: float, model: str = "SP") -> np.ndarray:
    (sr, st, sn), growth = COVARIANCE[model][kind]
    st = st + growth * t_s / 3600
    return np.diag([sr**2, st**2, sn**2])


def covariance_eci(kind: str, r: np.ndarray, v: np.ndarray, t_s: float, model: str = "SP") -> np.ndarray:
    B = rtn_basis(r, v)                    # rows = R, T, N in ECI
    return B.T @ covariance_rtn(kind, t_s, model) @ B


def encounter_frame(r1, v1, r2, v2):
    dr, dv = np.subtract(r2, r1), np.subtract(v2, v1)
    y = dv / np.linalg.norm(dv)
    z = np.cross(dr, dv); z /= np.linalg.norm(z)
    x = np.cross(y, z)
    return np.stack([x, z]), dr          # 2x3 projector onto the B-plane, relative position


def pc_2d(miss: np.ndarray, C: np.ndarray, R: float) -> float:
    """∫∫_{|u|<R} N(u; miss, C) du via polar Gauss-Legendre quadrature."""
    Ci = np.linalg.inv(C)
    norm = 1 / (2 * np.pi * np.sqrt(np.linalg.det(C)))
    rho = 0.5 * R * (_GL_X + 1)                          # [0, R]
    th = np.pi * (_GL_X + 1)                             # [0, 2π]
    P, T = np.meshgrid(rho, th, indexing="ij")
    U = np.stack([P * np.cos(T), P * np.sin(T)], -1) - miss
    q = np.einsum("...i,ij,...j->...", U, Ci, U)
    f = norm * np.exp(-0.5 * q) * P
    return float((0.5 * R) * np.pi * np.einsum("i,j,ij->", _GL_W, _GL_W, f))


def pc_circular_exact(sigma: float, R: float) -> float:
    """Closed form for a head-on hit (zero miss) with isotropic covariance: 1 - exp(-R²/2σ²)."""
    return float(-np.expm1(-R * R / (2 * sigma * sigma)))


def pc_monte_carlo(miss, C, R, n=400_000, seed=0) -> tuple[float, float]:
    """Monte Carlo Pc and its standard error."""
    s = np.random.default_rng(seed).multivariate_normal(miss, C, size=n)
    p = float(np.mean(np.einsum("ij,ij->i", s, s) < R * R))
    return p, float(np.sqrt(max(p * (1 - p), 1.0 / n) / n))


def pc_max(miss, C, R, ks=np.geomspace(0.03, 30, 61)) -> dict:
    """Alfano's maximum Pc over covariance scale k (C -> k²C), and whether k = 1 is past the peak."""
    pcs = np.array([pc_2d(miss, k * k * C, R) for k in ks])
    m = int(np.argmax(pcs))
    return {"pc_max": float(pcs[m]), "k_at_max": float(ks[m]), "dilution": bool(ks[m] < 1.0),
            "curve": [(float(k), float(p)) for k, p in zip(ks[::2], pcs[::2])]}


def _bplane(event, kinds, model="SP"):
    r1, v1, r2, v2 = (np.array(event[k]) for k in ("r1", "v1", "r2", "v2"))
    Pm, dr = encounter_frame(r1, v1, r2, v2)
    t = event["tca_s"]
    C3 = covariance_eci(kinds[0], r1, v1, t, model) + covariance_eci(kinds[1], r2, v2, t, model)
    R = (RADIUS_M[kinds[0]] + RADIUS_M[kinds[1]]) / 1000
    return r1, v1, r2, v2, Pm, dr, C3, R


def assess(event: dict, kinds: tuple[str, str], model: str = "SP") -> dict:
    r1, v1, r2, v2, Pm, dr, C3, R = _bplane(event, kinds, model)
    C = Pm @ C3 @ Pm.T
    miss = Pm @ dr
    pc = pc_2d(miss, C, R)
    w, V = np.linalg.eigh(C)
    # Encounter duration: time to cross ±3σ of the combined uncertainty along the relative velocity.
    dv = np.subtract(v2, v1); vrel = float(np.linalg.norm(dv)); u = dv / vrel
    cross_s = 6 * float(np.sqrt(u @ C3 @ u)) / vrel
    period = 2 * np.pi * np.sqrt((1 / (2 / np.linalg.norm(r1) - v1 @ v1 / MU)) ** 3 / MU)
    mx = pc_max(miss, C, R)
    return {"pc": pc, "miss_bplane_km": miss.tolist(), "cov_bplane_km2": C.tolist(), "hbr_km": R,
            "ellipse": {"sigma_km": np.sqrt(w).tolist(), "angle_rad": float(np.arctan2(V[1, 1], V[0, 1]))},
            "pc_max": mx["pc_max"], "k_at_max": mx["k_at_max"], "dilution": mx["dilution"], "pc_vs_k": mx["curve"],
            "encounter_s": cross_s, "long_encounter": bool(cross_s > LONG_ENCOUNTER_FRAC * period),
            "sigma_miss": float(np.sqrt(miss @ np.linalg.solve(C, miss)))}


def tier(pc: float) -> str:
    """Operational tiers in the spirit of NASA CARA: red needs a decision, yellow is watched."""
    return "red" if pc >= 1e-4 else "yellow" if pc >= 1e-6 else "green"


def cw_sweep(event: dict, kinds: tuple[str, str], lead_s: float, dv_max_ms: float, steps: int, model="SP"):
    r1, v1, r2, v2, Pm, dr, C3, R = _bplane(event, kinds, model)
    C = Pm @ C3 @ Pm.T
    a = 1 / (2 / np.linalg.norm(r1) - np.dot(v1, v1) / MU)
    n = np.sqrt(MU / a**3)
    tau = min(lead_s, event["tca_s"]) if event["tca_s"] > 0 else lead_s
    B = rtn_basis(r1, v1)
    curve = []
    fine = np.linspace(-0.2 * dv_max_ms, 0.2 * dv_max_ms, steps)     # burns are usually small: resolve them
    for dv_ms in np.unique(np.round(np.r_[np.linspace(-dv_max_ms, dv_max_ms, steps), fine], 6)):
        dv = dv_ms / 1000
        dx = 2 * dv / n * (1 - np.cos(n * tau))
        dy = dv / n * (4 * np.sin(n * tau) - 3 * n * tau)
        shift = dx * B[0] + dy * B[1]                     # satellite moves; relative position moves opposite
        dr_new = dr - shift
        m = Pm @ dr_new                                  # B-plane miss: the new closest approach
        curve.append((float(dv_ms), pc_2d(m, C, R), float(np.linalg.norm(m))))
    return tau, curve


def plan_maneuver(event: dict, kinds: tuple[str, str], lead_s: float = 2700, pc_max: float = 1e-4,
                  dv_max_ms: float = 1.0, steps: int = 201, cat: dict | None = None,
                  verify: int = 6, rescreen_cfg=None, model: str = "SP") -> dict:
    """Sweep along-track Δv on object 1 (the manoeuvrable one), then verify the smallest burns that
    satisfy the threshold with the full propagator and a re-screen, and keep the first clean one."""
    tau, curve = cw_sweep(event, kinds, lead_s, dv_max_ms, steps, model)
    ok = sorted((c for c in curve if c[1] <= pc_max and c[0] != 0), key=lambda c: abs(c[0]))
    pc0 = next(c[1] for c in curve if abs(c[0]) < 1e-12)
    out = {"lead_s": tau, "pc_max": pc_max, "curve": [(c[0], c[1]) for c in curve], "burn": None, "checked": [],
           "needed": bool(pc0 > pc_max)}
    if not ok or not out["needed"]:
        return out
    if cat is None or "satrec" in cat:
        b = ok[0]
        out["burn"] = {"dv_ms": b[0], "pc_after": b[1], "verified": False}
        return out
    for dv_ms, pc_cw, miss_cw in ok[:verify]:
        chk = verify_burn(cat, event, kinds, dv_ms, tau, pc_max, rescreen_cfg, model)
        chk |= {"dv_ms": dv_ms, "pc_cw": pc_cw, "miss_cw_km": miss_cw,
                "cw_error_m": abs(miss_cw - chk["miss_after_km"]) * 1000}
        out["checked"].append(chk)
        if chk["clean"]:
            out["burn"] = {"dv_ms": dv_ms, "pc_after": chk["pc_after"], "verified": True,
                           "miss_after_km": chk["miss_after_km"], "cw_error_m": chk["cw_error_m"]}
            break
    return out


def burned_catalog(cat: dict, obj: int, t_burn: float, dv_ms: float) -> dict:
    """The catalog with `obj` replaced by its orbit after an along-track burn at t_burn."""
    r, v = propagate(cat, t_burn, np.array([obj]))
    r, v = r[0], v[0]
    v = v + dv_ms / 1000 * v / np.linalg.norm(v)
    el = rv2coe(r, v)
    rd, wd, md = j2_rates(el["a"], el["e"], el["i"])
    new = {k: cat[k].copy() for k in ("a", "e", "i", "raan", "argp", "M0", "kind", "name")}
    for k, val in (("a", el["a"]), ("e", el["e"]), ("i", el["i"]), ("raan", el["raan"] - rd * t_burn),
                   ("argp", el["argp"] - wd * t_burn), ("M0", el["M"] - md * t_burn)):
        new[k][obj] = val
    return new


def verify_burn(cat, event, kinds, dv_ms, tau, pc_max, rescreen_cfg=None, model: str = "SP") -> dict:
    from .screen import ScreenConfig, refine_pair, screen_one
    i, j, tca = event["i"], event["j"], event["tca_s"]
    t_burn = max(0.0, tca - tau)
    new = burned_catalog(cat, i, t_burn, dv_ms)
    ev = refine_pair(new, i, j, tca, window=600.0)
    after = assess(ev, kinds, model)
    cfg = rescreen_cfg or ScreenConfig(horizon_s=6 * 3600, dt_s=30.0, threshold_km=5.0)
    others = [e for e in screen_one(new, i, cfg) if e["tca_s"] >= t_burn and e["j"] != j]
    new_risks = []
    for e in others:
        a = assess(e, (new["kind"][e["i"]], new["kind"][e["j"]]), model)
        new_risks.append({"secondary": str(new["name"][e["j"]]), "tca_s": e["tca_s"], "miss_km": e["miss_km"],
                          "pc": a["pc"]})
    worst = max((x["pc"] for x in new_risks), default=0.0)
    return {"t_burn_s": t_burn, "pc_after": after["pc"], "miss_after_km": ev["miss_km"],
            "tca_shift_s": ev["tca_s"] - tca,
            "new_conjunctions": sorted(new_risks, key=lambda x: -x["pc"])[:5], "worst_new_pc": worst,
            "clean": bool(after["pc"] <= pc_max and worst <= pc_max)}
