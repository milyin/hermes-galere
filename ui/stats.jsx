import React, { useState } from 'react'
import {
  Button,
  Empty,
  Heading,
  Pairs,
  Panel,
  Sheet,
  Tag,
  age,
  count,
  format,
  id,
  label,
  paint,
  useApp,
  useQuery,
} from './common'

const pct = (n) => Math.min(100, Math.max(0, n)) + '%'
const compact = {
  Developer: 'Dev',
  Reviewer: 'Rev',
  Merger: 'Merge',
  GitHubManager: 'GM',
  Architect: 'Arch',
  QA: 'QA',
  Technician: 'Tech',
  RepairService: 'Repair',
}
const titles = {
  reason: 'Reason',
  job: 'Job',
  floor_mib: 'Available memory floor (MiB)',
  disk_floor_mib: 'Free disk floor (MiB)',
  ceiling: 'CPU ceiling (%)',
  cpu_percent: 'CPU usage (%)',
  disk_mib: 'Free disk (MiB)',
  available_mib: 'Available memory (MiB)',
}
const hours = [
  ['15m', 900],
  ['1h', 3600],
  ['6h', 21600],
  ['24h', 86400],
  ['7d', 604800],
  ['30d', 2592000],
]
const readings = [
  ['available_mib', 'Available memory', 'MiB', 'var(--gl-teal)'],
  ['disk_mib', 'Free disk', 'MiB', 'var(--gl-purple)'],
  ['cpu_percent', 'CPU', '%', 'var(--gl-orange)'],
]

function Chart({ stats, points, max, caption, unit, color, step = false }) {
  const [selected, select] = useState()
  const span = stats.end - stats.start
  const gap = 180
  const x = (at) => ((at - stats.start) * 1000) / span
  const y = (v) => 40 - (35 * v) / max
  let d = ''
  for (let i = 0; i < points.length; i++) {
    const [at, v] = points[i],
      previous = points[i - 1]
    if (!previous || (!step && at - previous[0] > gap)) d += 'M' + x(at) + ' ' + y(v) + 'h0.3'
    else if (step) d += 'H' + x(at) + 'V' + y(v)
    else d += 'L' + x(at) + ' ' + y(v)
  }
  const last = selected || points.at(-1)
  return (
    <div className="gl-axis-row">
      <div>
        <b>{caption}</b>
        <p>{last ? count(Math.round(last[1])) + ' ' + unit : 'No sample'}</p>
      </div>
      <div
        className="gl-track"
        onMouseMove={(e) => {
          const rect = e.currentTarget.getBoundingClientRect()
          const at = stats.start + ((e.clientX - rect.x) * span) / rect.width
          let nearest
          for (const row of points)
            if (!nearest || Math.abs(row[0] - at) < Math.abs(nearest[0] - at)) nearest = row
          select(nearest)
        }}
        onMouseLeave={() => select()}
      >
        <svg viewBox="0 0 1000 46" preserveAspectRatio="none" height="46" width="100%" aria-label={caption}>
          <path
            d={d}
            fill="none"
            stroke={color}
            strokeWidth="1.8"
            vectorEffect="non-scaling-stroke"
            strokeLinejoin="round"
            strokeLinecap="round"
          />
        </svg>
        {selected && (
          <span className="gl-marker-note" style={{ left: pct(x(selected[0]) / 10) }}>
            {format(selected[0])}
          </span>
        )}
      </div>
    </div>
  )
}

function laneSlots(stats, project) {
  const changes = []
  for (const entry of stats.timeline) {
    if (entry.kind !== 'run' || entry.project !== project || entry.agent_type !== 'worker') continue
    changes.push([Math.max(entry.start, stats.start), 1])
    if (entry.finish && entry.finish <= stats.end) changes.push([entry.finish, -1])
  }
  let n = 0
  const values = [[stats.start, n]]
  changes.sort((a, b) => a[0] - b[0]).forEach(([at, add]) => values.push([at, (n += add)]))
  values.push([Math.min(stats.now, stats.end), n])
  return values
}

