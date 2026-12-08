/*
 * Conjunction detail. Content rank:
 *   primary   — Pc and its tier, and the recommendation (verified burn, escalate, or none needed)
 *   secondary — miss distance, relative speed, the B-plane geometry, the cautions on the Pc
 *               (dilution, long encounter)
 *   tertiary  — the Pc-vs-Δv curve that justifies the burn, the burns that were checked, the CDM
 */
import { useMemo } from "react"
import { CartesianGrid, Line, LineChart, ReferenceDot, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts"
import { scaleLinear } from "@visx/scale"
import { useParentSize } from "@visx/responsive"
import { BadgeCheck, CloudFog, Download, Hourglass, Orbit, ShieldOff, TriangleAlert } from "lucide-react"
import type { EventDetail } from "@/lib/api"
import { api } from "@/lib/api"
import { fmtMiss, fmtPc, hms, KIND_LABEL, KIND_VAR, tier } from "@/lib/format"
import { buttonVariants } from "@/components/ui/button"
import { Tooltip as Tip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip"
import { TierChip } from "./TierChip"
import { cn } from "@/lib/utils"

function Section({ title, aside, children }: { title: string; aside?: React.ReactNode; children: React.ReactNode }) {
  return (
    <section className="grid gap-2">
      <div className="flex items-baseline justify-between gap-3">
        <h3 className="text-[13px] font-medium text-foreground">{title}</h3>
        {aside && <span className="tnum text-[12px] text-muted-foreground">{aside}</span>}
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
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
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
        <Tip>
          <TooltipTrigger render={<a href={api.cdmUrl(ev.id)} download={`cdm-${ev.id}.txt`}
            className={cn(buttonVariants({ variant: "outline", size: "sm" }), "shrink-0 gap-1.5")} />}>
            <Download className="size-3.5" />CDM
          </TooltipTrigger>
          <TooltipContent>Conjunction Data Message (CCSDS 508.0-B-1 KVN)</TooltipContent>
        </Tip>
      </div>

      <div className="grid grid-cols-3 overflow-hidden rounded-md border">
        <Stat label="Pc"><span className="flex flex-wrap items-center gap-2"><span className={cn(t === "act" && "text-act", t === "watch" && "text-watch")}>{fmtPc(r.pc)}</span><TierChip pc={r.pc} /></span></Stat>
        <Stat label="Miss">{fmtMiss(ev.miss_m)}<span className="text-xs text-muted-foreground"> {r.sigma_miss.toFixed(1)}σ</span></Stat>
        <Stat label="Rel. speed">{ev.v_rel_kms}<span className="text-xs text-muted-foreground"> km/s</span></Stat>
      </div>

      <Recommendation ev={ev} />
      <Cautions ev={ev} />

      <Section title="Encounter plane" aside="1σ / 3σ combined covariance">
        <BPlane ev={ev} />
      </Section>

      {mv && (
        <Section title="Pc vs along-track Δv" aside={`burn ${Math.round(mv.lead_s / 60)} min before TCA`}>
          <PcCurve ev={ev} />
        </Section>
      )}

      {mv && mv.checked.length > 0 && (
        <Section title="Burns checked" aside="propagated, then re-screened">
          <Checked ev={ev} />
        </Section>
      )}
    </div>
  )
}

function Stat({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div className="flex flex-col border-r px-3 py-2.5 last:border-r-0">
      <span className="text-[12px] text-muted-foreground">{label}</span>
      <span className="tnum mt-0.5 font-mono text-[17px] font-medium leading-tight">{children}</span>
    </div>
  )
}

function Recommendation({ ev }: { ev: EventDetail }) {
  const mv = ev.maneuver
  if (!mv)
    return (
      <div className="flex items-start gap-2.5 rounded-md border border-dashed px-3 py-2.5 text-[13px] text-muted-foreground">
        <ShieldOff className="mt-0.5 size-4 shrink-0" />
        Neither object can manoeuvre. Track it and recompute when new observations arrive.
      </div>
    )
  if (!mv.needed)
    return (
      <div className="rounded-md border border-dashed px-3 py-2.5 text-[13px] text-muted-foreground">
        Below the {mv.pc_max.toExponential(0)} threshold. No manoeuvre needed; keep tracking.
      </div>
    )
  if (!mv.burn)
    return (
      <div className="flex items-start gap-2.5 rounded-md border border-act/40 bg-act/10 px-3 py-2.5 text-[13px]">
        <TriangleAlert className="mt-0.5 size-4 shrink-0 text-act" />
        <div><div className="font-medium">No verified burn within ±1 m/s clears the threshold</div><div className="text-muted-foreground">Escalate to the operator.</div></div>
      </div>
    )
  const b = mv.burn
  return (
    <div className="flex items-start gap-2.5 rounded-md border border-primary/35 bg-primary/10 px-3 py-2.5 text-[13px]" data-testid="burn">
      <Orbit className="mt-0.5 size-4 shrink-0 text-primary" />
      <div className="grid gap-1">
        <div>Burn <b className="font-mono">{b.dv_ms > 0 ? "+" : ""}{(b.dv_ms * 100).toFixed(1)} cm/s</b> along-track on <b>{ev.primary}</b>, {Math.round(mv.lead_s / 60)} min before TCA</div>
        <div className="flex flex-wrap items-center gap-x-1.5 font-mono text-xs text-muted-foreground">
          Pc {fmtPc(ev.risk.pc)} → <span className="text-foreground">{fmtPc(b.pc_after)}</span>
          {b.miss_after_km != null && <>, miss {fmtMiss(ev.miss_m)} → <span className="text-foreground">{fmtMiss(b.miss_after_km * 1000)}</span></>}
        </div>
        {b.verified && (
          <div className="flex items-start gap-1.5 text-xs text-muted-foreground">
            <BadgeCheck className="mt-px size-3.5 shrink-0 text-primary" />
            <span>Propagated and re-screened: no new conjunction above {mv.pc_max.toExponential(0)}.
              {b.cw_error_m != null && <> Linear prediction off by <span className="tnum font-mono text-foreground">{b.cw_error_m.toFixed(2)} m</span>.</>}</span>
          </div>
        )}
      </div>
    </div>
  )
}

function Cautions({ ev }: { ev: EventDetail }) {
  const r = ev.risk
  if (!r.dilution && !r.long_encounter) return null
  return (
    <div className="flex flex-wrap gap-2">
      {r.dilution && (
        <Tip>
          <TooltipTrigger render={<span className="inline-flex cursor-help items-center gap-1.5 rounded border border-watch/35 bg-watch/10 px-2 py-1 text-[12px] text-watch" />}>
            <CloudFog className="size-3.5" />Dilution region: Pc could reach {fmtPc(r.pc_max)}
          </TooltipTrigger>
          <TooltipContent className="max-w-72">
            The covariance is wider than the one that maximises Pc (peak at {r.k_at_max.toFixed(2)}× its size). A low Pc here
            reflects uncertainty, not separation: better tracking could raise it.
          </TooltipContent>
        </Tip>
      )}
      {r.long_encounter && (
        <Tip>
          <TooltipTrigger render={<span className="inline-flex cursor-help items-center gap-1.5 rounded border border-border px-2 py-1 text-[12px] text-muted-foreground" />}>
            <Hourglass className="size-3.5" />Slow encounter ({r.encounter_s.toFixed(0)} s)
          </TooltipTrigger>
          <TooltipContent className="max-w-72">
            The pair takes long enough to cross the uncertainty region that the straight-line encounter model behind this Pc is
            not reliable.
          </TooltipContent>
        </Tip>
      )}
    </div>
  )
}

function Checked({ ev }: { ev: EventDetail }) {
  const mv = ev.maneuver!
  return (
    <div className="overflow-hidden rounded-md border text-[12px]">
      <table className="w-full">
        <thead className="bg-muted/40 text-muted-foreground">
          <tr><th className="px-2.5 py-1.5 text-left font-medium">Δv</th><th className="px-2.5 py-1.5 text-right font-medium">Pc after</th>
            <th className="px-2.5 py-1.5 text-right font-medium">Miss after</th><th className="px-2.5 py-1.5 text-right font-medium">Worst new</th>
            <th className="px-2.5 py-1.5 text-right font-medium">Verdict</th></tr>
        </thead>
        <tbody className="tnum font-mono">
          {mv.checked.map((c) => (
            <tr key={c.dv_ms} className="border-t">
              <td className="px-2.5 py-1.5">{c.dv_ms > 0 ? "+" : ""}{(c.dv_ms * 100).toFixed(1)} cm/s</td>
              <td className="px-2.5 py-1.5 text-right">{fmtPc(c.pc_after)}</td>
              <td className="px-2.5 py-1.5 text-right">{fmtMiss(c.miss_after_km * 1000)}</td>
              <td className="px-2.5 py-1.5 text-right">{c.new_conjunctions.length ? fmtPc(c.worst_new_pc) : "—"}</td>
              <td className={cn("px-2.5 py-1.5 text-right font-sans", c.clean ? "text-primary" : "text-act")}>{c.clean ? "chosen" : c.pc_after > mv.pc_max ? "Pc too high" : "new conjunction"}</td>
            </tr>
          ))}
        </tbody>
      </table>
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
          <text x={8} y={H - 8} className="fill-muted-foreground font-mono text-[10px]">hard body {(r.hbr_km * 1000).toFixed(1)} m, miss {fmtMiss(Math.hypot(m[0], m[1]) * 1000)}</text>
        </svg>
      )}
    </div>
  )
}

