import React from 'react'
import { Tag, title, useApp } from './common'
import { inputOf, requirements, sequenceOf } from './pipeline-draft.mjs'
export { inputOf }

export const definition = (row, cfg) =>
  row.snapshot ? row.snapshot.pipelines?.[row.snapshot.active] : cfg.pipelines[row.pipeline]
export const currentNode = (row, cfg) => {
  const p = definition(row, cfg)
  return p?.states?.[row.node || p.entry]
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

export function Diagram({ pipe, signals, active, past = [], name }) {
  const {
    state: { catalog },
  } = useApp()
  const sequence = sequenceOf(pipe)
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
                <span>{heading}</span>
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
