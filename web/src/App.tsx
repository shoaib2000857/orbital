/*
 * Orbital console: "which close approach needs a decision, and what burn fixes it?"
 *   primary   — the conjunction list ranked by Pc, and the selected event's recommendation
 *   secondary — the globe (where and when), encounter-plane geometry
 *   tertiary  — the time controls, legend, ⌘K
 * Layout: globe | resizable side panel (events or assets over detail), and a Validation view with
 * the benchmark evidence. Dark "flight dynamics" palette in index.css; object kinds use the same
 * four hexes on the globe and in the UI.
 */
import { useEffect, useRef, useState } from "react"
import { keepPreviousData, useQuery } from "@tanstack/react-query"
import { BadgeCheck, Command as CommandIcon, Crosshair, Pause, Play, Search, SkipBack } from "lucide-react"
import { Button } from "@/components/ui/button"
import { Kbd } from "@/components/ui/kbd"
import { Slider } from "@/components/ui/slider"
import { Skeleton } from "@/components/ui/skeleton"
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group"
import { ResizableHandle, ResizablePanel, ResizablePanelGroup } from "@/components/ui/resizable"
import { CommandDialog, Command, CommandEmpty, CommandGroup, CommandInput, CommandItem, CommandList, CommandShortcut } from "@/components/ui/command"
import { api, type Catalog, type Kind } from "@/lib/api"
import { Assets } from "@/components/Assets"
import { Validation } from "@/components/Validation"
import { fmtPc, hms, KIND_LABEL, KIND_VAR } from "@/lib/format"
import { Globe } from "@/components/Globe"
import { EventTable } from "@/components/EventTable"
import { Detail } from "@/components/Detail"
import { TierChip } from "@/components/TierChip"

const SPEEDS = [60, 300, 1200]

/** Keep the catalog in step with the clock: one request in flight, always for the latest time. */
function useCatalog(t: number) {
  const [cat, setCat] = useState<Catalog>()
  const want = useRef(t), busy = useRef(false)
  useEffect(() => {
    want.current = t
    const pull = () => {
      if (busy.current) return
      busy.current = true
      const at = want.current
      api.catalog(at).then(setCat).catch(() => {}).finally(() => { busy.current = false; if (want.current !== at) pull() })
    }
    pull()
  }, [t])
  return cat
}

