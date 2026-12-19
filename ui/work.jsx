import React, { useEffect, useRef, useState } from 'react'
import {
  Button,
  Check,
  Doc,
  Empty,
  Heading,
  Help,
  IssueList,
  Problem,
  useDismiss,
  Icon,
  Input,
  IntakeOff,
  hasIntake,
  Link,
  LogLink,
  RunLink,
  Pairs,
  Panel,
  Sheet,
  Tag,
  age,
  copy,
  format,
  id,
  label,
  paint,
  states,
  skipReason,
  title,
  useApp,
  useQuery,
} from './common'
import { operationName } from './diagnostics'

const activityNames = {
  'card.tracking': 'Task converted to an umbrella',
  'plan.updated': 'Architect plan updated',
  'plan.reconsider': 'New assessment needed',
  'plan.evidence': 'New planning evidence',
  'plan.verification': 'Integrated result ready for QA',
  'plan.triggered': 'Architect pass requested',
  'report.review': 'Report sent to the Architect',
  'report.proposed': 'Architect proposal ready for your decision',
  'card.edit': 'Card edited',
  'card.dependencies': 'Prerequisites updated',
  'card.take': 'Operator took control',
  'card.release': 'Card returned to workflow',
  'card.park': 'Card parked',
  'card.unpark': 'Card unparked',
  'card.restart': 'Card restarted',
  'card.delete': 'Card deleted',
  'card.terminate': 'Stop requested',
  'card.retry': 'Retry requested',
  'card.route': 'Card returned to a Worker',
  'card.repair': 'Pipeline repaired',
  'card.accept': 'Operator approval recorded',
  'card.close': 'Card closed',
  'card.question': 'Question for the operator',
  'session.input': 'Message queued',
  'session.discard': 'Queued message discarded',
  'admission.refused': 'Launch refused',
  'schedule.skipped': 'Scheduled run skipped',
  'sync.completed': 'Backup synchronized',
  'sync.failed': 'Backup sync failed',
  'profile.refreshed': 'Profile reloaded',
  'project.label': 'Issue labeled',
  'run.terminate': 'Stop requested',
}
const eventName = (kind) => (Object.hasOwn(activityNames, kind) ? activityNames[kind] : title(kind))
const eventReason = (event) => {
  const reason = event.details.reason
  return reason && ['admission.refused', 'schedule.skipped'].includes(event.kind)
    ? skipReason(reason)
    : reason
}
function EventList({ events }) {
  const { state, open, showLogs } = useApp()
  return events.length ? (
    <div>
      {events.map((x) => {
        const row = state.cards.find((c) => c.id === x.card)
        return (
          <div key={x.seq} className="gl-event">
            <time dateTime={new Date(x.at * 1000).toISOString()}>{format(x.at, true)}</time>
            <span className="gl-dot" style={{ background: paint(x.details.worker || x.actor) }} />
            <div>
              <b>{eventName(x.kind)}</b>{' '}
              {(x.details.worker || x.details.role) && (
                <span> · {label(x.details.worker || x.details.role)}</span>
              )}
              <p>
                {label(x.actor)}
                {!x.project ? ' · Installation' : ''}
                {x.details.job ? ' · ' + x.details.job : ''}
                {x.card && !row ? ' · Previous card ' + id(x.card) : ''}
                {x.details.reason ? ' · ' + eventReason(x) : ''}
                {x.details.result ? ' · ' + x.details.result : ''}
                {x.details.revision ? ' · ' + id(x.details.revision) : ''}
                {x.details.message ? ' · ' + x.details.message : ''}
                {x.kind === 'plan.updated' && x.details.url && (
                  <>
                    {' '}
                    · Priority {x.details.priority} · <Link url={x.details.url}>Read plan</Link>
                  </>
                )}
                {x.kind === 'card.tracking' && x.details.report && (
                  <>
                    {' '}
                    · <Link url={x.details.report}>Earlier report</Link>
                  </>
                )}
              </p>
            </div>
            {row && (
              <button className="gl-text-btn gl-truncate" onClick={() => open('card', { card: row.id })}>
                {row.title}
              </button>
            )}
            {x.run && (
              <Button
                tone="ghost"
                title="View session output"
                aria-label={'View log for ' + (x.details.worker || row?.title || title(x.kind))}
                onClick={() => open('session', { run: x.run, card: row?.id })}
              >
                Log
              </Button>
            )}
            {!x.run && x.log_id && (
              <button
                type="button"
                className="gl-btn ghost"
                aria-label={'View diagnostic log for ' + eventName(x.kind)}
                onClick={() => showLogs({ filter: x.log_action, entry: x.log_id })}
              >
                Log
              </button>
            )}
          </div>
        )
      })}
    </div>
  ) : (
    <Empty>No events in this view.</Empty>
  )
}
export function Activity() {
  const { project, state, go } = useApp()
  const [limit, more] = useState(80)
  const [filter, set] = useState('')
  const events = useQuery('activity', { project: project.id, limit }, 8000)
  const cards = new Map(state.cards.map((c) => [c.id, c.title]))
  const rows = events?.filter((e) =>
    [
      eventName(e.kind),
      eventReason(e),
      label(e.actor),
      label(e.details.worker),
      cards.get(e.card),
      JSON.stringify(e),
    ]
      .join(' ')
      .toLowerCase()
      .includes(filter.trim().toLowerCase()),
  )
  return (
    <>
      <Heading
        name="Activity"
        note={
          <>
            Recent <Doc topic="stats">events</Doc> for {project.config.name} and this installation, newest
            first. Times are local.
          </>
        }
      >
        <LogLink />
        <Button onClick={() => go('Schedules')}>Check schedules</Button>
      </Heading>
      <div className="gl-row gl-filters gl-activity-filters">
        <Input
          type="search"
          placeholder="Card, agent, event or reason"
          label="Filter activity"
          value={filter}
          onChange={set}
        />
        {events && (
          <small role="status">
            {rows.length} of {events.length} loaded events
          </small>
        )}
        {filter && <Button onClick={() => set('')}>Clear filter</Button>}
      </div>
      <Panel>
        {!events ? (
          <Empty>
            <span role="status">Loading activity…</span>
          </Empty>
        ) : !rows.length && filter ? (
          <Empty>
            Nothing matches this filter.{' '}
            {events.length >= limit && limit < 500
              ? 'Clear it or load earlier events.'
              : 'Clear it or try a different term.'}
          </Empty>
        ) : (
          <EventList events={rows} />
        )}
      </Panel>
      {events?.length >= limit && limit < 500 && (
        <Button onClick={() => more(Math.min(500, limit + 80))}>Show earlier events</Button>
      )}
      <p>
        Open a card by its title. Choose Log on a run to read its session. A skipped job waits for the next
        scheduled time. See Schedules for the reason or use Run now when capacity is available.
      </p>
    </>
  )
}
function Runs({ runs }) {
  const { state, open } = useApp()
  return runs.map((r) => {
    const card = state.cards.find((c) => c.id === r.card)
    return (
      <div className="gl-line" key={r.id}>
        <div className="gl-worker">
          <i style={{ background: paint(r.worker) }} />
          {label(r.worker)}
        </div>
        <div className="gl-grow gl-truncate">
          {card?.title || r.job || id(r.card)}
          <p>
            {format(r.start)} · {age((r.finish || state.now) - r.start)} ·{' '}
            {r.awaiting_collection ? 'Reply received · awaiting scheduler' : r.result || r.state}
          </p>
        </div>
        <Button
          tone="small"
          aria-label={'View session · ' + label(r.worker) + ' · ' + format(r.start, true) + ' · View log'}
          onClick={() => open('session', { run: r.id, card: card?.id, info: r })}
        >
          View log
        </Button>
      </div>
    )
  })
}
const currentCard = (r) => !r.closed && r.hold !== 'parked'
const blockedCard = (r) => currentCard(r) && r.blocked && !r.hold
const needsApproval = (r) => ['approval', 'report_decision'].includes(r.state)
function Intake() {
  const { state, project, go, live } = useApp()
  const p = project.config
  const scans = state.schedules.filter(
    (s) => s.project === project.id && p.schedules[s.job]?.agent === 'GitHubManager',
  )
  const scanning = state.active.find((r) => r.project === project.id && r.worker === 'GitHubManager')
  return (
    <div className="gl-stack">
      <h3>{state.cards.length ? 'GitHub intake' : 'Bring in your first issue'}</h3>
      <p>
        On GitHub, open an issue as <b>@{p.operator}</b> and add the <b>{p.label}</b> label. The GitHub
        Manager creates a <Doc topic="cards">card</Doc> on its next scan. Removing the label later leaves the
        card in place. <Doc topic="first">Follow your first issue</Doc>
      </p>
      <p>
        For a larger goal, add <b>umbrella</b> along with <b>{p.label}</b>. The Architect creates and orders
        the work. <Doc topic="planning">Follow a project plan</Doc>
      </p>
      <div className="gl-row">
        {p.repositories.map((r) => (
          <IssueList key={r.name} repository={r.name} intake={p.label} />
        ))}
      </div>
      {!scans.length && <IntakeOff />}
      <div className="gl-row">
        <small>
          {scanning
            ? 'GitHub Manager is scanning now.'
            : !scans.length
              ? null
              : project.paused
                ? 'Scans begin after you start this project.'
                : !live
                  ? 'Automatic scans require an active scheduler.'
                  : scans[0].due <= state.now
                    ? 'Scan due · waiting for the gateway.'
                    : 'Next scan · ' + format(scans[0].due, true) + ' local time'}
        </small>
        {scanning && <RunLink run={scanning.id}>View scan log</RunLink>}
        <button className="gl-text-btn" onClick={() => go('Schedules')}>
          View schedules
        </button>
      </div>
    </div>
  )
}
function ProjectStatus() {
  const { state, project, go, live } = useApp()
  const gm = state.profiles.find((x) => x.project === project.id && x.role === 'GitHubManager' && x.managed)
  const scheduled = hasIntake(project.config)
  const message = state.hermes_paused
    ? 'Hermes is paused for the entire installation.'
    : project.paused
      ? 'No new work starts while this project is paused. Review the team and schedules, then start automation when ready.'
      : !state.cron.enabled
        ? 'The shared scheduler is off. Enable it to check GitHub and dispatch work for unpaused projects.'
        : !live
          ? 'Waiting for the Hermes gateway. Check that the gateway and the Galère cron job are running.'
          : !gm
            ? 'The GitHub Manager profile is missing. Prepare it in Team to scan for issues.'
            : ''
  const first = !state.cards.length
  if (!message && !first && scheduled) return null
  return (
    <div className="gl-panel">
      {message && (
        <div className="gl-line">
          <div className="gl-grow">
            <p>{message}</p>
          </div>
          {state.hermes_paused || (!project.paused && !live) ? (
            <Button onClick={() => go('Settings', 'Installation')}>View installation</Button>
          ) : (
            <Button onClick={() => go('Team')}>Review team</Button>
          )}
        </div>
      )}
      {!first && !scheduled && (
        <div className="gl-line">
          <div className="gl-grow">
            <IntakeOff />
          </div>
          <Button onClick={() => go('Schedules')}>View schedules</Button>
        </div>
      )}
      {first && (
        <div className="gl-line">
          <Intake />
        </div>
      )}
    </div>
  )
}
const priorityOrder = (a, b) =>
  b.effective - a.effective || a.position - b.position || a.created - b.created || a.id.localeCompare(b.id)

