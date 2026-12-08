"""Conjunction Data Message export, in the KVN layout of CCSDS 508.0-B-1.

The CDM is the format conjunction assessment providers send operators. This writer covers the
header, relative metadata (TCA, miss distance, relative state in the RTN frame of object 1, Pc)
and one block per object with its state at TCA and its RTN position covariance. Fields Orbital
does not model (OD parameters, drag and SRP coefficients) are left out rather than invented.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import numpy as np

from .astro import rtn_basis
from .risk import covariance_rtn

JD_UNIX = 2440587.5


def epoch_utc(cat: dict) -> datetime:
    """Catalog epoch: the newest TLE epoch for SGP4 catalogs, a fixed date for synthetic ones."""
    if "epoch_jd" in cat:
        jd, fr = cat["epoch_jd"]
        return datetime(1970, 1, 1, tzinfo=timezone.utc) + timedelta(days=jd + fr - JD_UNIX)
    return cat.get("epoch_utc", datetime(2026, 12, 1, tzinfo=timezone.utc))


def _ts(d: datetime) -> str:
    return d.strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3]


def to_cdm(cat: dict, ev: dict, risk: dict, model: str = "SP", message_id: str | None = None) -> str:
    ep = epoch_utc(cat)
    tca = ep + timedelta(seconds=ev["tca_s"])
    r1, v1, r2, v2 = (np.array(ev[k]) for k in ("r1", "v1", "r2", "v2"))
    B = rtn_basis(r1, v1)
    dr, dv = B @ (r2 - r1), B @ (v2 - v1)
    now = datetime.now(timezone.utc)
    mid = message_id or f"ORBITAL_{ev.get('id', 0):05d}_{tca:%Y%m%dT%H%M%S}"
    L = [
        ("CCSDS_CDM_VERS", "1.0"), ("CREATION_DATE", _ts(now)), ("ORIGINATOR", "ORBITAL"),
        ("MESSAGE_FOR", str(cat["name"][ev["i"]])), ("MESSAGE_ID", mid), None,
        ("TCA", _ts(tca)), ("MISS_DISTANCE", f"{ev['miss_km'] * 1000:.3f} [m]"),
        ("RELATIVE_SPEED", f"{np.linalg.norm(dv) * 1000:.3f} [m/s]"),
        ("RELATIVE_POSITION_R", f"{dr[0] * 1000:.3f} [m]"), ("RELATIVE_POSITION_T", f"{dr[1] * 1000:.3f} [m]"),
        ("RELATIVE_POSITION_N", f"{dr[2] * 1000:.3f} [m]"),
        ("RELATIVE_VELOCITY_R", f"{dv[0] * 1000:.3f} [m/s]"), ("RELATIVE_VELOCITY_T", f"{dv[1] * 1000:.3f} [m/s]"),
        ("RELATIVE_VELOCITY_N", f"{dv[2] * 1000:.3f} [m/s]"),
        ("COLLISION_PROBABILITY", f"{risk['pc']:.4e}"), ("COLLISION_PROBABILITY_METHOD", "FOSTER-1992"), None,
    ]
    for n, (obj, r, v) in enumerate(((ev["i"], r1, v1), (ev["j"], r2, v2)), 1):
        kind = str(cat["kind"][obj])
        C = covariance_rtn(kind, ev["tca_s"], model) * 1e6            # km² -> m²
        L += [
            ("OBJECT", f"OBJECT{n}"), ("OBJECT_DESIGNATOR", str(obj)), ("CATALOG_NAME", "ORBITAL"),
            ("OBJECT_NAME", str(cat["name"][obj])), ("INTERNATIONAL_DESIGNATOR", "UNKNOWN"),
            ("OBJECT_TYPE", {"debris": "DEBRIS", "rocket_body": "ROCKET BODY"}.get(kind, "PAYLOAD")),
            ("EPHEMERIS_NAME", "NONE"), ("COVARIANCE_METHOD", "DEFAULT"),
            ("MANEUVERABLE", "YES" if kind in ("payload", "constellation") else "NO"),
            ("REF_FRAME", "TEME" if "satrec" in cat else "EME2000"), None,
            ("X", f"{r[0]:.6f} [km]"), ("Y", f"{r[1]:.6f} [km]"), ("Z", f"{r[2]:.6f} [km]"),
            ("X_DOT", f"{v[0]:.9f} [km/s]"), ("Y_DOT", f"{v[1]:.9f} [km/s]"), ("Z_DOT", f"{v[2]:.9f} [km/s]"), None,
            ("CR_R", f"{C[0, 0]:.6e} [m**2]"), ("CT_R", f"{C[1, 0]:.6e} [m**2]"), ("CT_T", f"{C[1, 1]:.6e} [m**2]"),
            ("CN_R", f"{C[2, 0]:.6e} [m**2]"), ("CN_T", f"{C[2, 1]:.6e} [m**2]"), ("CN_N", f"{C[2, 2]:.6e} [m**2]"), None,
        ]
    return "\n".join("" if x is None else f"{x[0]:<36}= {x[1]}" for x in L).rstrip() + "\n"