export default function App() {
  const [t, setT] = useState(0)
  const [playing, setPlaying] = useState(false)
  const [speed, setSpeed] = useState(300)
  const [sel, setSel] = useState<number>()
  const [palette, setPalette] = useState(false)
  const [view, setView] = useState<"ops" | "validation">(() => (new URLSearchParams(location.search).get("view") === "validation" ? "validation" : "ops"))
  const [side, setSide] = useState<"events" | "assets">("events")
  const cat = useCatalog(t)

  const status = useQuery({ queryKey: ["status"], queryFn: api.status, refetchInterval: (q) => (q.state.data?.state === "ready" ? false : 800) })
  const ready = status.data?.state === "ready"
  const HORIZON = status.data?.horizon_s ?? 6 * 3600
  const list = useQuery({ queryKey: ["conjunctions"], queryFn: () => api.conjunctions(300), staleTime: Infinity, enabled: ready })
  const ev = useQuery({ queryKey: ["conjunction", sel], queryFn: () => api.conjunction(sel!), enabled: sel != null, staleTime: Infinity, placeholderData: keepPreviousData })

  // the clock
  useEffect(() => {
    if (!playing) return
    let last = performance.now(), raf = 0
    const tick = (now: number) => {
      const dt = (now - last) / 1000; last = now
      setT((v) => { const n = v + dt * speed; return n >= HORIZON ? (setPlaying(false), HORIZON) : n })
      raf = requestAnimationFrame(tick)
    }
    raf = requestAnimationFrame(tick)
    return () => cancelAnimationFrame(raf)
  }, [playing, speed])

  const select = (id: number) => {
    setSel(id)
    const e = list.data?.events.find((x) => x.id === id)
    if (e) { setPlaying(false); setT(Math.max(0, e.tca_s - 600)) }
  }

  // deep link: ?event=<id> opens that conjunction once the list is in
  useEffect(() => {
    const id = new URLSearchParams(location.search).get("event")
    if (id != null && list.data && sel == null) select(+id)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [list.data])

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") { e.preventDefault(); setPalette((o) => !o); return }
      if ((e.target as HTMLElement).closest("input, textarea, [role=slider]")) return
      if (e.key === " ") { e.preventDefault(); setPlaying((p) => !p) }
      const evs = list.data?.events ?? []
      if (e.key === "j" || e.key === "k") {
        const i = evs.findIndex((x) => x.id === sel)
        const n = evs[Math.min(evs.length - 1, Math.max(0, i + (e.key === "j" ? 1 : -1)))]
        if (n) select(n.id)
      }
    }
    window.addEventListener("keydown", onKey)
    return () => window.removeEventListener("keydown", onKey)
  })

  const d = list.data
  const top = d?.events[0]
  const act = d?.tiers.red ?? 0
  const watch = d?.tiers.yellow ?? 0
  const st = status.data

  return (
    <div className="flex h-svh flex-col">
      <header className="flex h-12 shrink-0 items-center gap-5 border-b px-4">
        <div className="flex items-center gap-2">
          <Mark />
          <span className="text-[16px] font-semibold tracking-[-0.01em]">orbital</span>
        </div>
        <ToggleGroup value={[view]} onValueChange={(v) => v[0] && setView(v[0] as "ops" | "validation")} size="sm" variant="outline" aria-label="View">
          <ToggleGroupItem value="ops" className="px-2.5 text-[12px]">Operations</ToggleGroupItem>
          <ToggleGroupItem value="validation" className="px-2.5 text-[12px]">Validation</ToggleGroupItem>
        </ToggleGroup>
        <div className="ml-auto flex items-center gap-4 text-xs text-muted-foreground">
          {st && (
            <span className="hidden items-center gap-3 font-mono md:flex" data-testid="meta">
              <span>{st.source === "tle" ? "TLE catalog, SGP4" : "synthetic catalog, J2"}</span>
              <span><b className="font-medium text-foreground">{st.objects.toLocaleString()}</b> objects</span>
              {ready && st.stats ? <span>screened in <b className="font-medium text-foreground">{st.stats.wall_s}s</b></span>
                : <span>screening <b className="font-medium text-foreground">{Math.round(st.progress * 100)}%</b></span>}
              {d && <span><b className="font-medium text-foreground">{d.count}</b> events &lt; {st.threshold_km} km</span>}
            </span>
          )}
          <Button variant="outline" size="sm" className="gap-2 text-muted-foreground" onClick={() => setPalette(true)}>
            <Search className="size-3.5" />Commands<Kbd><CommandIcon className="size-3" />K</Kbd>
          </Button>
        </div>
      </header>

      {view === "validation" ? <div className="min-h-0 flex-1 overflow-auto"><Validation /></div> : (
      <ResizablePanelGroup orientation="horizontal" className="min-h-0 flex-1">
        <ResizablePanel defaultSize="64" minSize="35">
          <div className="relative h-full bg-[radial-gradient(ellipse_at_40%_45%,oklch(0.2_0.03_240)_0%,var(--background)_65%)]">
            <Globe cat={cat} ev={ev.data} />
            <div className="pointer-events-none absolute top-4 left-4 flex flex-col gap-1.5 rounded-md border bg-card/80 px-3 py-2 backdrop-blur">
              {(["constellation", "payload", "rocket_body", "debris"] as Kind[]).map((k) => (
                <span key={k} className="flex items-center gap-2 text-[11px] text-muted-foreground"><i className="size-2 rounded-full" style={{ background: KIND_VAR[k] }} />{KIND_LABEL[k]}</span>
              ))}
            </div>
            <Clock horizon={HORIZON} t={t} playing={playing} speed={speed} onT={(v) => { setPlaying(false); setT(v) }} onPlay={() => setPlaying((p) => !p)} onSpeed={setSpeed} />
          </div>
        </ResizablePanel>
        <ResizableHandle />
        <ResizablePanel defaultSize="36" minSize="24" maxSize="55">
          <aside className="flex h-full flex-col bg-card">
            <div className="flex h-11 shrink-0 items-center justify-between gap-3 border-b px-3">
              <ToggleGroup value={[side]} onValueChange={(v) => v[0] && setSide(v[0] as "events" | "assets")} size="sm" variant="outline" aria-label="List">
                <ToggleGroupItem value="events" className="px-2.5 text-[12px]">Conjunctions</ToggleGroupItem>
                <ToggleGroupItem value="assets" className="px-2.5 text-[12px]">Satellites at risk</ToggleGroupItem>
              </ToggleGroup>
              <span className="flex items-center gap-2 font-mono text-[11px] text-muted-foreground">
                <span className="text-act">{act} act</span><span className="text-watch">{watch} watch</span>
              </span>
            </div>
            <ResizablePanelGroup orientation="vertical" className="min-h-0 flex-1">
              <ResizablePanel defaultSize="42" minSize="20">
                <div className="h-full overflow-auto">
                  {list.isError ? <p className="p-4 text-sm text-act">Could not load conjunctions: {String(list.error)}</p>
                    : !d ? <Screening progress={st?.progress ?? 0} objects={st?.objects} />
                      : side === "assets" ? <Assets horizon={HORIZON} onOpen={select} />
                        : <EventTable events={d.events} selected={sel} onSelect={select} />}
                </div>
              </ResizablePanel>
              <ResizableHandle />
              <ResizablePanel defaultSize="58" minSize="25">
                <div className="h-full overflow-auto">
                  {ev.data ? <Detail ev={ev.data} />
                    : sel != null ? <div className="grid gap-3 p-4"><Skeleton className="h-10" /><Skeleton className="h-16" /><Skeleton className="h-56" /></div>
                      : (
                        <div className="flex h-full flex-col items-center justify-center gap-3 p-6 text-center">
                          <Crosshair className="size-5 text-muted-foreground" />
                          <p className="max-w-64 text-[13px] text-muted-foreground">Pick a conjunction to see its encounter plane, Pc and the recommended burn.</p>
                          {top && <Button size="sm" variant="outline" onClick={() => select(top.id)}>Open highest risk ({fmtPc(top.pc)})</Button>}
                        </div>
                      )}
                </div>
              </ResizablePanel>
            </ResizablePanelGroup>
          </aside>
        </ResizablePanel>
      </ResizablePanelGroup>
      )}

      <CommandDialog open={palette} onOpenChange={setPalette} title="Commands" description="Jump to a conjunction">
        <Command>
          <CommandInput placeholder="Search objects or actions…" />
          <CommandList>
            <CommandEmpty>Nothing found.</CommandEmpty>
            <CommandGroup heading="View">
              <CommandItem onSelect={() => { setView("ops"); setPalette(false) }}><Crosshair />Operations</CommandItem>
              <CommandItem onSelect={() => { setView("validation"); setPalette(false) }}><BadgeCheck />Validation</CommandItem>
            </CommandGroup>
            <CommandGroup heading="Clock">
              <CommandItem onSelect={() => { setPlaying((p) => !p); setPalette(false) }}>{playing ? <Pause /> : <Play />}{playing ? "Pause" : "Play"}<CommandShortcut>Space</CommandShortcut></CommandItem>
              <CommandItem onSelect={() => { setT(0); setPalette(false) }}><SkipBack />Back to T+0</CommandItem>
            </CommandGroup>
            <CommandGroup heading="Conjunctions">
              {(d?.events ?? []).slice(0, 100).map((e) => (
                <CommandItem key={e.id} value={`${e.primary} ${e.secondary} ${e.id}`} onSelect={() => { select(e.id); setPalette(false) }}>
                  <span className="truncate">{e.primary} × {e.secondary}</span>
                  <span className="ml-auto flex items-center gap-2 font-mono text-[11px] text-muted-foreground">{fmtPc(e.pc)}<TierChip pc={e.pc} /></span>
                </CommandItem>
              ))}
            </CommandGroup>
          </CommandList>
        </Command>
      </CommandDialog>
    </div>
  )
}

