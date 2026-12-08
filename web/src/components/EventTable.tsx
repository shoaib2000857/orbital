import { useMemo, useState } from "react"
import { createColumnHelper, flexRender, getCoreRowModel, getSortedRowModel, useReactTable, type SortingState } from "@tanstack/react-table"
import { ArrowDown, ArrowUp, CloudFog, Hourglass } from "lucide-react"
import type { EventBrief } from "@/lib/api"
import { fmtMiss, fmtPc, hms, KIND_VAR, tier } from "@/lib/format"
import { cn } from "@/lib/utils"
import { TierChip } from "./TierChip"

const col = createColumnHelper<EventBrief>()
const num = "block text-right"

export function EventTable({ events, selected, onSelect }: { events: EventBrief[]; selected?: number; onSelect: (id: number) => void }) {
  const [sorting, setSorting] = useState<SortingState>([{ id: "pc", desc: true }])
  const columns = useMemo(() => [
    col.accessor((e) => `${e.primary} ${e.secondary}`, {
      id: "pair", header: "Pair", enableSorting: false,
      cell: (c) => {
        const e = c.row.original
        return (
          <div className="min-w-0">
            <div className="flex items-center gap-1.5 truncate font-medium">
              <i className="size-1.5 shrink-0 rounded-full" style={{ background: KIND_VAR[e.kinds[0]] }} />{e.primary}
              <span className="text-muted-foreground">×</span>
              <i className="size-1.5 shrink-0 rounded-full" style={{ background: KIND_VAR[e.kinds[1]] }} />{e.secondary}
            </div>
            <div className="flex items-center gap-1.5 truncate whitespace-nowrap font-mono text-[11px] text-muted-foreground">
              T+{hms(e.tca_s)}, {e.v_rel_kms} km/s
              {e.dilution && tier(e.pc) !== "clear" && <CloudFog className="size-3 text-watch" aria-label="dilution region" />}
              {e.long_encounter && <Hourglass className="size-3" aria-label="slow encounter" />}
            </div>
          </div>
        )
      },
    }),
    col.accessor("miss_m", { header: () => <span className={num}>Miss</span>, cell: (c) => <span className={cn(num, "tnum font-mono")}>{fmtMiss(c.getValue())}</span> }),
    col.accessor("pc", {
      header: () => <span className={num}>Pc</span>,
      cell: (c) => {
        const t = tier(c.getValue())
        return (
          <div className="flex flex-col items-end gap-0.5">
            <span className={cn("tnum font-mono font-medium", t === "act" && "text-act", t === "watch" && "text-watch", t === "clear" && "text-muted-foreground")}>{fmtPc(c.getValue())}</span>
            {t !== "clear" && <TierChip pc={c.getValue()} />}
          </div>
        )
      },
    }),
  ], [])
  const table = useReactTable({ data: events, columns, state: { sorting }, onSortingChange: setSorting, getCoreRowModel: getCoreRowModel(), getSortedRowModel: getSortedRowModel() })

  return (
    <table className="w-full table-fixed text-[13px]" data-testid="events">
      <colgroup><col /><col className="w-[84px]" /><col className="w-[96px]" /></colgroup>
      <thead className="sticky top-0 z-10 bg-card">
        {table.getHeaderGroups().map((hg) => (
          <tr key={hg.id} className="border-b">
            {hg.headers.map((h) => (
              <th key={h.id} className="h-8 px-3 text-left text-[12px] font-medium text-muted-foreground">
                {h.column.getCanSort() ? (
                  <button className="inline-flex w-full items-center justify-end gap-1 hover:text-foreground" onClick={h.column.getToggleSortingHandler()}>
                    {flexRender(h.column.columnDef.header, h.getContext())}
                    {h.column.getIsSorted() === "asc" ? <ArrowUp className="size-3" /> : h.column.getIsSorted() === "desc" ? <ArrowDown className="size-3" /> : null}
                  </button>
                ) : flexRender(h.column.columnDef.header, h.getContext())}
              </th>
            ))}
          </tr>
        ))}
      </thead>
      <tbody>
        {table.getRowModel().rows.map((r) => {
          const on = r.original.id === selected
          return (
            <tr key={r.id} onClick={() => onSelect(r.original.id)} aria-selected={on}
              className={cn("cursor-pointer border-b border-border/60 transition-colors hover:bg-accent/60", on && "bg-primary/[.09] shadow-[inset_2px_0_0_var(--primary)] hover:bg-primary/[.12]")}>
              {r.getVisibleCells().map((c) => <td key={c.id} className="px-3 py-2 align-middle">{flexRender(c.column.columnDef.cell, c.getContext())}</td>)}
            </tr>
          )
        })}
      </tbody>
    </table>
  )
}
