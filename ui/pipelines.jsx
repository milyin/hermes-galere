import React, { useEffect, useRef, useState } from 'react'
import {
  Button,
  Check,
  Doc,
  Heading,
  Input,
  Panel,
  Problem,
  Sheet,
  Tag,
  copy,
  title,
  useApp,
  useDismiss,
} from './common'

export const inputOf = (pipe) => pipe?.input || 'task'
export const definition = (row, cfg) =>
  row.snapshot?.pipelines?.[row.snapshot.active] || (!row.snapshot && cfg.pipelines[row.pipeline])
export const currentNode = (row, cfg) => {
  const p = definition(row, cfg)
  return p?.states[row.node || p.entry]
}
export const isGoal = (row) =>
  row?.snapshot?.tracking || inputOf(row?.snapshot?.pipelines?.[row.snapshot.active]) === 'objective'
export const isReport = (row) =>
  !!row?.snapshot?.report_worker || inputOf(row?.snapshot?.pipelines?.[row.snapshot.active]) === 'report'

const rekey = (map, original, name) =>
  Object.fromEntries(Object.entries(map).map(([k, v]) => [k === original ? name : k, v]))
export function refactorWorker(cfg, old, name, agent, keep) {
  if (!keep) cfg.workers = rekey(cfg.workers, old, name)
  cfg.workers[name] = agent
  for (const pipe of Object.values(cfg.pipelines)) {
    for (const node of Object.values(pipe.states)) if (node.worker === old) node.worker = name
  }
  for (const job of Object.values(cfg.schedules)) if (job.agent === old) job.agent = name
  for (const repo of [...cfg.repositories, cfg.backup].filter(Boolean)) {
    if (!Object.hasOwn(repo.identities, old)) continue
    if (keep) repo.identities[name] = repo.identities[old]
    else repo.identities = rekey(repo.identities, old, name)
  }
}
const routeName = (r) =>
  r.to
    ? 'to.' + r.to
    : r.pipeline
      ? 'pipeline.' + r.pipeline
      : r.complete
        ? 'complete'
        : r.wait
          ? 'wait.' + r.wait
          : ''
const where = (r, id) =>
  r.to ||
  (r.pipeline
    ? 'Pipeline ' + r.pipeline
    : r.complete
      ? 'Complete'
      : r.wait === 'resolution'
        ? 'Wait for resolution, then retry ' + id
        : r.wait === 'event'
          ? 'Wait for a change'
          : 'Choose destination')
const requirements = (node, key, signals, catalog) => {
  if (!node.worker) return []
  const route = node.on[key]
  return [
    ...new Set([
      ...(signals[key]?.require || []),
      ...(route.require || []),
      ...(catalog.required[node.assignment]?.[key] || []),
      ...(route.wait === 'resolution' ? ['reason'] : []),
      ...(catalog.external[node.assignment]?.[key] || []).map((k) => k + ' on GitHub'),
    ]),
  ]
}
const uses = (cfg, name) => [
  ...(cfg.default_pipeline === name ? ['Default pipeline'] : []),
  ...(cfg.umbrella_pipeline === name ? ['Umbrella label'] : []),
  ...Object.entries(cfg.routes)
    .filter(([, v]) => v === name)
    .map(([k]) => 'Label ' + k),
  ...Object.entries(cfg.pipelines).flatMap(([other, p]) =>
    other === name
      ? []
      : Object.entries(p.states).flatMap(([id, n]) =>
          Object.entries(n.on)
            .filter(([, r]) => r.pipeline === name)
            .map(([k]) => 'From ' + other + ' / ' + id + ' · ' + k),
        ),
  ),
]
const bySignal = (cfg, key) =>
  Object.entries(cfg.pipelines).flatMap(([name, p]) =>
    Object.entries(p.states)
      .filter(([, n]) => n.worker && Object.hasOwn(n.on, key))
      .map(([id]) => name + ' / ' + id),
  )

// Walk the first route down the diagram before showing branches. Presentation
// order never selects the next step. Cycles and transfers stay explicit.
function order(pipe) {
  const seen = new Set()
  const visit = (id) => {
    if (seen.has(id) || !Object.hasOwn(pipe.states, id)) return
    seen.add(id)
    for (const r of Object.values(pipe.states[id].on)) if (r.to) visit(r.to)
  }
  visit(pipe.entry)
  Object.keys(pipe.states).forEach(visit)
  return [...seen]
}
export function stepTitle(node, catalog) {
  if (!node) return 'Unavailable step'
  return (
    node.worker || catalog.checks[node.operation || node.wait]?.title || title(node.operation || node.wait)
  )
}

