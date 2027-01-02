import React, { useRef, useState } from 'react'
import { Runs } from './runs'
import { eventName } from './work'
import { ListTable, SearchFilter } from './lists'
import { matchesSearch } from './search.mjs'
import { cardSummary } from './pipelines'
import { incompleteTokens, laneTokens, tokenReport, tokenText, tokenUsage } from './token-usage.mjs'
import {
  Button,
  CardRef,
  cardLabel,
  Check,
  Doc,
  Empty,
  Help,
  Icon,
  skipReason,
  title,
  Pairs,
  Panel,
  RunLink,
  runDuration,
  runState,
  tagLabel,
  Sheet,
  Tag,
  Tabs,
  projectName,
  age,
  cardDisk,
  count,
  format,
  id,
  label,
  names,
  paint,
  useApp,
  useFocusFallback,
  useQuery,
} from './common'

const pct = (n) => Math.min(100, Math.max(0, n)) + '%'
const shortCount = new Intl.NumberFormat(undefined, { notation: 'compact', maximumFractionDigits: 1 })
const compact = {
  Developer: 'Dev',
  Reviewer: 'Rev',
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
  quota_window: 'Codex window',
  used_percent: 'Quota used (%)',
  threshold_percent: 'Allowed so far (%)',
  pickup_at: 'Expected pickup',
  cpu_percent: 'CPU usage (%)',
  hottest_cpu_c: 'Hottest CPU sensor (°C)',
  temperature_limit_c: 'CPU temperature limit (°C)',
  disk_mib: 'Hermes free disk (MiB)',
  workspace_mib: 'Scratch disk free space (MiB)',
  available_mib: 'Available memory (MiB)',
}
function reasonLabel(reason) {
  if (reason === 'codex_quota') return 'Codex quota allowance reached'
  if (reason === 'codex_priority') return 'Codex Workers had priority'
  if (reason === 'workspace_disk') return 'Low free space on the project scratch disk'
  if (reason === 'workspace_unavailable') return 'Project scratch directory unavailable'
  return reason === 'cpu' ? 'CPU' : String(reason)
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
  ['available_mib', 'Available memory', 'MiB', 'var(--gl-teal)', 'memory_mib'],
  ['cpu_percent', 'CPU', '%', 'var(--gl-orange)', 'cpu_percent'],
  ['disk_mib', 'Free disk', 'MiB', 'var(--gl-purple)', 'disk_mib'],
]

function runOutcome(run, detail = false) {
  if (runState(run) === 'verifying') return tagLabel('verifying')
  return run.result || (detail && run.message) || run.state
}

function runUsage(run, disk) {
  const usage = tokenText(tokenReport(run), ' tokens')
  return run.card ? usage + ' · Card disk now ' + cardDisk(disk, run.card) : usage
}

function taskHint(card, report, disk) {
  const lines = [card.name + ' ' + card.title, age(card.working) + ' work', age(card.waiting) + ' wait']
  if (!card.deleted) lines.push(cardDisk(disk, card.id) + ' disk usage')
  if (report) lines.push(tokenText(report, ' tokens'))
  return lines.join('\n')
}

