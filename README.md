# Orbital

**Space situational awareness for low Earth orbit.** Orbital propagates a catalog of thousands of objects, screens every pair for close approaches, computes the probability of collision in the encounter plane, and recommends the smallest avoidance burn that brings risk under an operator threshold. Everything is shown on an interactive 3D globe.

> Status: **MVP code, not yet run**. It runs offline on a synthetic, physically realistic catalog, and real TLEs plug in via `from_tles()`.

## Pipeline
```
catalog (synthetic | TLE) ─► J2 secular propagation (vectorised, N objects × T steps)
   ─► KD-tree sieve per step, radius = threshold + v_rel,max·Δt/2   (provably complete)
   ─► local minima per pair ─► Brent TCA refinement on true trajectories
   ─► encounter-plane projection of combined RTN covariance
   ─► Pc via Gauss–Legendre polar quadrature (cross-checked by Monte Carlo)
   ─► Clohessy–Wiltshire along-track Δv sweep ─► minimum-|Δv| burn with Pc ≤ 1e-4
```

| Module | Highlights |
|---|---|
| `astro.py` | Vectorised Kepler solver, J2 secular rates (RAAN/ω/M drift), COE↔RV, RTN frames |
| `catalog.py` | Walker-like 1,584-sat shell, SSO payloads, rocket bodies, and a **fragmentation debris cloud** (isotropic log-normal Δv kicks). Planted scenario encounters via TCA back-propagation. TLE ingest |
| `screen.py` | All-vs-all screening. The KD-tree pad bound guarantees no missed encounters between samples |
| `risk.py` | 2-D short-encounter Pc (Foster/Alfano model), covariance growth, CW manoeuvre planning |
| `web/` | React console: R3F globe with time controls, conjunction table ranked by Pc, B-plane plot with 1σ/3σ ellipses, Pc-vs-Δv curve, ⌘K palette (single-file fallback in `ui/`) |

## Quickstart
```bash
pip install -e ".[ui,tle,dev]"
pytest -q
cd web && npm ci && npm run build && cd ..   # React console
uvicorn server:app --port 8002     # http://localhost:8002
```

## Console stack

| Concern | Library |
|---|---|
| App | React 19, TypeScript, Vite |
| Styling and components | Tailwind CSS v4, shadcn/ui (Base UI primitives), lucide icons |
| 3D globe | React Three Fiber + drei (three.js) |
| Data | TanStack Query |
| Charts | Recharts (log-scale Pc vs Δv), visx scales (encounter plane) |
| Tables | TanStack Table (sortable conjunction list) |
| Layout | react-resizable-panels |
| Command palette | cmdk (⌘K) |

`server.py` serves `web/dist` with an SPA fallback and falls back to `ui/index.html` when it is missing. The API is unchanged.

## Validation built in
- Kepler solver residual < 1e-10; COE→RV→COE round trip; vis-viva energy check
- **Sun-synchronous check**: J2 RAAN drift at 700 km / 98.19° equals 0.9856°/day
- Pc quadrature vs. 2M-sample Monte Carlo
- A planted encounter (known TCA and miss distance) must be recovered by the screen

## Roadmap
**Phase 1, MVP (this repo)**: done once the tests pass on first run.

**Phase 2, fidelity**
- [ ] Full SGP4/SDP4 propagation path (`sgp4.api.SatrecArray`) for real TLE catalogs, with epoch alignment
- [ ] Ingest CelesTrak SOCRATES / CDM messages and benchmark miss distance and Pc against published values
- [ ] Non-linear / long-encounter Pc (Coppola) for low-velocity GEO and formation cases
- [ ] Covariance realism: fit growth models from TLE-to-TLE residuals per object class
- [ ] GPU screening: CuPy/JAX propagation plus a uniform-grid spatial hash. Target: full public catalog (~30k objects) × 7 days in under a minute

**Phase 3, decision support**
- [ ] Multi-event manoeuvre optimisation: one burn must not create a new conjunction (re-screen the post-burn orbit), as an LP/QP over Δv
- [ ] Constellation-level risk budget dashboard (cumulative Pc per sat per week)
- [ ] Kessler-style debris-cloud evolution after a simulated breakup

## Resume bullets (draft; fill in the X's after benchmarking)
- Built **Orbital**, a LEO conjunction-assessment system: vectorised J2 propagation of X objects, a **provably complete KD-tree screening sieve**, Brent TCA refinement, and **encounter-plane collision probability** (Gauss–Legendre quadrature, validated against Monte Carlo to <X).
- Implemented Clohessy–Wiltshire **avoidance-manoeuvre planning** that finds the minimum along-track Δv bringing Pc under 1e-4, and a three.js mission-control UI with B-plane covariance visualisation. Screened X pairs over a 6 h horizon in X s.

_Last reviewed: 2026-12-08_
