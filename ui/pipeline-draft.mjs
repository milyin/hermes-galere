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
const own = (map, key) => (map && Object.hasOwn(map, key) ? map[key] : undefined)
const duties = { worklist: 'assessment', gaps: 'findings' }
export const publicationDuty = (output) => own(duties, output) || output
const trimmed = (list) => list.map((v) => v.trim()).filter(Boolean)
export const entries = Object.entries
export const slot = '{{choices}}'
export const countSlots = (prompt) => prompt.match(/(?<!\\)\{\{choices\}\}/g)?.length || 0
export function linkedOperation(p, route) {
  return route?.to && p.states[route.to]?.operation
}
export const integrates = (p, node, steps) =>
  !!node.step &&
  (Object.values(steps?.[node.step]?.choices || {}).some((c) => c.publish === 'integration') ||
    Object.values(node.on).some((route) => linkedOperation(p, route) === 'verify_delivery'))
export const needsWorker = (catalog, node) => catalog.publication_checks.includes(node?.operation)
// One rule for the diagram, links from Operations and draft validation. Keep
// incompatible destinations in the draft until the operator chooses a new one.
export function connects(d, p, node, key, route) {
  if (!routeName(route)) return false
  const output = d.steps[node.step]?.choices[key]?.publish
  if (output === 'integration' || output === 'plan') return linkedOperation(p, route) === 'close'
  if (output === 'report') return !!route.pipeline && inputOf(d.pipelines[route.pipeline]) === 'report'
  if (output === 'worklist' || output === 'gaps') {
    const target = route.pipeline ? d.pipelines[route.pipeline] : p
    const next = target?.states[route.pipeline ? target.entry : route.to]
    if (next?.wait === 'objective' || next?.operation === 'close') return false
    const choices = d.steps[next?.step]?.choices || {}
    if (Object.values(choices).some((choice) => publicationDuty(choice.publish) === 'findings')) return false
  }
  if (route.pipeline) {
    const target = inputOf(d.pipelines[route.pipeline])
    return (
      target === inputOf(p) ||
      (node.operation === 'check_report' && key === 'verified' && target === 'report')
    )
  }
  return !output || !route.wait
}
export const legacyChecks = (catalog, draft) =>
  Object.keys(catalog.operations).filter(
    (op) => !catalog.builtins.includes(op) && references(draft, 'operation', op).length,
  )
export function resolve(p, node, steps) {
  if (!node?.step || !steps?.[node.step]) return node
  return {
    ...steps[node.step],
    ...node,
    checks: Object.fromEntries(
      entries(node.on)
        .map(([k, route]) => [k, linkedOperation(p, route)])
        .filter(([, op]) => op),
    ),
  }
}
export const requirements = (node, key, signals, catalog) => {
  if (!node.worker) return []
  const route = node.on[key]
  const op = own(node.checks, key)
  const publication = own(catalog.publications, node.choices?.[key]?.publish)
  const fields = node.choices
    ? [
        ...trimmed(node.choices[key]?.require || []),
        ...(publication?.require || catalog.inputs_required[op] || []),
      ]
    : [
        ...(own(signals, key)?.require || []),
        ...(route.require || []),
        ...(own(catalog.required?.[node.assignment], key) || []),
      ]
  if (
    route.wait === 'resolution' &&
    (!node.choices ||
      Object.values(node.checks || {}).some(
        (op) => catalog.publication_checks?.includes(op) || op === 'verify_delivery',
      ))
  )
    fields.push('reason')
  const external = node.choices
    ? publication?.external || catalog.external_inputs[op]
    : own(catalog.external?.[node.assignment], key)
  for (const k of external || []) if (!fields.includes(k)) fields.push(k + ' on GitHub')
  return Array.from(new Set(fields))
}
export function conditions(node, key, signals, catalog) {
  const fields = requirements(node, key, signals, catalog)
  const kind = node.choices?.[key]?.publish
  const label = own(catalog.publications, kind)?.title
  const publication =
    label && (kind === 'integration' ? 'Approved integration' : 'Signed ' + label.toLowerCase())
  return [publication, fields.length ? 'Needs ' + fields.join(', ') : ''].filter(Boolean).join(' · ')
}