function Chart({ stats, points, min = 0, max, threshold = 0, caption, unit, color, areas, describe, lines, forecast }) {
  const [selected, select] = useState()
  const span = stats.end - stats.start
  const width = forecast ? 660 : 1000
  const x = (at) => ((at - stats.start) * width) / span
  const scale = max ?? Math.max(1, threshold, ...points.map(([, value]) => value))
  const height = 46
  const y = (v) => 40 - (35 * (v - min)) / (scale - min)
  const limit = threshold > 0 ? count(threshold) + ' ' + unit : null
  const limitY = y(threshold)
  // Moving the cursor should not redraw a month of readings for every core.
  const paths = React.useMemo(() => {
    if (areas) return areas
    return (lines || [{ color }]).map(({ name, color, dashed }) => {
      let d = ''
      let previous
      for (const [at, value, gapBefore, channels, maxGap = 180] of points) {
        const v = name ? channels[name] : value
        if (v == null) {
          previous = undefined
          continue
        }
        if (previous == null || gapBefore || at - previous > maxGap) d += 'M' + x(at) + ' ' + y(v) + 'h0.3'
        else d += 'L' + x(at) + ' ' + y(v)
        previous = at
      }
      return (
        <path
          key={name || caption}
          d={d}
          fill="none"
          stroke={color}
          strokeWidth="1.8"
          strokeDasharray={dashed ? '5 3' : undefined}
          vectorEffect="non-scaling-stroke"
          strokeLinejoin="round"
          strokeLinecap="round"
        />
      )
    })
  }, [areas, lines, color, caption, points, stats.start, span, min, scale, width])
  const cursor = selected == null ? -1 : Math.min(points.length - 1, selected)
  const last = points[cursor] || points.at(-1)
  const reading = describe
    ? describe(cursor)
    : last
      ? count(Math.round(last[1] * 10) / 10) + ' ' + unit
      : 'No sample'
  const stamp = last && format(last[0], !areas || span >= 86400)
  const legend = lines?.map(({ name, color }) => {
    const value = last[3][name]
    return { name, color, text: name + ' · ' + (value == null ? '—' : count(value) + ' ' + unit) }
  })
  const point = (e) => {
    if (!points.length) return
    const rect = e.currentTarget.getBoundingClientRect()
    const at = stats.start + ((e.clientX - rect.x) * span * 1000) / (rect.width * width)
    let best = 0
    for (let i = 1; i < points.length; i++) {
      if (Math.abs(points[i][0] - at) < Math.abs(points[best][0] - at)) best = i
    }
    select(best)
  }
  return (
    <div className={forecast ? 'gl-axis-row gl-quota-forecast' : 'gl-axis-row'}>
      <div>
        <b>{caption}</b>
        <p>{lines && !describe ? 'Max ' + reading : reading}</p>
        {forecast && (
          <div className="gl-pickup-time">
            <small>Expected pickup</small>
            <b>{forecast.label}</b>
            <small>{forecast.check}</small>
          </div>
        )}
      </div>
      <div
        className={lines ? 'gl-track gl-sensor-track' : 'gl-track'}
        {...(points.length
          ? {
              role: 'slider',
              tabIndex: 0,
              'aria-label': caption + ' readings',
              'aria-description': forecast ? 'Expected pickup ' + forecast.label : limit ? 'Current limit ' + limit : undefined,
              'aria-valuemin': 1,
              'aria-valuemax': points.length,
              'aria-valuenow': cursor < 0 ? points.length : cursor + 1,
              'aria-valuetext': [reading, stamp, ...(legend || []).map((s) => s.text)].join(' · '),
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
        <svg viewBox={`0 0 1000 ${height}`} preserveAspectRatio="none" height={height} width="100%" aria-hidden="true">
          {limit && (
            <line
              x1="0"
              x2="1000"
              y1={limitY}
              y2={limitY}
              strokeDasharray="4 3"
              stroke="var(--gl-red)"
              strokeOpacity="0.6"
              strokeWidth="1"
              vectorEffect="non-scaling-stroke"
            />
          )}
          {paths}
          {forecast && (
            <QuotaProjection forecast={forecast} left={width} height={height} y={y} color={color} />
          )}
        </svg>
        {forecast && (
          <div aria-hidden="true" className="gl-projection-axis">
            <span>−{interval(span)}</span>
            <span style={{ left: pct(width / 10) }}>Now</span>
            <span>+{interval(forecast.span)}</span>
          </div>
        )}
        {limit && (
          <span className="gl-chart-limit" aria-hidden="true" style={{ top: pct((limitY * 100) / height) }}>
            {limit}
          </span>
        )}
        {cursor >= 0 && last && (
          <>
            <span className="gl-marker-line" style={{ left: pct(x(last[0]) / 10) }} />
            <span
              className="gl-marker-note"
              style={{ left: 'clamp(74px,' + pct(x(last[0]) / 10) + ',calc(100% - 74px))' }}
            >
              {stamp}
            </span>
          </>
        )}
      </div>
      {legend && (
        <div className="gl-legend gl-sensors">
          {legend.map(({ name, color, text }) => (
            <span key={name}>
              <i style={{ background: color }} />
              {text}
            </span>
          ))}
          {forecast && <span><i className="gl-pickup-key" />Expected pickup · in {age(forecast.wait)}</span>}
        </div>
      )}
    </div>
  )
}

// The timeline is ordered by start time. Slots are capacity, without persistent
// IDs, so reuse the first free track and keep concurrent runs on separate tracks.
function slotTracks(events) {
  const tracks = []
  for (const run of events) {
    if (run.kind !== 'run' || run.agent_type !== 'worker') continue
    const free = tracks.find((track) => (track.at(-1).finish ?? Infinity) <= run.start)
    if (free) free.push(run)
    else tracks.push([run])
  }
  return tracks
}

const eventClock = new Intl.DateTimeFormat(undefined, { dateStyle: 'medium', timeStyle: 'medium' })
const eventTime = (r) => eventClock.format(r.at * 1000)
function actorName(actor) {
  if (!actor) return 'Unknown'
  return ['operator', 'scheduler', 'supervisor'].includes(actor) ? title(actor) : label(actor)
}

function statusChange(r) {
  const { pipeline, step, result, destination, state, target } = r.details
  const position = (route, node, status) =>
    [status, [route, node].filter(Boolean).join(' / ')].filter(Boolean).join(' · ')
  return {
    change: result || r.details.cause || eventName({ kind: r.event, card: r.card }),
    from: position(pipeline, step, r.details.from_status),
    to: target || position(destination, state, r.details.to_status),
    initiator: actorName(r.initiator),
  }
}

function statusSummary(r) {
  const { change, from, to, initiator } = statusChange(r)
  const steps = [from, to].filter(Boolean).join(' → ')
  return ['Status change', change, steps, initiator].filter(Boolean).join(' · ')
}

function StatusDetails({ event }) {
  const { change, from, to, initiator } = statusChange(event)
  return (
    <Pairs
      items={[
        ['Change', change],
        ...(from ? [[to ? 'From' : 'Step', from]] : []),
        ...(to ? [['To', to]] : []),
        ['Initiated by', initiator],
        ...(event.actor && event.actor !== event.initiator ? [['Recorded by', actorName(event.actor)]] : []),
        ...(event.run ? [['Run', event.run]] : []),
      ]}
    />
  )
}

function standaloneRun(r) {
  return r.kind === 'run' && !r.project && r.agent_type === 'worker' && !r.card && !r.job
}

function TimelineList({ stats, projects, select }) {
  const [q, set] = useState('')
  const [limit, more] = useState(40)
  const cards = new Map(stats.lanes.map((c) => [c.id, c]))
  const projectNames = new Map(projects.map((p) => [p.id, p.name]))
  const rows = stats.timeline
    .map((r) => {
      const source = standaloneRun(r)
        ? 'Standalone Ollama'
        : cardLabel(cards.get(r.card)) || r.job || label(r.worker) || 'Installation'
      const project = r.project ? projectNames.get(r.project) || 'Previous project' : 'Installation'
      const summary =
        r.kind === 'run'
          ? [label(r.worker), runOutcome(r), runDuration(r, stats.now), runUsage(r, stats.disk)].join(' · ')
          : r.kind === 'status'
            ? statusSummary(r)
            : (r.kind === 'skip' ? 'Skipped' : 'Launch refused') + ' · ' + skipReason(r.reason)
      return { r, source, project, summary }
    })
    .sort((a, b) => b.r.at - a.r.at)
    .filter((row) =>
      matchesSearch(q, row.source, row.r.card, row.project, row.summary),
    )
  return (
    <Panel
      name="Timeline events"
      sub="Newest first. Inspect a status change, a run and its session, or a reason work did not start."
      action={
        <div className="gl-row">
          <SearchFilter
            label="Find a timeline event"
            placeholder="Agent, card, change or reason"
            summary={rows.length + ' events'}
            value={q}
            change={(value) => {
              set(value)
              more(40)
            }}
          />
        </div>
      }
    >
      {/* Keep the same inert ancestor as Filter replaces the event rows. */}
      <div className="gl-timeline-events">
        {rows.slice(0, limit).map(({ r, source, project, summary }, i) => (
          <div key={r.id || r.at + '-' + i} className="gl-line">
            <time>{eventTime(r)}</time>
            <div className="gl-grow">
              <b>{source}</b>
              <p>
                {project} · {summary}
              </p>
            </div>
            <Button
              aria-label={'Inspect ' + source + ' · ' + summary + ' · ' + eventTime(r)}
              onClick={() => select(r)}
            >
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
      </div>
    </Panel>
  )
}

function interval(seconds) {
  if (seconds % 86400 === 0) return seconds / 86400 + 'd'
  if (seconds % 3600 === 0) return seconds / 3600 + 'h'
  if (seconds % 60 === 0) return seconds / 60 + 'm'
  return age(seconds)
}

function TokenChart({ stats, color }) {
  const { points, series, width } = tokenUsage(stats)
  const gap = incompleteTokens(stats.usage) ? ' · incomplete' : ''
  const max = Math.max(1, ...points.map(([, total]) => total))
  const baseline = new Float64Array(points.length)
  const areas = []
  for (const [agent, values] of series) {
    // Each step spans the whole bucket. Stack on the previous agents' totals.
    let path = ''
    const dx = 1000 / points.length
    values.forEach((value, i) => {
      if (!value) return
      const height = (35 * value) / max
      path += 'M' + i * dx + ' ' + (40 - baseline[i]) + 'v-' + height + 'h' + dx + 'v' + height + 'Z'
      baseline[i] += height
    })
    areas.push(<path key={agent} fill={color(agent)} d={path} />)
  }
  const amount = (n) => count(Math.round(n * 10) / 10)
  function describe(i) {
    if (!points.length) return 'No token totals' + gap
    if (i < 0) return '≈ ' + amount(points.reduce((sum, p) => sum + p[1], 0)) + ' tokens in view' + gap
    const parts = [...series]
      .filter(([, values]) => values[i] > 0)
      .map(([agent, values]) => label(agent) + ' ' + amount(values[i]))
    return [amount(points[i][1]) + ' tokens', ...parts].join(' · ') + gap
  }
  return (
    <Chart
      stats={stats}
      points={points}
      caption={'Estimated tokens per ' + interval(width)}
      describe={describe}
      areas={areas}
    />
  )
}

const pickupTime = new Intl.DateTimeFormat(undefined, {
  day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit', second: '2-digit',
})

function quotaForecast(stats, key, window, allowance) {
  const schedule = stats.codex_schedule
  if (!allowance || schedule?.quota_window !== key || schedule.pickup_at <= stats.now) return
  const wait = schedule.pickup_at - stats.now
  // Give the projection its own labelled scale. A week-long wait should
  // leave the past 15 minutes legible, with no invented history samples.
  const span = [300, 900, 1800, 3600, 7200, 14400, 21600, 43200, 86400, 172800, 345600, 604800]
    .find((seconds) => seconds >= wait * 1.05) ?? Math.ceil(wait * 1.05 / 86400) * 86400
  const label = pickupTime.format(schedule.pickup_at * 1000)
  const check = schedule.next_check_at <= stats.now ? 'Recheck due' : 'Next check ' + format(schedule.next_check_at)
  const duration = window?.minutes * 60
  const reset = window?.resets_at - stats.now
  const allowed = (seconds) => allowance * (1 + (seconds - reset) / duration)
  const projection = window?.threshold != null && reset > 0
    ? { used: 100 - window.remaining, end: Math.min(reset, span), allowed }
    : null
  return { wait, span, label, check, projection }
}

function QuotaProjection({ forecast, left, height, y, color }) {
  const { span, wait, projection } = forecast
  const x = (seconds) => left + (seconds * (1000 - left)) / span
  const bar = x(wait)
  return (
    <g>
      <rect x={left} y="0" width={1000 - left} height={height} fill="var(--tint)" />
      {projection && (
        <g strokeWidth="1.5" strokeDasharray="3 4">
          <line x1={left} x2={x(projection.end)} y1={y(projection.used)} y2={y(projection.used)}
            stroke={color} vectorEffect="non-scaling-stroke" />
          <line x1={left} x2={x(projection.end)} y1={y(projection.allowed(0))} y2={y(projection.allowed(projection.end))}
            stroke="var(--gl-red)" vectorEffect="non-scaling-stroke" />
        </g>
      )}
      <line className="gl-pickup-bar" x1={bar} x2={bar} y1="0" y2={height}
        stroke="var(--accent)" strokeWidth="3" vectorEffect="non-scaling-stroke" />
    </g>
  )
}

function QuotaCharts({ stats, allowance, pollMinutes }) {
  const samples = stats.samples
  if (!stats.codex_schedule && !samples.some((s) => s.quotas?.codex)) return null
  return (
    <>
      <div className="gl-group">
        {allowance ? 'Codex quota used · shared · ' + count(allowance) + '% allowance' : 'Codex quota remaining · shared'}
      </div>
      {['primary', 'secondary'].map((key) => {
        const points = []
        let minutes, reset, latest
        let max = 100
        let missing = false
        for (const sample of samples) {
          if (!sample.quotas?.codex) continue // A machine-only tick between quota polls.
          const window = sample.quotas?.codex?.[key]
          latest = window
          if (window?.remaining == null) {
            missing = true
            continue
          }
          const gap = missing || minutes !== window.minutes || reset !== window.resets_at
          const values = { Used: 100 - window.remaining, 'Allowed so far': window.threshold }
          // Allow the same 15 seconds of scheduler jitter as timer admission.
          const cadence = sample.poll_seconds ?? (pollMinutes || 1) * 60
          points.push([sample.at, window.remaining, gap, values, cadence + 15])
          max = Math.max(max, window.threshold ?? 0)
          reset = window.resets_at
          minutes = window.minutes
          missing = false
        }
        const forecast = quotaForecast(stats, key, latest, allowance)
        if (!points.length && key === 'secondary' && !forecast) return null
        const duration = minutes && interval(minutes * 60)
        const color = key === 'primary' ? 'var(--gl-blue)' : 'var(--gl-green)'
        const paced = allowance > 0 && points.length > 0
        const projected = forecast?.projection
        if (projected) max = Math.max(max, projected.allowed(projected.end))
        return (
          <Chart
            key={key}
            stats={stats}
            points={points}
            caption={'Codex ' + key + (duration ? ' · ' + duration : '')}
            forecast={forecast}
            unit="%"
            color={color}
            max={max}
            lines={paced ? [
              { name: 'Used', color },
              { name: 'Allowed so far', color: 'var(--gl-red)', dashed: true },
            ] : undefined}
            describe={paced ? (i) => count(points.at(i)[1]) + ' % remaining' : undefined}
          />
        )
      })}
    </>
  )
}

function TemperatureChart({ stats, threshold }) {
  const sensors = new Map()
  const points = []
  let min = 0
  let missing = false
  for (const { at, cpu_temperatures_c: readings } of stats.samples) {
    if (!readings || !Object.keys(readings).length) {
      missing = true
      continue
    }
    const values = Object.values(readings)
    min = Math.min(min, ...values)
    points.push([at, Math.max(...values), missing, readings])
    missing = false
    for (const name of Object.keys(readings)) {
      if (!sensors.has(name)) {
        const color = 'hsl(' + ((sensors.size * 137.5 + 205) % 360) + ' 65% 45%)'
        sensors.set(name, { name, color })
      }
    }
  }
  if (!points.length) return null
  return (
    <Chart
      stats={stats}
      points={points}
      min={min}
      lines={[...sensors.values()]}
      caption="CPU temperature"
      unit="°C"
      threshold={threshold}
    />
  )
}

function HealthCharts({ stats, projects, limits }) {
  const disks = new Map()
  for (const sample of stats.samples) {
    for (const [device, disk] of Object.entries(sample.workspace_disks || {})) {
      const owners = projects.filter((p) => disk.projects.includes(p.id))
      if (!owners.length) continue
      if (!disks.has(device)) disks.set(device, { names: new Set(), points: [] })
      const series = disks.get(device)
      owners.forEach((p) => series.names.add(p.name))
      series.points.push([sample.at, disk.free_mib])
    }
  }
  return (
    <>
      <div className="gl-group">Machine health · shared</div>
      {!stats.samples.length && (
        <p>
          No measurements in this interval. Look at Settings → System for the scheduler and
          retention limits.
        </p>
      )}
      {readings.map(([key, name, unit, color, limit]) => {
        const points = stats.samples.map((r) => [r.at, r[key]]).filter((r) => r[1] != null)
        return (
          <Chart
            key={key}
            stats={stats}
            points={points}
            caption={disks.size && key === 'disk_mib' ? 'Hermes free disk' : name}
            unit={unit}
            color={color}
            threshold={limits[limit]}
            max={key === 'cpu_percent' ? 100 : undefined}
          />
        )
      })}
      {[...disks].map(([device, { names, points }]) => (
        <Chart
          key={device}
          stats={stats}
          points={points}
          caption={'Scratch disk free space · ' + [...names].join(', ') + (disks.size > 1 ? ' · ' + device : '')}
          unit="MiB"
          color="var(--gl-teal)"
          threshold={limits.disk_mib}
        />
      ))}
      <TemperatureChart stats={stats} threshold={limits.cpu_temperature_c} />
    </>
  )
}

function TimelineGroup({ name, project, folded, onToggle, children }) {
  const Heading = project ? 'h5' : 'h4'
  const label = project ? name + ' · ' + project : name
  return (
    <div className={project ? 'gl-timeline-section' : 'gl-timeline-group'}>
      <Heading>
        <button
          type="button"
          className="gl-text-btn gl-fold"
          aria-label={label}
          title={label}
          aria-expanded={!folded}
          onClick={onToggle}
        >
          <Icon name="right" />
          <span className="gl-truncate">{name}</span>
        </button>
      </Heading>
      {!folded && children()}
    </div>
  )
}

function TimelineProject({ project, stats, folded, onFold, lane, track }) {
  const events = stats.timeline.filter((r) => r.project === project.id)
  function toggle(section) {
    onFold({ ...folded, [section]: !folded[section] })
  }
  function section(name, rows) {
    return (
      <TimelineGroup name={name} project={project.name} folded={folded[name]} onToggle={() => toggle(name)}>
        {rows}
      </TimelineGroup>
    )
  }
  function taskRows() {
    const tasks = stats.lanes.filter((r) => r.project === project.id && (!stats.runningOnly || r.running_worker))
    if (!tasks.length) {
      return <p>{stats.runningOnly ? 'No cards in this interval are running now.' : 'No cards in this interval.'}</p>
    }
    return tasks.map((row) => lane(events.filter((r) => r.card === row.id), row.title, row))
  }
  function runRows() {
    const jobs = new Set()
    for (const row of [...stats.jobs, ...events]) {
      if (row.project === project.id && row.job) jobs.add(row.job)
    }
    if (!jobs.size) {
      return project.id
        ? <p>No scheduled runs in this interval.</p>
        : <p>No installation Staff activity in this interval.</p>
    }
    return [...jobs].map((name) => {
      const rows = events.filter((r) => r.job === name)
      return lane(rows, name, null, rows.some((r) => r.config?.topic) ? null : 'Schedule')
    })
  }
  function slotRows() {
    const slots = slotTracks(events)
    return (
      <div className="gl-axis-row">
        <div>
          <b>Worker slots</b>
          <p>Peak {slots.length} · Limit {project.slots}</p>
          {slots.map((runs, i) => (
            <small key={i}>
              {slots.length > 1 && 'Track ' + (i + 1) + ' · '}{tokenText(laneTokens(runs), ' tokens')}
            </small>
          ))}
        </div>
        <div className="gl-slot-tracks">
          {slots.map((runs, i) => track('Worker slots · ' + (i + 1), runs, { slot: true }))}
          {!slots.length && <div className="gl-track" />}
        </div>
      </div>
    )
  }
  return (
    <TimelineGroup name={project.name} folded={folded.project} onToggle={() => toggle('project')}>
      {() => project.id ? (
        <>
          {section('Tasks', taskRows)}
          {section('Runs', runRows)}
          {section('Stats', slotRows)}
        </>
      ) : runRows()}
    </TimelineGroup>
  )
}

function agentColors(usage) {
  const colors = new Map()
  let custom = 0
  for (const { worker } of usage) {
    if (colors.has(worker)) continue
    const color = Object.hasOwn(names, worker)
      ? paint(worker)
      : 'hsl(' + ((custom++ * 137.5 + 325) % 360) + ' 60% 41%)'
    colors.set(worker, color)
  }
  return colors
}

function TimelineGraph({ stats, projects, folded, setFolded, select, showGroup, onTaskFocus }) {
  const { open, state } = useApp()
  const colors = agentColors(stats.usage)
  const color = (agent) => colors.get(agent)
  const standalone = stats.timeline.filter(standaloneRun)
  const titlesByCard = new Map(stats.lanes.map((c) => [c.id, cardLabel(c)]))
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
            const end = r.kind === 'run' ? r.finish ?? stats.now : r.at
            return time + radius >= r.at && time - radius <= end
          })
    const choices = near.length ? near : events
    if (choices.length === 1) select(choices[0])
    else showGroup({ name, events: choices })
  }
  function track(name, events, { card, slot } = {}) {
    return (
      <div className="gl-track" key={name}>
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
              if (r.kind === 'status') {
                return (
                  <span
                    key={'status-' + r.seq}
                    className="gl-block status"
                    title={statusSummary(r) + ' · ' + eventTime(r)}
                    style={{ left: pct(x(r.at)) }}
                  />
                )
              }
              const run = r.kind === 'run'
              const source = slot && (titlesByCard.get(r.card) || r.job || 'Previous card')
              const short = Object.hasOwn(compact, r.worker) ? compact[r.worker] : r.worker
              const report = run && tokenReport(r)
              const measured = report && report.tokens != null
              const text =
                (source ? source + ' · ' : '') +
                (run
                  ? label(r.worker) + ' · ' + runDuration(r, stats.now) + ' · ' + runUsage(r, stats.disk)
                  : title(r.kind) + ' · ' + reasonLabel(r.reason)) +
                ' · ' +
                eventTime(r)
              return (
                <span
                  key={r.id || i}
                  className={'gl-block ' + r.kind + (r.finish != null ? '' : ' live') + (measured ? ' measured' : '')}
                  title={text}
                  style={
                    run
                      ? { ...position(r.start, r.finish ?? stats.now), '--agent': color(r.worker) }
                      : { left: pct(x(r.at)) }
                  }
                >
                  {run && (
                    <>
                      <span>
                        {measured && tokenText(report, ' tokens') + ' · '}
                        {label(r.worker)}
                        {source && ' · ' + source}
                        {r.card && ' · Disk now ' + cardDisk(stats.disk, r.card)}
                      </span>
                      <span className="gl-short-role">
                        {measured ? (
                          <>
                            {shortCount.format(report.tokens)}{report.token_status !== 'complete' && '?'}
                            <b> {short}</b>
                          </>
                        ) : (
                          source || short
                        )}
                      </span>
                    </>
                  )}
                </span>
              )
            })}
          </button>
        )}
      </div>
    )
  }
  function lane(events, name, card, source = 'Schedule') {
    const report = laneTokens(events)
    const hint = card && taskHint(card, report, stats.disk)
    const progress = card && !card.deleted && cardSummary(card, state.catalog)
    return (
      <div
        className={card ? 'gl-axis-row gl-task-row' : 'gl-axis-row'}
        key={card ? card.id : 'job-' + name}
        onFocus={card && stats.runningOnly ? onTaskFocus : undefined}
      >
        <div className="gl-lane-name">
          {card ? (
            <>
              <div className="gl-task-label">
                <CardRef name={card.name} />
                {card.deleted ? (
                  <b className="gl-truncate" title={hint}>{name}</b>
                ) : (
                  <button
                    className="gl-text-btn gl-truncate"
                    title={hint}
                    onClick={() => open('card', { card: card.id, project: card.project })}
                  >
                    {name}
                  </button>
                )}
              </div>
              {progress && (
                <p className="gl-truncate" title={progress}>
                  {progress}
                </p>
              )}
            </>
          ) : (
            <>
              <b title={name}>{name}</b>
              {source && <p>{source}</p>}
            </>
          )}
          {report && <small>{tokenText(report, ' tokens')}</small>}
        </div>
        {track(cardLabel(card) || name, events, { card })}
      </div>
    )
  }
  return (
    <Panel
      name="Timeline"
      sub="Select a block or mark for details. Focus a lane and press Enter to inspect its events."
    >
      <div className="gl-line">
        <Help title="How do I read this timeline?">
          <p>
            Select a project name on the left to fold or expand it. Within each project, use Tasks for
            cards, Runs for scheduled jobs and Stats for Worker slots. Press Enter or Space to toggle
            a heading. Use Shared statistics to hide or show token estimates, remaining quota
            and machine health together. Folding leaves token totals unchanged.
          </p>
          <p>
            Thin lines on a task mark status changes. Inspect one to see what changed and who initiated it.
            Stripes mark waiting time, diamonds mark refused starts and orange lines mark skipped
            schedules. Overlapping Workers appear on separate tracks. Folding Tasks or Runs keeps
            their runs in Stats. Staff use no slots.
          </p>
          <p>
            The second line shows the latest outcome, destination and status, even in a past interval.
            Select the card name to copy it. Hover over the title for work and wait times, disk usage and tokens
            for whole runs overlapping this interval. Card disk shows the latest size of the whole
            card scratch directory across all Workers, even when viewing an earlier run.
          </p>
          <p>
            Lane counts include whole overlapping runs. Press Enter on a lane to inspect each turn.
            A question mark flags an incomplete or uncertain count in a short block.
            Token areas estimate consumption by spreading each reported total evenly over its run.
            Colors stack when agents overlap. Runs without reports are omitted. Codex percentages
            show the quota left in each account window. With an allowance in Settings → System,
            compare usage with the dashed red line showing how much is allowed so far.
            While waiting, the shaded area has its own time scale starting now. The vertical bar
            marks the expected pickup across all windows if usage stays unchanged. Each check can move it.
          </p>
          <p>
            Machine charts show the latest value in the interval. Dashed red lines start with the current
            limits from Settings → System, even in earlier intervals. Point, tap or focus a chart and use
            the arrow keys to inspect readings. Home and End go to the first and last values.
            When CPU sensors are available, the temperature chart shows each sensor and reports
            the hottest reading at the selected time.
          </p>
        </Help>
      </div>
      {!stats.timeline.length && (
        <div className="gl-line">
          <p>No events here yet. Try a longer interval or check the project’s schedules.</p>
        </div>
      )}
      <div className="gl-legend">
        {[...colors.keys()].map((name) => (
          <span key={name}>
            <i style={{ background: color(name) }} />
            {label(name)}
          </span>
        ))}
        <span>
          <i className="gl-stripe" />
          Waiting
        </span>
        <span>
          <i className="gl-status" />
          Status change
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
          {projects.map((proj) => (
            <TimelineProject
              key={proj.id}
              project={proj}
              stats={stats}
              folded={folded[proj.id] || {}}
              onFold={(next) => setFolded({ ...folded, [proj.id]: next })}
              lane={lane}
              track={track}
            />
          ))}
          {!!standalone.length && lane(standalone, 'Standalone Ollama', null, 'Installation')}
          <TimelineGroup
            name="Shared statistics"
            folded={folded.shared}
            onToggle={() => setFolded({ ...folded, shared: !folded.shared })}
          >
            {() => (
              <>
                <TokenChart stats={stats} color={color} />
                <QuotaCharts
                  stats={stats}
                  allowance={state.settings.codex_allowance_percent}
                  pollMinutes={state.cron.minutes}
                />
                <HealthCharts stats={stats} projects={projects} limits={state.settings} />
              </>
            )}
          </TimelineGroup>
        </div>
      </div>
    </Panel>
  )
}

