// The agent graph: what the session's agents are and how each stands, built from Claude Code's events by one pure
// reducer. No `claude-code` import at run time: tested by flow.unit.ts under node --test.

import type { Agent, Graph, Launch, Remote, RunBudget, Status } from './state.d.ts'
import { callerOf, type RemoteRun, type Task } from './remote.ts'

export type { Agent, Graph, Launch, Remote, RunBudget, Status }

export type FlowEvent =
  | { kind: 'spawn'; at: number; id: string; parent: string; type: string; desc: string; model: string | null; parentModel: string | null; toolUseId: string | null }
  | { kind: 'tool'; at: number; agent: string; tool: string; summary: string }
  | { kind: 'toolEnd'; at: number; agent: string }
  | { kind: 'check'; at: number; agent: string; toolUseId: string }
  | { kind: 'checkEnd'; at: number; agent: string; toolUseId: string }
  | { kind: 'turnStart'; at: number; agent: string }
  | { kind: 'turnEnd'; at: number; agent: string; reason: string; outputTokens: number | null }
  | { kind: 'spawnFailed'; at: number; toolUseId: string; why: string }
  /** A Bash call that runs remote-agent began, and ended (with the run ids its output named). */
  | { kind: 'launch'; at: number; toolUseId: string; agent: string; name: string | null; desc: string | null; background: boolean }
  | { kind: 'launchEnd'; at: number; toolUseId: string; runIds: string[] }
  /** A remote run as its folder reads now, and a subagent it ran. */
  | { kind: 'remote'; at: number; run: RemoteRun }
  | { kind: 'remoteTask'; at: number; runId: string; folder: string; task: Task; model: string | null }
  /** A context reading: `used` tokens of a `window` (both from the engine). */
  | { kind: 'ctx'; at: number; agent: string; used: number; window: number }
  | { kind: 'cost'; at: number; agent: string; usd: number }
  /** The engine's own list of the session's agents (`$.agent.list()`), with where each loop stands. */
  | { kind: 'listed'; at: number; agents: Listed[] }
  /** The repo's runs of other sessions, as one scan found them (OTHERS_MAX newest): they replace the last list. */
  | { kind: 'others'; at: number; runs: RemoteRun[] }
  /** The session's last budgeted run as its record reads now; null when there is none. */
  | { kind: 'budget'; at: number; budget: RunBudget | null }

/** An agent as `$.agent.list()` gives it: its id, status (AgentStatus), parent (absent: main), type, task and model. */
export type Listed = { id: string; status: string; parent: string | null; type: string; desc: string; model: string | null }

/** How long after an agent's end the engine's list may still call it at work. */
export const LIST_LAG_MS = 3000

/** Statuses of a loop that is still at work; `idle` is not, nor an ended one. */
const LIVE = new Set(['pending', 'running', 'waiting'])
/** Statuses of an ended loop, and why a failed one failed. */
const ENDED: Readonly<Record<string, string | null>> = { completed: null, failed: 'error', killed: 'stopped' }

/** Agents kept at most: past it the oldest finished ones go (main never). */
export const MAX_AGENTS = 100
/** A permission check pending this long shows the agent as waiting for you; quicker ones are the classifier's. */
export const WAIT_MS = 1000

export const MAIN = 'main'

export function emptyGraph(): Graph {
  return {
    agents: [{ id: MAIN, parent: null, type: 'main', desc: '', model: null, status: 'done', why: null, started: 0, ended: null, steps: 0, tokens: 0, step: null, toolUseId: null, turn: 0, checks: {}, ctx: null, window: null, cost: null, remote: null }],
    turn: 0,
    turnStarted: 0,
    lastTurn: null,
    launches: [],
    others: [],
    budget: null,
  }
}

/** The figures of a budget record's text; null for text that is missing, half written, of another schema or without a budget. Never throws. */
export function parseBudget(raw: string | null): RunBudget | null {
  if (!raw) return null
  let r: unknown
  try {
    r = JSON.parse(raw)
  } catch {
    return null
  }
  if (typeof r !== 'object' || r === null) return null
  const o = r as Record<string, unknown>
  const n = (v: unknown) => (typeof v === 'number' && Number.isFinite(v) ? v : null)
  const budget = n(o.budget_usd)
  if (o.schema !== 'skill-budget/v1' || budget === null || budget <= 0 || typeof o.phase !== 'string') return null
  return { usd: n(o.spent_usd), budget, estimated: o.estimated === true, phase: o.phase }
}

