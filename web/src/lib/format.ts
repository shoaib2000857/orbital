import type { Kind } from "./api"

export const RE = 6378.137

/** Pc in scientific notation; anything under 1e-12 is operationally zero. */
export const fmtPc = (p: number) => (p < 1e-12 ? "<1e-12" : p.toExponential(1).replace("e-", "e−"))

export const hms = (s: number) => {
  const v = Math.max(0, Math.floor(s))
  return [Math.floor(v / 3600), Math.floor((v % 3600) / 60), v % 60].map((x) => String(x).padStart(2, "0")).join(":")
}

export const fmtMiss = (m: number) => (m < 1000 ? `${m.toFixed(0)} m` : `${(m / 1000).toFixed(2)} km`)

export type Tier = "act" | "watch" | "clear"
/** Operator tiers: above 1e-4 needs a decision, above 1e-6 is tracked, the rest is noise. */
export const tier = (pc: number): Tier => (pc >= 1e-4 ? "act" : pc >= 1e-6 ? "watch" : "clear")
export const TIER_LABEL: Record<Tier, string> = { act: "Act", watch: "Watch", clear: "Clear" }

export const KIND_LABEL: Record<Kind, string> = { constellation: "constellation", payload: "payload", rocket_body: "rocket body", debris: "debris" }
export const KIND_VAR: Record<Kind, string> = {
  constellation: "var(--k-const)", payload: "var(--k-payload)", rocket_body: "var(--k-rb)", debris: "var(--k-debris)",
}

/** Hex (three.js can't parse oklch); index.css mirrors these as --k-* tokens. */
export const KIND_HEX: Record<Kind, string> = { constellation: "#7dd3e8", payload: "#a5b4fc", rocket_body: "#e3b56a", debris: "#e8806f" }