export function Diagram({ pipe, signals, active, past = [], edit, name }) {
  const {
    state: { catalog },
  } = useApp()
  const sequence = order(pipe)
  return (
    <ol className="gl-map" aria-label={name + ' steps'}>
      {sequence.map((id, i) => {
        const s = pipe.states[id]
        const done = past.filter((e) => e.step === id)
        const now = active === id
        const info = catalog.checks[s.wait || s.operation]
        const heading = (
          <>
            <b>{stepTitle(s, catalog)}</b> <code>{id}</code>
          </>
        )
        return (
          <li
            key={id}
            className={
              (now ? 'current' : done.length ? 'visited' : '') +
              (s.worker ? ' worker' : s.wait ? ' decision' : ' check')
            }
            aria-current={now ? 'step' : undefined}
          >
            <div className="gl-map-node">
              <div className="gl-map-id">
                {edit ? (
                  <Button
                    tone="ghost"
                    aria-label={'Edit ' + stepTitle(s, catalog) + ' ' + id + ' in ' + name}
                    onClick={() => edit(id)}
                  >
                    {heading}
                  </Button>
                ) : (
                  <span>{heading}</span>
                )}
                {now && <Tag tone="good">Current</Tag>}
              </div>
              <small>
                {!i && 'Start · '}
                {s.worker
                  ? catalog.assignments[s.assignment || 'task']
                  : s.wait
                    ? 'Wait for a decision'
                    : 'Automatic check'}
                {s.stackable && ' · Stacking allowed'}
                {s.requires_closed && ' · Needs closed prerequisites'}
              </small>
              {(info || s.prompt) && (
                <details>
                  <summary>{info ? 'Inputs and identity' : 'Instructions'}</summary>
                  {info && (
                    <p>
                      {info.inputs} <b>{info.actor}</b>
                    </p>
                  )}
                  {s.prompt && <p className="gl-map-copy">{s.prompt}</p>}
                </details>
              )}
            </div>
            <div className="gl-map-links">
              {Object.entries(s.on).map(([signal, r]) => {
                const fields = requirements(s, signal, signals, catalog)
                const loop = r.to && sequence.indexOf(r.to) <= i
                const used = done.some((x) => x.result === signal)
                return (
                  <div
                    key={signal}
                    className={'gl-transition' + (r.pipeline ? ' transfer' : '') + (used ? ' taken' : '')}
                  >
                    <div>
                      <code>{signal}</code>
                      <span aria-hidden="true">{loop ? '↩' : '→'}</span>
                      <b>{where(r, id)}</b>
                    </div>
                    {!!fields.length && <small>Needs {fields.join(', ')}</small>}
                  </div>
                )
              })}
            </div>
          </li>
        )
      })}
    </ol>
  )
}

function Requirements({ value = [], update, label = 'Required fields', note }) {
  return (
    <Input
      label={label}
      note={note || 'Use reason or named links such as links.report. Separate fields with commas.'}
      placeholder="links.delivery, reason"
      value={value.join(',')}
      onChange={(v) => update(v ? v.split(',') : [])}
      onBlur={() => {
        const clean = value.map((v) => v.trim()).filter(Boolean)
        if (clean.join(',') !== value.join(',')) update(clean)
      }}
    />
  )
}