const isFinished = (a: Agent) => a.status !== 'running'

/** Tokens as people say them: `950`, `42k`, `1.2M`, `1M`. */
export function fmtTokens(n: number): string {
  if (n >= 1_000_000) {
    const m = n / 1_000_000
    return `${Number.isInteger(Math.round(m * 10) / 10) ? Math.round(m) : (Math.round(m * 10) / 10).toFixed(1)}M`
  }
  if (n >= 1000) return `${Math.round(n / 1000)}k`
  return String(Math.round(n))
}

/** The share of its window an agent has used, 0 to 1; null without a reading. */
export function ctxShare(a: Pick<Agent, 'ctx' | 'window'>): number | null {
  return a.ctx === null || !a.window ? null : Math.min(1, Math.max(0, a.ctx / a.window))
}

/** The theme colour of a context share: under half `success`, to 80% `warning`, past it `error`. */
/** What an agent cost: its own reading, else a remote run's from result.json; null when neither is known. */
export const costOf = (a: Pick<Agent, 'cost' | 'remote'>): number | null => a.cost ?? a.remote?.cost ?? null

/** Dollars as the pane shows them: `$0.12`, `<$0.01` for a cost under a cent, `$123` from a hundred up. */
export const fmtUsd = (usd: number) => (usd >= 100 ? `$${Math.round(usd)}` : usd > 0 && usd < 0.005 ? '<$0.01' : `$${usd.toFixed(2)}`)

/** The summed cost of `agents`, or null when none has one. */
export function costSum(agents: readonly Pick<Agent, 'cost' | 'remote'>[]): number | null {
  const known = agents.map(costOf).filter((c): c is number => c !== null)
  return known.length ? known.reduce((p, c) => p + c, 0) : null
}

export const ctxColor = (share: number) => (share >= 0.8 ? 'error' : share >= 0.5 ? 'warning' : 'success')

/** A gauge `w` cells wide: ▰ for the share used (at least one once any is), ▱ for the rest. */
export function gauge(share: number, w: number): string {
  const f = Math.min(w, Math.max(share > 0 ? 1 : 0, Math.round(share * w)))
  return '▰'.repeat(f) + '▱'.repeat(w - f)
}

