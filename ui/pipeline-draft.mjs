// Names shown on the canvas are editable. Keep references keyed by their
// original IDs while typing, even when a name is blank or temporarily duplicated.
// Only compile these IDs to the project schema for a preview or a save.
export const inputOf = (pipe) => pipe?.input || 'task'
export const routeName = (r) =>
  r.to
    ? 'to.' + r.to
    : r.pipeline
      ? 'pipeline.' + r.pipeline
      : r.complete
        ? 'complete'
        : r.wait
          ? 'wait.' + r.wait
          : ''
// Preserve the visible order when an edge changes. Only the entry is
// special. The same order appears on a card with the captured graph.
export const sequenceOf = (p) => [p.entry, ...Object.keys(p.states).filter((k) => k !== p.entry)]
const assigned = (rules, key) => (rules && Object.hasOwn(rules, key) ? rules[key] : [])
const trimmed = (list) => list.map((v) => v.trim()).filter(Boolean)
export const requirements = (node, key, signals, catalog) => {
  if (!node.worker) return []
  const route = node.on[key]
  return [
    ...new Set([
      ...trimmed(signals[key]?.require || []),
      ...trimmed(route.require || []),
      ...assigned(catalog.required[node.assignment], key),
      ...(route.wait === 'resolution' ? ['reason'] : []),
      ...assigned(catalog.external[node.assignment], key).map((k) => k + ' on GitHub'),
    ]),
  ]
}
export function chosen(value) {
  if (value === 'complete') return { complete: true }
  const dot = value.indexOf('.')
  return dot >= 0 ? { [value.slice(0, dot)]: value.slice(dot + 1) } : {}
}

const entries = Object.entries
const named = (map, extend = () => ({})) =>
  Object.fromEntries(entries(map).map(([id, value]) => [id, { ...value, name: id, ...extend(value) }]))

export function draftFor(cfg) {
  return {
    pipelines: named(structuredClone(cfg.pipelines), (pipe) => ({ states: named(pipe.states) })),
    signals: named(structuredClone(cfg.signals)),
    rules: entries(cfg.routes),
    default_pipeline: cfg.default_pipeline,
    umbrella_pipeline: cfg.umbrella_pipeline,
  }
}

// A revision may include a schedule change, new Worker instructions or a Git
// sync. Save onto that revision only if the graph and its Worker bindings match.
export function compatibleRevision(base, latest, before, after) {
  const roles = (cfg) => entries(cfg.workers).map(([id, worker]) => [id, worker.role])
  return (
    JSON.stringify(base) === JSON.stringify(latest) &&
    JSON.stringify(roles(before)) === JSON.stringify(roles(after))
  )
}

export const display = (row) => row.name.trim() || 'Unnamed'
export const bySignal = (draft, key) =>
  Object.values(draft.pipelines).flatMap((p) =>
    Object.values(p.states)
      .filter((n) => n.worker && Object.hasOwn(n.on, key))
      .map((n) => display(p) + ' / ' + display(n)),
  )
export const incoming = (pipe, step) =>
  entries(pipe.states).flatMap(([s, n]) =>
    entries(n.on)
      .filter(([, r]) => r.to === step && s !== step)
      .map(([k]) => ({ step: s, result: k })),
  )
export const uses = (d, key) => [
  ...(d.default_pipeline === key ? ['Default pipeline'] : []),
  ...(d.umbrella_pipeline === key ? ['Umbrella label'] : []),
  ...d.rules.filter(([, v]) => v === key).map(([label]) => 'Label ' + (label || '…')),
  ...entries(d.pipelines).flatMap(([other, p]) =>
    other === key
      ? []
      : Object.values(p.states).flatMap((n) =>
          entries(n.on)
            .filter(([, r]) => r.pipeline === key)
            .map(
              ([k]) =>
                'From ' + display(p) + ' / ' + display(n) + ' · ' + (n.worker ? display(d.signals[k]) : k),
            ),
        ),
  ),
]

