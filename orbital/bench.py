"""Benchmark: is the screen complete, is it accurate, how does it scale, and are Pc and the
manoeuvres right?   python -m orbital.bench [--quick]   ->  results/bench.json

1. Completeness against an independent reference. The reference samples every pair at 1 s with a
   KD-tree, then refines each sampled minimum with Brent's method on the true trajectories. It
   shares nothing with the screen except the propagator. Run at several screening steps Δt.
2. Planted encounters with known TCA and miss distance: recall and error.
3. Scaling with catalog size.
4. Pc: closed form, and Monte Carlo on every red and yellow event of the default screen.
5. Manoeuvres: every red event gets a verified burn; linear (CW) vs propagated miss distance.
"""
from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

import numpy as np
from scipy.optimize import minimize_scalar
from scipy.spatial import cKDTree

from .astro import rv_grid, rv_pairs
from .catalog import plant_conjunction, synthetic_catalog
from .risk import _bplane, assess, pc_2d, pc_circular_exact, pc_monte_carlo, plan_maneuver, tier
from .screen import ACTIVE, ScreenConfig, ScreenStats, screen

OUT = Path(__file__).resolve().parent.parent / "results" / "bench.json"


def reference_screen(cat, horizon_s, D, step=1.0):
    """Dense brute-force reference: 1 s sampling, then Brent refinement of every sampled minimum."""
    times = np.arange(0.0, horizon_s + step / 2, step)
    pad = D + 15.8 * step
    hist: dict[int, list] = {}
    n = len(cat["a"])
    for b0 in range(0, len(times), 256):
        tb = times[b0:b0 + 256]
        R, _ = rv_grid(cat, tb)
        for k in range(len(tb)):
            p = cKDTree(R[k]).query_pairs(pad, output_type="ndarray")
            if not len(p):
                continue
            d = np.linalg.norm(R[k][p[:, 1]] - R[k][p[:, 0]], axis=1)
            for key, dist in zip(p[:, 0].astype(np.int64) * n + p[:, 1], d):
                hist.setdefault(int(key), []).append((b0 + k, float(dist)))
    out = []
    for key, s in hist.items():
        i, j = divmod(key, n)
        for m, (k, d) in enumerate(s):
            left = m == 0 or s[m - 1][0] != k - 1 or s[m - 1][1] > d
            right = m == len(s) - 1 or s[m + 1][0] != k + 1 or s[m + 1][1] >= d
            if not (left and right) or k in (0, len(times) - 1) or d > D + 15.8 * step:
                continue
            f = lambda t: float(np.linalg.norm(np.subtract(*[rv_pairs(cat, [o], [t])[0][0] for o in (j, i)])))
            res = minimize_scalar(f, bounds=(times[k] - step, times[k] + step), method="bounded",
                                  options={"xatol": 1e-4})
            if res.fun <= D:
                out.append((i, j, float(res.x), float(res.fun)))
    return out


def match(found, ref, tol_s=2.0):
    by = {}
    for e in found:
        by.setdefault((e["i"], e["j"]), []).append(e)
    hits, dt, dm = 0, [], []
    for i, j, t, d in ref:
        c = [e for e in by.get((i, j), []) if abs(e["tca_s"] - t) < tol_s]
        if c:
            hits += 1
            dt.append(abs(c[0]["tca_s"] - t)); dm.append(abs(c[0]["miss_km"] - d) * 1000)
    return hits, dt, dm


