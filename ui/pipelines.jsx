import React from 'react'
import { Tag, tagLabel, title, useApp } from './common'
import { inputOf, conditions, publicationDuty, resolve, sequenceOf } from './pipeline-draft.mjs'
export { inputOf }

export function boundPipe(p, steps) {
  if (!p || !steps) return p
  return {
    ...p,
    states: Object.fromEntries(Object.entries(p.states).map(([k, node]) => [k, resolve(node, steps)])),
  }
}
export const definition = (row, cfg) =>
  row.snapshot
    ? boundPipe(row.snapshot.pipelines?.[row.snapshot.active], row.snapshot.steps)
    : boundPipe(cfg.pipelines[row.active_pipeline || row.pipeline], cfg.steps)
export const publishes = (node, ...kinds) =>
  Object.values(node?.choices || {}).some(({ publish }) => kinds.includes(publicationDuty(publish)))
export const currentNode = (row, cfg) => {
  const p = definition(row, cfg)
  return p?.states?.[row.node || p.entry]
}
export const isGoal = (row) =>
  (!row?.snapshot && row?.selection?.input === 'objective') ||
  inputOf(row?.snapshot?.pipelines?.[row.snapshot.active]) === 'objective'
export const isReport = (row) =>
  inputOf(row?.snapshot?.pipelines?.[row.snapshot.active]) === 'report'

const rekey = (map, original, name) =>
  Object.fromEntries(Object.entries(map).map(([k, v]) => [k === original ? name : k, v]))
export function refactorWorker(cfg, old, name, agent) {
  cfg.workers = rekey(cfg.workers, old, name)
  cfg.workers[name] = agent
  for (const node of Object.values(cfg.steps)) if (node.worker === old) node.worker = name
  for (const job of Object.values(cfg.schedules)) if (job.agent === old) job.agent = name
  for (const repo of [...cfg.resources, cfg.backup].filter(Boolean)) {
    if (!Object.hasOwn(repo.identities, old)) continue
    repo.identities = rekey(repo.identities, old, name)
  }
}
export const where = (r, id) =>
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
export function stepTitle(node, catalog) {
  if (!node) return 'Unavailable step'
  return (
    node.worker || catalog.checks[node.operation || node.wait]?.title || title(node.operation || node.wait)
  )
}

export function destinationTitle(row, catalog) {
  if (row.closed) return 'Closed'
  return row.destination ? stepTitle(row.destination, catalog) : 'Missing step'
}

export function routeStep(row, cfg, pipeline, step) {
  // Only link to routes shown in this card's captured workflow or its pre-start preview.
  const preview = !row.closed && pipeline === row.active_pipeline
  const workflow = row.snapshot || (preview ? cfg : null)
  return workflow && resolve(workflow.pipelines?.[pipeline]?.states[step], workflow.steps)
}

const cardRoute = (row) => [row.active_pipeline, row.node].filter(Boolean).join(' / ')

function outcomeTitle(row) {
  const { last_outcome: result, last_outcome_pipeline: pipeline, last_outcome_step: step } = row
  if (!result || !step) return result
  const source = pipeline && pipeline !== row.active_pipeline ? pipeline + ' / ' + step : step
  return result + ' from ' + source
}

export function runTitle(row) {
  if (!row.run_state) return 'No active run'
  return [row.run_worker, row.run_purpose === 'dialogue' && 'Operator chat', tagLabel(row.run_state)]
    .filter(Boolean).join(' · ')
}

export function cardSummary(row, catalog) {
  return [
    (outcomeTitle(row) || 'No outcome') + ' → ' + destinationTitle(row, catalog),
    row.run_worker && row.run_worker === row.destination?.worker && row.run_purpose !== 'dialogue'
      ? tagLabel(row.run_state)
      : !row.closed && runTitle(row),
    row.hold && tagLabel(row.hold),
    row.stop && tagLabel(row.stop),
    row.unmet.length > 0 && 'Waiting for ' + row.unmet.map((p) => p.title).join(', '),
    cardRoute(row),
  ].filter(Boolean).join(' · ')
}

export function Diagram({ pipe, steps, workers, active, past = [], name, target }) {
  const selected = React.useRef()
  React.useEffect(() => {
    const item = selected.current
    if (!item) return
    item.closest('details').open = true
    const instructions = item.querySelector('details')
    if (instructions) instructions.open = true
    item.focus({ preventScroll: true })
    item.scrollIntoView({ block: 'start', behavior: 'instant' })
  }, [target])
  const {
    state: { catalog },
  } = useApp()
  const sequence = sequenceOf(pipe)
  return (
    <ol className="gl-map" aria-label={name + ' steps'}>
      {sequence.map((id, i) => {
        const s = resolve(pipe.states[id], steps)
        const agent = workers?.[s.worker]
        const done = past.filter((e) => e.step === id)
        const now = active === id
        const linked = target?.pipeline === name && target.step === id
        const info = catalog.checks[s.wait || s.operation]
        const heading = (
          <>
            <b>{stepTitle(s, catalog)}</b> <code>{id}</code>
          </>
        )
        return (
          <li
            key={id}
            ref={linked ? selected : undefined}
            tabIndex={linked ? -1 : undefined}
            className={
              (now ? 'current' : done.length ? 'visited' : '') +
              (s.worker ? ' worker' : s.wait ? ' decision' : ' check')
            }
            aria-current={now ? 'step' : undefined}
          >
            <div className="gl-map-node">
              <div className="gl-map-id">
                <span>{heading}</span>
                {now && <Tag tone="good">Current</Tag>}
              </div>
              <small>
                {!i && 'Start · '}
                {s.worker
                  ? s.step
                    ? 'Step · ' + s.step
                    : 'Captured Worker instructions'
                  : s.wait
                    ? 'Wait for a decision'
                    : 'Automatic check'}
                {s.stackable && ' · Stacking allowed'}
                {s.requires_closed && ' · Needs closed prerequisites'}
              </small>
              {(info || s.prompt || agent) && (
                <details>
                  <summary>{info ? 'Inputs and identity' : 'Instructions'}</summary>
                  {info && (
                    <p>
                      {info.inputs} <b>{info.actor}</b>
                    </p>
                  )}
                  {agent && (
                    <>
                      <p>
                        <b>{agent.role}</b> · {agent.harness} · {agent.model || 'Harness default'} ·{' '}
                        {agent.effort}
                      </p>
                      <p className="gl-map-copy">
                        <b>Role prompt</b>
                        <br />
                        {agent.prompt}
                      </p>
                    </>
                  )}
                  {s.prompt && (
                    <p className="gl-map-copy">
                      <b>Operation prompt</b>
                      <br />
                      {s.prompt}
                    </p>
                  )}
                  {s.choices &&
                    Object.entries(s.choices).map(([k, choice]) => (
                      <p className="gl-map-copy" key={k}>
                        <code>{k}</code> · {choice.prompt}
                      </p>
                    ))}
                </details>
              )}
            </div>
            <div className="gl-map-links">
              {Object.entries(s.on).map(([signal, r]) => {
                const hint = conditions(s, signal, catalog)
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
                    {hint && <small>{hint}</small>}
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