/** Applies one event; returns the same graph when nothing changed, so a caller can skip a write. */
export function reduce(g: Graph, ev: FlowEvent): Graph {
  const at = ev.at
  const patch = (id: string, fn: (a: Agent) => Agent): Graph => {
    const i = g.agents.findIndex(a => a.id === id)
    const was = g.agents[i]
    if (!was) return g
    const next = fn(was)
    if (next === was) return g
    const agents = g.agents.slice()
    agents[i] = next
    return { ...g, agents }
  }
  switch (ev.kind) {
    case 'spawn': {
      if (g.agents.some(a => a.id === ev.id)) return g
      const parent = g.agents.some(a => a.id === ev.parent) ? ev.parent : MAIN
      const agent: Agent = {
        id: ev.id, parent, type: ev.type, desc: ev.desc, model: ev.model, status: 'running', why: null, started: at, ended: null,
        steps: 0, tokens: 0, step: null, toolUseId: ev.toolUseId, turn: g.turn, checks: {}, ctx: null, window: null, cost: null, remote: null,
      }
      const withMain = ev.parentModel && parent === MAIN ? patch(MAIN, m => (m.model ? m : { ...m, model: ev.parentModel })) : g
      return cap({ ...withMain, agents: [...withMain.agents, agent] })
    }
    case 'tool':
      return patch(ev.agent, a => ({ ...a, steps: a.steps + 1, step: ev.summary, ...(a.id !== MAIN && isFinished(a) ? reopen(a) : {}) }))
    case 'toolEnd':
      return patch(ev.agent, a => (a.step === null ? a : { ...a, step: null }))
    case 'check':
      return patch(ev.agent, a => ({ ...a, checks: { ...a.checks, [ev.toolUseId]: at } }))
    case 'checkEnd':
      return patch(ev.agent, a => {
        if (!(ev.toolUseId in a.checks)) return a
        const checks = { ...a.checks }
        delete checks[ev.toolUseId]
        return { ...a, checks }
      })
    case 'turnStart': {
      if (ev.agent !== MAIN) return patch(ev.agent, a => (isFinished(a) ? { ...a, ...reopen(a) } : a))
      const prev = g.agents.filter(a => a.id !== MAIN && a.turn === g.turn)
      const lastTurn = g.turn === 0 ? null : { done: prev.filter(a => a.status === 'done').length, failed: prev.filter(a => a.status === 'failed').length }
      return { ...patch(MAIN, a => ({ ...a, status: 'running', why: null, started: a.started || at, ended: null })), turn: g.turn + 1, turnStarted: at, lastTurn }
    }
    case 'turnEnd': {
      const failed = ev.reason === 'aborted' ? 'stopped' : ev.reason === 'refusal' || ev.reason === 'error' ? ev.reason : null
      return patch(ev.agent, a => ({
        ...a,
        status: ev.agent === MAIN ? 'done' : failed ? 'failed' : 'done',
        why: ev.agent === MAIN ? null : failed,
        ended: at,
        step: null,
        checks: {},
        tokens: a.tokens + (ev.outputTokens ?? 0),
      }))
    }
    case 'cost':
      return patch(ev.agent, a => (a.cost === ev.usd ? a : { ...a, cost: ev.usd }))
    case 'ctx':
      return patch(ev.agent, a => (a.ctx === ev.used && a.window === ev.window ? a : { ...a, ctx: ev.used, window: ev.window }))
    case 'launch': {
      if (g.launches.some(l => l.toolUseId === ev.toolUseId)) return g
      const launch: Launch = { toolUseId: ev.toolUseId, agent: ev.agent, at, ended: null, name: ev.name, desc: ev.desc, background: ev.background, runIds: [] }
      return { ...g, launches: [...g.launches, launch].slice(-MAX_LAUNCHES) }
    }
    case 'launchEnd': {
      const i = g.launches.findIndex(l => l.toolUseId === ev.toolUseId)
      const was = g.launches[i]
      if (!was) return g
      const launch = { ...was, ended: at, runIds: [...new Set([...was.runIds, ...ev.runIds])] }
      const launches = g.launches.slice()
      launches[i] = launch
      // A run its output named hangs under the call's agent from now on.
      const agents = g.agents.map(a =>
        a.remote && a.remote.taskId === null && launch.runIds.includes(a.remote.runId) && (a.parent !== launch.agent || !a.remote.linked) && g.agents.some(p => p.id === launch.agent)
          ? { ...a, parent: launch.agent, desc: launch.desc ?? a.desc, remote: { ...a.remote, linked: true } }
          : a,
      )
      return { ...g, launches, agents }
    }
    case 'remote': {
      const r = ev.run
      const id = `remote:${r.runId}`
      const caller = callerOf(g.launches, { id: r.runId, name: r.name, started: r.started })
      const linked = caller !== null && g.agents.some(a => a.id === caller.agent)
      const was = g.agents.find(a => a.id === id)
      const remote: Remote = {
        runId: r.runId, folder: r.folder, taskId: null, toolUseId: null, phase: r.phase, exit: r.exit, cost: r.cost, turns: r.turns, files: r.files, linked,
        worktree: r.worktree, hasSession: r.hasSession,
      }
      const fields = {
        parent: linked ? caller!.agent : MAIN, desc: (linked ? caller!.desc : null) ?? was?.desc ?? r.name ?? 'remote run', model: r.model, status: r.status,
        why: r.why, ended: r.ended, steps: r.steps, step: r.step, remote,
      }
      if (!was) {
        const agent: Agent = {
          id, type: `☁ ${r.name ?? 'remote-agent'}`, started: r.started, tokens: 0, toolUseId: null, turn: g.turn, checks: {}, ctx: null, window: null, cost: null, ...fields,
        }
        return cap({ ...g, agents: [...g.agents, agent] })
      }
      return patch(id, a => (same(a, fields) ? a : { ...a, ...fields }))
    }
    case 'remoteTask': {
      const parent = `remote:${ev.runId}`
      if (!g.agents.some(a => a.id === parent)) return g
      const t = ev.task
      const id = `${parent}:${t.id}`
      const remote: Remote = {
        runId: ev.runId, folder: ev.folder, taskId: t.id, toolUseId: t.toolUseId, phase: null, exit: null, cost: null, turns: null, files: null, linked: true,
        worktree: null, hasSession: false,
      }
      const fields = {
        parent, type: printable(t.type), desc: printable(t.desc), model: ev.model, status: t.status, why: t.status === 'failed' ? 'failed' : null,
        ended: t.ended, steps: t.steps, step: t.step, remote,
        // Its start from the transcript, else the run's scan that found it; never after it ended.
        ...(t.started !== null ? { started: t.started } : {}),
      }
      const was = g.agents.find(a => a.id === id)
      if (!was) {
        const agent: Agent = { id, started: Math.min(at, t.ended ?? at), tokens: 0, toolUseId: null, turn: g.turn, checks: {}, ctx: null, window: null, cost: null, ...fields }
        return cap({ ...g, agents: [...g.agents, agent] })
      }
      return patch(id, a => (same(a, fields) ? a : { ...a, ...fields }))
    }
    case 'listed': {
      // The engine's word wins over the hook events: a missed or early turn end never hides an agent at work, a
      // missed one never leaves an ended agent spinning, and one spawned before this graph (a reload, a mod loaded
      // late) joins it.
      let next = g
      for (const l of ev.agents) {
        const was = next.agents.find(a => a.id === l.id)
        const live = LIVE.has(l.status)
        if (!was) {
          if (!live || l.id === MAIN) continue
          const parent = l.parent !== null && next.agents.some(a => a.id === l.parent) ? l.parent : MAIN
          const agent: Agent = {
            id: l.id, parent, type: printable(l.type) || 'agent', desc: printable(l.desc), model: l.model, status: 'running', why: null, started: at, ended: null,
            steps: 0, tokens: 0, step: null, toolUseId: null, turn: next.turn, checks: {}, ctx: null, window: null, cost: null, remote: null,
          }
          next = cap({ ...next, agents: [...next.agents, agent] })
          continue
        }
        if (was.remote || was.id === MAIN) continue
        const i = next.agents.indexOf(was)
        let now: Agent = was
        // An agent that ended a moment ago may still be listed as at work: the list lags the turn's end.
        if (live && isFinished(was) && at - (was.ended ?? at) >= LIST_LAG_MS) now = { ...was, ...reopen(was) }
        else if (l.status in ENDED && was.status === 'running') {
          const why = ENDED[l.status] ?? null
          now = { ...was, status: why ? 'failed' : 'done', why, ended: at, step: null, checks: {} }
        }
        if (now === was) continue
        const agents = next.agents.slice()
        agents[i] = now
        next = { ...next, agents }
      }
      return next
    }
    case 'others': {
      const others = ev.runs.map((r): Agent => {
        const id = `remote:${r.runId}`
        const was = g.others.find(a => a.id === id)
        const remote: Remote = {
          runId: r.runId, folder: r.folder, taskId: null, toolUseId: null, phase: r.phase, exit: r.exit, cost: r.cost, turns: r.turns, files: r.files, linked: false,
          worktree: r.worktree, hasSession: r.hasSession,
        }
        const agent: Agent = {
          id, parent: MAIN, type: `☁ ${r.name ?? 'remote-agent'}`, desc: r.name ?? 'remote run', model: r.model, status: r.status, why: r.why, started: r.started,
          ended: r.ended, steps: r.steps, tokens: 0, step: r.step, toolUseId: null, turn: -1, checks: {}, ctx: null, window: null, cost: null, remote,
        }
        return was && JSON.stringify(was) === JSON.stringify(agent) ? was : agent
      })
      return others.length === g.others.length && others.every((a, i) => a === g.others[i]) ? g : { ...g, others }
    }
    case 'budget': {
      const was = g.budget
      if (was === ev.budget || (was && ev.budget && JSON.stringify(was) === JSON.stringify(ev.budget))) return g
      return { ...g, budget: ev.budget }
    }
    case 'spawnFailed': {
      const a = g.agents.find(x => x.toolUseId === ev.toolUseId)
      if (!a || isFinished(a)) return g
      return patch(a.id, x => ({ ...x, status: 'failed', why: ev.why, ended: at, step: null, checks: {} }))
    }
  }
}