function Objectives() {
  const { state, project, go, open } = useApp()
  const objectives = state.cards.filter((r) => currentCard(r) && r.snapshot?.tracking).sort(priorityOrder)
  if (!objectives.length) return null
  const ranked = objectives.filter((r) => !r.hold && r.plan?.priority)
  const tied = ranked.some((r, index) =>
    ranked.slice(0, index).some((o) => o.plan.priority === r.plan.priority),
  )
  const planner = Object.values(project.config.pipelines).find((p) => p.tracking)?.steps[0]
  const scheduled = Object.entries(project.config.schedules).filter(([, j]) => j.agent === planner)
  const latest = state.occurrences.find(
    (r) => r.project === project.id && r.run && scheduled.some(([n]) => r.job === n),
  )
  return (
    <Panel
      name="Project direction"
      sub={
        <>
          <Doc topic="planning">Umbrella issues</Doc> in priority order. Open a plan to see its required
          tasks.
        </>
      }
      action={
        <Button tone="small" onClick={() => go('Schedules')}>
          Planning schedule
        </Button>
      }
    >
      {tied && (
        <p className="gl-line">
          Some goals share a priority. The Architect will review their order on the next planning pass.
        </p>
      )}
      {objectives.map((r) => (
        <div className="gl-line" key={r.id}>
          <div className="gl-grow">
            <button type="button" className="gl-name" onClick={() => open('card', { card: r.id })}>
              {r.title}
            </button>
            <p>
              {r.plan?.url ? (
                <>
                  Priority {r.effective} · {r.plan.remaining.length} of {r.plan.children.length} open in the
                  plan
                  {' · '}
                  <Link url={r.plan.url}>Read plan</Link>
                </>
              ) : (
                'Awaiting the Architect’s first assessment'
              )}
            </p>
            {r.reason && <small>{r.reason}</small>}
          </div>
          <Tag value={r.state} />
        </div>
      ))}
      <div className="gl-line">
        <span className="gl-grow">
          {scheduled.some(([, j]) => j.enabled)
            ? 'The Architect reassesses plans when evidence changes.'
            : 'Automatic planning is off. Enable the Architect in Schedules or use Run now.'}
        </span>
        {latest && <RunLink run={latest.run}>Latest planning log</RunLink>}
      </div>
    </Panel>
  )
}
export function Overview() {
  const { state, project, act, open, go, select, ask, live } = useApp()
  const cards = state.cards
  const p = project.config
  const active = state.active.filter((r) => !r.project || r.project === project.id)
  const background = (state.background || []).filter((x) => !x.project || x.project === project.id)
  const metrics = [
    ['Open cards', cards.filter(currentCard).length, 'Cards', 'Current'],
    ['Worker slots', project.used + ' / ' + p.slots, 'Stats'],
    ['Awaiting approval', cards.filter(needsApproval).length, 'Cards', 'approval'],
    ['Blocked or waiting', cards.filter(blockedCard).length, 'Cards', 'Blocked or waiting'],
  ]
  return (
    <>
      <Heading name={p.name} note={p.repositories.map((x) => x.name + ' · ' + x.branch).join('   /   ')}>
        <Tag tone={project.paused || !live ? 'amber' : 'good'}>
          {project.paused ? 'Paused' : live ? 'Active' : 'Waiting for scheduler'}
        </Tag>
        {project.paused ? (
          <Button tone="primary" icon="play" onClick={() => open('activation', { project: project.id })}>
            Start automation
          </Button>
        ) : (
          <Button
            icon="pause"
            onClick={() => act('pause')}
            title="Stop new work on this project and let active turns finish"
          >
            Pause project
          </Button>
        )}
        <Button icon="plus" onClick={() => open('edit')}>
          New card
        </Button>
      </Heading>
      <ProjectStatus />
      <div className="gl-metrics">
        {metrics.map(([k, v, page, filter]) => (
          <button key={k} onClick={() => go(page, filter)}>
            <span>{k}</span>
            <strong>{v}</strong>
          </button>
        ))}
      </div>
      <Objectives />
      <div className="gl-two">
        <Panel name="Needs your decision" sub="Across all projects">
          {state.notices.map((n) => {
            const other = state.projects.find((x) => x.id === n.project)
            return (
              <div className="gl-line" key={n.id}>
                <div className="gl-grow">
                  <span className="gl-eyebrow">
                    {other?.name || 'Installation'} · {n.kind}
                  </span>
                  <h4>{n.title}</h4>
                  {n.kind === 'proposal' && (
                    <p>Reply on the issue to approve the plan, ask a question or suggest changes.</p>
                  )}
                  <div className="gl-row">
                    {n.url && (
                      <Link url={n.url}>
                        {n.kind === 'proposal'
                          ? 'Read proposal and reply'
                          : n.kind === 'approval'
                            ? 'Review delivery'
                            : n.kind === 'question'
                              ? 'Open question'
                              : 'Open source'}
                      </Link>
                    )}
                    {n.card && (
                      <button
                        className="gl-text-btn"
                        onClick={() => {
                          if (other && other.id !== project.id) select(other.id)
                          open('card', { card: n.card })
                        }}
                      >
                        View card
                      </button>
                    )}
                    {n.kind === 'repair' && (
                      <button className="gl-text-btn" onClick={() => go('Settings', 'Repairs')}>
                        Repair notes
                      </button>
                    )}
                  </div>
                </div>
                {['repair', 'question'].includes(n.kind) && (
                  <Button
                    tone="small"
                    onClick={() =>
                      ask(
                        'Mark as handled',
                        'This clears the reminder in Galère. Answer any question at its source. Card status, merge approval and installed code stay unchanged.',
                        () => act('resolve', { id: n.id }),
                        'primary',
                      )
                    }
                  >
                    Mark as handled
                  </Button>
                )}
              </div>
            )
          })}
          {!state.notices.length && (
            <Empty>
              <Icon name="check" size={22} />
              No decisions pending.
            </Empty>
          )}
        </Panel>
        <Panel
          name="In progress"
          action={
            <button className="gl-text-btn" onClick={() => go('Stats')}>
              Timeline →
            </button>
          }
        >
          <Runs runs={active} />
          {background.map((op) => (
            <div className="gl-line" key={op.id}>
              <div className="gl-grow">
                <strong>{operationName(op.action, op.role)}</strong>
                <p>
                  {op.steps.at(-1)?.name} · {age(state.now - op.start)}
                </p>
              </div>
              <LogLink action={op.action} trace={op.trace} />
            </div>
          ))}
          {!active.length && !background.length && (
            <Empty>{project.paused ? 'Project paused. No active runs.' : 'No active runs.'}</Empty>
          )}
        </Panel>
      </div>
      <Panel
        name="Latest activity"
        action={
          <button className="gl-text-btn" onClick={() => go('Activity')}>
            View all →
          </button>
        }
      >
        <EventList events={state.events.slice(0, 6)} />
      </Panel>
    </>
  )
}

