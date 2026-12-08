# Orbital

**Conjunction assessment for low Earth orbit: find every close approach, say how likely a collision is, and plan the smallest burn that avoids it without creating a new one.**

Orbital propagates a catalog of thousands of objects, screens every pair over a 6-hour horizon, computes the probability of collision (Pc) in the encounter plane, and recommends an avoidance burn. It verifies that burn: the post-burn orbit is propagated with the full model and re-screened against the whole catalog. It also writes a CCSDS Conjunction Data Message for each event, and a console shows it all on a 3-D globe. It screens real TLE catalogs with SGP4, or a synthetic one offline.

![Orbital console: the highest-risk conjunction, its encounter plane and a verified 3 cm/s avoidance burn](docs/console.png)

## Results

From `python -m orbital.bench` (`results/bench.json`, 11 min on one CPU core). The console's Validation tab shows the same data.

| Check | Result |
|---|---|
| **Completeness** against a brute-force reference (every pair sampled each second, minima refined with Brent) | **202/202** close approaches found at every screening step from 5 s to 60 s, with 0 extra and 0 missed. Miss distance agrees to 0.05 mm at the median and 4.3 cm at worst, on a slow pair whose minimum is nearly flat; TCA agrees to 0.2 ms at the median |
| **Planted encounters** with known TCA and miss distance (5 m to 4.5 km) | **150/150** found; TCA error ≤ 0.67 ms, miss error ≤ 1.0 cm |
| **Screen speed**, 3,927 objects × 6 h (2,161 time steps, 16.6 billion pair-intervals) | **19 s**; the sieve leaves 320,772 pair-interval checks |
| **Pc** against the closed form (head-on, isotropic covariance) | relative error ≤ 5e-15 |
| **Pc** against Monte Carlo (2M samples) on every red and yellow event | all within 1.6 standard errors |
| **Avoidance burns** for every red event (Pc ≥ 1e-4) | 6/6 cleared: burns of 0.6–3 cm/s; linear (Clohessy-Wiltshire) prediction within 22.2 cm of the propagated miss; no burn created a new conjunction above 1e-4 |

Scaling, 2-hour screen (wall time on one core):

| objects | 978 | 1,960 | 3,919 | 7,833 | 15,655 |
|---|---|---|---|---|---|
| seconds | 2.2 | 4.2 | 6.7 | 13.2 | 27.1 |
| pair checks after the sieve | 6,308 | 22,736 | 102,342 | 499,217 | 1,994,027 |

On the default catalog the 6-hour screen finds 277 conjunctions under 5 km: 6 red (Pc ≥ 1e-4), 3 yellow (≥ 1e-6), 268 green. 5 of them are in the *dilution region* (see below).

![Validation view](docs/validation.png)

## How it works

```mermaid
flowchart LR
  CAT["Catalog<br/>synthetic (J2) · TLE (SGP4)"] --> PROP["Vectorised propagation<br/>T × N states per call"]
  PROP --> SIEVE["KD-tree sieve<br/>pad = D + v_max·Δt/2"]
  SIEVE --> BR["Bracket<br/>ρ·ρ̇ changes sign"]
  BR --> HER["Hermite spline<br/>bisection"]
  HER --> NEWT["Newton polish<br/>true trajectories"]
  NEWT --> PC["Pc in the B-plane<br/>+ max Pc, encounter length"]
  PC --> MAN["Δv sweep (CW)"]
  MAN --> VER["Verify: propagate post-burn orbit,<br/>re-screen the catalog"]
  PC --> CDM["CCSDS CDM"]
  VER --> UI["Console"]
  CDM --> UI
```

**Screening, each close approach found once.** The catalog is propagated in blocks of 64 time steps per vectorised call. At each step a KD-tree finds the pairs within a pad of `D + v_max·Δt/2` (D = 5 km, v_max = 15.8 km/s). A pair that comes within D inside an interval is within the pad at the nearer end, so the union of both ends' pairs is a complete candidate set. A close approach is inside the interval exactly when `g = ρ·ρ̇` (relative position · relative velocity) goes from negative to non-negative. That half-open test assigns every minimum to one interval, so there are no duplicate events and no de-duplication pass. The minimum is located by bisecting `g` on a cubic Hermite spline through both ends, vectorised over every bracketed pair. Then Newton steps on the true trajectories polish it (`ġ = |ρ̇|² + ρ·ρ̈`).

