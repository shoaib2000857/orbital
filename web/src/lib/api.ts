// Typed client for the Orbital API (server.py). The backend is unchanged by the console.

export type Kind = "constellation" | "payload" | "rocket_body" | "debris"

export interface Catalog { t: number; n: number; pos: number[]; kind: Kind[] }

export type Tier = "red" | "yellow" | "green"

export interface EventBrief {
  id: number
  primary: string
  secondary: string
  kinds: [Kind, Kind]
  tca_s: number
  miss_m: number
  v_rel_kms: number
  pc: number
  tier: Tier
  pc_max: number
  dilution: boolean
  long_encounter: boolean
}

export interface Conjunctions { screen_seconds: number; objects: number; count: number; tiers: Record<Tier, number>; events: EventBrief[] }

export interface ScreenStats {
  objects: number; steps: number; pad_km: number; pair_intervals_naive: number; candidates: number
  bracketed: number; events: number; seconds: Record<string, number>; wall_s: number
}

export interface Status {
  state: "screening" | "ready"
  progress: number
  stats: ScreenStats | null
  source: "synthetic" | "tle"
  covariance: "SP" | "TLE"
  objects: number
  epoch: string
  horizon_s: number
  threshold_km: number
  kinds: Record<Kind, number>
}

export interface Risk {
  pc: number
  miss_bplane_km: [number, number]
  cov_bplane_km2: [[number, number], [number, number]]
  hbr_km: number
  ellipse: { sigma_km: [number, number]; angle_rad: number }
  pc_max: number
  k_at_max: number
  dilution: boolean
  pc_vs_k: [number, number][]
  encounter_s: number
  long_encounter: boolean
  sigma_miss: number
}

export interface NewConjunction { secondary: string; tca_s: number; miss_km: number; pc: number }

export interface BurnCheck {
  dv_ms: number; t_burn_s: number; pc_cw: number; pc_after: number; miss_cw_km: number; miss_after_km: number
  cw_error_m: number; tca_shift_s: number; new_conjunctions: NewConjunction[]; worst_new_pc: number; clean: boolean
}

export interface Maneuver {
  lead_s: number
  pc_max: number
  needed: boolean
  curve: [number, number][]
  burn: { dv_ms: number; pc_after: number; verified: boolean; miss_after_km?: number; cw_error_m?: number } | null
  checked: BurnCheck[]
}

export type Vec3 = [number, number, number]
export interface EventDetail extends EventBrief {
  risk: Risk; maneuver: Maneuver | null; tracks: [Vec3[], Vec3[]]; r1: Vec3; r2: Vec3; v1: Vec3; v2: Vec3
}

export interface Asset {
  name: string; kind: Kind; events: number; pc_total: number; pc_worst: number; worst_id: number
  timeline: [number, number][]
}

export interface Bench {
  quick: boolean
  completeness: {
    objects: number; horizon_s: number; threshold_km: number; reference_seconds: number
    by_dt: { dt_s: number; pad_km: number; seconds: number; events: number; reference_events: number; found: number
      recall: number; extra: number; tca_err_ms_max: number; miss_err_m_max: number; candidates: number
      tca_err_ms_median?: number; miss_err_m_median?: number }[]
  }
  planted: { objects: number; planted: number; found: number; tca_err_ms: Quant; miss_err_m: Quant }
  scaling: (ScreenStats & { horizon_s: number; sieve_ratio: number })[]
  default: ScreenStats & { tiers: Record<Tier, number>; dilution: number; long_encounter: number }
  pc: {
    closed_form: { sigma_km: number; hbr_km: number; quadrature: number; exact: number; rel_err: number }[]
    monte_carlo: { id: number; pc: number; mc: number; mc_se: number; z: number }[]
    max_abs_z: number | null
  }
  maneuvers: { id: number; primary: string; secondary: string; pc_before: number; miss_before_m: number; dv_ms: number | null
    pc_after: number | null; miss_after_m: number | null; cw_error_m: number | null; candidates_checked: number
    rejected_for_new_conjunction: number; seconds: number }[]
  seconds: number
}
export interface Quant { median: number; p95: number; max: number }

async function get<T>(url: string): Promise<T> {
  const r = await fetch(url)
  if (!r.ok) throw new Error(`${r.status} ${await r.text()}`)
  return r.json() as Promise<T>
}

export const api = {
  status: () => get<Status>("/api/status"),
  catalog: (t: number) => get<Catalog>(`/api/catalog?t=${t.toFixed(1)}`),
  conjunctions: (limit = 300) => get<Conjunctions>(`/api/conjunctions?limit=${limit}`),
  conjunction: (id: number) => get<EventDetail>(`/api/conjunctions/${id}`),
  assets: () => get<{ assets: Asset[]; count: number }>("/api/assets"),
  bench: () => get<Bench>("/api/bench"),
  cdmUrl: (id: number) => `/api/conjunctions/${id}/cdm`,
}