function ResultEditor({ cfg, revision, draft, close, validName, nameHelp }) {
  const {
    act,
    ask,
    state: { catalog },
    focusInvalid,
  } = useApp()
  const [name, rename] = useState(draft)
  const [value, set] = useState(cfg.signals[draft] || { description: '' })
  const [error, warn] = useState()
  const dismiss = useDismiss(
    name !== draft || JSON.stringify(value) !== JSON.stringify(cfg.signals[draft] || { description: '' }),
    close,
  )
  const refs = draft ? bySignal(cfg, draft) : []
  const builtIn = Object.hasOwn(catalog.signals, draft)
  const minimum = catalog.signals[draft]?.require || []
  const commit = (remove = false) => {
    const key = name.trim()
    if (
      !remove &&
      (!validName(key) || (key !== draft && Object.hasOwn(cfg.signals, key)) || !value.description.trim())
    ) {
      warn(
        !validName(key)
          ? nameHelp
          : key !== draft && Object.hasOwn(cfg.signals, key)
            ? 'Choose an unused result name.'
            : 'Explain when the Worker should return this result.',
      )
      focusInvalid()
      return
    }
    const next = copy(cfg)
    if (remove) delete next.signals[draft]
    else {
      if (draft && key !== draft) {
        next.signals = rekey(next.signals, draft, key)
        for (const p of Object.values(next.pipelines))
          for (const s of Object.values(p.states)) if (s.worker) s.on = rekey(s.on, draft, key)
      }
      next.signals[key] = value
    }
    act('configure', { config: next, revision }, close, (e) => {
      if (!e.fields?.config) return false
      warn(e.fields.config)
      focusInvalid()
      return true
    })
  }
  return (
    <Sheet
      name={draft ? 'Edit result' : 'New result'}
      close={dismiss}
      footer={
        <>
          {!!draft && !builtIn && (
            <Button
              tone="dangerText"
              disabled={!!refs.length}
              onClick={() =>
                ask('Delete ' + draft, 'Remove this unused result from the project.', () => commit(true))
              }
            >
              Delete
            </Button>
          )}
          <span className="gl-spacer" />
          <Button onClick={dismiss}>Cancel</Button>
          <Button tone="primary" onClick={() => commit()}>
            Save result
          </Button>
        </>
      }
    >
      <p>
        Define what a Worker can report. Add the result to a Worker step and choose its destination in the
        pipeline editor. <Doc topic="results">Using results</Doc>
      </p>
      <Input
        label="Result name"
        note={builtIn ? 'Built-in result. Its meaning is shared by the supplied steps.' : nameHelp}
        disabled={builtIn}
        value={name}
        onChange={(v) => {
          rename(v)
          warn()
        }}
        placeholder="needs_benchmark"
        error={error && value.description.trim() ? error : undefined}
      />
      <Input
        label="When to return it"
        rows={3}
        value={value.description}
        maxLength={1000}
        error={error && !value.description.trim() ? error : undefined}
        onChange={(v) => {
          set({ ...value, description: v })
          warn()
        }}
        note="These instructions appear in the Worker’s prompt."
      />
      {minimum.length > 0 && (
        <p>
          Always required · <code>{minimum.join(', ')}</code>
        </p>
      )}
      <Requirements
        label={minimum.length ? 'Additional required fields' : 'Required fields'}
        value={(value.require || []).filter((field) => !minimum.includes(field))}
        update={(require) => set({ ...value, require: [...minimum, ...require] })}
      />
      {refs.length > 0 && <p>Used in {refs.join(', ')}. Changes apply to new work and restarts.</p>}
      {builtIn && (
        <Button onClick={() => set(copy(catalog.signals[draft]))}>Restore built-in definition</Button>
      )}
    </Sheet>
  )
}

function TestReply({ config, pipeline, step, showError }) {
  const { read } = useApp()
  const [test, set] = useState()
  const [error, warn] = useState('')
  const [busy, working] = useState(false)
  const payload = JSON.stringify({ config, pipeline, state: step })
  const make = (meta, signal) => {
    const body = { request: 'preview', status: signal, links: { ...meta.links } }
    for (const field of meta.contract[signal].require) {
      if (field === 'reason') body.reason = 'Example explanation'
      else if (field.startsWith('links.')) {
        const name = field.slice(6)
        body.links[name] ??= 'work:' + name
      }
    }
    return { meta, signal, body: JSON.stringify(body, null, 2) }
  }
  const sample = async () => {
    working(true)
    warn('')
    try {
      const data = await read('preview', JSON.parse(payload))
      set(make(data, Object.keys(data.contract)[0]))
    } catch (e) {
      if (!showError(e)) warn(e.message)
    } finally {
      working(false)
    }
  }
  const validate = async () => {
    working(true)
    warn('')
    try {
      const result = await read('preview', { ...JSON.parse(payload), reply: test.body })
      if (result.error) warn(result.error)
      set({ ...test, destination: result.destination })
    } catch (e) {
      if (!showError(e)) warn(e.message)
    } finally {
      working(false)
    }
  }
  useEffect(() => {
    set()
    warn('')
  }, [payload])
  return (
    <section className="gl-test gl-stack">
      <div className="gl-row">
        <Button icon="play" disabled={busy} onClick={sample}>
          {test ? 'Reset sample' : 'Test reply'}
        </Button>
        <small>
          Try the unsaved rules. No Worker or GitHub request runs. <Doc topic="preview">What this tests</Doc>
        </small>
      </div>
      {busy && <p role="status">Checking the draft…</p>}
      {test && (
        <>
          <Input
            label="Sample result"
            options={Object.keys(test.meta.contract)}
            value={test.signal}
            onChange={(signal) => {
              warn('')
              set(make(test.meta, signal))
            }}
          />
          <Input
            label="Sample JSON reply"
            value={test.body}
            rows={8}
            spellCheck={false}
            onChange={(body) => {
              warn('')
              set({ ...test, body, destination: null })
            }}
            note="Use preview as the request ID. Keep the sample task link. Try removing a required field."
          />
          <div className="gl-row">
            <Button tone="primary" onClick={validate} disabled={busy}>
              Check reply
            </Button>
            {test.destination && !error && (
              <span role="status">
                <b>Valid reply</b> → {where(test.destination, step)}
              </span>
            )}
          </div>
          <details>
            <summary>JSON Schema for this step</summary>
            <pre>{JSON.stringify(test.meta.schema, null, 2)}</pre>
          </details>
        </>
      )}
      {error && <Problem>{error}</Problem>}
    </section>
  )
}