function Timeline({ stats, projects }) {
  const { open, project, select: chooseProject } = useApp()
  const [selected, select] = useState()
  const span = stats.end - stats.start
  const x = (at) => ((at - stats.start) * 100) / span
  const position = (start, end) => ({
    left: pct(x(start)),
    width: pct(x(Math.min(stats.end, end)) - x(Math.max(stats.start, start))),
  })
  const tick = (at) =>
    new Date(at * 1000).toLocaleString(
      undefined,
      span >= 604800 ? { month: 'short', day: 'numeric' } : { hour: '2-digit', minute: '2-digit' },
    )
  const axis = [0, 0.25, 0.5, 0.75, 1]
  function lane(p, name, card, job) {
    const events = stats.timeline.filter(
      (r) => r.project === p && ((card && r.card === card.id) || (job && r.job === job)),
    )
    return (
      <div className="gl-axis-row" key={p + (card?.id || job)}>
        <div className="gl-lane-name" title={name}>
          {card && !card.deleted ? (
            <button
              className="gl-text-btn gl-truncate"
              onClick={() => {
                if (p !== project.id) chooseProject(p)
                open('card', { card: card.id })
              }}
            >
              {name}
            </button>
          ) : (
            <b>{name}</b>
          )}
          <p>{card ? age(card.working) + ' work · ' + age(card.waiting) + ' wait' : 'Schedule'}</p>
        </div>
        <div className="gl-track">
          {card && <div className="gl-wait" style={position(card.from, card.to)} />}
          {events.map((r, i) => {
            const run = r.kind === 'run'
            const text =
              (run
                ? label(r.worker) + ' · ' + age((r.finish || stats.now) - r.start)
                : r.kind + ' · ' + r.reason) +
              ' · ' +
              format(r.at, true)
            return (
              <button
                key={i}
                className={'gl-block ' + r.kind + (r.finish ? '' : ' live')}
                aria-label={text}
                title={text}
                onClick={() => select(r)}
                style={
                  run
                    ? { ...position(r.start, r.finish || stats.now), background: paint(r.worker) }
                    : { left: pct(x(r.at)) }
                }
              >
                {run && (
                  <>
                    <span>{label(r.worker)}</span>
                    <span className="gl-short-role">{compact[r.worker] || r.worker}</span>
                  </>
                )}
              </button>
            )
          })}
        </div>
      </div>
    )
  }
  const agents = [...new Set(stats.timeline.filter((r) => r.kind === 'run').map((x) => x.worker))]
  return (
    <>
      <Panel name="Timeline" sub={format(stats.start, true) + ' — ' + format(stats.end, true)}>
        <div className="gl-legend">
          {agents.map((name) => (
            <span key={name}>
              <i style={{ background: paint(name) }} />
              {label(name)}
            </span>
          ))}
          <span>
            <i className="gl-stripe" />
            Waiting
          </span>
          <span>
            <i className="gl-ref" />
            Refused
          </span>
          <span>
            <i className="gl-skip" />
            Skipped
          </span>
        </div>
        <div className="gl-scroll">
          <div className="gl-timeline">
            <div className="gl-axis-row gl-axis">
              <div>Local time</div>
              <div>
                {axis.map((n) => (
                  <time key={n} style={{ left: pct(100 * n), transform: 'translateX(-' + 100 * n + '%)' }}>
                    {tick(stats.start + span * n)}
                  </time>
                ))}
              </div>
            </div>
            {projects.map((proj) => {
              const tasks = stats.lanes.filter((r) => r.project === proj.id)
              const jobs = [
                ...new Set(
                  [...stats.jobs, ...stats.timeline]
                    .filter((x) => x.project === proj.id && x.job)
                    .map((x) => x.job),
                ),
              ]
              const usage = laneSlots(stats, proj.id)
              return (
                <React.Fragment key={proj.id}>
                  <div className="gl-group">{proj.name}</div>
                  {tasks.map((row) => lane(proj.id, row.title, row))}
                  {jobs.map((name) => lane(proj.id, name, null, name))}
                  {proj.id && (
                    <Chart
                      stats={stats}
                      points={usage}
                      caption="Worker slots"
                      unit={'/ ' + proj.slots}
                      max={Math.max(proj.slots, ...usage.map((x) => x[1]))}
                      color="var(--gl-blue)"
                      step
                    />
                  )}
                </React.Fragment>
              )
            })}
            <div className="gl-group">Machine health</div>
            {readings.map(([key, name, unit, color]) => {
              const points = stats.samples.map((r) => [r.at, r[key]]).filter((r) => r[1] != null)
              return (
                <Chart
                  key={key}
                  stats={stats}
                  points={points}
                  caption={name}
                  unit={unit}
                  color={color}
                  max={key === 'cpu_percent' ? 100 : Math.max(1, ...points.map((x) => x[1]))}
                />
              )
            })}
          </div>
        </div>
      </Panel>
      {selected && (
        <Sheet
          name={
            selected.worker
              ? label(selected.worker)
              : selected.kind === 'refusal'
                ? 'Launch refused'
                : 'Occurrence skipped'
          }
          close={() => select()}
        >
          <p>{format(selected.at, true)}</p>
          <div className="gl-pad">
            {selected.kind === 'run' ? (
              <>
                <Pairs
                  items={[
                    ['Run', selected.id],
                    ['Outcome', selected.result || selected.message || selected.state],
                    ['Duration', age((selected.finish || stats.now) - selected.start)],
                    ['Purpose', selected.purpose],
                    ['Model', selected.config.model || 'Default'],
                    ['Reasoning', selected.config.effort],
                    ['Harness', selected.config.harness],
                    ['Revision', selected.config.version],
                    ['Identity', Object.values(selected.config.identity).join(', ') || 'Hermes profile'],
                  ]}
                />
                <div>
                  <Button
                    onClick={() =>
                      open('session', {
                        run: selected.id,
                        info: selected,
                        card: stats.lanes.find((x) => x.id === selected.card && !x.deleted)?.id,
                      })
                    }
                  >
                    View session
                  </Button>
                </div>
              </>
            ) : (
              <Pairs
                items={Object.entries(selected.details || { reason: selected.reason, job: selected.job })
                  .filter(([, v]) => v != null)
                  .map(([k, v]) => [titles[k] || k, v === 'cpu' ? 'CPU' : String(v)])}
              />
            )}
          </div>
        </Sheet>
      )}
    </>
  )
}