/** The most remote-agent calls the graph keeps; the oldest go. */
export const MAX_LAUNCHES = 50

/** Whether `a` already has every field of `fields`, compared by value. */
function same(a: Agent, fields: Partial<Agent>): boolean {
  return Object.entries(fields).every(([k, v]) => JSON.stringify(a[k as keyof Agent]) === JSON.stringify(v))
}

const reopen = (_a: Agent): Partial<Agent> => ({ status: 'running', why: null, ended: null })

/** Past MAX_AGENTS, drops the oldest finished agents that are no one's parent. */
function cap(g: Graph): Graph {
  if (g.agents.length <= MAX_AGENTS) return g
  const parents = new Set(g.agents.map(a => a.parent))
  const drop = g.agents
    .filter(a => a.id !== MAIN && isFinished(a) && !parents.has(a.id))
    .sort((x, y) => (x.ended ?? 0) - (y.ended ?? 0))
    .slice(0, g.agents.length - MAX_AGENTS)
    .map(a => a.id)
  const gone = new Set(drop)
  return { ...g, agents: g.agents.filter(a => !gone.has(a.id)) }
}

/** Since when the agent waits for a person: its oldest check pending at least WAIT_MS; null when it does not. */
export function waitingSince(a: Agent, now: number): number | null {
  const oldest = Math.min(...Object.values(a.checks))
  return Number.isFinite(oldest) && now - oldest >= WAIT_MS ? oldest : null
}