function PcCurve({ ev }: { ev: EventDetail }) {
  const mv = ev.maneuver!
  // zoom to the burn: the Pc dip is narrow, so ±1 m/s would hide it
  const L = mv.burn ? Math.min(1, Math.max(0.1, 5 * Math.abs(mv.burn.dv_ms))) : 1
  const data = useMemo(() => mv.curve.filter(([dv]) => Math.abs(dv) <= L + 1e-9).map(([dv, pc]) => ({ dv, pc: Math.max(pc, 1e-14) })), [mv, L])
  const ticks = [-L, -L / 2, 0, L / 2, L].map((v) => +v.toPrecision(2))
  const flat = data.every((d) => d.pc <= 1e-14)
  if (flat) return <div className="grid h-[180px] place-items-center rounded-md border border-dashed text-[13px] text-muted-foreground">Pc is below 1e−14 across the whole Δv range</div>
  return (
    <div className="h-[180px] rounded-md border bg-[var(--plot)] pt-2 pr-3">
      <ResponsiveContainer width="100%" height="100%">
        <LineChart data={data} margin={{ left: 0, right: 0, top: 6, bottom: 0 }}>
          <CartesianGrid stroke="var(--border)" vertical={false} />
          <XAxis dataKey="dv" type="number" domain={["dataMin", "dataMax"]} ticks={ticks} tickFormatter={(v) => { const cm = v * 100; return `${v > 0 ? "+" : ""}${L < 1 ? `${Number.isInteger(+cm.toFixed(3)) ? cm.toFixed(0) : cm.toFixed(1)} cm/s` : `${v} m/s`}` }}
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