function Pipeline({ row }) {
  const { project } = useApp()
  const snap = row.snapshot || project.config.pipelines[row.pipeline]
  if (!snap) return <Tag value="invalid" />
  const stages = snap.report_worker
    ? ['Report', snap.report_worker, 'Your decision', 'Plan update']
    : [...snap.steps, 'Approval', ...(snap.tracking ? [] : [snap.delivery])]
  const progress = snap.report_worker
    ? row.acceptance
      ? 3
      : row.phase === 'report_decision'
        ? 2
        : 1
    : row.step + (row.acceptance ? 1 : 0) + (['verify', 'closed'].includes(row.phase) ? 1 : 0)
  return (
    <div className="gl-progress" title={row.pipeline + ' · ' + stages.join(' → ')}>
      {stages.map((step, i) => {
        return (
          <i
            key={i}
            style={{ background: i <= progress ? paint(step) : undefined, opacity: i === progress ? 1 : 0.5 }}
          />
        )
      })}
      <small>
        {row.phase === 'closed'
          ? 'Complete'
          : snap.report_worker
            ? stages[progress]
            : row.phase === 'verify'
              ? 'Verification'
              : row.phase === 'approval'
                ? 'Operator'
                : row.phase === 'invalid'
                  ? row.pipeline
                  : row.acceptance
                    ? snap.delivery
                    : snap.steps[row.step] || row.pipeline}
      </small>
    </div>
  )
}

