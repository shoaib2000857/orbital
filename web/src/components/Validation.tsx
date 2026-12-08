/*
 * Validation: "can the screen and its numbers be trusted?" Every value comes from
 * results/bench.json (python -m orbital.bench).
 *   primary   — four checks with their verdict: completeness, planted recall, Pc accuracy, burns
 *   secondary — completeness by screening step, scaling with catalog size
 *   tertiary  — Pc against Monte Carlo per event, each red event's burn
 */
import { useMemo } from "react"
import { useQuery } from "@tanstack/react-query"
import { CartesianGrid, Line, LineChart, ReferenceLine, ResponsiveContainer, Scatter, ScatterChart, Tooltip, XAxis, YAxis } from "recharts"
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card"
import { Skeleton } from "@/components/ui/skeleton"
import { api, type Bench } from "@/lib/api"
import { fmtMiss, fmtPc } from "@/lib/format"
import { cn } from "@/lib/utils"

const margin = { left: 0, right: 12, top: 6, bottom: 0 }
const axis = { fontSize: 10, fontFamily: "var(--font-mono)", fill: "var(--muted-foreground)" }
const tip = { background: "var(--popover)", border: "1px solid var(--border)", borderRadius: 6, fontFamily: "var(--font-mono)", fontSize: 11 }

export function Validation() {
  const q = useQuery({ queryKey: ["bench"], queryFn: api.bench, staleTime: Infinity, retry: false })
  if (q.isError)
    return <div className="grid h-full place-items-center p-8 text-center text-[13px] text-muted-foreground">No benchmark yet. Run <code className="font-mono text-foreground">python -m orbital.bench</code> to produce results/bench.json.</div>
  if (!q.data) return <div className="grid gap-3 p-5">{Array.from({ length: 4 }, (_, i) => <Skeleton key={i} className="h-32" />)}</div>
  const b = q.data
  return (
    <div className="mx-auto grid max-w-[1400px] gap-4 p-5" data-testid="validation">
      <Kpis b={b} />
      <div className="grid gap-4 xl:grid-cols-[1.15fr_1fr]">
        <Completeness b={b} />
        <Scaling b={b} />
      </div>
      <div className="grid gap-4 xl:grid-cols-[1fr_1.15fr]">
        <PcVsMc b={b} />
        <Burns b={b} />
      </div>
      {b.quick && <p className="text-[12px] text-muted-foreground">Quick run: smaller catalogs and horizons than the full benchmark.</p>}
    </div>
  )
}

function Kpi({ label, value, sub, ok }: { label: string; value: React.ReactNode; sub: React.ReactNode; ok: boolean }) {
  return (
    <Card size="sm" className="gap-1">
      <CardContent className="grid gap-1">
        <span className="flex items-center gap-1.5 text-[12px] text-muted-foreground"><i className={cn("size-1.5 rounded-full", ok ? "bg-primary" : "bg-act")} />{label}</span>
        <span className="tnum font-mono text-[22px] font-medium leading-tight">{value}</span>
        <span className="text-[12px] text-muted-foreground">{sub}</span>
      </CardContent>
    </Card>
  )
}

function Kpis({ b }: { b: Bench }) {
  const rows = b.completeness.by_dt
  const ref = rows[0]?.reference_events ?? 0
  const allFound = rows.every((r) => r.found === r.reference_events)
  const worstZ = b.pc.max_abs_z
  const relErr = Math.max(...b.pc.closed_form.map((c) => c.rel_err))
  const burns = b.maneuvers.filter((m) => m.dv_ms != null)
  const cwMax = Math.max(0, ...burns.map((m) => m.cw_error_m ?? 0))
  return (
    <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
      <Kpi label="Completeness" ok={allFound}
        value={<>{Math.min(...rows.map((r) => r.found))}<span className="text-muted-foreground">/{ref}</span></>}
        sub={`reference events found at every step from ${rows[0]?.dt_s}s to ${rows.at(-1)?.dt_s}s`} />
      <Kpi label="Planted encounters" ok={b.planted.found === b.planted.planted}
        value={<>{b.planted.found}<span className="text-muted-foreground">/{b.planted.planted}</span></>}
        sub={<>TCA error ≤ {b.planted.tca_err_ms.max?.toFixed(2)} ms, miss ≤ {(b.planted.miss_err_m.max * 100).toFixed(1)} cm</>} />
      <Kpi label="Collision probability" ok={(worstZ ?? 0) < 4}
        value={<>{relErr < 1e-9 ? "<1e−9" : relErr.toExponential(0)}</>}
        sub={<>error vs closed form; within {worstZ != null ? `${Math.abs(worstZ).toFixed(1)}σ` : "—"} of Monte Carlo</>} />
      <Kpi label="Avoidance burns" ok={burns.length === b.maneuvers.length}
        value={<>{burns.length}<span className="text-muted-foreground">/{b.maneuvers.length}</span></>}
        sub={<>red events cleared, re-screened; linear model within {cwMax.toFixed(2)} m</>} />
    </div>
  )
}