function Timeline({ stats: data, projects, list, folded, setFolded, project, runningOnly, runningFilter }) {
  const { open } = useApp()
  const disk = useQuery('workspace_usage', { project }, 60000)
  const stats = { ...data, disk, runningOnly }
  const [selected, select] = useState()
  const [group, showGroup] = useState()
  const onTaskFocus = useFocusFallback(runningFilter)
  return (
    <>
      {list ? (
        <TimelineList stats={stats} projects={projects} select={select} />
      ) : (
        <TimelineGraph
          stats={stats}
          projects={projects}
          folded={folded}
          setFolded={setFolded}
          select={select}
          showGroup={showGroup}
          onTaskFocus={onTaskFocus}
        />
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
              : selected.kind === 'status'
                ? 'Status change'
                : selected.kind === 'refusal'
                  ? 'Launch refused'
                  : 'Occurrence skipped'
          }
          close={() => select()}
        >
          <p>
            {eventTime(selected)} ·{' '}
            {standaloneRun(selected) ? 'Installation · Standalone Ollama' : (
              <>
                {projects.find((p) => p.id === selected.project)?.name || 'Previous project'} ·{' '}
                {cardLabel(stats.lanes.find((c) => c.id === selected.card)) || selected.job || label(selected.worker)}
              </>
            )}
          </p>
          {(selected.kind === 'refusal' || selected.kind === 'skip') && (
            <div className="gl-advice">
              {skipReason(selected.reason)}{' '}
              {selected.kind === 'refusal'
                ? 'Review machine limits in Settings → System.'
                : 'There is no backlog. Check Schedules to request a new run.'}
            </div>
          )}
          <div className="gl-pad">
            {selected.kind === 'run' ? (
              <>
                <Pairs
                  items={[
                    ['Run', selected.id],
                    ['Outcome', runOutcome(selected, true)],
                    ['Duration', runDuration(selected, stats.now)],
                    ['Tokens', tokenText(tokenReport(selected))],
                    ...(selected.card ? [['Card disk now', cardDisk(disk, selected.card)]] : []),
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
                        project: selected.project,
                        card: stats.lanes.find((x) => x.id === selected.card && !x.deleted)?.id,
                      })
                    }
                  >
                    View session
                  </Button>
                </div>
              </>
            ) : selected.kind === 'status' ? (
              <StatusDetails event={selected} />
            ) : (
              <Pairs
                items={Object.entries(selected.details || { reason: selected.reason, job: selected.job })
                  .filter(([, v]) => v != null)
                  .map(([k, v]) => [
                    titles[k] || k,
                    k === 'reason' ? reasonLabel(v) : k === 'pickup_at' ? pickupTime.format(v * 1000) : String(v),
                  ])}
              />
            )}
          </div>
        </Sheet>
      )}
    </>
  )
}