def completeness(quick: bool):
    cat = synthetic_catalog(seed=7, n_sso=150, n_rb=60, n_debris=400, planes=24, per_plane=22, scenarios=0)
    # Completeness does not depend on the threshold, so test it at 25 km: many more events to miss.
    horizon, D = (1800.0 if quick else 3 * 3600.0), 25.0
    t0 = time.perf_counter()
    ref = reference_screen(cat, horizon, D)
    ref_s = time.perf_counter() - t0
    rows = []
    for dt in (5.0, 10.0, 30.0, 60.0):
        st = ScreenStats()
        t0 = time.perf_counter()
        ev = screen(cat, ScreenConfig(horizon_s=horizon, dt_s=dt, threshold_km=D), st)
        sec = time.perf_counter() - t0
        hits, dts, dms = match(ev, ref)
        rows.append({"dt_s": dt, "pad_km": st.pad_km, "seconds": round(sec, 2), "events": len(ev),
                     "reference_events": len(ref), "found": hits, "recall": hits / max(len(ref), 1),
                     "extra": len(ev) - hits, "tca_err_ms_max": round(1000 * max(dts, default=0), 3),
                     "tca_err_ms_median": round(1000 * float(np.median(dts)) if dts else 0, 4),
                     "miss_err_m_median": round(float(np.median(dms)) if dms else 0, 6),
                     "miss_err_m_max": round(max(dms, default=0), 4), "candidates": st.candidates})
        print(f"  dt={dt:>4}s  recall {hits}/{len(ref)}  extra {len(ev) - hits}  "
              f"max |dTCA| {rows[-1]['tca_err_ms_max']} ms  max |dmiss| {rows[-1]['miss_err_m_max']} m  {sec:.1f}s")
    return {"objects": len(cat["a"]), "horizon_s": horizon, "threshold_km": D,
            "reference_seconds": round(ref_s, 1), "by_dt": rows}


def planted(quick: bool):
    rng = np.random.default_rng(11)
    cat = synthetic_catalog(seed=3, scenarios=0)
    n0 = len(cat["a"])
    K = 30 if quick else 150
    truth = []
    for _ in range(K):
        t_ca = float(rng.uniform(900, 6 * 3600 - 900))
        miss = float(np.exp(rng.uniform(np.log(0.005), np.log(4.5))))
        cat = plant_conjunction(cat, rng, t_ca=t_ca, miss_km=miss)
        truth.append((len(cat["a"]) - 1, t_ca, miss))
    ev = screen(cat, ScreenConfig())
    found, terr, merr = 0, [], []
    for o, t, m in truth:
        c = [e for e in ev if o in (e["i"], e["j"]) and abs(e["tca_s"] - t) < 5]
        if c:
            best = min(c, key=lambda e: abs(e["tca_s"] - t))
            found += 1; terr.append(abs(best["tca_s"] - t)); merr.append(abs(best["miss_km"] - m) * 1000)
    print(f"  planted {found}/{K}")
    return {"objects": n0, "planted": K, "found": found, "tca_err_ms": _q(np.array(terr) * 1000),
            "miss_err_m": _q(np.array(merr))}


def scaling(quick: bool):
    rows = []
    sizes = (0.5, 1, 2) if quick else (0.25, 0.5, 1, 2, 4)
    horizon = 3600.0 if quick else 2 * 3600.0
    for f in sizes:
        cat = synthetic_catalog(seed=5, n_sso=int(600 * f), n_rb=int(250 * f), n_debris=int(1500 * f),
                                planes=max(4, int(round(72 * f))), per_plane=22, scenarios=0)
        st = ScreenStats()
        t0 = time.perf_counter()
        ev = screen(cat, ScreenConfig(horizon_s=horizon), st)
        sec = time.perf_counter() - t0
        rows.append(st.as_dict() | {"wall_s": round(sec, 2), "horizon_s": horizon,
                                    "sieve_ratio": st.candidates / max(st.as_dict()["pair_intervals_naive"], 1)})
        print(f"  N={len(cat['a']):>6}  {sec:6.1f}s  events {len(ev)}  candidates {st.candidates}")
    return rows


def pc_checks(events, cat):
    closed = []
    for sigma, R in ((0.01, 0.02), (0.05, 0.005), (0.2, 0.01)):
        q = pc_2d(np.zeros(2), np.eye(2) * sigma**2, R)
        closed.append({"sigma_km": sigma, "hbr_km": R, "quadrature": q, "exact": pc_circular_exact(sigma, R),
                       "rel_err": abs(q / pc_circular_exact(sigma, R) - 1)})
    mc = []
    for e in events:
        if tier(e["risk"]["pc"]) == "green":
            continue
        *_, Pm, dr, C3, R = _bplane(e, (cat["kind"][e["i"]], cat["kind"][e["j"]]))
        p, se = pc_monte_carlo(Pm @ dr, Pm @ C3 @ Pm.T, R, n=2_000_000, seed=e["id"])
        mc.append({"id": e["id"], "pc": e["risk"]["pc"], "mc": p, "mc_se": se,
                   "z": (e["risk"]["pc"] - p) / se})
    return {"closed_form": closed, "monte_carlo": mc,
            "max_abs_z": max((abs(m["z"]) for m in mc), default=None)}