function Usage({ stats }) {
  const { state } = useApp()
  const skipped = stats.occurrences.filter((x) => x.outcome === 'skipped')
  const pn = (p) => state.projects.find((x) => x.id === p)?.name || 'Installation'
  return (
    <>
      <Panel name="Agent usage" sub="Costs appear only when supplied by the harness.">
        <div className="gl-scroll">
          <table>
            <thead>
              <tr>
                {['Agent', 'Runs', 'Working', 'Tokens', 'Cost', 'Rework', 'Resends'].map((k) => (
                  <th key={k}>{k}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {stats.usage.map((x) => (
                <tr key={x.project + x.worker}>
                  <td>
                    <b>{label(x.worker)}</b>
                    <p>{pn(x.project)}</p>
                  </td>
                  <td>{x.runs}</td>
                  <td>{age(x.seconds)}</td>
                  <td>{count(x.tokens)}</td>
                  <td>{x.cost == null ? '—' : x.cost.toFixed(3)}</td>
                  <td>{x.changes}</td>
                  <td>{x.retries}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        {!stats.usage.length && <Empty>No agent runs in this interval.</Empty>}
      </Panel>
      <Panel name="Time by card" sub="Working time includes operator conversations.">
        {stats.lanes.map((c) => (
          <div key={c.id} className="gl-line">
            <span className="gl-grow gl-truncate">{c.title}</span>
            <div className="gl-bar">
              <i style={{ width: pct((100 * c.working) / Math.max(1, c.working + c.waiting)) }} />
            </div>
            <small>
              {age(c.working)} work · {age(c.waiting)} wait
            </small>
          </div>
        ))}
        {!stats.lanes.length && <Empty>No cards in this interval.</Empty>}
      </Panel>
      <Panel name={'Skipped occurrences · ' + skipped.length}>
        {skipped
          .slice(-50)
          .reverse()
          .map((x) => (
            <div className="gl-line" key={x.project + x.job + x.at}>
              <span className="gl-grow">
                {pn(x.project)} · {x.job}
              </span>
              <Tag value="skipped">{x.reason}</Tag>
              <small>{format(x.at, true)}</small>
            </div>
          ))}
      </Panel>
    </>
  )
}

export function Stats() {
  const { project, state } = useApp()
  const [all, both] = useState(false)
  const [span, zoom] = useState(21600)
  const [step, shift] = useState(0)
  const [view, set] = useState('Timeline')
  const data = useQuery('stats', { project: all ? '' : project.id, span, step }, 15000)
  const projects = all
    ? [...state.projects, { id: '', name: 'Installation Staff' }]
    : state.projects.filter((x) => x.id === project.id)
  return (
    <>
      <Heading name="Stats" note="Select a block or marker to inspect an event">
        <select
          aria-label="Scope"
          value={all ? 'all' : 'project'}
          onChange={(e) => both(e.target.value === 'all')}
        >
          <option value="project">{project.config.name}</option>
          <option value="all">All projects</option>
        </select>
        <Button icon="left" aria-label="Earlier" onClick={() => shift(step + 1)} />
        <select
          aria-label="Interval"
          value={span}
          onChange={(e) => {
            zoom(Number(e.target.value))
            shift(0)
          }}
        >
          {hours.map(([name, time]) => (
            <option key={time} value={time}>
              {name}
            </option>
          ))}
        </select>
        <Button icon="right" aria-label="Later" disabled={!step} onClick={() => shift(step - 1)} />
        {!!step && <Button onClick={() => shift(0)}>Now</Button>}
      </Heading>
      <div className="gl-row">
        <div className="gl-switch">
          {['Timeline', 'Usage'].map((k) => (
            <button key={k} aria-pressed={k === view} onClick={() => set(k)}>
              {k}
            </button>
          ))}
        </div>
      </div>
      {data ? (
        view === 'Timeline' ? (
          <Timeline key={String(all) + step + span} stats={data} projects={projects} />
        ) : (
          <Usage stats={data} />
        )
      ) : (
        <Empty>Loading statistics…</Empty>
      )}
    </>
  )
}