const usageMetrics = [
  ['runs', 'Runs', count],
  ['seconds', 'Working', age],
  ['tokens', 'Tokens', count],
  ['cost', 'Cost', (value) => (value == null ? '—' : value.toFixed(3))],
  ['changes', 'Rework', count],
  ['retries', 'Resends', count],
]
const percent = new Intl.NumberFormat(undefined, { style: 'percent', maximumFractionDigits: 1 })

function shareLabel(share) {
  if (share < 0.001) return '<' + percent.format(0.001)
  if (share > 0.999 && share < 1) return '>' + percent.format(0.999)
  return percent.format(share)
}

function UsagePie({ usage, colors, metric, name, formatValue }) {
  const amounts = new Map()
  for (const row of usage) {
    const value = row[metric]
    if (value > 0) amounts.set(row.worker, (amounts.get(row.worker) || 0) + value)
  }
  if (!amounts.size) return null

  const total = [...amounts.values()].reduce((sum, value) => sum + value, 0)
  let offset = 0
  const stops = []
  const legend = []
  for (const [worker, value] of amounts) {
    const color = colors.get(worker)
    const start = offset
    offset += value
    stops.push(`${color} ${pct((100 * start) / total)} ${pct((100 * offset) / total)}`)
    legend.push(
      <li key={worker}>
        <i style={{ background: color }} />
        <span>{label(worker)}</span>
        <small>{formatValue(value)}</small>
        <b>{shareLabel(value / total)}</b>
      </li>,
    )
  }
  return (
    <figure aria-label={name}>
      <figcaption>
        {name} · {formatValue(total)}
        {metric === 'tokens' && incompleteTokens(usage) && ' · incomplete'}
      </figcaption>
      <div
        className="gl-pie"
        aria-hidden="true"
        style={{ background: `conic-gradient(${stops.join(',')})` }}
      />
      <ul>{legend}</ul>
    </figure>
  )
}