/** What the agent shows: its own status, or `waiting` while a check is pending for a person. */
export function shownStatus(a: Agent, now: number): Status | 'waiting' {
  return a.status === 'running' && waitingSince(a, now) !== null ? 'waiting' : a.status
}

/** A tool call as one line: the tool and the input field that says what it does, control characters dropped. */
export function summarize(tool: string, input: Record<string, unknown>): string {
  const pick = (k: string) => (typeof input[k] === 'string' ? (input[k] as string) : null)
  let what: string | null
  if (tool === 'Agent') what = [pick('subagent_type'), pick('description')].filter(Boolean).join(' · ')
  else what = pick('command') ?? pick('file_path') ?? pick('pattern') ?? pick('url') ?? pick('path') ?? pick('description') ?? pick('query')
  const line = what ? `${tool} ${what}` : tool
  return printable(line.split('\n')[0] ?? '').slice(0, 120)
}

/** Text from outside with control characters (escapes included) removed, so it can never move the terminal. */
export function printable(s: string): string {
  return s.replace(/[\u0000-\u001f\u007f-\u009f]/g, '')
}

/** A model id as people say it: `claude-opus-5-5` → `opus 5.5`; an id it cannot read, as given. */
export function modelLabel(id: string | null): string {
  if (!id) return ''
  const m = /(opus|sonnet|haiku|fable)[-_ ]?(\d+)(?:[-_.](\d+))?/i.exec(id)
  return m?.[1] && m[2] ? `${m[1].toLowerCase()} ${m[2]}${m[3] ? `.${m[3]}` : ''}` : printable(id).slice(0, 24)
}

/** The plan's dark palette, by the theme key each colour stands in for (haiku's teal is already a hex). */
export const PALETTE: Readonly<Record<string, string>> = {
  claude: '#e0835f',
  suggestion: '#7fa8f2',
  merged: '#c39cf2',
  warning: '#e8b34f',
  success: '#6cc58a',
  error: '#f0727a',
  inactive: '#3c3f49',
  inverseText: '#131418',
  text: '#d8d9df',
}

/** The fill of a selected tab or filter in the plan's palette. */
export const TAB_FILL = '#2a2c34'

/** A colour as drawn: the plan's hex when `fixed`, else the theme key itself, so the person's theme decides. */
export function ink(color: string, fixed: boolean): string
export function ink(color: string | undefined, fixed: boolean): string | undefined
export function ink(color: string | undefined, fixed: boolean): string | undefined {
  return color === undefined || !fixed ? color : (PALETTE[color] ?? color)
}

/** The color of a model's family: Claude's own for opus, the theme's blue for sonnet; teal and violet for haiku, fable. */
export function modelColor(id: string | null): string {
  const fam = /(opus|sonnet|haiku|fable)/i.exec(id ?? '')?.[1]?.toLowerCase()
  switch (fam) {
    case 'opus':
      return 'claude'
    case 'sonnet':
      return 'suggestion'
    case 'haiku':
      return '#5cc9a7'
    case 'fable':
      return 'merged'
    default:
      return 'text'
  }
}

/** Agent `id`: one of this session's, else a run of another session; undefined when neither. */
export const findAgent = (g: Pick<Graph, 'agents' | 'others'>, id: string): Agent | undefined => g.agents.find(a => a.id === id) ?? g.others.find(a => a.id === id)

