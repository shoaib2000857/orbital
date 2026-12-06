/*
 * Conjunction detail. Content rank:
 *   primary   — Pc and its tier, and the recommendation (burn or escalate)
 *   secondary — miss distance, relative speed, the B-plane geometry
 *   tertiary  — the Pc-vs-Δv curve that justifies the burn
 */
import { useMemo } from "react"
import { CartesianGrid, Line, LineChart, ReferenceDot, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts"
import { scaleLinear } from "@visx/scale"
import { useParentSize } from "@visx/responsive"
import { ArrowRight, Rocket, TriangleAlert } from "lucide-react"
import type { EventDetail } from "@/lib/api"
import { fmtMiss, fmtPc, hms, KIND_LABEL, KIND_VAR, tier } from "@/lib/format"
import { TierChip } from "./TierChip"
import { cn } from "@/lib/utils"

function Section({ title, aside, children }: { title: string; aside?: React.ReactNode; children: React.ReactNode }) {
  return (
    <section className="grid gap-2">
      <div className="flex items-baseline justify-between gap-3">
        <h3 className="text-[11px] font-medium uppercase tracking-[0.08em] text-muted-foreground">{title}</h3>
        {aside && <span className="font-mono text-[10.5px] text-muted-foreground">{aside}</span>}
      </div>
      {children}
    </section>
  )
}

export function Detail({ ev }: { ev: EventDetail }) {
  const r = ev.risk, mv = ev.maneuver
  const t = tier(r.pc)
  return (
    <div className="grid gap-5 p-4" data-testid="detail">
      <div>
        <div className="flex items-center gap-2 text-[15px] font-semibold">
          <span className="truncate">{ev.primary}</span>
          <span className="text-muted-foreground">×</span>
          <span className="truncate">{ev.secondary}</span>
        </div>
        <div className="mt-1 flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-muted-foreground">
          {ev.kinds.map((k, i) => (
            <span key={i} className="flex items-center gap-1.5"><i className="size-2 rounded-full" style={{ background: KIND_VAR[k] }} />{KIND_LABEL[k]}</span>
          ))}
          <span className="font-mono">TCA T+{hms(ev.tca_s)}</span>
        </div>
      </div>

      <div className="grid grid-cols-3 overflow-hidden rounded-md border">
        <Stat label="Pc"><span className={cn(t === "act" && "text-act", t === "watch" && "text-watch")}>{fmtPc(r.pc)}</span><TierChip pc={r.pc} className="mt-1" /></Stat>
        <Stat label="Miss">{fmtMiss(ev.miss_m)}</Stat>
        <Stat label="Rel. speed">{ev.v_rel_kms}<span className="text-xs text-muted-foreground"> km/s</span></Stat>
      </div>

      <Recommendation ev={ev} />

      <Section title="Encounter plane" aside="1σ / 3σ combined covariance">
        <BPlane ev={ev} />
      </Section>

      <Section title="Pc vs along-track Δv" aside={`burn ${Math.round(mv.lead_s / 60)} min before TCA`}>
        <PcCurve ev={ev} />
      </Section>
    </div>
  )
}

function Stat({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div className="flex flex-col border-r px-3 py-2.5 last:border-r-0">
      <span className="text-[10.5px] font-medium uppercase tracking-[0.08em] text-muted-foreground">{label}</span>
      <span className="tnum mt-0.5 font-mono text-[17px] font-medium leading-tight">{children}</span>
    </div>
  )
}

function Recommendation({ ev }: { ev: EventDetail }) {
  const { burn, pc_max } = ev.maneuver
  const needs = ev.risk.pc >= pc_max
  if (!needs)
    return (
      <div className="rounded-md border border-dashed px-3 py-2.5 text-[13px] text-muted-foreground">
        Below the {pc_max.toExponential(0)} threshold. No manoeuvre needed; keep tracking.
      </div>
    )
  if (!burn)
    return (
      <div className="flex items-start gap-2.5 rounded-md border border-act/40 bg-act/10 px-3 py-2.5 text-[13px]">
        <TriangleAlert className="mt-0.5 size-4 shrink-0 text-act" />
        <div><div className="font-medium">No burn within ±1 m/s meets the threshold</div><div className="text-muted-foreground">Escalate to the operator.</div></div>
      </div>
    )
  return (
    <div className="flex items-start gap-2.5 rounded-md border border-primary/35 bg-primary/10 px-3 py-2.5 text-[13px]">
      <Rocket className="mt-0.5 size-4 shrink-0 text-primary" />
      <div className="grid gap-0.5">
        <div>Burn <b className="font-mono">{burn.dv_ms > 0 ? "+" : ""}{(burn.dv_ms * 100).toFixed(1)} cm/s</b> along-track on <b>{ev.primary}</b></div>
        <div className="flex items-center gap-1.5 font-mono text-xs text-muted-foreground">
          Pc {fmtPc(ev.risk.pc)} <ArrowRight className="size-3" /> <span className="text-foreground">{fmtPc(burn.pc_after)}</span>
        </div>
      </div>
    </div>
  )
}

function BPlane({ ev }: { ev: EventDetail }) {
  const { parentRef, width } = useParentSize({ debounceTime: 30 })
  const H = 230
  const r = ev.risk
  const [sx, sy] = r.ellipse.sigma_km
  const ang = (r.ellipse.angle_rad * 180) / Math.PI
  const m = r.miss_bplane_km
  const ext = Math.max(3 * Math.max(sx, sy), Math.hypot(m[0], m[1]) * 1.4, r.hbr_km * 6)
  const s = useMemo(() => {
    const k = (H / 2 - 16) / ext
    return { k, x: scaleLinear({ domain: [-ext, ext], range: [width / 2 - ext * k, width / 2 + ext * k] }), y: scaleLinear({ domain: [-ext, ext], range: [H / 2 + ext * k, H / 2 - ext * k] }) }
  }, [ext, width])
  const cx = s.x(0), cy = s.y(0), mx = s.x(m[0]), my = s.y(m[1])
  const ticks = [-ext, -ext / 2, ext / 2, ext].map((v) => +v.toPrecision(2))

  return (
    <div ref={parentRef} className="relative h-[230px] overflow-hidden rounded-md border bg-[var(--plot)]">
      {width > 0 && (
        <svg width={width} height={H} className="block">
          {ticks.map((v) => (
            <g key={v}>
              <line x1={s.x(v)} x2={s.x(v)} y1={0} y2={H} stroke="var(--border)" />
              <line x1={0} x2={width} y1={s.y(v)} y2={s.y(v)} stroke="var(--border)" />
            </g>
          ))}
          <line x1={0} x2={width} y1={cy} y2={cy} stroke="var(--muted-foreground)" strokeOpacity={0.35} />
          <line x1={cx} x2={cx} y1={0} y2={H} stroke="var(--muted-foreground)" strokeOpacity={0.35} />
          {[3, 1].map((n) => (
            <ellipse key={n} cx={mx} cy={my} rx={n * sx * s.k} ry={n * sy * s.k} transform={`rotate(${-ang} ${mx} ${my})`}
              fill={n === 1 ? "var(--watch)" : "none"} fillOpacity={0.14} stroke="var(--watch)" strokeOpacity={n === 1 ? 0.95 : 0.5} strokeDasharray={n === 3 ? "4 3" : undefined} />
          ))}
          <line x1={cx} y1={cy} x2={mx} y2={my} stroke="var(--primary)" strokeWidth={1.5} />
          <circle cx={cx} cy={cy} r={Math.max(2.5, r.hbr_km * s.k)} fill="var(--act)" />
          <circle cx={mx} cy={my} r={3} fill="var(--primary)" />
          <text x={8} y={16} className="fill-muted-foreground font-mono text-[10px]">±{ext < 1 ? `${(ext * 1000).toFixed(0)} m` : `${ext.toFixed(2)} km`}</text>
          <text x={8} y={H - 8} className="fill-muted-foreground font-mono text-[10px]">hard body {(r.hbr_km * 1000).toFixed(1)} m · miss {fmtMiss(Math.hypot(m[0], m[1]) * 1000)}</text>
        </svg>
      )}
    </div>
  )
}

function PcCurve({ ev }: { ev: EventDetail }) {
  const mv = ev.maneuver
  const data = useMemo(() => mv.curve.map(([dv, pc]) => ({ dv, pc: Math.max(pc, 1e-14) })), [mv])
  const flat = data.every((d) => d.pc <= 1e-14)
  if (flat) return <div className="grid h-[180px] place-items-center rounded-md border border-dashed text-[13px] text-muted-foreground">Pc is below 1e−14 across the whole Δv range</div>
  return (
    <div className="h-[180px] rounded-md border bg-[var(--plot)] pt-2 pr-3">
      <ResponsiveContainer width="100%" height="100%">
        <LineChart data={data} margin={{ left: 0, right: 0, top: 6, bottom: 0 }}>
          <CartesianGrid stroke="var(--border)" vertical={false} />
          <XAxis dataKey="dv" type="number" domain={["dataMin", "dataMax"]} ticks={[-1, -0.5, 0, 0.5, 1]} tickFormatter={(v) => `${v > 0 ? "+" : ""}${v} m/s`}
            tick={{ fontSize: 10, fontFamily: "var(--font-mono)", fill: "var(--muted-foreground)" }} stroke="var(--border)" tickLine={false} />
          <YAxis dataKey="pc" scale="log" domain={["auto", "auto"]} allowDataOverflow width={52} tickFormatter={(v) => `1e${Math.round(Math.log10(v))}`}
            tick={{ fontSize: 10, fontFamily: "var(--font-mono)", fill: "var(--muted-foreground)" }} stroke="var(--border)" tickLine={false} />
          <Tooltip
            cursor={{ stroke: "var(--muted-foreground)", strokeDasharray: "3 3" }}
            contentStyle={{ background: "var(--popover)", border: "1px solid var(--border)", borderRadius: 6, fontFamily: "var(--font-mono)", fontSize: 11 }}
            labelFormatter={(v) => `Δv ${Number(v) > 0 ? "+" : ""}${Number(v).toFixed(2)} m/s`}
            formatter={(v) => [fmtPc(Number(v)), "Pc"]}
          />
          <ReferenceLine y={mv.pc_max} stroke="var(--act)" strokeDasharray="4 3" label={{ value: `threshold ${mv.pc_max.toExponential(0)}`, position: "insideTopRight", fontSize: 10, fill: "var(--act)" }} />
          <Line dataKey="pc" type="monotone" stroke="var(--primary)" strokeWidth={1.6} dot={false} isAnimationActive={false} />
          {mv.burn && <ReferenceDot x={mv.burn.dv_ms} y={Math.max(mv.burn.pc_after, 1e-14)} r={4} fill="var(--primary)" stroke="var(--background)" />}
        </LineChart>
      </ResponsiveContainer>
    </div>
  )
}