function Usage({ stats }) {
  const { state } = useApp()
  const colors = agentColors(stats.usage)
  const incomplete = incompleteTokens(stats.usage)
  const skipped = stats.occurrences.filter((x) => x.outcome === 'skipped')
  const pn = (p) => projectName(state, p)
  return (
    <>
      <Panel
        name="Agent usage"
        sub="Charts combine agents with the same name across projects. Working time counts only the selected interval. Tokens and costs include available reports for entire runs that overlap it. A dash means cost was unavailable."
      >
        {incomplete && (
          <div className="gl-token-warning gl-advice" role="status">
            <b>Token totals and shares are incomplete.</b> Only available counts are included.
            Check Events for missing, partial, unknown or pending reports.
          </div>
        )}
        {!!stats.usage.length && (
          <div className="gl-usage-pies">
            {usageMetrics.map(([metric, name, formatValue]) => (
              <UsagePie
                key={metric}
                usage={stats.usage}
                colors={colors}
                metric={metric}
                name={name}
                formatValue={formatValue}
              />
            ))}
          </div>
        )}
        <ListTable
          region="Agent usage"
          name="Agent usage by project"
          rows={stats.usage}
          rowKey={(x) => x.project + x.worker}
          columns={[
            { label: 'Agent', render: (x) => <><b>{label(x.worker)}</b><p>{pn(x.project)}</p></> },
            ...usageMetrics.map(([metric, label, formatValue]) => ({
              label,
              render: (row) => metric === 'tokens' ? tokenText(row) : formatValue(row[metric]),
            })),
          ]}
        />
        {stats.usage.length ? (
          <div className="gl-line">
            <p>
              Rework counts requests for changes. A resend is a retry after a missing or invalid response. An
              unmarked zero is a measured count.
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
              {cardLabel(c)}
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
        <ListTable
          region="Invalid Worker replies"
          name="Reply validation"
          rows={failures}
          rowKey={(r, i) => r.run + '-' + i}
          columns={[
            { label: 'Attempt', render: (r) => (
              <>
                #{r.attempt} · {format(r.at, true)}
                {projects.length > 1 && (
                  <p>{projects.find((p) => p.id === r.project)?.name || id(r.project)}</p>
                )}
              </>
            ) },
            { label: 'Pipeline and step', render: (r) => (
              <>
                {r.pipeline ? r.pipeline + ' / ' + r.step : 'Schedule'}
                <p>{r.revision}</p>
              </>
            ) },
            { label: 'Worker and prompt', render: (r) => (
              <>
                {r.worker} · {r.version}
                <p>
                  {r.harness} · {r.model || 'Default'} · {r.effort}
                </p>
              </>
            ) },
            { label: 'Problem', render: (r) => (
              <>
                {title(r.category)}
                <p>
                  <code>{r.field}</code>
                </p>
              </>
            ) },
            { label: 'Outcome', render: (r) => (
              <>
                <Tag value={r.outcome}>{r.outcome}</Tag>
              </>
            ) },
            { label: 'Details', render: (r) => (
              <>
                <CardRef name={r.card_name} />
                <RunLink run={r.run} card={r.card}>
                  View log
                </RunLink>
              </>
            ) },
          ]}
        />
      )}
    </Panel>
  )
}