/**
 * The band, drawn on the status line: this turn's running agents by task up to `BAND_NAMES`, past it only their count; how
 * many wait for the person or failed; the repo's live remote runs, this session's and others'; how many of this
 * turn's agents ended. Null when nothing runs, waits or failed this turn.
 */
export type Band = {
  /** The running agents named, oldest first; empty past `BAND_NAMES`. */
  names: { id: string; name: string; model: string | null }[]
  running: number
  waiting: number
  remote: number
  failed: number
  /** This turn's agents that ended, of `total`. */
  ended: number
  total: number
}

/** The band names its running agents up to this many; past it, it counts them. */
export const BAND_NAMES = 4

export function band(g: Graph, now: number): Band | null {
  const mine = g.agents.filter(a => a.id !== MAIN && (a.status === 'running' || a.turn === g.turn))
  const waiting = mine.filter(a => shownStatus(a, now) === 'waiting').length
  const busy = mine.filter(a => a.status === 'running' && shownStatus(a, now) !== 'waiting')
  const failed = mine.filter(a => a.status === 'failed').length
  const isRun = (a: Agent) => a.remote !== null && a.remote.taskId === null && a.status === 'running'
  const remote = g.agents.filter(isRun).length + g.others.filter(isRun).length
  if (!busy.length && !waiting && !remote && !failed) return null
  const names = busy.length <= BAND_NAMES ? busy.map(a => ({ id: a.id, name: bandName(a.desc || a.type), model: a.model })) : []
  const ended = mine.length - mine.filter(a => a.status === 'running').length
  return { names, running: busy.length, waiting, remote, failed, ended, total: mine.length }
}

/** An agent's task as the band names it: one line, at most 32 columns. */
function bandName(s: string): string {
  const t = printable(s.replace(/\s+/g, ' ').trim())
  return t.length > 32 ? t.slice(0, 31) + '…' : t
}

/** A spinner's frames, one a step. */
export const SPIN = '⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏'

/**
 * The band as a status line script prints it: one line per spinner frame (`SPIN.length` of them), coloured with ANSI
 * truecolor in the plan's palette, so the script picks the line of the second it runs in and the spinners turn; each
 * running agent's spinner starts 3 frames after the one before. Empty when there is no band.
 */
export function bandLines(b: Band | null): string {
  if (b === null) return ''
  const fg = (hex: string, t: string) => {
    const n = parseInt(hex.slice(1), 16)
    return `\x1b[38;2;${n >> 16};${(n >> 8) & 255};${n & 255}m${t}\x1b[0m`
  }
  const c = (key: string) => PALETTE[key] ?? (key.startsWith('#') ? key : PALETTE.text!)
  const dim = (t: string) => `\x1b[2m${t}\x1b[0m`
  const frame = (f: number) => {
    const s = (i: number) => SPIN.charAt((f + i * 3) % SPIN.length)
    const parts = b.names.map((n, i) => fg(c(modelColor(n.model)), `${s(i)} ${n.name}`))
    if (!b.names.length && b.running) parts.push(`\x1b[1m${fg(c('claude'), `${s(0)} ${b.running} running`)}`)
    if (b.waiting) parts.push(fg(c('warning'), `◐ ${b.waiting} needs you`))
    if (b.remote) parts.push(fg(c('suggestion'), `☁ ${b.remote} remote`))
    if (b.failed) parts.push(fg(c('error'), `✗ ${b.failed} failed`))
    const bar = b.total > 1 ? `   ${fg(c(b.failed ? 'error' : 'success'), gauge(b.ended / b.total, 8))}${dim(` ${b.ended}/${b.total}`)}` : ''
    return parts.join(dim('  ·  ')) + bar
  }
  return Array.from({ length: SPIN.length }, (_, f) => frame(f)).join('\n') + '\n'
}

/** `text` without a JSON object: the whole of it when it is one, else each line that is one. */
export function withoutJson(text: string): string {
  const isObject = (t: string) => {
    try {
      const v: unknown = JSON.parse(t.trim())
      return v !== null && typeof v === 'object' && !Array.isArray(v)
    } catch {
      return false
    }
  }
  if (isObject(text)) return ''
  return text
    .split('\n')
    .filter(l => !isObject(l))
    .join('\n')
}