export function fresh(map, base, reserved = {}) {
  // A copy may be made while the original label is still being typed.
  // Never turn punctuation in that label into part of a reference.
  const prefix =
    base
      .replace(/[^a-zA-Z0-9_-]+/g, '-')
      .replace(/^[^a-zA-Z]+/, '')
      .slice(0, 43) || 'copy'
  let key = prefix
  const taken = new Set([...Object.keys(map), ...Object.keys(reserved), ...Object.values(map).map(display)])
  for (let index = 2; taken.has(key); index++) key = prefix + index
  return key
}

export function duplicate(draft, base, id) {
  const pipe = structuredClone(draft.pipelines[base])
  pipe.name = id
  for (const n of Object.values(pipe.states))
    for (const r of Object.values(n.on)) if (r.pipeline === base) r.pipeline = id
  draft.pipelines[id] = pipe
}

export function workers(cfg, assignment) {
  return Object.keys(cfg.workers).filter(
    (n) => (cfg.workers[n].role === 'Merger') === (assignment === 'merge'),
  )
}

// Insert on just one edge. The new step continues to its previous destination.
// A branch without a destination needs an explicit choice on its new step.
export function insert(pipe, worker, id, from, result) {
  const previous = from ? pipe.states[from].on[result] : { to: pipe.entry }
  const { require, ...target } = previous
  const node = {
    name: id,
    worker,
    assignment: 'task',
    on: { ready: target, blocked: { wait: 'resolution' } },
  }
  const list = entries(pipe.states)
  if (from) pipe.states[from].on[result] = { to: id, ...(require ? { require } : {}) }
  else pipe.entry = id
  list.splice(from ? list.findIndex(([k]) => k === from) + 1 : 0, 0, [id, node])
  pipe.states = Object.fromEntries(list)
}

export function remove(pipe, id, target) {
  if (pipe.entry === id) pipe.entry = target
  delete pipe.states[id]
  for (const n of Object.values(pipe.states))
    for (const r of Object.values(n.on)) if (r.to === id) r.to = target
}

export function replaceKind(node, kind, action, catalog, cfg) {
  const keep = { name: node.name }
  if (node.stackable) keep.stackable = true
  if (node.requires_closed && node.assignment !== 'merge') keep.requires_closed = true
  if (kind === 'worker') {
    const choices = workers(cfg, action)
    if (!choices.length) return null
    const worker = choices.includes(node.worker) ? node.worker : choices[0]
    const on = node.worker ? { ...node.on } : { ready: {}, blocked: { wait: 'resolution' } }
    if (action === 'merge' || action === 'apply') on.stale ??= {}
    if (action === 'verify_goal') on.decline ??= {}
    if (action === 'merge') keep.requires_closed = true
    return { ...keep, worker, assignment: action, on, ...(node.prompt ? { prompt: node.prompt } : {}) }
  }
  const outcomes = (kind === 'operation' ? catalog.operations : catalog.waits)[action]
  const on = Object.fromEntries(
    outcomes.map((k) => {
      if (k === 'pending') return [k, { wait: 'event' }]
      if (k === 'closed') return [k, { complete: true }]
      const r = node.on[k]
      return [k, r?.to ? { to: r.to } : r?.pipeline ? { pipeline: r.pipeline } : {}]
    }),
  )
  return { ...keep, [kind]: action, on }
}