export function Cards() {
  const { state, open, destination } = useApp()
  const [query, search] = useState('')
  const [filter, choose] = useState(destination || 'Current')
  const rows = state.cards
    .filter(
      (r) =>
        (filter === 'Current'
          ? currentCard(r)
          : filter === 'Blocked or waiting'
            ? blockedCard(r)
            : filter === 'approval'
              ? needsApproval(r)
              : filter === 'All' || r.state === filter) &&
        (r.title + ' ' + r.id + ' ' + Object.values(r.links).join(' '))
          .toLowerCase()
          .includes(query.toLowerCase()),
    )
    .sort(priorityOrder)
  return (
    <>
      <Heading
        name="Cards"
        note={
          <>
            Open a card to check its <Doc topic="status">status</Doc> or{' '}
            <Doc topic="conversation">talk to a Worker</Doc>. Higher priorities run first.
          </>
        }
      >
        <Button tone="primary" icon="plus" onClick={() => open('edit')}>
          New card
        </Button>
      </Heading>
      <div className="gl-row gl-filters">
        <Input
          type="search"
          label="Search cards"
          placeholder="Title, ID or link"
          value={query}
          onChange={search}
        />
        <Input
          label="Card status"
          value={filter}
          onChange={choose}
          options={[
            ...new Set([
              'Current',
              'All',
              'approval',
              'Blocked or waiting',
              ...state.cards.map((x) => x.state),
              'parked',
              'closed',
              filter,
            ]),
          ].map((k) => [
            k,
            k === 'Current' ? 'Open cards' : k === 'All' ? 'All cards' : states[k] || title(k),
          ])}
        />
        {(query || filter !== 'Current') && (
          <Button
            onClick={() => {
              choose('Current')
              search('')
            }}
          >
            Reset filters
          </Button>
        )}
        <small role="status">
          {rows.length} of {state.cards.length} cards
        </small>
      </div>
      <Panel>
        {rows.length ? (
          <div className="gl-scroll" tabIndex={0} role="region" aria-label="Cards by priority">
            <table className="gl-card-table" aria-label="Cards">
              <thead>
                <tr>
                  <th>Card</th>
                  <th>Status</th>
                  <th>Current step</th>
                  <th>Priority</th>
                  <th>Updated</th>
                </tr>
              </thead>
              <tbody>
                {rows.map((row) => (
                  <tr key={row.id} onClick={() => open('card', { card: row.id })}>
                    <td>
                      <button className="gl-name" aria-label={'Open card ' + row.title}>
                        {row.title}
                      </button>
                      <p>
                        {id(row.id)}
                        {row.snapshot?.tracking
                          ? ' · Umbrella'
                          : row.position
                            ? ' · Plan item ' + row.position
                            : ''}
                        {row.dependencies.length
                          ? ' · ' +
                            row.dependencies.length +
                            (row.dependencies.length === 1 ? ' prerequisite' : ' prerequisites')
                          : ''}
                      </p>
                    </td>
                    <td>
                      <Tag value={row.state} />
                    </td>
                    <td>
                      <Pipeline row={row} />
                    </td>
                    <td>
                      <small className="gl-narrow-only">Priority </small>
                      {row.effective}
                      {row.effective !== row.priority && (
                        <small>
                          {row.plan?.url || row.parents?.length ? ' · plan' : ' (base ' + row.priority + ')'}
                        </small>
                      )}
                    </td>
                    <td>
                      <small>
                        <span className="gl-narrow-only">Updated </span>
                        {format(row.changed, true)}
                      </small>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : !state.cards.length ? (
          <div className="gl-pad">
            <Intake />
            <p>For work outside GitHub, create a card manually with one or more links to the task.</p>
          </div>
        ) : (
          <Empty>
            <div className="gl-stack">
              <b>No cards match this view.</b>
              <Button
                onClick={() => {
                  search('')
                  choose('All')
                }}
              >
                Show all cards
              </Button>
            </div>
          </Empty>
        )}
      </Panel>
      {!!state.cards.length && (
        <Help title="How do priority and dependencies work?">
          <p>
            Open cards exclude parked and closed work. A <Doc topic="priority">prerequisite</Doc> inherits the
            highest priority of cards that need it. Work normally starts when the prerequisite reaches approval.
            Choose <b>Wait for closure</b> if you need its integrated result. Delivery always waits for closure.
          </p>
          <Intake />
        </Help>
      )}
    </>
  )
}

export function CardEditor({ row }) {
  const { project, close, act, state, open, focusInvalid } = useApp()
  const [base] = useState(
    () =>
      row || {
        title: '',
        priority: 0,
        links: { task: '' },
        pipeline: project.config.default_pipeline,
        dependencies: [],
        require_closed: [],
      },
  )
  const [data, set] = useState(base)
  const [refs, edit] = useState(Object.entries(base.links))
  const [errors, mark] = useState({})
  const [query, filter] = useState('')
  const dirty =
    JSON.stringify(data) !== JSON.stringify(base) ||
    JSON.stringify(refs) !== JSON.stringify(Object.entries(base.links))
  const dismiss = useDismiss(dirty, close)
  const bind = (key) => ({
    value: data[key],
    error: errors[key],
    onChange: (v) => {
      mark({ ...errors, [key]: null })
      set({ ...data, [key]: v })
    },
  })
  const latest = state.cards.find((c) => c.id === row?.id) || row
  const locked = !!(latest?.run || latest?.acceptance || latest?.snapshot?.report_worker)
  const reference = refs
    .find(([key]) => key.trim() === 'task')?.[1]
    .trim()
    .split('#')[0]
    .replace(/\/$/, '')
  const existing =
    reference &&
    state.cards.find(
      (c) => c.id !== row?.id && c.source && c.source.toLowerCase() === reference.toLowerCase(),
    )
  const choices = state.cards.filter((c) => c.id !== row?.id)
  const available = choices.filter((c) => (c.title + ' ' + c.id).toLowerCase().includes(query.toLowerCase()))
  const blocked = new Set(row ? [row.id] : [])
  // A dependent, including a transitive one, cannot become a prerequisite.
  const children = new Map()
  for (const c of choices)
    for (const dep of c.dependencies) {
      if (!children.has(dep)) children.set(dep, [])
      children.get(dep).push(c.id)
    }
  for (const id of blocked) for (const child of children.get(id) || []) blocked.add(child)
  const update = (i, j, value) => {
    const entries = copy(refs)
    entries[i][j] = value
    edit(entries)
    mark({ ...errors, ['name' + i]: null, ['value' + i]: null })
  }
  const save = () => {
    const problems = {}
    if (!data.title.trim() || data.title.trim().length > 250)
      problems.title = 'Give the card a title of 1–250 characters.'
    if (!Number.isInteger(data.priority) || Math.abs(data.priority) > 9999)
      problems.priority = 'Use a whole number from −9999 to 9999.'
    const links = Object.create(null)
    refs.forEach(([key, url], i) => {
      const name = key.trim()
      if (!/^[\p{L}\p{N}_ .:/-]{1,100}$/u.test(name))
        problems['name' + i] = 'Use up to 100 letters, digits, spaces or _ . : / -'
      else if (Object.hasOwn(links, name)) problems['name' + i] = 'Each link needs its own name.'
      if (!url.trim() || url.trim().length > 2048)
        problems['value' + i] = 'Enter a link or reference of up to 2,048 characters.'
      links[name] = url.trim()
    })
    if (Object.keys(problems).length) {
      mark(problems)
      focusInvalid()
      return
    }
    const fields = {
      title: data.title.trim(),
      priority: data.priority,
      links,
      pipeline: data.pipeline,
      dependencies: data.dependencies,
      require_closed: data.require_closed,
    }
    if (row) {
      for (const field of Object.keys(fields))
        if (JSON.stringify(fields[field]) === JSON.stringify(base[field])) delete fields[field]
    }
    act(row ? 'card.edit' : 'card.create', { card: row?.id, ...fields }, (created) => {
      close()
      if (!row) open('card', { card: created })
    })
  }
  const pipelines = Object.keys(project.config.pipelines).filter(
    (key) => !!project.config.pipelines[key].tracking === !!row?.snapshot?.tracking,
  )
  return (
    <Sheet
      name={row ? 'Edit card' : 'New card'}
      close={dismiss}
      wide
      footer={
        <>
          <Button onClick={dismiss}>Cancel</Button>
          <Button tone="primary" disabled={!!existing || (!!row && !dirty)} onClick={save}>
            Save card
          </Button>
        </>
      }
    >
      {!row && (
        <p>
          Give the Worker links to the original instructions. A GitHub issue marked with{' '}
          <b>{project.config.label}</b> normally gets a card automatically. Manual work can start as soon as
          the project is running.
        </p>
      )}
      <Input
        label="Title"
        note="A short name for the board. Put project instructions in the linked source."
        {...bind('title')}
      />
      <div className="gl-form">
        <Input
          label="Priority"
          type="number"
          min={-9999}
          max={9999}
          note={
            <>
              Higher runs first. Zero is normal. <Doc topic="priority">Effective priority</Doc>
            </>
          }
          {...bind('priority')}
        />
        <Input
          label="Pipeline"
          note={
            row?.snapshot ? (
              <>
                Changes apply on <Doc topic="snapshot">restart</Doc>.
              </>
            ) : (
              <>
                The <Doc topic="pipeline">Worker sequence</Doc> is fixed when work begins.
              </>
            )
          }
          options={
            pipelines.includes(data.pipeline)
              ? pipelines
              : [[data.pipeline, data.pipeline + ' · removed'], ...pipelines]
          }
          {...bind('pipeline')}
        />
      </div>
      <div className="gl-stack">
        <h3>Task and reference links</h3>
        <p>
          Use <Doc topic="links">task</Doc> for the primary source. A GitHub issue here binds this card to
          that issue and moves approval to GitHub. Give additional links distinct names like <b>design</b> or{' '}
          <b>notes</b>.
        </p>
        {row?.source && (
          <p>
            Keep the original issue link. The GitHub Manager can restore details from the issue on its next
            scan.
          </p>
        )}
        {locked && (
          <p>
            {latest?.snapshot?.report_worker
              ? 'The report and its discussion links are kept with the card. Reply on the issue to change the proposal.'
              : 'Links are locked during a turn and after approval.'}
          </p>
        )}
      </div>
      {refs.map(([name, url], i) => {
        const fixed = locked || !!(row?.source && name === 'task' && url === row.source)
        return (
          <div className="gl-row gl-filters gl-references" key={i}>
            <Input
              label={'Link name ' + (i + 1)}
              value={name}
              disabled={fixed}
              onChange={(v) => update(i, 0, v)}
              error={errors['name' + i]}
            />
            <Input
              label={'Link ' + (i + 1)}
              value={url}
              placeholder="https://…"
              disabled={fixed}
              onChange={(v) => update(i, 1, v)}
              error={errors['value' + i]}
            />
            {refs.length > 1 && !fixed && (
              <Button
                tone="ghost"
                aria-label={'Remove link ' + (i + 1)}
                title="Remove link"
                icon="close"
                onClick={() => {
                  edit(refs.filter((_, k) => i !== k))
                  mark({})
                }}
              />
            )}
          </div>
        )
      })}
      {existing && (
        <Problem>
          This issue already has a card.{' '}
          <Button
            onClick={() => {
              close()
              open('card', { card: existing.id })
            }}
          >
            Open {existing.title}
          </Button>
        </Problem>
      )}
      {!locked && refs.length < 64 && (
        <div>
          <Button icon="plus" tone="small" onClick={() => edit([...refs, ['', '']])}>
            Add link
          </Button>
        </div>
      )}
      <div className="gl-stack">
        <h3>Prerequisites · {data.dependencies.length} selected</h3>
        {choices.length ? (
          <p>
            Select the <Doc topic="priority">prerequisites</Doc> for this card. Work can build on a reviewed
            change while it awaits approval. Choose <b>Wait for closure</b> to require the merged result first,
            for example to measure performance on the target branch. Delivery always waits for closure.
          </p>
        ) : (
          <p>You can add prerequisites once another card exists in this project.</p>
        )}
        {choices.length > 7 && (
          <Input type="search" label="Find a prerequisite" value={query} onChange={filter} />
        )}
        {available.map((c) => (
          <div key={c.id}>
            <Check
              disabled={blocked.has(c.id)}
              checked={data.dependencies.includes(c.id)}
              onChange={(v) =>
                set({
                  ...data,
                  dependencies: v ? [...data.dependencies, c.id] : data.dependencies.filter((x) => x !== c.id),
                  require_closed: v ? data.require_closed : data.require_closed.filter((x) => x !== c.id),
                })
              }
            >
              {c.title} · {blocked.has(c.id) ? 'Would create a cycle' : states[c.state] || title(c.state)}
            </Check>
            {data.dependencies.includes(c.id) && (
              <div className="gl-prerequisite-rule">
                <Check
                  checked={data.require_closed.includes(c.id)}
                  onChange={(v) =>
                    bind('require_closed').onChange(
                      v ? [...data.require_closed, c.id] : data.require_closed.filter((x) => x !== c.id),
                    )
                  }
                >
                  Wait for closure<span className="gl-sr"> of {c.title}</span>
                </Check>
              </div>
            )}
          </div>
        ))}
        {!!choices.length && !available.length && <p>No matching cards. Try another title or ID.</p>}
      </div>
    </Sheet>
  )
}

function NextAction({ row, queued }) {
  const { project, state, live } = useApp()
  const owner = state.projects.find((p) => p.id === row.project)
  const step = row.snapshot?.steps[row.step] || row.pipeline
  const report = row.snapshot?.report_worker
  let description = {
    report_review:
      'The Architect will review the report and propose what to change in the project plan. Wait for a comment on the issue.',
    report_decision:
      'Reply on the original issue as @' +
      project.config.operator +
      '. Approve the proposed plan, reject it or explain what to change. The Architect will answer questions and revise the proposal there. Final approval authorizes the plan updates and closes this investigation once they are recorded.',
    report_apply:
      'You approved the proposal. The Architect will record your decision in the listed umbrellas and close this investigation after checking the updates.',
    tracking:
      'The Architect will compare the goal with the integrated result and update the plan. This card uses no Worker slot while tracking.',
    parked:
      'The card keeps its issue and available harness history. Unpark to rebuild clean workspaces when work resumes.',
    controlled:
      row.run || queued
        ? 'Wait for this turn and any queued messages to finish. Open a session to check the conversation.'
        : report
          ? 'Automation is frozen. Return the card to the workflow to ' +
            (row.phase === 'report_review'
              ? 'let the Architect review the report and propose a plan.'
              : 'resume the Architect’s discussion of this report.')
          : 'Automation is frozen. Open a session to talk to a Worker or return the card to the workflow.',
    invalid:
      'The saved steps no longer match the team. Restore the missing Worker, or choose a valid pipeline and restart.',
    stalled:
      'Automatic retries stopped. Inspect the last run before retrying this step. The Technician can help recover stalled work.',
    closed: report
      ? 'The Architect recorded your decision in the linked plans and closed this investigation. Each umbrella stays open for its own verification.'
      : 'Work is complete and local working directories are released. Restart only if you intend to run this card again.',
    blocked:
      'Review the reason and any linked question. Resolve it at the source, then retry the step if necessary.',
    waiting:
      row.phase === 'delivery' || report
        ? 'Delivery waits until every prerequisite is closed.'
        : row.waiting.some((id) => row.require_closed.includes(id))
          ? 'Work resumes automatically when the marked prerequisites close and the others reach approval.'
          : 'Check the waiting prerequisites below. Work can build on them once they reach approval.',
    approval: row.snapshot?.tracking
      ? 'Read the plan and the independent QA report. If the entire goal is met, explicitly agree to close the umbrella in an issue comment.'
      : row.source
        ? 'On GitHub, approve the current pull request or confirm agreement in the linked discussion as @' +
          project.config.operator +
          '. The GitHub Manager checks for that decision.'
        : 'Review the linked result. Accept a report to skip merging or authorize delivery to send this card to its Merger.',
    running: report
      ? 'The Architect is ' +
        (row.phase === 'report_apply'
          ? 'updating the approved plans.'
          : 'reviewing the report and discussion.') +
        ' Follow the session below.'
      : 'A turn is in progress. View the session to follow the work without interrupting it.',
    verify: row.source
      ? 'The GitHub Manager will check delivery and your approval before closing this card.'
      : 'Check the linked result and close this card when satisfied.',
    delivery: 'Approval recorded. The Merger is next.',
    work: 'Ready for ' + step + '. Eligible work starts automatically as capacity becomes available.',
  }[row.state]
  return (
    <div className="gl-stack gl-advice">
      <h4>What happens next</h4>
      <div>
        {description}{' '}
        {['approval', 'delivery', 'verify'].includes(row.state) && (
          <Doc topic="approval">Approval and delivery rules</Doc>
        )}
        {['stalled', 'invalid', 'parked', 'blocked', 'closed'].includes(row.state) && (
          <Doc topic="restart">When to retry, park or restart</Doc>
        )}
        {row.state === 'waiting' && <Doc topic="priority">How dependencies work</Doc>}
        {row.state === 'tracking' && <Doc topic="planning">Planning and independent QA</Doc>}
        {report && <Doc topic="reports">How report decisions work</Doc>}
      </div>
      {report && (
        <div className="gl-row">
          <Link url={row.links.report}>Read report</Link>
          {row.links.proposal && (
            <Link url={row.links.proposal}>
              {row.state === 'report_decision' ? 'Read proposal and reply' : 'Read proposal'}
            </Link>
          )}
          {row.links.approval && <Link url={row.links.approval}>Your approval</Link>}
          {row.closed &&
            Object.entries(row.links)
              .filter(([name]) => name.startsWith('plan'))
              .map(([name, url]) => (
                <Link key={name} url={url}>
                  Read updated {name.replace('-', ' ')}
                </Link>
              ))}
        </div>
      )}
      {row.waiting.length > 0 && row.state !== 'waiting' && !row.closed && (
        <p>Some prerequisites are still unresolved. Check them below before delivery or closure.</p>
      )}
      {row.eligible && (owner?.paused || !live) && (
        <p>
          {owner?.paused
            ? 'Start this project from Overview to run new work.'
            : 'Check the shared scheduler in Settings → Installation.'}
        </p>
      )}
      {row.reason && (
        <div>
          <b>Last result</b> · {row.reason}
        </div>
      )}
    </div>
  )
}
export function CardSheet({ card }) {
  const { state, open, close, act, ask } = useApp()
  const data = useQuery('detail', { card }, 3500)
  if (!data) return <Sheet name="Loading card" close={close} />
  const row = data.card
  const send = (action, extra = {}, done) =>
    act('card.' + action, { project: row.project, card, ...extra }, done)
  const confirm = (name, note, action) =>
    ask(name, note, () => send(action, {}, action === 'delete' ? close : undefined))
  const live = row.hold === 'controlled'
  const held = !!row.hold
  return (
    <Sheet
      name={'Card ' + id(card)}
      close={close}
      wide
      footer={
        <>
          <Button
            tone="dangerText"
            onClick={() =>
              confirm(
                'Delete card',
                'Stop any work and remove this card, its dependencies, local sessions and workspaces. A labeled open issue may return as a new card. To prevent that, park the card instead.',
                'delete',
              )
            }
          >
            Delete
          </Button>
          <span className="gl-spacer" />
          {row.hold === 'parked' ? (
            <Button onClick={() => send('unpark')}>Unpark</Button>
          ) : (
            !row.closed && (
              <Button
                onClick={() =>
                  confirm(
                    'Park card',
                    'Stop work, discard queued messages and remove local checkouts. The card still reserves the issue. Unpark to rebuild clean directories and reuse any available harness history.',
                    'park',
                  )
                }
              >
                Park
              </Button>
            )
          )}
          <Button
            onClick={() =>
              confirm(
                'Restart card',
                'Stop work and start again at the first step of ' +
                  row.pipeline +
                  ' with its latest configuration. This clears approval, queued messages, operator control, sessions and checkouts. ' +
                  (row.snapshot?.report_worker
                    ? 'Only the task link stays on this card. The GitHub discussion stays on the issue.'
                    : 'GitHub changes and card links stay in place.'),
                'restart',
              )
            }
          >
            Restart card
          </Button>
          <Button tone="primary" icon="edit" onClick={() => open('edit', { row })}>
            Edit
          </Button>
        </>
      }
    >
      <div className="gl-row">
        <Tag value={row.state} />
        <span>
          {row.plan?.url || row.parents?.length ? (
            <Doc topic="planning">Plan priority</Doc>
          ) : (
            <>
              Priority {row.priority} · <Doc topic="priority">effective priority</Doc>
            </>
          )}{' '}
          {row.effective}
        </span>
      </div>
      <h2>{row.title}</h2>
      <Pipeline row={row} />
      {row.snapshot && (
        <p>
          {row.snapshot.report_worker
            ? 'Report → ' + row.snapshot.report_worker + ' review → Your decision → Plan update'
            : row.snapshot.steps.join(' → ') +
              ' → Operator' +
              (row.snapshot.tracking ? '' : ' → ' + row.snapshot.delivery)}{' '}
          · execution {row.generation}
        </p>
      )}
      <NextAction row={row} queued={data.queued.length} />
      <h3>Task and results</h3>
      <Pairs items={Object.entries(row.links).map(([k, url]) => [k, <Link url={url} />])} />
      {!!row.plan?.children?.length && (
        <div className="gl-stack">
          <h3>Required work in priority order</h3>
          <p>
            Each item shows its current card status. The Architect updates the{' '}
            <Doc topic="planning">plan</Doc> after reassessment.
          </p>
          <ol className="gl-stack">
            {row.plan.children.map((url) => {
              const child = state.cards.find((r) => r.source === url)
              return (
                <li key={url}>
                  {child ? (
                    <>
                      <button className="gl-text-btn" onClick={() => open('card', { card: child.id })}>
                        {child.title}
                      </button>{' '}
                      <Tag value={child.state} />
                    </>
                  ) : (
                    <Link url={url} />
                  )}
                </li>
              )
            })}
          </ol>
        </div>
      )}
      {row.parents?.map((key) => (
        <button key={key} className="gl-text-btn" onClick={() => open('card', { card: key })}>
          Umbrella · {state.cards.find((r) => r.id === key)?.title || id(key)}
        </button>
      ))}
      {row.dependencies.length > 0 && (
        <div className="gl-stack">
          <h3>Prerequisites</h3>
          {row.dependencies.map((d) => (
            <button key={d} className="gl-text-btn" onClick={() => open('card', { card: d })}>
              {state.cards.find((c) => c.id === d)?.title || d}
              {row.require_closed.includes(d)
                ? row.waiting.includes(d) ? ' · waiting for closure' : ' · closed'
                : row.waiting.includes(d) ? ' · waiting' : ''}
            </button>
          ))}
        </div>
      )}
      <div className="gl-row">
        {live ? (
          <Button disabled={!!row.run || data.queued.length > 0} onClick={() => send('release')}>
            Return to workflow
          </Button>
        ) : (
          !held &&
          !row.closed &&
          data.sessions.length > 0 && <Button onClick={() => send('take')}>Take control</Button>
        )}
        {!held && !row.run && ['blocked', 'stalled', 'invalid'].includes(row.phase) && (
          <Button onClick={() => send('retry')}>Retry step</Button>
        )}
        {!held && !row.source && row.phase === 'approval' && (
          <>
            <Button
              onClick={() =>
                ask(
                  'Accept report',
                  'Record your approval and skip the Merger. You’ll still need to close the card after checking the result.',
                  () => send('accept', { delivery: false }),
                  'primary',
                )
              }
            >
              Accept report
            </Button>
            <Button
              tone="primary"
              onClick={() =>
                ask(
                  'Authorize delivery',
                  'This authorizes the Merger to change the repository as soon as the prerequisites are closed and capacity is available.',
                  () => send('accept', { delivery: true }),
                  'primary',
                )
              }
            >
              Authorize delivery
            </Button>
          </>
        )}
        {!held && !row.source && row.phase === 'verify' && (
          <Button
            disabled={!!row.waiting.length}
            onClick={() =>
              ask(
                'Close card',
                'Confirm the result and release local working directories. Starting again requires a full restart.',
                () => send('close'),
              )
            }
          >
            Close card
          </Button>
        )}
        {!held &&
          !row.run &&
          !row.closed &&
          row.source &&
          !row.acceptance &&
          !row.snapshot?.tracking &&
          !row.snapshot?.report_worker && (
            <Button
              onClick={() =>
                confirm(
                  'Track as umbrella',
                  'Add the umbrella label on GitHub first. This converts the existing card to a project plan, clears the previous approval request and releases checkouts. Run history is kept.',
                  'track',
                )
              }
            >
              Track as umbrella
            </Button>
          )}
        {!held && !row.run && !row.closed && row.snapshot?.tracking && (
          <Button
            onClick={() =>
              confirm(
                'Request reassessment',
                'Return this objective to the Architect and clear any current closure decision. Automatic planning must be enabled or run once from Schedules.',
                'route',
              )
            }
          >
            Request reassessment
          </Button>
        )}
        {!held &&
          !row.run &&
          !row.closed &&
          row.snapshot &&
          !row.snapshot.tracking &&
          !row.snapshot.report_worker && (
            <select
              aria-label="Return to step"
              value=""
              onChange={(e) => {
                const worker = e.target.value
                if (worker)
                  ask(
                    'Return to ' + worker,
                    'Send the card back to the first occurrence of this Worker. This clears any previous delivery approval.',
                    () => send('route', { worker }),
                  )
              }}
            >
              <option value="">Return to step…</option>
              {[...new Set(row.snapshot.steps)].map((x, i) => (
                <option key={i}>{x}</option>
              ))}
            </select>
          )}
      </div>
      <Panel
        name="Sessions and runs"
        sub={
          row.closed || row.hold === 'parked' ? (
            'Available history is read-only.'
          ) : live ? (
            <>
              Reading a <Doc topic="workspace">session</Doc> leaves work running.{' '}
              <Doc topic="conversation">Take control</Doc> to hold the card and send a message.
            </>
          ) : (
            'View a run without pausing. Take control to freeze this card after the current turn.'
          )
        }
      >
        {data.runs.length ? <Runs runs={data.runs} /> : <Empty>No Worker has started.</Empty>}
      </Panel>
      <Panel name="History">
        <EventList events={data.events} />
      </Panel>
    </Sheet>
  )
}

export function Session({ run, card, info }) {
  const { state, close, act, read, ask, live } = useApp()
  const [lines, show] = useState([])
  const [text, set] = useState('')
  const [meta, update] = useState(info)
  const [active, follow] = useState(run)
  const [disconnected, offline] = useState(false)
  const [following, auto] = useState(true)
  const dismiss = useDismiss(
    !!text.trim(),
    close,
    'This message hasn’t been queued. Discard the draft and close this session?',
  )
  const detail = useQuery(card ? 'detail' : 'overview', card ? { card } : {}, card ? 2400 : 0)
  const row = detail?.card
  const base = detail?.runs?.find((x) => x.id === run) || info
  const latest = detail?.runs?.find((x) => x.session === base?.session)
  const [watch, setWatch] = useState(info?.purpose === 'dialogue' || !info?.finish)
  const held = row?.hold === 'controlled'
  const end = useRef()
  useEffect(() => {
    if (held && watch && latest && latest.id !== active) {
      follow(latest.id)
      update(latest)
    }
  }, [held, watch, latest?.id])
  useEffect(() => {
    let timer,
      alive = true,
      offset = 0
    const refresh = async () => {
      try {
        const data = await read('session', { run: active, offset })
        if (!alive) return
        offline(false)
        update((old) => ({ ...old, ...data.run }))
        const delta = data.offset - offset
        offset = data.offset
        if (data.items.length)
          show((old) => [...old, ...data.items.map((item) => ({ ...item, run: active }))].slice(-1500))
        if (!data.done || delta >= 128000) timer = setTimeout(refresh, delta >= 128000 ? 10 : 1200)
      } catch {
        if (alive) {
          offline(true)
          timer = setTimeout(refresh, 4000)
        }
      }
    }
    refresh()
    return () => {
      alive = false
      clearTimeout(timer)
    }
  }, [active])
  useEffect(() => {
    if (following && end.current) end.current.scrollTop = end.current.scrollHeight
  }, [lines, following])
  const session = detail?.sessions?.find((s) => s.id === base?.session)
  const message = () =>
    act('say', { card, project: row.project, session: session.id, text }, () => {
      set('')
      setWatch(true)
    })
  const cfg = meta?.config
  return (
    <Sheet name={label(meta?.worker || 'Session') + ' · ' + id(active)} close={dismiss} wide>
      {row && <h3>{row.title}</h3>}
      {meta && (
        <>
          <div className="gl-row">
            <Tag value={meta.state} />
            {!!meta.awaiting_collection && <span>Reply received · awaiting scheduler</span>}
            {meta.result && <b>{meta.result}</b>}
            {format(meta.start, true)}
            <small>{age((meta.finish || state.now) - meta.start)}</small>
          </div>
          {cfg && (
            <Pairs
              items={[
                ['Harness', cfg.harness],
                ['Model', (cfg.model || 'Profile default') + ' · ' + cfg.effort],
                ['Revision', cfg.version],
                ['Identity', Object.values(cfg.identity || {}).join(', ') || 'Hermes profile'],
                ['Session', session?.thread || meta.session],
                ['Tokens', meta.metrics?.tokens],
              ]}
            />
          )}
          {meta.message && <div className="gl-callout">{meta.message}</div>}
        </>
      )}
      <div className="gl-row">
        <h3>Session output</h3>
        <span className="gl-spacer" />
        <Check checked={following} onChange={auto}>
          Follow latest output
        </Check>
      </div>
      <div
        className="gl-transcript"
        ref={end}
        role="log"
        tabIndex={0}
        aria-label="Session output"
        aria-live={following ? 'polite' : 'off'}
        onScroll={(e) => {
          const el = e.currentTarget
          if (el.scrollHeight - el.scrollTop - el.clientHeight > 32) auto(false)
        }}
      >
        {lines.length ? (
          lines.map((x, i) => (
            <div key={i}>
              <span>
                {format(x.at)} · {x.kind} · {id(x.run)}
              </span>
              <pre>{x.text}</pre>
            </div>
          ))
        ) : (
          <span>
            {meta?.finish
              ? 'No saved output for this run. Check the result and the card history.'
              : 'Waiting for the first output…'}
          </span>
        )}
      </div>
      {disconnected && (
        <p role="status">Connection lost. Retrying in four seconds. Check Hermes if this continues.</p>
      )}
      {!card && (
        <p>
          Scheduled runs start a new session each time. This view is read-only.{' '}
          <Doc topic="retention">How long logs are kept</Doc>
        </p>
      )}
      {row && (!session || row.closed || row.hold === 'parked') && (
        <p>
          {row.hold === 'parked'
            ? 'Unpark the card before taking control.'
            : 'This run belongs to a closed or previous session. Its output is read-only.'}
        </p>
      )}
      {session &&
        !row.closed &&
        row.hold !== 'parked' &&
        (held ? (
          <>
            <p>
              <Doc topic="conversation">Operator control</Doc> freezes automatic progression.{' '}
              {!live
                ? 'Check Settings → Installation. An active scheduler delivers queued messages.'
                : state.projects.find((p) => p.id === row.project)?.paused
                  ? 'Resume the project to deliver messages.'
                  : 'Messages run in this session after the active turn finishes and a slot is available.'}
            </p>
            {detail.queued.map((entry) => (
              <div className="gl-row" key={entry.id}>
                <small>
                  Queued for {label(detail.sessions.find((s) => s.id === entry.session)?.worker || 'Worker')}{' '}
                  · {format(entry.at)}
                </small>
                <Button
                  tone="small"
                  onClick={() =>
                    ask(
                      'Discard message',
                      'Remove the message queued at ' +
                        format(entry.at) +
                        ' before the Worker reads it? The card will stay under your control.',
                      () => act('discard', { project: row.project, card, message: entry.id }),
                    )
                  }
                >
                  Discard message
                </Button>
              </div>
            ))}
            <Input
              rows={3}
              label="Message this Worker"
              note="The Worker uses the same workspace and can make changes. Keep credentials out of messages."
              maxLength={32000}
              value={text}
              onChange={set}
            />
            <div className="gl-row">
              <Button tone="primary" onClick={message} disabled={!text.trim()}>
                Queue message
              </Button>
              <Button
                disabled={!!row.run || !!detail.queued.length || !!text.trim()}
                onClick={() => act('card.release', { project: row.project, card })}
              >
                Return to workflow
              </Button>
              <small>
                {text.trim()
                  ? 'Send or clear your draft before returning.'
                  : row.run || detail.queued.length
                    ? 'Wait for all turns and messages to finish before returning.'
                    : 'Closing this window leaves the card under your control.'}
              </small>
            </div>
          </>
        ) : (
          <div className="gl-row">
            <Button onClick={() => act('card.take', { project: row.project, card }, () => setWatch(true))}>
              Take control
            </Button>
            <small>
              Viewing leaves the workflow running. Take control to chat with this Worker and hold the next
              step until you return the card.
            </small>
          </div>
        ))}
    </Sheet>
  )
}