function Completeness({ b }: { b: Bench }) {
  const c = b.completeness
  return (
    <Card size="sm">
      <CardHeader>
        <CardTitle className="text-[13px] font-medium">Completeness against brute force</CardTitle>
        <p className="text-[12px] text-muted-foreground">{c.objects.toLocaleString()} objects, {c.horizon_s / 3600} h, events under {c.threshold_km} km. Reference: every pair sampled each second, minima refined with Brent ({c.reference_seconds}s). The worst miss error is a slow pair with a nearly flat minimum.</p>
      </CardHeader>
      <CardContent>
        <table className="w-full text-[12px]">
          <thead className="text-muted-foreground">
            <tr className="border-b">{["Step", "Sieve pad", "Pair checks", "Found", "Extra", "TCA error, median", "Miss error, median / max", "Time"].map((h, i) =>
              <th key={h} className={cn("py-1.5 font-medium", i ? "text-right" : "text-left")}>{h}</th>)}</tr>
          </thead>
          <tbody className="tnum font-mono">
            {c.by_dt.map((r) => (
              <tr key={r.dt_s} className="border-b border-border/60 last:border-0">
                <td className="py-1.5">{r.dt_s}s</td>
                <td className="py-1.5 text-right">{r.pad_km.toFixed(0)} km</td>
                <td className="py-1.5 text-right">{r.candidates.toLocaleString()}</td>
                <td className={cn("py-1.5 text-right", r.found === r.reference_events ? "text-primary" : "text-act")}>{r.found}/{r.reference_events}</td>
                <td className="py-1.5 text-right">{r.extra}</td>
                <td className="py-1.5 text-right">{(r.tca_err_ms_median ?? r.tca_err_ms_max).toFixed(2)} ms</td>
                <td className="py-1.5 text-right">{((r.miss_err_m_median ?? 0) * 1000).toFixed(2)} / {(r.miss_err_m_max * 1000).toFixed(1)} mm</td>
                <td className="py-1.5 text-right">{r.seconds.toFixed(1)}s</td>
              </tr>
            ))}
          </tbody>
        </table>
      </CardContent>
    </Card>
  )
}

function Scaling({ b }: { b: Bench }) {
  const data = useMemo(() => b.scaling.map((s) => ({ n: s.objects, wall: s.wall_s, ratio: s.sieve_ratio })), [b])
  const ticks = useMemo(() => data.map((d) => d.n), [data])
  const h = b.scaling[0]?.horizon_s ?? 0
  return (
    <Card size="sm">
      <CardHeader>
        <CardTitle className="text-[13px] font-medium">Scaling with catalog size</CardTitle>
        <p className="text-[12px] text-muted-foreground">Wall time for a {h / 3600} h screen on one CPU core; the sieve keeps {fmtRatio(Math.max(...data.map((d) => d.ratio)))} of all pair-intervals or fewer.</p>
      </CardHeader>
      <CardContent className="h-[210px]">
        <ResponsiveContainer width="100%" height="100%">
          <LineChart data={data} margin={margin}>
            <CartesianGrid stroke="var(--border)" vertical={false} />
            <XAxis dataKey="n" type="number" scale="log" domain={["dataMin", "dataMax"]} ticks={ticks} tickFormatter={(v) => `${(v / 1000).toFixed(v < 2000 ? 1 : 0)}k`} tick={axis} stroke="var(--border)" tickLine={false} />
            <YAxis dataKey="wall" type="number" scale="log" domain={["auto", "auto"]} width={44} tickFormatter={(v) => `${v}s`} tick={axis} stroke="var(--border)" tickLine={false} />
            <Tooltip contentStyle={tip} labelFormatter={(v) => `${Number(v).toLocaleString()} objects`} formatter={(v) => [`${Number(v).toFixed(1)} s`, "wall time"]} />
            <Line dataKey="wall" stroke="var(--primary)" strokeWidth={1.6} dot={{ r: 3, fill: "var(--primary)" }} isAnimationActive={false} />
          </LineChart>
        </ResponsiveContainer>
      </CardContent>
    </Card>
  )
}

const fmtRatio = (r: number) => (r < 1e-4 ? `1 in ${Math.round(1 / r).toLocaleString()}` : `${(r * 100).toFixed(3)}%`)