function Screening({ progress, objects }: { progress: number; objects?: number }) {
  return (
    <div className="grid gap-3 p-4" data-testid="screening">
      <div className="flex items-baseline justify-between text-[13px]">
        <span>Screening every pair{objects ? ` of ${objects.toLocaleString()} objects` : ""}</span>
        <span className="tnum font-mono text-muted-foreground">{Math.round(progress * 100)}%</span>
      </div>
      <div className="h-1 overflow-hidden rounded-full bg-muted"><div className="h-full rounded-full bg-primary transition-[width] duration-500" style={{ width: `${Math.max(2, progress * 100)}%` }} /></div>
      {Array.from({ length: 5 }, (_, i) => <Skeleton key={i} className="h-10" />)}
    </div>
  )
}

function Clock({ horizon: HORIZON, t, playing, speed, onT, onPlay, onSpeed }: { horizon: number; t: number; playing: boolean; speed: number; onT: (t: number) => void; onPlay: () => void; onSpeed: (s: number) => void }) {
  return (
    <div className="absolute inset-x-0 bottom-4 mx-auto flex w-[min(560px,calc(100%-2rem))] items-center gap-3 rounded-lg border bg-card/85 px-2.5 py-2 shadow-lg backdrop-blur" data-testid="clock">
      <Button size="icon-sm" variant="secondary" onClick={onPlay} aria-label={playing ? "Pause" : "Play"}>{playing ? <Pause /> : <Play />}</Button>
      <span className="tnum w-[84px] font-mono text-[13px]">T+{hms(t)}</span>
      <Slider aria-label="Time" className="flex-1" min={0} max={HORIZON} step={10} value={[t]} onValueChange={(v) => onT(Array.isArray(v) ? v[0] : v)} />
      <ToggleGroup value={[String(speed)]} onValueChange={(v) => v[0] && onSpeed(+v[0])} size="sm" variant="outline">
        {SPEEDS.map((s) => <ToggleGroupItem key={s} value={String(s)} className="px-2 font-mono text-[11px]">×{s}</ToggleGroupItem>)}
      </ToggleGroup>
    </div>
  )
}

function Mark() {
  return (
    <svg width="20" height="20" viewBox="0 0 20 20" aria-hidden>
      <circle cx="10" cy="10" r="4.2" fill="var(--k-const)" opacity="0.9" />
      <ellipse cx="10" cy="10" rx="8.6" ry="3.4" fill="none" stroke="var(--foreground)" strokeOpacity="0.55" strokeWidth="1.1" transform="rotate(-28 10 10)" />
      <circle cx="17" cy="6.4" r="1.4" fill="var(--act)" />
    </svg>
  )
}