const timeWindow = new Intl.DateTimeFormat(undefined, { dateStyle: 'short', timeStyle: 'short' })
const tabs = ['Timeline', 'Events', 'Usage', 'Replies', 'Runs and skips', 'Event journal']

export function Stats() {
  const { state, destination, projectScope: scope } = useApp()
  const [span, zoom] = useState(21600)
  const [step, shift] = useState(0)
  const [view, set] = useState(destination?.tab || 'Timeline')
  const [folded, setFolded] = useState({})
  const runningFilter = useRef()
  const [runningOnly, setRunningOnly] = useState(!!destination?.running)
  const history = view === 'Runs and skips' || view === 'Event journal'
  const data = useQuery(history ? null : 'stats', { project: scope, span, step }, 15000)
  const projects = state.projects
    .filter((p) => !scope || scope === p.id)
    .map((p) => ({ ...p, name: projectName(state, p.id) }))
  if (!scope) projects.push({ id: '', name: 'Installation Staff' })
  return (
    <Tabs
      label="Statistics"
      focusOnMount={!!destination?.running}
      items={tabs}
      selected={view}
      choose={set}
    >
      <h2 className="gl-sr">Stats · {view}</h2>
      {!history && (
        <div className="gl-row gl-time-window">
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
          {view === 'Timeline' && (
            <Check inputRef={runningFilter} checked={runningOnly} onChange={setRunningOnly}>
              Running tasks only
            </Check>
          )}
          {data && (
            <small>
              {timeWindow.formatRange(data.start * 1000, data.end * 1000)} · {timeWindow.resolvedOptions().timeZone}
            </small>
          )}
          <div className="gl-row gl-toolbar-links">
            <Doc topic="stats">Guide</Doc>
            <Doc topic="limits">Limits</Doc>
          </div>
        </div>
      )}
      {history ? (
        <Runs key={scope} scope={scope} journal={view === 'Event journal'} />
      ) : data ? (
        view === 'Replies' ? (
          <Replies stats={data} projects={projects} />
        ) : view !== 'Usage' ? (
          <Timeline
            key={[scope, step, span].join()}
            project={scope}
            stats={data}
            projects={projects}
            folded={folded}
            setFolded={setFolded}
            runningOnly={runningOnly}
            runningFilter={runningFilter}
            list={view === 'Events'}
          />
        ) : (
          <Usage stats={data} />
        )
      ) : (
        <Empty>Loading statistics…</Empty>
      )}
    </Tabs>
  )
}