**Collision probability.** The combined position covariance is projected onto the encounter plane, perpendicular to the relative velocity. The 2-D Gaussian is integrated over the combined hard-body disc with 48×48 Gauss-Legendre polar quadrature (Foster's method). Two cautions come with every Pc:
- **Dilution.** A low Pc can mean the objects are far apart, or only that their positions are so uncertain the probability is spread thin. Orbital scales the covariance by k² and finds the k that maximises Pc (Alfano). If the actual covariance is wider than that worst case, the event is flagged: better tracking could *raise* its Pc.
- **Slow encounters.** The straight-line encounter model needs the pair to cross the uncertainty region in a small fraction of an orbit. Pairs that don't, for example fragments drifting together, are flagged instead of trusted.

**Avoidance burns.** An along-track burn τ before TCA shifts the satellite at TCA by `δx = 2Δv/n (1 − cos nτ)` radially and `δy = Δv/n (4 sin nτ − 3nτ)` along-track (Clohessy-Wiltshire). The sweep over Δv takes milliseconds. Then the smallest burns that clear the threshold are verified in turn. Each one is applied to the real orbit, the encounter is propagated again, and the new orbit is screened against the whole catalog. The first burn that clears the threshold and creates no new conjunction above it is recommended.

**Covariance.** The synthetic catalog uses special-perturbations (SP) grade uncertainties, as a conjunction service screens with: tens of metres, growing with time since epoch. A TLE catalog uses kilometre-level TLE-grade uncertainties instead. Hard-body radii are conservative (they enclose solar arrays).

**The synthetic catalog** is physically built:
- a Walker-delta constellation shell (53°: 1584/72/65), whose phasing factor F is chosen by search so the shell never comes within 71.5 km of itself;
- 600 sun-synchronous payloads;
- 250 rocket bodies on elliptical orbits;
- a fragmentation cloud: log-normal Δv kicks from a breakup 400 days before epoch, so each fragment's own J2 drift has spread it into a shell, as Fengyun-1C and Cosmos 2251 did;
- a few planted encounters with known geometry.

## What changed in v0.2

The first version took over 10 minutes for this screen and reported tens of thousands of near-duplicate events. Profiling found three causes:
1. **The debris cloud was born at epoch.** All 1,484 fragments sat almost on one point at t ≈ 0, which put 1.1 million debris pairs within the sieve radius at every step. Ageing the breakup by 400 days spreads the cloud the way real ones spread.
2. **The constellation had random inter-plane phasing.** Its satellites kept meeting at plane crossings (2,817 self-conjunctions). Real Walker constellations pick a phasing factor to avoid that.
3. **The screen looped over pairs in Python** and found minima from sampled distances, so a flat minimum showed up several times. The rewrite above is vectorised, and its bracket test finds each minimum exactly once.

## Quickstart

```bash
pip install -e ".[ui,tle,dev]"
pytest -q                                      # 13 tests, including brute-force completeness
python -m orbital.bench                        # results/bench.json (--quick for a fast check)
cd web && npm ci && npm run build && cd ..
uvicorn server:app --port 8002                 # http://localhost:8002
```

Real catalog: `python scripts/fetch_tles.py` downloads the active satellites and four debris clouds from CelesTrak (LEO only) to `data/leo.tle`. Then run `ORBITAL_TLE=data/leo.tle uvicorn server:app --port 8002`.

### API

| Endpoint | |
|---|---|
| `GET /api/status` | screening progress, catalog source, timing breakdown |
| `GET /api/conjunctions` | events ranked by Pc, with tier, dilution and slow-encounter flags |
| `GET /api/conjunctions/{id}` | encounter-plane geometry, Pc vs covariance scale, verified burn, tracks |
| `GET /api/conjunctions/{id}/cdm` | the event as a CCSDS 508.0-B-1 Conjunction Data Message (KVN) |
| `GET /api/assets` | risk budget: each satellite's aggregate Pc over the horizon |
| `GET /api/catalog?t=` | every object's position at time t |
| `GET /api/bench` | benchmark results |

## Code map

| Module | |
|---|---|
| `orbital/astro.py` | Kepler solver, J2 secular rates, element ↔ state, grid and paired propagation (J2 or SGP4) |
| `orbital/catalog.py` | synthetic catalog (Walker shell, SSO, rocket bodies, aged breakup cloud), TLE ingest, covariance models |
| `orbital/screen.py` | all-vs-all and one-vs-all screening, brute-force reference |
| `orbital/risk.py` | Pc (quadrature, closed form, Monte Carlo), max Pc and dilution, encounter length, CW sweep, verified burns |
| `orbital/cdm.py` | CCSDS Conjunction Data Message writer |
| `orbital/bench.py` | the benchmark above |
| `web/` | React console |

## Console stack

| Concern | Library |
|---|---|
| App | React 19, TypeScript, Vite |
| Styling and components | Tailwind CSS v4, shadcn/ui (Base UI primitives), lucide icons |
| 3-D globe | React Three Fiber + drei (three.js) |
| Data | TanStack Query |
| Charts | Recharts (Pc vs Δv, scaling, Pc vs Monte Carlo), visx scales (encounter plane) |
| Tables | TanStack Table |
| Layout, palette | react-resizable-panels, cmdk (⌘K) |

## Limits

- Propagation is J2-secular for the synthetic catalog and SGP4 for TLEs: right for screening, not for the final decision on a real manoeuvre, which uses high-precision ephemerides.
- Pc uses the short-encounter (Foster) model; slow encounters are flagged, not computed with a long-encounter method.
- Covariances are modelled per object class, not taken from orbit determination.
- Burns are along-track impulses at a fixed lead time.

## Roadmap

- [x] Vectorised, provably complete screening; one event per close approach
- [x] SGP4 path for real TLE catalogs
- [x] Max Pc and dilution, slow-encounter flag
- [x] Verified burns with a catalog re-screen
- [x] CCSDS CDM export
- [ ] Long-encounter Pc (Coppola) for slow and co-orbital pairs
- [ ] Benchmark miss distance and Pc against published CelesTrak SOCRATES reports
- [ ] Burn optimisation over lead time and direction, and across several events at once
- [ ] GPU propagation (JAX) for the full public catalog over 7 days

## Resume bullets

- Built **Orbital**, a LEO conjunction-assessment system. A vectorised screening sieve with a **range-rate bracket test** finds each close approach exactly once. Against a brute-force reference it found **202/202** events at every time step from 5 to 60 s, and it screens **3,927 objects over 6 h in 19 s** on one CPU core, after cutting a >10-minute run.
- Implemented **encounter-plane collision probability** (Gauss-Legendre quadrature, within 5e-15 of the closed form and 1.6σ of Monte Carlo) with **dilution-region** and slow-encounter flags, and **CCSDS CDM** export.
- Planned **verified avoidance burns**: Clohessy-Wiltshire sweep, then full propagation and a catalog re-screen so a burn cannot create a new conjunction. Every red event was cleared with 0.6–3 cm/s, and the linear prediction was within 22.2 cm of the propagated result.

_Last reviewed: 2026-12-08_
