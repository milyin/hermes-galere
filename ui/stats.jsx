import React, { useState } from 'react'
import {
  Button,
  Doc,
  Empty,
  Heading,
  Input,
  Help,
  skipReason,
  title,
  Pairs,
  Panel,
  RunLink,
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
  const cursor = selected == null ? -1 : Math.min(points.length - 1, selected)
  const last = points[cursor] || points.at(-1)
  const reading = last ? count(Math.round(last[1] * 10) / 10) + ' ' + unit : 'No sample'
  const point = (e) => {
    if (!points.length) return
    const rect = e.currentTarget.getBoundingClientRect()
    const at = stats.start + ((e.clientX - rect.x) * span) / rect.width
    let best = 0
    for (let i = 1; i < points.length; i++) {
      if (Math.abs(points[i][0] - at) < Math.abs(points[best][0] - at)) best = i
    }
    select(best)
  }
  return (
    <div className="gl-axis-row">
      <div>
        <b>{caption}</b>
        <p>{reading}</p>
      </div>
      <div
        className="gl-track"
        {...(points.length
          ? {
              role: 'slider',
              tabIndex: 0,
              'aria-label': caption + ' readings',
              'aria-valuemin': 1,
              'aria-valuemax': points.length,
              'aria-valuenow': cursor < 0 ? points.length : cursor + 1,
              'aria-valuetext': reading + ' · ' + format(last[0], true),
              onPointerMove: point,
              onPointerDown: point,
              onMouseLeave: () => select(),
              onBlur: () => select(),
              onFocus: () => select((v) => v ?? points.length - 1),
              onKeyDown: (e) => {
                const i = cursor < 0 ? points.length - 1 : cursor
                const index = {
                  Home: 0,
                  End: points.length - 1,
                  ArrowLeft: i - 1,
                  ArrowDown: i - 1,
                  ArrowRight: i + 1,
                  ArrowUp: i + 1,
                  PageDown: i - 10,
                  PageUp: i + 10,
                }[e.key]
                if (index !== undefined) {
                  e.preventDefault()
                  select(Math.max(0, Math.min(points.length - 1, index)))
                }
              },
            }
          : {})}
      >
        <svg viewBox="0 0 1000 46" preserveAspectRatio="none" height="46" width="100%" aria-hidden="true">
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
        {cursor >= 0 && last && (
          <>
            <span className="gl-marker-line" style={{ left: pct(x(last[0]) / 10) }} />
            <span
              className="gl-marker-note"
              style={{ left: 'clamp(74px,' + pct(x(last[0]) / 10) + ',calc(100% - 74px))' }}
            >
              {format(last[0], true)}
            </span>
          </>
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

function TimelineList({ stats, projects, select }) {
  const [q, set] = useState('')
  const [limit, more] = useState(40)
  const cards = new Map(stats.lanes.map((c) => [c.id, c]))
  const projectNames = new Map(projects.map((p) => [p.id, p.name]))
  const rows = stats.timeline
    .map((r) => {
      const source = cards.get(r.card)?.title || r.job || label(r.worker) || 'Installation'
      const project = projectNames.get(r.project) || 'Previous project'
      const summary =
        r.kind === 'run'
          ? label(r.worker) + ' · ' + (r.result || r.state) + ' · ' + age((r.finish || stats.now) - r.start)
          : (r.kind === 'skip' ? 'Skipped' : 'Launch refused') + ' · ' + skipReason(r.reason)
      return { r, source, project, summary }
    })
    .reverse()
    .filter((row) =>
      [row.source, row.project, row.summary].join(' ').toLowerCase().includes(q.trim().toLowerCase()),
    )
  return (
    <Panel
      name="Timeline events"
      sub="Newest first. Select an event to inspect the run, its session or a reason work did not start."
    >
      <div className="gl-line">
        <Input
          type="search"
          label="Find a timeline event"
          value={q}
          placeholder="Agent, card or reason"
          onChange={(v) => {
            set(v)
            more(40)
          }}
        />
        <small role="status">{rows.length} events</small>
        {q && <Button onClick={() => set('')}>Clear filter</Button>}
      </div>
      {rows.slice(0, limit).map(({ r, source, project, summary }, i) => (
        <div key={r.id || r.at + '-' + i} className="gl-line">
          <time>{format(r.at, true)}</time>
          <div className="gl-grow">
            <b>{source}</b>
            <p>
              {project} · {summary}
            </p>
          </div>
          <Button aria-label={'Inspect ' + source + ' · ' + summary} onClick={() => select(r)}>
            Inspect
          </Button>
        </div>
      ))}
      {!rows.length && (
        <Empty>
          {q
            ? 'Clear the filter or try a different term.'
            : 'No events here. Choose a longer interval or check Schedules.'}
        </Empty>
      )}
      {rows.length > limit && (
        <div className="gl-line">
          <Button onClick={() => more(limit + 40)}>Show more events</Button>
        </div>
      )}
    </Panel>
  )
}

function Timeline({ stats, projects, list }) {
  const { open, project, select: chooseProject } = useApp()
  const [selected, select] = useState()
  const [group, showGroup] = useState()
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
  // Runs can be much shorter than a pixel. Give each lane a single large
  // target and let people choose an event wherever hit areas overlap.
  function inspect(e, name, events) {
    const rect = e.currentTarget.getBoundingClientRect()
    const time = stats.start + ((e.clientX - rect.left) * span) / rect.width
    const radius = (14 * span) / rect.width
    const near =
      e.detail === 0
        ? events
        : events.filter((r) => {
            const end = r.kind === 'run' ? r.finish || stats.now : r.at
            return time + radius >= r.at && time - radius <= end
          })
    const choices = near.length ? near : events
    if (choices.length === 1) select(choices[0])
    else showGroup({ name, events: choices })
  }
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
          {!!events.length && (
            <button
              type="button"
              className="gl-lane-events"
              title={'Inspect ' + name}
              onClick={(e) => inspect(e, name, events)}
            >
              <span className="gl-sr">
                Inspect lane {name} · {events.length} {events.length === 1 ? 'event' : 'events'}
              </span>
              {events.map((r, i) => {
                const run = r.kind === 'run'
                const text =
                  (run
                    ? label(r.worker) + ' · ' + age((r.finish || stats.now) - r.start)
                    : r.kind + ' · ' + r.reason) +
                  ' · ' +
                  format(r.at, true)
                return (
                  <span
                    key={i}
                    className={'gl-block ' + r.kind + (r.finish ? '' : ' live')}
                    title={text}
                    style={
                      run
                        ? { ...position(r.start, r.finish || stats.now), '--agent': paint(r.worker) }
                        : { left: pct(x(r.at)) }
                    }
                  >
                    {run && (
                      <>
                        <span>{label(r.worker)}</span>
                        <span className="gl-short-role">
                          {Object.hasOwn(compact, r.worker) ? compact[r.worker] : r.worker}
                        </span>
                      </>
                    )}
                  </span>
                )
              })}
            </button>
          )}
        </div>
      </div>
    )
  }
  const agents = [...new Set(stats.timeline.filter((r) => r.kind === 'run').map((x) => x.worker))]
  return (
    <>
      {list ? (
        <TimelineList stats={stats} projects={projects} select={select} />
      ) : (
        <Panel
          name="Timeline"
          sub="Each row is a card, scheduled job or Staff task. Select a block for details, a lane for nearby events or Events to search all runs."
        >
          {!stats.timeline.length && (
            <div className="gl-line">
              <p>No runs or skips here yet. Try a longer interval or check the project’s schedules.</p>
            </div>
          )}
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
          <div className="gl-line">
            <Help title="How do I read this timeline?">
              <p>
                Time moves from left to right. Stripes show time outside Worker turns. A diamond marks a
                refused start due to resources. A thin orange line marks a skipped schedule. One occurrence
                can show both.
              </p>
              <p>
                Each chart shows the latest value in the selected interval. Point, tap or focus it and use the
                arrow keys to inspect readings. Home and End go to the first and last values. Machine health
                covers every project.
              </p>
            </Help>
          </div>
          <div className="gl-scroll" tabIndex={0} role="region" aria-label="Timeline and resource charts">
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
              <div className="gl-group">Machine health · shared</div>
              {!stats.samples.length && (
                <p>
                  No measurements in this interval. Look at Service → Installation for the scheduler and
                  retention limits.
                </p>
              )}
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
      )}
      {group && (
        <Sheet name={'Events · ' + group.name} close={() => showGroup()}>
          <TimelineList stats={{ ...stats, timeline: group.events }} projects={projects} select={select} />
        </Sheet>
      )}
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
          <p>
            {format(selected.at, true)} ·{' '}
            {projects.find((p) => p.id === selected.project)?.name || 'Previous project'} ·{' '}
            {stats.lanes.find((c) => c.id === selected.card)?.title || selected.job || label(selected.worker)}
          </p>
          {selected.kind !== 'run' && (
            <div className="gl-advice">
              {skipReason(selected.reason)}{' '}
              {selected.kind === 'refusal'
                ? 'Review machine limits in Service → Installation.'
                : 'There is no backlog. Check Schedules to request a new run.'}
            </div>
          )}
          <div className="gl-pad">
            {selected.kind === 'run' ? (
              <>
                <Pairs
                  items={[
                    ['Run', selected.id],
                    ['Outcome', selected.result || selected.message || selected.state],
                    ['Duration', age((selected.finish || stats.now) - selected.start)],
                    ['Purpose', title(selected.purpose)],
                    ['Model', selected.config.model || 'Default'],
                    ['Reasoning', selected.config.effort],
                    ['Harness', selected.config.harness],
                    ['Revision', selected.config.version],
                    [
                      'Identity',
                      Object.values(selected.config.identity || {}).join(', ') || 'Hermes profile',
                    ],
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
      <Panel
        name="Agent usage"
        sub="Working time counts only the selected interval. Token and cost totals use available reports for entire runs that overlap it. A dash means cost was unavailable."
      >
        <div className="gl-scroll" tabIndex={0} role="region" aria-label="Agent usage">
          <table aria-label="Agent usage by project">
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
        {stats.usage.length ? (
          <div className="gl-line">
            <p>
              Rework counts requests for changes. A resend is a retry after a missing or invalid response. A
              zero token count can mean the agent reported no usage data.
            </p>
          </div>
        ) : (
          <Empty>No agent runs here. Try a longer interval or check Schedules.</Empty>
        )}
      </Panel>
      <Panel
        name="Time by card"
        sub="Working time includes conversations with an operator. Waiting time is the rest of each card’s life in this interval."
      >
        {stats.lanes.map((c) => (
          <div key={c.id} className="gl-line">
            <span className="gl-grow">
              {c.title}
              <small> · {pn(c.project)}</small>
            </span>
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
      <Panel
        name={'Skipped occurrences · ' + skipped.length}
        sub="Showing the latest 50 skips. A skipped job waits for its next scheduled time."
      >
        {!skipped.length && <Empty>No skipped jobs in this interval.</Empty>}
        {skipped
          .slice(-50)
          .reverse()
          .map((x) => (
            <div className="gl-line" key={x.project + x.job + x.at}>
              <span className="gl-grow">
                {pn(x.project)} · {x.job}
              </span>
              <Tag value="skipped" />
              <small>{skipReason(x.reason)}</small>
              <small>{format(x.at, true)}</small>
            </div>
          ))}
      </Panel>
    </>
  )
}

function Replies({ stats, projects }) {
  const failures = stats.validation || []
  return (
    <Panel
      name="Invalid replies"
      sub={
        <>
          Each rejected attempt is listed, including{' '}
          <Doc topic="preview">replies corrected in the same session</Doc>. The outcome includes later
          retries. Raw replies and correction messages expire with the{' '}
          <Doc topic="retention">diagnostic logs</Doc>.
        </>
      }
    >
      {!failures.length ? (
        <Empty>No invalid replies in this interval.</Empty>
      ) : (
        <div className="gl-scroll" tabIndex={0} role="region" aria-label="Invalid Worker replies">
          <table aria-label="Reply validation">
            <thead>
              <tr>
                <th>Attempt</th>
                <th>Pipeline and step</th>
                <th>Worker and prompt</th>
                <th>Problem</th>
                <th>Outcome</th>
                <th>Details</th>
              </tr>
            </thead>
            <tbody>
              {failures.map((r, i) => (
                <tr key={r.run + '-' + i}>
                  <td>
                    #{r.attempt} · {format(r.at, true)}
                    {projects.length > 1 && (
                      <p>{projects.find((p) => p.id === r.project)?.name || id(r.project)}</p>
                    )}
                  </td>
                  <td>
                    {r.pipeline ? r.pipeline + ' / ' + r.step : 'Schedule'}
                    <p>{r.revision}</p>
                  </td>
                  <td>
                    {r.worker} · {r.version}
                    <p>
                      {r.harness} · {r.model || 'Default'} · {r.effort}
                    </p>
                  </td>
                  <td>
                    {title(r.category)}
                    <p>
                      <code>{r.field}</code>
                    </p>
                  </td>
                  <td>
                    <Tag value={r.outcome}>{r.outcome}</Tag>
                  </td>
                  <td>
                    <RunLink run={r.run} card={r.card}>
                      View log
                    </RunLink>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </Panel>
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
      <Heading
        name="Stats"
        note={
          <>
            Read the <Doc topic="stats">timeline and usage totals</Doc>, investigate missed starts and check{' '}
            <Doc topic="limits">machine limits</Doc>.
          </>
        }
      >
        <div className="gl-row gl-time-window">
          <select
            aria-label="Scope"
            value={all ? 'all' : 'project'}
            onChange={(e) => both(e.target.value === 'all')}
          >
            <option value="project">{project.config.name}</option>
            <option value="all">All projects</option>
          </select>
          <div className="gl-row gl-range">
            <Button
              icon="left"
              aria-label="Earlier"
              title="Previous interval"
              onClick={() => shift(step + 1)}
            />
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
            <Button
              icon="right"
              aria-label="Later"
              title="Next interval"
              disabled={!step}
              onClick={() => shift(step - 1)}
            />
            {!!step && <Button onClick={() => shift(0)}>Now</Button>}
          </div>
        </div>
      </Heading>
      <div className="gl-row">
        <div className="gl-switch" role="group" aria-label="Statistics view">
          {['Timeline', 'Events', 'Usage', 'Replies'].map((k) => (
            <button key={k} aria-pressed={k === view} onClick={() => set(k)}>
              {k}
            </button>
          ))}
        </div>
        {data && (
          <p>
            {format(data.start, true)} — {format(data.end, true)} ·{' '}
            {Intl.DateTimeFormat().resolvedOptions().timeZone}
          </p>
        )}
      </div>
      {data ? (
        view === 'Replies' ? (
          <Replies stats={data} projects={projects} />
        ) : view !== 'Usage' ? (
          <Timeline
            key={String(all) + step + span}
            stats={data}
            projects={projects}
            list={view === 'Events'}
          />
        ) : (
          <Usage stats={data} />
        )
      ) : (
        <Empty>Loading statistics…</Empty>
      )}
    </>
  )
}