export function chosen(value) {
  if (value === 'complete') return { complete: true }
  const dot = value.indexOf('.')
  return dot >= 0 ? { [value.slice(0, dot)]: value.slice(dot + 1) } : {}
}

const named = (map, extend = () => ({})) =>
  Object.fromEntries(entries(map).map(([id, value]) => [id, { ...value, name: id, ...extend(value) }]))

export function draftFor(cfg) {
  return {
    pipelines: named(structuredClone(cfg.pipelines), (pipe) => ({ states: named(pipe.states) })),
    steps: named(structuredClone(cfg.steps), (step) => ({ choices: named(step.choices) })),
    loop_limit: cfg.loop_limit,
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
export const references = (d, kind, key) =>
  entries(d.pipelines).flatMap(([pipe, p]) =>
    entries(p.states)
      .filter(([, n]) => n[kind] === key)
      .map(([step, n]) => ({ pipe, step, label: display(p) + ' / ' + display(n) })),
  )
// Choice IDs are stable while editing. A rename keeps each placement's
// destination. A new choice always needs an explicit route at every use.
export function setChoice(d, id, key, choice) {
  const choices = d.steps[id].choices
  if (choice) choices[key] = choice
  else delete choices[key]
  for (const { pipe, step } of references(d, 'step', id)) {
    const routes = d.pipelines[pipe].states[step].on
    if (!choice) delete routes[key]
    else if (!Object.hasOwn(routes, key)) routes[key] = {}
  }
}
export const choiceLabel = (d, n, k) => (n.step ? display(d.steps[n.step].choices[k]) : k)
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
            .map(([k]) => 'From ' + display(p) + ' / ' + display(n) + ' · ' + choiceLabel(d, n, k)),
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

// Use a stable key even when a choice or its parent is renamed before the
// draft is saved. Steps own the choice text. Placements own the routes.
export function outcomes(kind, id, d, catalog) {
  if (kind === 'step') return Object.keys(d.steps[id].choices)
  return (kind === 'wait' ? catalog.waits : catalog.operations)[id]
}

export function fixedRoute(kind, key) {
  if (kind !== 'operation') return null
  if (key === 'pending') return { wait: 'event' }
  if (key === 'closed') return { complete: true }
  return null
}

export function placement(name, kind, id, d, catalog, old = {}) {
  const node = { name, [kind]: id, on: {} }
  for (const key of ['stackable', 'requires_closed']) if (old[key]) node[key] = true
  const keep = new Map(entries(old.on || {}).map(([key, route]) => [choiceLabel(d, old, key), route]))
  for (const key of outcomes(kind, id, d, catalog)) {
    const label = choiceLabel(d, node, key)
    const previous = keep.get(label)
    const fixed = fixedRoute(kind, key)
    const retry = kind === 'step' && label === 'blocked'
    node.on[key] =
      fixed ||
      (previous?.to || previous?.pipeline || (previous?.wait === 'resolution' && kind === 'step')
        ? previous
        : retry
          ? { wait: 'resolution' }
          : {})
  }
  return node
}

// Splice just this one edge. The user chooses which outcome continues it.
export function insert(pipe, node, continuation, from, result) {
  const previous = from ? pipe.states[from].on[result] : { to: pipe.entry }
  const id = node.name
  if (continuation) node.on[continuation] = previous
  const list = entries(pipe.states)
  if (from) pipe.states[from].on[result] = { to: id }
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

// Keep raw typed commas and spaces until preview/save. Blurring a text field
// must never create a second undo entry or overwrite the redo stack.
const normalize = (value) => (value.require ? { ...value, require: trimmed(value.require) } : value)
const clean = ({ name, ...value }) => normalize(value)
const renamed = (map, fn) => Object.fromEntries(Object.values(map).map((row) => [display(row), fn(row)]))
export const definitionOf = (s) => ({ ...clean(s), choices: renamed(s.choices, clean) })
export function materialize(d, cfg) {
  const name = (k) => display(d.pipelines[k])
  const pipelines = renamed(d.pipelines, (p) => ({
    ...clean(p),
    entry: display(p.states[p.entry]),
    states: renamed(p.states, (n) => ({
      ...clean(n),
      ...(n.step ? { step: display(d.steps[n.step]) } : {}),
      ...(integrates(p, n, d.steps) ? { requires_closed: true } : {}),
      on: Object.fromEntries(
        entries(n.on).map(([k, r]) => [
          choiceLabel(d, n, k),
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
      steps: renamed(d.steps, definitionOf),
      loop_limit: d.loop_limit,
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
    return 'This name belongs to a saved ' + what + '. Save your changes before reusing it.'
}

export function stepError(d, cfg, id) {
  const step = d.steps[id]
  const error = nameError(d.steps, id, 'step', cfg.steps)
  if (error) return { field: 'name', message: error }
  if (!step.worker) return { field: 'worker', message: 'Choose a Worker.' }
  if (countSlots(step.prompt) !== 1)
    return { field: 'prompt', message: 'Include ' + slot + ' exactly once to show the choices.' }
  for (const [key, choice] of entries(step.choices)) {
    const bad = nameError(step.choices, key, 'choice')
    if (bad) return { field: 'name', choice: key, message: bad }
    if (!choice.prompt.trim())
      return { field: 'prompt', choice: key, message: 'Describe when to return ' + display(choice) + '.' }
    const fields = trimmed(choice.require || [])
    if (
      fields.filter((f) => f !== 'reason').length > 64 ||
      new Set(fields).size !== fields.length ||
      fields.some((f) => !/^(reason|links\.[A-Za-z][A-Za-z0-9_-]{0,63})$/.test(f))
    )
      return {
        field: 'require',
        choice: key,
        message: 'Use reason or up to 64 unique named links such as links.report.',
      }
  }
}
export const validLimit = (n) => Number.isInteger(n) && n >= 1 && n <= 100
export function firstError(d, cfg, validLabel) {
  for (const id of Object.keys(d.steps)) {
    const problem = stepError(d, cfg, id)
    if (problem) return { page: 'steps', kind: 'step', id, ...problem }
  }
  if (!validLimit(d.loop_limit))
    return { page: 'routing', field: 'limit', message: 'Allow 1–100 visits to a Worker step.' }
  for (const [pipe, p] of entries(d.pipelines)) {
    const error = nameError(d.pipelines, pipe, 'pipeline', cfg.pipelines)
    if (error) return { pipe, editor: 'name', message: error }
    for (const step of Object.keys(p.states)) {
      const error = nameError(p.states, step, 'position')
      if (error) return { pipe, step, editor: 'step', message: error }
      const node = p.states[step]
      const missing = entries(node.on).find(([key, route]) => !connects(d, p, node, key, route))
      if (missing) {
        const result = missing[0]
        const label = choiceLabel(d, node, result)
        return {
          pipe,
          step,
          result,
          editor: 'step',
          message: 'Choose exactly one destination for ' + label + ' on ' + display(node) + '.',
        }
      }
    }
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
  const find = (rows, label) => entries(rows).find(([, row]) => display(row) === label)?.[0]
  const definition = message.match(/^Operation ([\w-]+)(?: \/ ([\w-]+))?/)
  const id = definition && find(d.steps, definition[1])
  if (id)
    return { page: 'steps', kind: 'step', id, choice: find(d.steps[id].choices, definition[2]), message }
  const path = message.match(/^([\w-]+) \/ ([\w-]+)(?: \/ ([\w-]+))?/)
  if (!path) return { message }
  const pipe = find(d.pipelines, path[1])
  const step = pipe && find(d.pipelines[pipe].states, path[2])
  if (!step) return { message }
  const node = d.pipelines[pipe].states[step]
  const result = node.step ? find(d.steps[node.step].choices, path[3]) : path[3]
  return { pipe, step, result, editor: 'step', message }
}