// Keep raw typed commas and spaces until preview/save. Blurring a text field
// must never create a second undo entry or overwrite the redo stack.
const normalize = (value) => (value.require ? { ...value, require: trimmed(value.require) } : value)
const clean = ({ name, ...value }) => normalize(value)
const renamed = (map, fn) => Object.fromEntries(Object.values(map).map((row) => [display(row), fn(row)]))
export function materialize(d, cfg) {
  const name = (k) => display(d.pipelines[k])
  const pipelines = renamed(d.pipelines, (p) => ({
    ...clean(p),
    entry: display(p.states[p.entry]),
    states: renamed(p.states, (n) => ({
      ...clean(n),
      on: Object.fromEntries(
        entries(n.on).map(([k, r]) => [
          n.worker ? display(d.signals[k]) : k,
          normalize(
            r.to
              ? { ...r, to: display(p.states[r.to]) }
              : r.pipeline
                ? { ...r, pipeline: name(r.pipeline) }
                : r,
          ),
        ]),
      ),
    })),
  }))
  const changes = entries(d.pipelines)
    .filter(([id, p]) => Object.hasOwn(cfg.pipelines, id) && id !== display(p))
    .map(([id, p]) => [id, display(p)])
  return {
    ...(changes.length ? { rename_pipelines: Object.fromEntries(changes) } : {}),
    config: {
      ...cfg,
      pipelines,
      signals: renamed(d.signals, clean),
      default_pipeline: name(d.default_pipeline),
      umbrella_pipeline: name(d.umbrella_pipeline),
      routes: Object.fromEntries(d.rules.map(([tag, key]) => [tag.trim(), name(key)])),
    },
  }
}

export const nameHelp = 'Start with a letter. Use up to 48 letters, digits, underscores or hyphens.'
export const validName = (name) => /^[a-zA-Z][a-zA-Z0-9_-]{0,47}$/.test(name)
export function nameError(rows, key, what, original = {}) {
  const value = rows[key].name.trim()
  if (!validName(value)) return nameHelp
  if (key !== value && entries(rows).some(([k, r]) => k !== key && r.name.trim() === value))
    return 'Choose a unique ' + what + ' name.'
  if (key !== value && Object.hasOwn(original, value))
    return 'This name belongs to a saved pipeline. Save your changes before reusing it.'
}

export function firstError(d, cfg, validLabel) {
  for (const [pipe, p] of entries(d.pipelines)) {
    const error = nameError(d.pipelines, pipe, 'pipeline', cfg.pipelines)
    if (error) return { pipe, editor: 'name', message: error }
    for (const step of Object.keys(p.states)) {
      const error = nameError(p.states, step, 'step')
      if (error) return { pipe, step, editor: 'step', message: error }
      const node = p.states[step]
      const missing = entries(node.on).find(([, route]) => !routeName(route))
      if (missing) {
        const result = missing[0]
        const label = node.worker ? display(d.signals[result]) : result
        return {
          pipe,
          step,
          result,
          editor: node.worker ? 'result' : 'step',
          message: 'Choose exactly one destination for ' + label + ' on ' + display(node) + '.',
        }
      }
    }
  }
  for (const [signal, result] of entries(d.signals)) {
    const error =
      nameError(d.signals, signal, 'result') ||
      (!result.description.trim() && 'Explain when the Worker should return this result.')
    if (error) return { page: 'results', signal, message: error }
  }
  const seen = new Set()
  for (const [i, [tag]] of d.rules.entries()) {
    const k = tag.trim().toLowerCase()
    const issue = !validLabel(tag)
      ? 'Use a label of 1–50 characters without a comma.'
      : k === 'umbrella'
        ? 'The umbrella label has its own rule above.'
        : seen.has(k)
          ? 'This label already has a rule. Remove one or choose a different label.'
          : ''
    if (issue) return { page: 'routing', rule: i, message: issue }
    seen.add(k)
  }
}

// Map a schema error back to the exact draft element, including renamed steps.
export function locate(d, message) {
  const signal = message.match(/^(?:Result )?([\w-]+) · Require /) || message.match(/^Result ([\w-]+) ·/)
  const find = (rows, label) => entries(rows).find(([, row]) => display(row) === label)?.[0]
  if (signal && find(d.signals, signal[1]))
    return { page: 'results', signal: find(d.signals, signal[1]), message }
  const path = message.match(/^([\w-]+) \/ ([\w-]+)(?: \/ ([\w-]+))?/)
  if (!path) return { message }
  const pipe = find(d.pipelines, path[1])
  const step = pipe && find(d.pipelines[pipe].states, path[2])
  if (!step) return { message }
  const node = d.pipelines[pipe].states[step]
  const result = node.worker ? find(d.signals, path[3]) : path[3]
  return { pipe, step, result, editor: result && node.worker ? 'result' : 'step', message }
}
