/*
 * Risk budget: one row per active satellite, ranked by its aggregate collision probability over
 * the horizon (1 − Π(1 − Pc)). The strip shows when its events happen; marker height is log Pc.
 * Clicking a row opens that satellite's worst event.
 */
import { useQuery } from "@tanstack/react-query"
import { Skeleton } from "@/components/ui/skeleton"
import { api } from "@/lib/api"
import { fmtPc, KIND_VAR, tier } from "@/lib/format"
import { cn } from "@/lib/utils"

export function Assets({ horizon, onOpen }: { horizon: number; onOpen: (id: number) => void }) {
  const q = useQuery({ queryKey: ["assets"], queryFn: api.assets, staleTime: Infinity })
  if (!q.data) return <div className="grid gap-2 p-3">{Array.from({ length: 6 }, (_, i) => <Skeleton key={i} className="h-10" />)}</div>
  return (
    <table className="w-full table-fixed text-[13px]" data-testid="assets">
      <colgroup><col /><col className="w-[38%]" /><col className="w-[84px]" /></colgroup>
      <thead className="sticky top-0 z-10 bg-card">
        <tr className="border-b text-[12px] text-muted-foreground">
          <th className="h-8 px-3 text-left font-medium">Satellite</th>
          <th className="h-8 px-3 text-left font-medium">Events over {horizon / 3600} h</th>
          <th className="h-8 px-3 text-right font-medium">Total Pc</th>
        </tr>
      </thead>
      <tbody>
        {q.data.assets.map((a) => {
          const t = tier(a.pc_total)
          return (
            <tr key={a.name} onClick={() => onOpen(a.worst_id)} className="cursor-pointer border-b border-border/60 hover:bg-accent/60">
              <td className="px-3 py-2">
                <div className="flex items-center gap-1.5 truncate font-medium"><i className="size-1.5 shrink-0 rounded-full" style={{ background: KIND_VAR[a.kind] }} />{a.name}</div>
                <div className="font-mono text-[11px] text-muted-foreground">{a.events} event{a.events > 1 ? "s" : ""}, worst {fmtPc(a.pc_worst)}</div>
              </td>
              <td className="px-3 py-2"><Strip timeline={a.timeline} horizon={horizon} /></td>
              <td className={cn("tnum px-3 py-2 text-right font-mono font-medium", t === "act" && "text-act", t === "watch" && "text-watch", t === "clear" && "text-muted-foreground")}>{fmtPc(a.pc_total)}</td>
            </tr>
          )
        })}
      </tbody>
    </table>
  )
}

function Strip({ timeline, horizon }: { timeline: [number, number][]; horizon: number }) {
  const h = (pc: number) => Math.max(3, Math.min(18, (Math.log10(Math.max(pc, 1e-12)) + 12) * 1.8))
  return (
    <svg viewBox={`0 0 100 20`} preserveAspectRatio="none" className="block h-5 w-full">
      <line x1={0} x2={100} y1={19.5} y2={19.5} stroke="var(--border)" vectorEffect="non-scaling-stroke" />
      {timeline.map(([t, pc], k) => {
        const x = (t / horizon) * 100, tt = tier(pc)
        return <line key={k} x1={x} x2={x} y1={20} y2={20 - h(pc)} vectorEffect="non-scaling-stroke" strokeWidth={2}
          stroke={tt === "act" ? "var(--act)" : tt === "watch" ? "var(--watch)" : "var(--muted-foreground)"} />
      })}
    </svg>
  )
}