function nextConfig(cfg, original, name, pipe) {
  const clone = copy(cfg)
  if (original && name !== original) {
    clone.pipelines = rekey(clone.pipelines, original, name)
    if (clone.default_pipeline === original) clone.default_pipeline = name
    if (clone.umbrella_pipeline === original) clone.umbrella_pipeline = name
    for (const [k, v] of Object.entries(clone.routes)) if (v === original) clone.routes[k] = name
  }
  clone.pipelines[name] = copy(pipe)
  if (original && name !== original)
    for (const p of Object.values(clone.pipelines)) {
      for (const node of Object.values(p.states))
        for (const r of Object.values(node.on)) if (r.pipeline === original) r.pipeline = name
    }
  return clone
}

function chosen(value) {
  if (value === 'complete') return { complete: true }
  const [kind, key] = value.split('.')
  return value ? { [kind]: key } : {}
}

function RoutesForStep({ cfg, pipe, node, change, step, catalog }) {
  const resultNames = Object.keys(cfg.signals).filter((k) => !Object.hasOwn(node.on, k))
  const [pick, choose] = useState()
  const selected = resultNames.includes(pick) ? pick : resultNames[0]
  const set = (key, route) => change({ ...node, on: { ...node.on, [key]: route } })
  const drop = (key) => {
    const on = { ...node.on }
    delete on[key]
    change({ ...node, on })
  }
  const options = Object.keys(pipe.states).map((id) => [
    'to.' + id,
    'Step · ' + id + (step === id ? ' (repeat)' : ''),
  ])
  const pipelines = Object.entries(cfg.pipelines)
    .filter(
      ([, p]) =>
        inputOf(p) === inputOf(pipe) || (inputOf(pipe) === 'task' && inputOf(p) === 'report' && node.worker),
    )
    .map(([k]) => ['pipeline.' + k, 'Transfer · ' + k])
  return (
    <div className="gl-stack">
      <div>
        <h3>Results and destinations</h3>
        <p>
          Each result takes exactly one route. A transfer keeps the same card and sessions.{' '}
          <Doc topic="results">Routing results</Doc>
        </p>
      </div>
      {Object.entries(node.on).map(([k, route]) => {
        const end = node.operation === 'close' && k === 'closed'
        const pending = node.operation && k === 'pending'
        const required = requirements(
          { ...node, on: { [k]: { ...route, require: [] } } },
          k,
          cfg.signals,
          catalog,
        )
        const destinations = end
          ? [['complete', 'Complete card']]
          : pending
            ? [['wait.event', 'Wait for a change']]
            : [
                ['', 'Choose a destination'],
                ...options,
                ...pipelines,
                ...(node.worker ? [['wait.resolution', 'Wait for resolution and retry']] : []),
              ]
        return (
          <div key={k} className="gl-edit-route">
            <div className="gl-row">
              <code>{k}</code>
              {node.worker && <small className="gl-grow">{cfg.signals[k].description}</small>}
              {node.worker && k !== 'blocked' && (
                <Button tone="ghost" aria-label={'Remove result ' + k} onClick={() => drop(k)}>
                  Remove
                </Button>
              )}
            </div>
            <div className="gl-form">
              <Input
                label={'Destination for ' + k}
                value={routeName(route)}
                disabled={!!end || !!pending}
                options={destinations}
                onChange={(v) =>
                  set(k, { ...chosen(v), ...(route.require?.length ? { require: route.require } : {}) })
                }
              />
              {node.worker && (
                <Requirements
                  label={'Extra fields for ' + k}
                  value={route.require}
                  note={
                    required.length
                      ? 'Already required · ' + required.join(', ')
                      : 'Optional · reason or links.name'
                  }
                  update={(require) => set(k, { ...route, require })}
                />
              )}
            </div>
          </div>
        )
      })}
      {node.worker && resultNames.length > 0 && (
        <div className="gl-row gl-filters">
          <Input label="Available result" options={resultNames} value={selected} onChange={choose} />
          <Button icon="plus" onClick={() => set(selected, {})}>
            Add result
          </Button>
        </div>
      )}
    </div>
  )
}