def default_screen(cat):
    st = ScreenStats()
    t0 = time.perf_counter()
    ev = screen(cat, ScreenConfig(), st)
    sec = time.perf_counter() - t0
    for e in ev:
        if cat["kind"][e["i"]] not in ACTIVE and cat["kind"][e["j"]] in ACTIVE:
            e.update(i=e["j"], j=e["i"], r1=e["r2"], v1=e["v2"], r2=e["r1"], v2=e["v1"])
        e["risk"] = assess(e, (cat["kind"][e["i"]], cat["kind"][e["j"]]))
    ev.sort(key=lambda e: -e["risk"]["pc"])
    for k, e in enumerate(ev):
        e["id"] = k
    tiers = {t: sum(tier(e["risk"]["pc"]) == t for e in ev) for t in ("red", "yellow", "green")}
    print(f"  {len(ev)} events in {sec:.1f}s  {tiers}")
    return ev, st.as_dict() | {"wall_s": round(sec, 2), "tiers": tiers,
                               "dilution": sum(e["risk"]["dilution"] for e in ev),
                               "long_encounter": sum(e["risk"]["long_encounter"] for e in ev)}


def maneuvers(events, cat):
    rows = []
    for e in events:
        if tier(e["risk"]["pc"]) != "red" or cat["kind"][e["i"]] not in ACTIVE:
            continue
        t0 = time.perf_counter()
        m = plan_maneuver(e, (cat["kind"][e["i"]], cat["kind"][e["j"]]), cat=cat)
        b = m["burn"]
        rows.append({"id": e["id"], "primary": str(cat["name"][e["i"]]), "secondary": str(cat["name"][e["j"]]),
                     "pc_before": e["risk"]["pc"], "miss_before_m": e["miss_km"] * 1000,
                     "dv_ms": b and b["dv_ms"], "pc_after": b and b["pc_after"],
                     "miss_after_m": b and b["miss_after_km"] * 1000, "cw_error_m": b and b["cw_error_m"],
                     "candidates_checked": len(m["checked"]),
                     "rejected_for_new_conjunction": sum(not c["clean"] and c["worst_new_pc"] > m["pc_max"]
                                                         for c in m["checked"]),
                     "seconds": round(time.perf_counter() - t0, 2)})
        print(f"  {rows[-1]['primary']}: Pc {e['risk']['pc']:.1e} -> {b and b['pc_after']:.1e} "
              f"with {b and b['dv_ms']:+.2f} m/s, CW error {b and b['cw_error_m']:.2f} m")
    return rows


def _q(x):
    x = np.asarray(x, float)
    return {} if not len(x) else {"median": float(np.median(x)), "p95": float(np.percentile(x, 95)),
                                  "max": float(x.max())}


SECTIONS = ("completeness", "planted", "scaling", "default")   # default also re-runs pc and maneuvers


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--quick", action="store_true", help="smaller runs, for a fast check")
    ap.add_argument("--only", nargs="+", choices=SECTIONS, help="re-run these sections, keep the rest of bench.json")
    a = ap.parse_args(argv)
    run = set(a.only or SECTIONS)
    res = json.loads(OUT.read_text()) if a.only and OUT.exists() else {"quick": a.quick}
    t0 = time.perf_counter()
    if "completeness" in run:
        print("completeness vs brute-force reference")
        res["completeness"] = completeness(a.quick)
    if "planted" in run:
        print("planted encounters")
        res["planted"] = planted(a.quick)
    if "scaling" in run:
        print("scaling")
        res["scaling"] = scaling(a.quick)
    if "default" in run:
        print("default screen (synthetic catalog, 6 h)")
        cat = synthetic_catalog()
        ev, res["default"] = default_screen(cat)
        print("collision probability")
        res["pc"] = pc_checks(ev, cat)
        print(f"  closed form max rel err {max(c['rel_err'] for c in res['pc']['closed_form']):.1e}; "
              f"MC max |z| {res['pc']['max_abs_z']}")
        print("manoeuvres")
        res["maneuvers"] = maneuvers(ev, cat)
    res["seconds"] = round(time.perf_counter() - t0, 1) if not a.only else res.get("seconds")
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(json.dumps(res, indent=2, default=float))
    print(f"wrote {OUT}")

if __name__ == "__main__":
    main()
