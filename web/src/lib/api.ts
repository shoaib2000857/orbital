// Typed client for the Orbital API (server.py). The backend is unchanged by the console.

export type Kind = "constellation" | "payload" | "rocket_body" | "debris"

export interface Catalog { t: number; n: number; pos: number[]; kind: Kind[] }

export interface EventBrief {
  id: number
  primary: string
  secondary: string
  kinds: [Kind, Kind]
  tca_s: number
  miss_m: number
  v_rel_kms: number
  pc: number
}

export interface Conjunctions { screen_seconds: number; objects: number; count: number; events: EventBrief[] }

export interface Risk {
  pc: number
  miss_bplane_km: [number, number]
  cov_bplane_km2: [[number, number], [number, number]]
  hbr_km: number
  ellipse: { sigma_km: [number, number]; angle_rad: number }
}

export interface Maneuver {
  lead_s: number
  pc_max: number
  curve: [number, number][]
  burn: { dv_ms: number; pc_after: number } | null
}

export type Vec3 = [number, number, number]
export interface EventDetail extends EventBrief { risk: Risk; maneuver: Maneuver; tracks: [Vec3[], Vec3[]]; r1: Vec3; r2: Vec3 }

async function get<T>(url: string): Promise<T> {
  const r = await fetch(url)
  if (!r.ok) throw new Error(`${r.status} ${await r.text()}`)
  return r.json() as Promise<T>
}

export const api = {
  catalog: (t: number) => get<Catalog>(`/api/catalog?t=${t.toFixed(1)}`),
  conjunctions: (limit = 200) => get<Conjunctions>(`/api/conjunctions?limit=${limit}`),
  conjunction: (id: number) => get<EventDetail>(`/api/conjunctions/${id}`),
}