function PipelineEdit({ draft, close, validName, nameHelp }) {
  const {
    project,
    state: { catalog },
    act,
    ask,
    focusInvalid,
  } = useApp()
  const { cfg, revision, original, base } = draft
  const [name, rename] = useState(original)
  const [pipe, update] = useState(cfg.pipelines[base])
  const [step, select] = useState(draft.step || pipe.entry)
  const [key, setKey] = useState(step)
  const [insert, pick] = useState('')
  const [error, warn] = useState('')
  const [editing, setEditing] = useState(false)
  const controls = useRef()
  const node = pipe.states[step]
  const kind = node.worker ? 'worker' : node.operation ? 'operation' : 'wait'
  const contract = catalog.checks[node.operation || node.wait]
  const actions = Object.entries(catalog.assignments).filter(
    ([a]) => !catalog.kinds[a] || catalog.kinds[a] === inputOf(pipe),
  )
  const compatible = (category) =>
    Object.entries(catalog[category])
      .filter(([a]) => !catalog.kinds[a] || catalog.kinds[a] === inputOf(pipe))
      .map(([a]) => [a, catalog.checks[a].title])
  const workers = (assignment) =>
    Object.keys(cfg.workers).filter((n) => (cfg.workers[n].role === 'Merger') === (assignment === 'merge'))
  const refs = original ? uses(cfg, original) : []
  const inbound = Object.entries(pipe.states).flatMap(([s, n]) =>
    Object.entries(n.on)
      .filter(([, r]) => r.to === step && s !== step)
      .map(([k]) => s + ' · ' + k),
  )
  const choices = Object.entries(node.on)
    .filter(([, r]) => r.to)
    .map(([k, r]) => [k, k + ' → ' + r.to])
  const split = choices.some(([k]) => k === insert) ? insert : choices[0]?.[0]
  const outdated = project.revision !== revision
  const validKey = validName(key) && (step === key || !Object.hasOwn(pipe.states, key))
  const changed =
    original !== name || key !== step || JSON.stringify(cfg.pipelines[base]) !== JSON.stringify(pipe)
  const dismiss = useDismiss(changed, close)
  const show = (id, focus = false) => {
    warn('')
    pick('')
    setKey(id)
    select(id)
    if (focus) requestAnimationFrame(() => controls.current?.scrollIntoView({ block: 'start' }))
  }
  const setNode = (value) => {
    warn('')
    update({ ...pipe, states: { ...pipe.states, [step]: value } })
  }
  const changeKey = (value) => {
    setKey(value)
    if (!validName(value) || Object.hasOwn(pipe.states, value)) return
    const states = rekey(copy(pipe.states), step, value)
    for (const n of Object.values(states))
      for (const r of Object.values(n.on)) if (r.to === step) r.to = value
    update({ ...pipe, entry: pipe.entry === step ? value : pipe.entry, states })
    select(value)
  }
  const insertStep = () => {
    let id = 'step'
    for (let i = 2; Object.hasOwn(pipe.states, id); i++) id = 'step' + i
    const states = copy(pipe.states)
    const target = split ? node.on[split].to : step
    const next = {
      worker: workers('task').find((k) => cfg.workers[k].role === 'Custom') || workers('task')[0],
      assignment: 'task',
      on: { ready: { to: target }, blocked: { wait: 'resolution' } },
    }
    if (split) states[step].on[split].to = id
    states[id] = next
    update({ ...pipe, states, entry: !split && step === pipe.entry ? id : pipe.entry })
    show(id, true)
  }
  const drop = () => {
    const states = copy(pipe.states)
    delete states[step]
    update({ ...pipe, states })
    show(pipe.entry, true)
  }
  const choose = (type, action) => {
    let next
    if (type === 'worker') {
      const worker = workers(action).includes(node.worker) ? node.worker : workers(action)[0]
      if (!worker) {
        warn('Add a compatible Worker in Team before assigning this step.')
        return
      }
      next = {
        worker,
        assignment: action,
        on: node.worker ? node.on : { ready: {}, blocked: { wait: 'resolution' } },
        prompt: node.prompt || '',
      }
      if (action === 'merge') next.requires_closed = true
    } else {
      const outcomes = (type === 'operation' ? catalog.operations : catalog.waits)[action]
      const on = Object.fromEntries(
        outcomes.map((k) => [
          k,
          k === 'pending'
            ? { wait: 'event' }
            : k === 'closed'
              ? { complete: true }
              : node.on[k]?.to
                ? { to: node.on[k].to }
                : {},
        ]),
      )
      next = { [type]: action, on }
    }
    if (node.stackable) next.stackable = true
    if (node.requires_closed && node.assignment !== 'merge') next.requires_closed = true
    setNode(next)
  }
  const showError = (e) => {
    const message = e.fields?.config || e.message
    const match = message?.match(/^([\w-]+) \/ ([\w-]+)/)
    if (!match || match[1] !== name.trim() || !Object.hasOwn(pipe.states, match[2])) return false
    setEditing(false)
    show(match[2], true)
    warn(message)
    return true
  }
  const save = (remove = false) => {
    const target = name.trim()
    if (
      !remove &&
      (!validName(target) || (original !== target && Object.hasOwn(cfg.pipelines, target)) || !validKey)
    ) {
      warn(
        !validName(target)
          ? nameHelp
          : !validKey
            ? 'Give this step a unique name.'
            : 'This pipeline already exists.',
      )
      focusInvalid()
      return
    }
    const value = remove ? copy(cfg) : nextConfig(cfg, original, target, pipe)
    if (remove) delete value.pipelines[original]
    const rename_pipeline =
      original && !remove && target !== original ? { from: original, to: target } : undefined
    act('configure', { config: value, revision, rename_pipeline }, close, showError)
  }
  const validDraft =
    validName(name.trim()) && (name.trim() === original || !Object.hasOwn(cfg.pipelines, name.trim()))
  const testName = validDraft ? name.trim() : original || base
  const testConfig = nextConfig(cfg, original, testName, pipe)
  return (
    <Sheet
      name={original ? 'Edit pipeline ' + original : 'New pipeline'}
      close={dismiss}
      wide
      footer={
        <>
          {!!original && (
            <Button
              tone="dangerText"
              disabled={refs.length > 0 || outdated}
              onClick={() =>
                ask(
                  'Delete ' + original,
                  'Started cards keep the captured graph. Select a different pipeline before restarting affected cards.',
                  () => save(true),
                )
              }
            >
              Delete
            </Button>
          )}
          <span className="gl-spacer" />
          <Button onClick={dismiss}>Cancel</Button>
          <Button tone="primary" disabled={outdated} onClick={() => save()}>
            Save changes
          </Button>
        </>
      }
    >
      {outdated && (
        <Problem>
          Settings changed while you were editing. Keep a copy of your edits and reopen this pipeline.
        </Problem>
      )}
      {refs.length > 0 && <p>In use · {refs.join(' · ')}</p>}
      <div className="gl-form">
        <Input
          label="Name"
          value={name}
          onChange={(v) => {
            warn('')
            rename(v)
          }}
          error={error && !validDraft ? error : undefined}
          note={
            original
              ? 'Renaming updates intake, handoffs and future restarts. Running cards keep the captured name and steps.'
              : nameHelp
          }
        />
        <Input
          label="Entry step"
          value={pipe.entry}
          options={Object.keys(pipe.states)}
          note={catalog.inputs[inputOf(pipe)]}
          onChange={(entry) => update({ ...pipe, entry })}
        />
      </div>
      {!original && (
        <p>
          Starting with a copy of <b>{base}</b>. To start from another pipeline, use its Copy button. Set a
          routing rule or a handoff after saving.
        </p>
      )}
      <p>
        Started cards keep their <Doc topic="snapshot">captured steps</Doc>. Route each result below. To edit
        a different step, select it or use the diagram.
      </p>
      <details className="gl-graph-details" open={editing} onToggle={(e) => setEditing(e.currentTarget.open)}>
        <summary>View draft routes · {Object.keys(pipe.states).length} steps</summary>
        <Diagram
          pipe={pipe}
          signals={cfg.signals}
          active={step}
          edit={(id) => {
            setEditing(false)
            show(id, true)
          }}
          name={testName}
        />
      </details>
      <div className="gl-edit-picker" ref={controls}>
        {error && validDraft && <Problem>{error}</Problem>}
        <Input
          label="Step to edit"
          value={step}
          options={order(pipe).map((id) => [id, id + ' · ' + stepTitle(pipe.states[id], catalog)])}
          onChange={(id) => show(id)}
        />
        <div className="gl-row gl-filters">
          {choices.length > 0 && (
            <Input label="Insert after result" options={choices} value={split} onChange={pick} />
          )}
          <Button icon="plus" onClick={insertStep} disabled={Object.keys(pipe.states).length >= 64}>
            Add step
          </Button>
        </div>
        <small>
          {split
            ? 'Adding a step redirects ' + split + ' through the new step.'
            : step === pipe.entry
              ? 'Adding a step creates a new entry before this one.'
              : 'Add a step, then route a result to it.'}
        </small>
      </div>
      <div className="gl-form">
        <Input
          label="Step name"
          value={key}
          onChange={changeKey}
          error={!validKey ? 'Use an unused step name. ' + nameHelp : undefined}
        />
        <Input
          label="Step type"
          options={[
            ['worker', 'Worker assignment'],
            ['wait', 'Wait for a decision'],
            ['operation', 'Built-in operation'],
          ]}
          value={kind}
          onChange={(type) =>
            choose(
              type,
              type === 'worker' ? 'task' : compatible(type === 'operation' ? 'operations' : 'waits')[0][0],
            )
          }
        />
      </div>
      {inbound.length > 0 && <p>Reached from {inbound.join(', ')}</p>}
      {node.worker ? (
        <>
          <div className="gl-form">
            <Input
              label="Assignment"
              value={node.assignment || 'task'}
              options={actions}
              onChange={(assignment) => choose('worker', assignment)}
            />
            <Input
              label="Worker"
              options={workers(node.assignment)}
              value={node.worker}
              onChange={(worker) => setNode({ ...node, worker })}
            />
          </div>
          <Input
            label="Step instructions"
            value={node.prompt}
            rows={3}
            maxLength={32000}
            onChange={(prompt) => setNode({ ...node, prompt })}
            note="Use these instructions to give the same Worker a different job here. Edit the shared model and prompt in Team."
          />
        </>
      ) : (
        <>
          <Input
            label={node.wait ? 'Decision' : 'Operation'}
            options={compatible(node.wait ? 'waits' : 'operations')}
            value={node.wait || node.operation}
            onChange={(v) => choose(kind, v)}
          />
          <div className="gl-advice">
            <b>{contract.actor}</b>
            <p>{contract.inputs}</p>
          </div>
        </>
      )}
      <RoutesForStep cfg={cfg} pipe={pipe} node={node} change={setNode} step={step} catalog={catalog} />
      {node.worker && <TestReply config={testConfig} pipeline={testName} step={step} showError={showError} />}
      <div className="gl-stack">
        <h3>Dependencies</h3>
        <Check checked={node.stackable} onChange={(stackable) => setNode({ ...node, stackable })}>
          Allow dependent cards to stack on work at this step
        </Check>
        <Check
          checked={
            !!node.requires_closed ||
            ['prerequisites', 'verify_delivery', 'verify_objective', 'close'].includes(node.operation)
          }
          disabled={
            node.assignment === 'merge' ||
            ['prerequisites', 'verify_delivery', 'verify_objective', 'close'].includes(node.operation)
          }
          onChange={(requires_closed) => setNode({ ...node, requires_closed })}
        >
          Wait for all prerequisites to close before proceeding
        </Check>
        <p>
          Individual <Doc topic="priority">dependencies</Doc> can still require closure. Waiting uses no
          Worker slot.
        </p>
      </div>
      <div className="gl-row">
        <Button
          tone="dangerText"
          disabled={!!inbound.length || pipe.entry === step}
          onClick={() =>
            ask('Remove ' + step, 'Remove this step and all its outgoing results from the draft.', drop)
          }
        >
          Remove step
        </Button>
        <small className="gl-grow">
          {pipe.entry === step
            ? 'Select another entry before removing this step.'
            : inbound.length
              ? 'Redirect incoming results first.'
              : 'This step has no incoming results.'}
        </small>
      </div>
    </Sheet>
  )
}

