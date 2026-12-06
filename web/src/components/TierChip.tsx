import { CircleAlert, CircleDot, CircleMinus } from "lucide-react"
import { cn } from "@/lib/utils"
import { tier, TIER_LABEL } from "@/lib/format"

const STYLE = {
  act: "bg-act/15 text-act ring-act/35",
  watch: "bg-watch/12 text-watch ring-watch/30",
  clear: "bg-muted text-muted-foreground ring-border",
} as const
const ICON = { act: CircleAlert, watch: CircleDot, clear: CircleMinus } as const

export function TierChip({ pc, className }: { pc: number; className?: string }) {
  const t = tier(pc)
  const Icon = ICON[t]
  return (
    <span className={cn("inline-flex w-fit items-center gap-1 rounded px-1.5 py-px font-sans text-[10.5px] font-medium ring-1 ring-inset", STYLE[t], className)}>
      <Icon className="size-3" />{TIER_LABEL[t]}
    </span>
  )
}