function PcVsMc({ b }: { b: Bench }) {
  const { data, dom, seg, decades } = useMemo(() => {
    const data = b.pc.monte_carlo.map((m) => ({ pc: m.pc, mc: Math.max(m.mc, 1e-9), err: 2 * m.mc_se, z: m.z, id: m.id }))
    const lo = Math.min(...data.map((d) => Math.min(d.pc, d.mc))) / 2, hi = Math.max(...data.map((d) => Math.max(d.pc, d.mc))) * 2
    const decades = Array.from({ length: Math.floor(Math.log10(hi)) - Math.ceil(Math.log10(lo)) + 1 }, (_, i) => 10 ** (Math.ceil(Math.log10(lo)) + i))
    return { data, dom: [lo, hi] as [number, number], seg: [{ x: lo, y: lo }, { x: hi, y: hi }] as const, decades }
  }, [b])
  return (
    <Card size="sm">
      <CardHeader>
        <CardTitle className="text-[13px] font-medium">Pc: quadrature against Monte Carlo</CardTitle>
        <p className="text-[12px] text-muted-foreground">Every red and yellow event, 2M samples each. Points on the diagonal agree; hover for the gap in standard errors.</p>
      </CardHeader>
      <CardContent className="h-[230px]">
        {data.length ? (
          <ResponsiveContainer width="100%" height="100%">
            <ScatterChart margin={margin}>
              <CartesianGrid stroke="var(--border)" />
              <XAxis dataKey="pc" type="number" scale="log" domain={dom} ticks={decades} tickFormatter={(v) => `1e${Math.round(Math.log10(v))}`} tick={axis} stroke="var(--border)" tickLine={false} name="quadrature" />
              <YAxis dataKey="mc" type="number" scale="log" domain={dom} ticks={decades} width={44} tickFormatter={(v) => `1e${Math.round(Math.log10(v))}`} tick={axis} stroke="var(--border)" tickLine={false} name="Monte Carlo" />
              <ReferenceLine segment={seg} stroke="var(--muted-foreground)" strokeDasharray="4 3" />
              <Tooltip contentStyle={tip} content={({ payload }) => {
                const d = payload?.[0]?.payload as (typeof data)[number] | undefined
                if (!d) return null
                return (
                  <div style={tip} className="grid gap-0.5 px-2.5 py-1.5">
                    <span>quadrature {fmtPc(d.pc)}</span><span>Monte Carlo {fmtPc(d.mc)}</span>
                    <span className="text-muted-foreground">{d.z >= 0 ? "+" : ""}{d.z.toFixed(2)} standard errors</span>
                  </div>
                )
              }} />
              <Scatter data={data} fill="var(--primary)" isAnimationActive={false} />
            </ScatterChart>
          </ResponsiveContainer>
        ) : <div className="grid h-full place-items-center text-[13px] text-muted-foreground">No red or yellow events in this run.</div>}
      </CardContent>
    </Card>
  )
}

function Burns({ b }: { b: Bench }) {
  return (
    <Card size="sm">
      <CardHeader>
        <CardTitle className="text-[13px] font-medium">Avoidance burns for every red event</CardTitle>
        <p className="text-[12px] text-muted-foreground">Smallest along-track burn whose propagated orbit clears 1e−4 and creates no new conjunction above it.</p>
      </CardHeader>
      <CardContent>
        <table className="w-full text-[12px]">
          <thead className="text-muted-foreground">
            <tr className="border-b">{["Satellite", "Pc before", "Δv", "Pc after", "Miss", "Linear error", "Checked"].map((h, i) =>
              <th key={h} className={cn("py-1.5 font-medium", i ? "text-right" : "text-left")}>{h}</th>)}</tr>
          </thead>
          <tbody className="tnum font-mono">
            {b.maneuvers.map((m) => (
              <tr key={m.id} className="border-b border-border/60 last:border-0">
                <td className="truncate py-1.5 font-sans">{m.primary}</td>
                <td className="py-1.5 text-right text-act">{fmtPc(m.pc_before)}</td>
                <td className="py-1.5 text-right">{m.dv_ms == null ? "—" : `${m.dv_ms > 0 ? "+" : ""}${(m.dv_ms * 100).toFixed(1)} cm/s`}</td>
                <td className="py-1.5 text-right">{m.pc_after == null ? "—" : fmtPc(m.pc_after)}</td>
                <td className="py-1.5 text-right">{fmtMiss(m.miss_before_m)} → {m.miss_after_m == null ? "—" : fmtMiss(m.miss_after_m)}</td>
                <td className="py-1.5 text-right">{m.cw_error_m == null ? "—" : `${m.cw_error_m.toFixed(2)} m`}</td>
                <td className="py-1.5 text-right">{m.candidates_checked}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </CardContent>
    </Card>
  )
}