export function PipelineList({ model, validName, nameHelp }) {
  const {
    project,
    state: { catalog },
  } = useApp()
  const cfg = model.cfg
  const [draft, set] = useState()
  const [results, toggle] = useState(false)
  const index = useRef()
  const jump = (value) => {
    const panels = index.current.parentElement.querySelectorAll(':scope > .gl-panel')
    const target = panels[value + (results ? 1 : 0)]
    if (target) {
      target.tabIndex = -1
      target.focus({ preventScroll: true })
      target.scrollIntoView({ block: 'start' })
    }
  }
  const close = () => set()
  const edit = (base, step, clone = false) =>
    set({ cfg, revision: project.revision, base, original: clone ? '' : base, step })
  const result = (id) => set({ cfg, revision: project.revision, result: id })
  const properties = { validName, nameHelp, close }
  return (
    <>
      <Heading
        name="Pipelines"
        note={
          <>
            A <Doc topic="pipeline">pipeline</Doc> routes each card by the results it receives. Select a step
            to edit its rules or test a reply.
          </>
        }
      >
        <Button aria-expanded={results} onClick={() => toggle(!results)}>
          Results
        </Button>
        <Button icon="plus" tone="primary" onClick={() => edit(cfg.default_pipeline, null, true)}>
          New pipeline
        </Button>
      </Heading>
      <div ref={index} className="gl-row gl-route-index" role="group" aria-label="Go to pipeline">
        <small>Jump to</small>
        {Object.keys(cfg.pipelines).map((name, i) => (
          <Button key={name} tone="small" onClick={() => jump(i)}>
            {name}
          </Button>
        ))}
        <Button tone="ghost" onClick={() => jump(Object.keys(cfg.pipelines).length)}>
          Issue routing
        </Button>
      </div>
      {results && (
        <Panel
          name="Results"
          action={
            <Button icon="plus" onClick={() => result('')}>
              New result
            </Button>
          }
          sub={
            <>
              Pick which <Doc topic="results">results</Doc> a Worker can return at each step. These
              definitions are shared across this project.
            </>
          }
        >
          {Object.entries(cfg.signals).map(([k, v]) => (
            <div key={k} className="gl-line">
              <div className="gl-grow">
                <h4>
                  <code>{k}</code>
                </h4>
                <p>{v.description}</p>
                <small>
                  {v.require?.length ? 'Needs ' + v.require.join(', ') + ' · ' : ''}
                  {bySignal(cfg, k).length} steps
                </small>
              </div>
              <Button tone="small" aria-label={'Edit result ' + k} onClick={() => result(k)}>
                Edit
              </Button>
            </div>
          ))}
        </Panel>
      )}
      {Object.entries(cfg.pipelines).map(([name, pipe]) => {
        const refs = uses(cfg, name)
        return (
          <Panel
            key={name}
            name={name}
            sub={
              <>
                {catalog.inputs[inputOf(pipe)]} · {refs.join(' · ') || 'No incoming rule yet'}
              </>
            }
            action={
              <div className="gl-row">
                <Button
                  tone="small"
                  aria-label={'Copy pipeline ' + name}
                  onClick={() => edit(name, null, true)}
                >
                  Copy
                </Button>
                <Button tone="small" aria-label={'Edit pipeline ' + name} onClick={() => edit(name)}>
                  Edit
                </Button>
              </div>
            }
          >
            <Diagram name={name} signals={cfg.signals} pipe={pipe} edit={(id) => edit(name, id)} />
          </Panel>
        )
      })}
      {draft &&
        (draft.result !== undefined ? (
          <ResultEditor {...properties} draft={draft.result} cfg={draft.cfg} revision={draft.revision} />
        ) : (
          <PipelineEdit {...properties} draft={draft} />
        ))}
    </>
  )
}
