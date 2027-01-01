import { InstructionPreview } from './instruction-preview'
import React, { useEffect, useRef, useState } from 'react'
import {
  Button,
  CardRef,
  DeliveryChecks,
  cardLabel,
  Check,
  Doc,
  Empty,
  Heading,
  Help,
  IssueList,
  Problem,
  useDismiss,
  useFocusFallback,
  Input,
  IntakeOff,
  hasIntake,
  harnessNames,
  Link,
  ListDialog,
  LogLink,
  RunLink,
  runDuration,
  runState,
  Pairs,
  Panel,
  Sheet,
  EditSheet,
  Tag,
  age,
  cardDisk,
  copy,
  format,
  formatBytes,
  id,
  label,
  paint,
  projectName,
  tagLabel,
  skipReason,
  title,
  useApp,
  useQuery,
} from './common'
import { FilterFields, ListTable, SearchFilter } from './lists'
import { matchesSearch } from './search.mjs'
import { Automation, Decisions, Metric, Resources } from './projects'
import {
  allFilters, byFact, cardBoard, currentCard, defaultFilters, metrics, prerequisiteOptions,
  priorityOrder, shortcuts,
} from './card-board.mjs'
import { tokenReport, tokenText } from './token-usage.mjs'
import { cardTree } from './card-tree.mjs'
import { operationName } from './diagnostics'
import { Topics } from './forum'
import {
  boundPipe,
  publishes,
  currentNode,
  definition,
  Diagram,
  inputOf,
  isGoal,
  isReport,
  cardSummary,
  routeStep,
  stepTitle,
  runTitle,
  destinationTitle,
} from './pipelines'

const activityNames = {
  'card.tracking': 'Task converted to an umbrella',
  'plan.updated': 'Plan updated',
  'plan.reconsider': 'New assessment needed',
  'plan.evidence': 'New planning evidence',
  'plan.verification': 'Integrated result ready for review',
  'plan.cycle': 'Circular subtask link rejected',
  'pipeline.captured': 'Workflow captured',
  'pipeline.transition': 'Pipeline advanced',
  'pipeline.invalid': 'Invalid pipeline',
  'pipeline.stalled': 'Card stalled',
  'pipeline.reselected': 'Queued step changed',
  'pipeline.review_restored': 'Workspace check failed',
  'host.wait': 'Waiting for a quiet host',
  'host.resumed': 'Resumed on a quiet host',
  'pipeline.loop': 'Repeated route paused',
  'pipeline.preflight': 'Evidence changed before a turn',
  'pipeline.renamed': 'Pipeline renamed for future starts',
  'template.requested': 'Requested template merge help',
  'template.proposed': 'Repair Service proposal ready',
  'template.failed': 'Template proposal failed',
  'verification.pending': 'Reply saved for another GitHub check',
  'verification.resumed': 'Rechecking the saved reply',
  'result.invalid': 'Worker reply rejected',
  'plan.triggered': 'Project planning requested',
  'report.review': 'Report sent for discussion',
  'report.proposed': 'Proposal ready for your decision',
  'card.edit': 'Card edited',
  'card.dependencies': 'Prerequisites updated',
  'card.take': 'Operator took control',
  'card.release': 'Card returned to workflow',
  'card.park': 'Card parked',
  'card.unpark': 'Card unparked',
  'card.restart': 'Card restarted',
  'workspace.evidence': 'Review evidence saved on disk',
  'workspace.saved': 'Card scratch directory saved on restart',
  'card.delete': 'Card deleted',
  'card.terminate': 'Stop requested',
  'card.retry': 'Retry requested',
  'card.route': 'Card returned to a Worker',
  'card.repair': 'Pipeline repaired',
  'card.accept': 'Operator approval recorded',
  'merge.publishing': 'Publishing approved revision',
  'merge.landed': 'Merge verified',
  'merge.returned': 'Merge returned for rework',
  'merge.deferred': 'Merge deferred',
  'merge.paused': 'Merge queue paused',
  'merge.resumed': 'Merge queue resumed',
  'card.close': 'Card closed',
  'card.question': 'Question for the operator',
  'session.input': 'Message queued',
  'session.discard': 'Queued message discarded',
  'session.terminal': 'Opening the Worker terminal',
  'session.detached': 'Worker terminal disconnected',
  'admission.refused': 'Launch refused',
  'schedule.skipped': 'Scheduled run skipped',
  'sync.completed': 'Backup synchronized',
  'sync.failed': 'Backup sync failed',
  'profile.refreshed': 'Profile reloaded',
  'project.label': 'Issue labeled',
  'run.terminate': 'Stop requested',
}
export function eventName({ kind, card }) {
  if (kind === 'workspace.cleaned' || kind === 'workspace.cleanup_failed') {
    const directory = card ? 'Card scratch directory' : 'Scheduled job directory'
    return directory + (kind === 'workspace.cleaned' ? ' cleaned' : ' cleanup failed')
  }
  return Object.hasOwn(activityNames, kind) ? activityNames[kind] : title(kind)
}
const eventReason = (event) => {
  const reason = event.details.reason
  return reason && ['admission.refused', 'schedule.skipped', 'project.paused'].includes(event.kind)
    ? skipReason(reason)
    : reason
}
function EventList({ events, cards = null, all = false }) {
  const { state, open, showLogs } = useApp()
  return events.length ? (
    <div>
      {events.map((x) => {
        const row = (cards || state.cards).find((c) => c.id === x.card)
        return (
          <div key={x.seq} className="gl-event">
            <time dateTime={new Date(x.at * 1000).toISOString()}>{format(x.at, true)}</time>
            <span className="gl-dot" style={{ background: paint(x.details.worker || x.actor) }} />
            <div>
              <b>{eventName(x)}</b>{' '}
              {(x.details.worker || x.details.role) && (
                <span> · {label(x.details.worker || x.details.role)}</span>
              )}
              <p>
                {label(x.actor)}
                {all || !x.project ? ' · ' + projectName(state, x.project) : ''}
                {x.details.job ? ' · ' + x.details.job : ''}
                {x.details.pipeline &&
                  ' · ' + x.details.pipeline + (x.details.step ? ' / ' + x.details.step : '')}
                {x.kind === 'result.invalid' &&
                  ' · ' + x.details.category + ' · ' + x.details.field + ' · Attempt ' + x.details.attempt}
                {x.card && !row && <> · Previous card <CardRef name={x.card_name} /></>}
                {x.details.reason ? ' · ' + eventReason(x) : ''}
                {x.details.result ? ' · ' + x.details.result : ''}
                {x.kind === 'pipeline.loop' &&
                  ' · Limit ' +
                    x.details.limit +
                    ' · ' +
                    x.details.path.map((s) => s.at + ' (' + s.choice + ')').join(' → ')}
                {x.kind === 'pipeline.transition' &&
                  ' → ' + (x.details.target || x.details.destination + ' / ' + x.details.state)}
                {x.details.revision ? ' · ' + id(x.details.revision) : ''}
                {x.kind === 'workspace.saved' || x.kind === 'workspace.evidence'
                  ? row && ' · See card details for the recovery location.'
                  : x.details.message && ' · ' + x.details.message}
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
                {cardLabel(row)}
              </button>
            )}
            {x.run && (
              <Button
                tone="ghost"
                title="View session output"
                aria-label={'View log for ' + (x.details.worker || row?.title || eventName(x))}
                onClick={() => open('session', { run: x.run, project: x.project, card: row?.id })}
              >
                Log
              </Button>
            )}
            {!x.run && x.log_id && (
              <button
                type="button"
                className="gl-btn ghost"
                aria-label={'View diagnostic log for ' + eventName(x)}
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
export function Events({ scope, search: [filter, set], windowSize: [limit, more] }) {
  const { state, go } = useApp()
  const events = useQuery('activity', { project: scope, limit }, 8000)
  const cards = new Map(state.allCards.map((c) => [c.id, c.title]))
  const rows = events?.filter((e) =>
    matchesSearch(
      filter,
      projectName(state, e.project),
      eventName(e),
      eventReason(e),
      label(e.actor),
      label(e.details.worker),
      cards.get(e.card),
      JSON.stringify(e),
    ),
  )
  return (
    <>
      <div className="gl-row gl-history-tools">
        <SearchFilter
          label="Filter activity"
          placeholder="Card, agent, event or reason"
          summary={events && rows.length + ' of ' + events.length + ' loaded events'}
          value={filter}
          change={set}
        />
        <LogLink />
        {scope && <Button onClick={() => go('Workflow', 'Schedules', scope)}>Check schedules</Button>}
        <div className="gl-row gl-toolbar-links">
          <Doc topic="stats">Event guide</Doc>
        </div>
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
          <EventList events={rows} cards={state.allCards} all={!scope} />
        )}
      </Panel>
      <div className="gl-stack gl-list-pages">
        {events?.length >= limit && limit < 500 && (
          <Button onClick={() => more(Math.min(500, limit + 80))}>Show earlier events</Button>
        )}
      </div>
      <p>
        Events for {scope ? projectName(state, scope) : 'all projects'} and this installation appear newest first in local time.{' '}
        Open a card by its title. Choose Log on a run to read its session. A skipped job waits for the next
        scheduled time. See Stats → Runs and skips for the reason. Run now in Workflow → Schedules requests a new turn.
      </p>
    </>
  )
}
function WorkerCommand({ session }) {
  const field = useRef()
  const [notice, setNotice] = useState('')
  const name = label(session.worker)
  async function copyCommand() {
    try {
      await navigator.clipboard.writeText(session.command)
      setNotice('Copied. Paste into your terminal on the Hermes host.')
    } catch {
      field.current?.focus()
      if (field.current) window.getSelection()?.selectAllChildren(field.current)
      setNotice('Command selected. Press Ctrl+C or ⌘C to copy.')
    }
  }
  return (
    <div>
      <div className="gl-row">
        <b className="gl-worker">
          <i style={{ background: paint(session.worker) }} />
          {name} · {harnessNames[session.harness]}
        </b>
        <code
          ref={field}
          tabIndex={0}
          aria-label={harnessNames[session.harness] + ' command for ' + name}
          onFocus={(e) => window.getSelection()?.selectAllChildren(e.currentTarget)}
        >
          {session.command}
        </code>
        <Button tone="small" aria-label={'Copy command for ' + name} onClick={copyCommand}>
          Copy command
        </Button>
      </div>
      <small role="status">{notice}</small>
    </div>
  )
}

function WorkerTerminal({ detail, selected }) {
  if (detail.terminal)
    return (
      <div className="gl-terminal" role="status">
        <h4>{label(detail.terminal)} · Terminal in control</h4>
        <p>
          {detail.card.run
            ? 'Waiting for the current turn to finish.'
            : 'Continue the conversation in the terminal.'}{' '}
          Exit the terminal session before using WebApp chat or returning this card to the workflow.
        </p>
      </div>
    )
  const sessions = (selected ? [selected] : detail.sessions).filter((s) => s.command)
  if (!sessions.length) return null
  return (
    <div className="gl-terminal">
      <h4>Connect in a terminal</h4>
      {detail.queued.length ? (
        <p>Wait for queued messages or discard them before opening a terminal session.</p>
      ) : (
        <>
          <p>
            Run the command in a terminal on the <Doc topic="gateway">computer running Hermes</Doc>. It holds
            this card, waits for its current turn to finish and opens the same conversation and local checkouts. The
            CLI can change files and use the Worker’s GitHub App.
          </p>
          {sessions.map((s) => (
            <WorkerCommand key={s.id} session={s} />
          ))}
          <p>
            After exiting the CLI, choose <b>Return to workflow</b> to resume automation.{' '}
            <Doc topic="conversation">Session guide</Doc>
          </p>
        </>
      )}
    </div>
  )
}

function Runs({ runs, row }) {
  const { state, open, go } = useApp()
  return runs.map((r) => {
    const card = row || state.cards.find((c) => c.id === r.card)
    const status = card?.run === r.id && card.run_state === 'verifying'
      ? tagLabel('verifying')
      : r.result || r.state
    return (
      <div className="gl-line" key={r.id}>
        <div className="gl-worker">
          <i style={{ background: paint(r.worker) }} />
          {label(r.worker)}
        </div>
        <div className="gl-grow gl-truncate">
          {r.config?.topic ? (
            <button className="gl-text-btn" onClick={() => go('Forum', { topic: r.config.topic })}>
              Forum topic · {id(r.config.topic)}
            </button>
          ) : (
            cardLabel(card) || r.job || r.card_name
          )}
          <p>
            {format(r.start)} · {runDuration(r, state.now)} ·{' '}
            {r.awaiting_collection ? 'Reply received · awaiting scheduler' : status}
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
        {p.resources.map((r) => (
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
        <button className="gl-text-btn" onClick={() => go('Workflow', 'Schedules')}>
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
            <Button onClick={() => go('Settings', 'System')}>View system settings</Button>
          ) : (
            <Button onClick={() => go('Workflow', 'Team')}>Review team</Button>
          )}
        </div>
      )}
      {!first && !scheduled && (
        <div className="gl-line">
          <div className="gl-grow">
            <IntakeOff />
          </div>
          <Button onClick={() => go('Workflow', 'Schedules')}>View schedules</Button>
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
function SubtaskIntake({ row, summary = false }) {
  const { project } = useApp()
  const statuses = Object.values(row.subtasks || {})
  const unselected = statuses.filter((s) => s === 'not selected').length
  const failures = statuses.filter((s) => s === 'lookup failed').length
  const pending = statuses.includes('awaiting intake')
  if (row.closed || !(unselected || failures || pending)) return null
  if (summary)
    return (
      <>
        {unselected > 0 && <span> · {unselected} missing the intake label</span>}
        {failures > 0 && <span> · {failures} could not be checked</span>}
      </>
    )
  return (
    <>
      {unselected > 0 && (
        <p>
          <strong>Not selected</strong> means the issue is part of the plan and has no card. To start work
          here, open the issue and add <code>{project.config.label}</code>. Skip the label if you’ll handle it
          elsewhere. The goal waits until this task is resolved.{' '}
          <Doc topic="intake">How to select issues</Doc>
        </p>
      )}
      {pending && (
        <p>
          <strong>Awaiting intake</strong> means the issue has no card yet. Check its labels and any required
          authorization.{' '}
          {hasIntake(project.config)
            ? 'The GitHub Manager checks eligibility on each scan.'
            : 'Automatic GitHub checks are off.'}{' '}
          <Doc topic="scheduler">Check the schedule</Doc>
        </p>
      )}
      {failures > 0 && (
        <p>
          <strong>Lookup failed</strong> means GitHub could not confirm the issue’s status. Check the link and
          repository access. This goal waits until the status is known.{' '}
          <Doc topic="repositories">Check repository access</Doc>
        </p>
      )}
    </>
  )
}

function Objectives() {
  const { state, project, go, open } = useApp()
  const objectives = state.cards.filter((r) => currentCard(r) && isGoal(r)).sort(priorityOrder)
  if (!objectives.length) return null
  const ranked = objectives.filter((r) => !r.hold && r.plan?.priority)
  const tied = ranked.some((r, index) =>
    ranked.slice(0, index).some((o) => o.plan.priority === r.plan.priority),
  )
  const scheduled = Object.entries(project.config.schedules).filter(([, j]) => j.assignment === 'plan')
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
        <Button tone="small" onClick={() => go('Workflow', 'Schedules')}>
          Planning schedule
        </Button>
      }
    >
      {tied && (
        <p className="gl-line">
          Some goals share a priority. Review their order or run the project planning schedule.
        </p>
      )}
      {objectives.map((r) => (
        <div className="gl-line" key={r.id}>
          <div className="gl-grow">
            <button type="button" className="gl-name" onClick={() => open('card', { card: r.id })}>
              {r.title}
            </button> <CardRef name={r.name} />
            <p>
              {r.plan?.url ? (
                <>
                  Priority {r.effective} · {r.unfinished.length} of {r.plan.children.length} open
                  <SubtaskIntake row={r} summary />
                  {' · '}
                  <Link url={r.plan.url}>Read plan</Link>
                </>
              ) : (
                'Awaiting the first assessment'
              )}
            </p>
            {r.reason && <small>{r.reason}</small>}
          </div>
          <small>{cardSummary(r, state.catalog)}</small>
        </div>
      ))}
      <div className="gl-line">
        <span className="gl-grow">
          {scheduled.some(([, j]) => j.enabled)
            ? 'Project planning is scheduled. Each umbrella moves to assessment when its last subtask finishes.'
            : 'Project-wide planning is off. Each umbrella still progresses through its own pipeline.'}
        </span>
        {latest && <RunLink run={latest.run}>Latest planning log</RunLink>}
      </div>
    </Panel>
  )
}
export function Overview() {
  const { state, project, open, go } = useApp()
  const timeline = useRef()
  const onDecisionFocus = useFocusFallback(timeline)
  const cards = state.cards
  const forum = state.project_forum
  const showForum = (topic) =>
    go('Forum', {
      topic,
      filters: { mine: true, project: project.id, status: forum.closed_unread ? 'all' : 'open' },
    })
  const p = project.config
  const active = state.active.filter((r) => !r.project || r.project === project.id)
  const background = (state.background || []).filter((x) => !x.project || x.project === project.id)
  return (
    <>
      <Heading name={p.name} note={<Resources items={p.resources} />}>
        <Automation project={project} />
        <Button icon="plus" onClick={() => open('edit')}>
          New card
        </Button>
      </Heading>
      <ProjectStatus />
      <div className="gl-metrics">
        {metrics.map((metric) => (
          <Metric key={metric.label} metric={metric} project={project} cards={cards} />
        ))}
      </div>
      {forum.rows.length > 0 && (
        <Panel
          name="Your Forum topics"
          sub="Open or unread in this project"
          action={
            <Button tone="small" onClick={() => showForum()}>
              View in Forum · {forum.open + forum.closed_unread}
            </Button>
          }
        >
          <Topics rows={forum.rows} compact choose={showForum} />
        </Panel>
      )}
      <Objectives />
      <div className="gl-two">
        <Decisions scoped onFocus={onDecisionFocus} />
        <Panel
          name="In progress"
          action={
            <button
              ref={timeline}
              className="gl-text-btn"
              onClick={() => go('Stats', { project: project.id })}
            >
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
          <button className="gl-text-btn" onClick={() => go('Stats', { project: project.id, tab: 'Event journal' })}>
            View all →
          </button>
        }
      >
        <EventList events={state.events.slice(0, 6)} />
      </Panel>
    </>
  )
}

function CardStep({ row, outcome = false, onStep }) {
  const { state, project, open } = useApp()
  if (outcome && !row.last_outcome) return '—'
  const pipeline = outcome ? row.last_outcome_pipeline : row.active_pipeline
  const step = outcome ? row.last_outcome_step : row.node
  const route = [pipeline, step].filter(Boolean).join(' / ')
  const node = row.step_links
    ? row.step_links[outcome ? 'outcome' : 'current']
    : routeStep(row, project.config, pipeline, step)
  const assignment = outcome ? node : row.destination
  const label = outcome ? node && stepTitle(node, state.catalog) : destinationTitle(row, state.catalog)
  const badge = outcome ? row.last_outcome : row.stop
  function visit(event) {
    event.stopPropagation()
    const target = { pipeline, step, generation: row.generation }
    if (onStep) onStep(target)
    else open('card', { card: row.id, target })
  }
  return (
    <div className="gl-current-step">
      {label && (
        <span>
          <i className="gl-dot" style={{ background: paint(assignment?.worker) }} />
          {label}
        </span>
      )}
      {route && (
        <small>
          {node ? (
            <button
              type="button"
              className="gl-text-btn"
              title={'Open route / step · ' + route}
              onClick={visit}
            >
              {route}
            </button>
          ) : route}
        </small>
      )}
      {badge && <div><Tag value={badge}>{outcome ? badge : null}</Tag></div>}
    </div>
  )
}

function Captured({ row, events, target }) {
  const { project, go } = useApp()
  const snapshot = row.snapshot
  if (!snapshot) {
    if (row.closed) return null
    const active = row.active_pipeline || row.pipeline
    const source = row.last_outcome_pipeline
    const previews = [active]
    if (source && source !== active && routeStep(row, project.config, source, row.last_outcome_step))
      previews.push(source)
    return (
      <div className="gl-stack">
        <p>
          <b>Waiting to start</b> · Galère will capture the latest saved <Doc topic="snapshot">workflow</Doc>{' '}
          when this card starts.
          {row.selection?.manual
            ? ' This card uses the selected pipeline.'
            : isGoal(row)
              ? ' This card follows the umbrella pipeline.'
              : ' This card follows the project default.'}
        </p>
        {previews.map((name) => (
          <details className="gl-graph-details" key={name}>
            <summary>{name} · Preview</summary>
            <Diagram
              name={name}
              pipe={project.config.pipelines[name]}
              steps={project.config.steps}
              workers={project.config.workers}
              active={name === active ? row.node : undefined}
              target={target}
            />
          </details>
        ))}
      </div>
    )
  }
  const path = events
    .filter((e) => e.kind === 'pipeline.transition' && e.details.generation === row.generation)
    .map((e) => e.details)
  const current = snapshot.active
  const origin = snapshot.origin
  const configured = current === origin ? row.pipeline : current
  const visible = [current, ...Object.keys(snapshot.pipelines).filter((name) => name !== current)]
  return (
    <div className="gl-stack">
      <p>
        {origin !== current && (
          <>
            <b>
              {origin} → {current}
            </b>{' '}
            ·{' '}
          </>
        )}{' '}
        Execution {row.generation} · <Doc topic="snapshot">Captured pipeline</Doc> {id(snapshot.revision)}{' '}
        {snapshot.loop_limit && ' · Pause after ' + snapshot.loop_limit + ' visits to a Worker step'}
        {Object.hasOwn(project.config.pipelines, configured) && (
          <Button tone="small ghost" onClick={() => go('Workflow', { pipeline: configured })}>
            Open project pipeline · {configured}
          </Button>
        )}
      </p>
      {snapshot.workers && (
        <CapturedInstructions row={row} snapshot={snapshot} />
      )}
      {snapshot.instructions && (
        <details className="gl-graph-details">
          <summary>Project instructions</summary>
          <p className="gl-map-copy">{snapshot.instructions}</p>
        </details>
      )}
      {visible.map((name) => (
        <details className="gl-graph-details" key={name}>
          <summary>
            {name} ·{' '}
            {name === current
              ? row.closed
                ? 'Completed route'
                : 'Current route'
              : name === origin
                ? 'Original route'
                : 'Available transfer'}
          </summary>
          <Diagram
            name={name}
            pipe={snapshot.pipelines[name]}
            steps={snapshot.steps}
            workers={snapshot.workers}
            active={name === current && !row.closed ? row.node : undefined}
            target={target}
            past={path.filter((e) => e.pipeline === name)}
          />
        </details>
      ))}
    </div>
  )
}

function CapturedInstructions({ row, snapshot }) {
  const { go } = useApp()
  const [visible, show] = useState(false)
  const open = (group, key) => {
    if (group === 'Project settings') go('Project', 'General')
    else if (group === 'installation') go('Settings', { instruction: key })
    else go('Workflow', { instructionSource: { group, key } })
  }
  return (
    <details className="gl-graph-details" onToggle={(event) => show(event.currentTarget.open)}>
      <summary>Review captured instructions</summary>
      {visible && <InstructionPreview captured={snapshot} card={{ id: row.id, local: !row.source }} open={open} />}
    </details>
  )
}

const cardColumns = {
  destination: 'Current step',
  run: 'Run',
  outcome: 'Last outcome',
  hold: 'Hold',
  unmet: 'Unmet prerequisites',
}
function columnTitle(key) {
  return key === 'destination' || key === 'outcome' ? (
    <>{cardColumns[key]} <span className="gl-route-label">Route / step</span></>
  ) : cardColumns[key]
}

const columnKeys = Object.keys(cardColumns)
const defaultView = { hidden: [], filters: defaultFilters }

function CardChoices({ options, selected, change }) {
  return (
    <div className="gl-list-options">
      {options.map(([key, name]) => (
        <Check
          key={key}
          checked={selected.includes(key)}
          onChange={(on) => change(on ? [...selected, key] : selected.filter((k) => k !== key))}
        >
          {name}
        </Check>
      ))}
    </div>
  )
}

function TreeLines({ depth, guides }) {
  if (!depth) return null
  return (
    <span aria-hidden="true" className="gl-tree-lines">
      {guides.map((level) => <span key={level} style={{ '--level': level }} />)}
      <span className={guides.at(-1) === depth ? 'gl-tree-join' : 'gl-tree-elbow'} />
    </span>
  )
}

function relationshipDescription(row, umbrellas, needs) {
  const count = row.plan?.children?.length
  const names = (refs) => refs.map((ref) => cardLabel(ref.row)).join(', ')
  return [
    count && 'Umbrella with ' + count + (count === 1 ? ' plan item' : ' plan items'),
    umbrellas.length && 'In the plan for ' + names(umbrellas),
    needs.length && 'Depends on ' + names(needs),
  ].filter(Boolean).join('. ') || undefined
}

function CardReferences({
  row, depth, guides, umbrellas, sharedItems, filteredItems, needs, shared, filtered, hasChildren, span,
}) {
  const { open } = useApp()
  const level = depth + 1
  const lines = [
    { relation: 'Umbrellas', link: 'Umbrella for', refs: umbrellas.filter((ref) => ref.hidden), plan: true },
    { relation: 'Also includes', link: 'Plan item of', refs: sharedItems, visible: true },
    { relation: 'Plan items', link: 'Plan item of', refs: filteredItems, plan: true },
    { relation: 'Prerequisites', link: 'Prerequisite for', refs: needs.filter((ref) => ref.hidden) },
    { relation: 'Also needed by', link: 'Depends on', refs: shared, visible: true },
    { relation: 'Dependents', link: 'Depends on', refs: filtered },
  ].filter(({ refs }) => refs.length)

  function links(refs, description) {
    return refs.map(({ row }, i) => (
      <React.Fragment key={row.id}>
        {i > 0 && ', '}
        <button
          className="gl-text-btn"
          title={row.title}
          aria-label={'Open ' + row.name + ' · ' + row.title}
          aria-description={description}
          onClick={() => open('card', { card: row.id })}
        >
          {row.name}
        </button>
      </React.Fragment>
    ))
  }

  function filteredLinks(refs, description) {
    const active = refs.filter(({ row }) => !row.closed)
    const closed = refs.filter(({ row }) => row.closed)
    return (
      <>
        Filtered {active.length > 0 && <>open {links(active, description + ' · Filtered open')}</>}
        {active.length > 0 && closed.length > 0 && ', '}
        {closed.length > 0 && <>closed {links(closed, description + ' · Filtered closed')}</>}
      </>
    )
  }

  return lines.map(({ relation, link, refs, visible, plan }, i) => {
    const description = link + ' ' + row.name
    // All reference rows are leaves before the visible children.
    const more = i < lines.length - 1 || hasChildren
    return (
      <tr
        key={relation}
        className="gl-card-references"
        style={{ '--depth': level }}
        title={relation}
        aria-description={relation}
      >
        <td colSpan={span}>
          <TreeLines depth={level} guides={more ? [...guides, level] : guides} />
          <p>
            {plan && <>{relation} · </>}
            {visible ? <>{relation} {links(refs, description)}</> : filteredLinks(refs, description)}
          </p>
        </td>
      </tr>
    )
  })
}

function FactFilters({ filters, change, cards }) {
  const { state, projectScope } = useApp()
  const boards = Object.values(state.boards)
  const names = (key) => boards.flatMap((b) => b[key])
  // Include captured definitions and retain a saved choice when its last card moves on.
  function choices(key, names = [], describe = (v) => v) {
    const values = new Set([...names, ...cards.map(byFact[key]), filters[key]])
    return [...values].filter((v) => v && v !== '-').sort().map((v) => [v, describe(v)])
  }
  const check = (v) => state.catalog.checks[v]?.title || v
  const pipelines = state.projects.flatMap((p) => p.pipelines)
  const prerequisites = prerequisiteOptions(cards, { ...filters, project: projectScope })
  if (filters.prerequisite && !prerequisites.has(filters.prerequisite))
    prerequisites.set(filters.prerequisite, null)
  return (
    <>
      <CardChoices
        options={[['open', 'Open'], ['closed', 'Closed']]}
        selected={filters.scope}
        change={(scope) => change({ ...filters, scope })}
      />
      <div className="gl-list-options gl-card-filters">
        <FilterFields values={filters} change={change} fields={[
          { key: 'pipeline', label: 'Pipeline', options: [
            ['', 'All pipelines'], ...choices('pipeline', pipelines),
          ] },
          { key: 'step', label: 'Step', options: [
            ['', 'All steps'], ...choices('step', names('steps')),
          ] },
          { key: 'worker', label: 'Assigned Worker', options: [
            ['', 'All assignments'], ['-', 'No Worker'], ...choices('worker', names('workers')),
          ] },
          { key: 'decision', label: 'Pending decision', options: [
            ['', 'All decisions'], ['-', 'No decision'], ...choices('decision', Object.keys(state.catalog.waits), check),
          ] },
          { key: 'check', label: 'Automatic check', options: [
            ['', 'All checks'], ['-', 'No check'], ...choices('check', Object.keys(state.catalog.operations), check),
          ] },
          { key: 'outcome', label: 'Last outcome', options: [
            ['', 'All outcomes'], ['-', 'No outcome'], ...choices('outcome', [...names('outcomes'), 'failed', 'cancelled']),
          ] },
          { key: 'run', label: 'Run state', options: [
            ['', 'All run states'], ['-', 'No active run'], ...choices('run', ['reserved', 'running', 'verifying'], tagLabel),
          ] },
          { key: 'runner', label: 'Worker on run', options: [
            ['', 'All Workers'], ...choices('runner', names('workers')),
          ] },
          { key: 'hold', label: 'Hold', options: [
            ['', 'All holds'], ['unparked', 'Except parked'], ['-', 'No hold'],
            ['controlled', 'Operator control'], ['parked', 'Parked'],
          ] },
          { key: 'stop', label: 'Step interruption', options: [
            ['', 'All steps'], ['-', 'None'], ...choices('stop', ['blocked', 'quiet_host', 'invalid', 'stalled'], tagLabel),
          ] },
          { key: 'unmet', label: 'Unmet prerequisites', options: [
            ['', 'All cards'], ['some', 'One or more'], ['none', 'None'],
          ] },
          { key: 'prerequisite', label: 'Waiting for', options: [
            ['', 'Any prerequisite'],
            ...Array.from(prerequisites, ([key, p]) => [key, p ? cardLabel(p) : 'No longer waiting']),
          ] },
        ]} />
      </div>
    </>
  )
}

export function Cards() {
  const { state, open, projectScope, destination, ctx, cardQuery, setCardQuery } = useApp()
  const cards = state.allCards
  const disk = useQuery('workspace_usage', { project: '' }, 60000)
  const [boardQuery, setBoardQuery] = useState('')
  const toolbarSearch = useRef()
  const filterButton = useRef()
  const filterSearch = useRef()
  const storageKey = 'cardFacts.all'
  const [view, setView] = useState(() => {
    const saved = ctx.storage.get(storageKey, defaultView)
    // Older versions saved the project inside the Cards filter.
    const { project, ...filters } = saved.filters
    return { ...saved, filters }
  })
  // A project count opens with its own empty search. Dismissing it restores the saved view.
  const [shortcut, choose] = useState(destination)
  const query = shortcut ? shortcut.query || '' : cardQuery
  function search(value) {
    if (shortcut) choose({ ...shortcut, query: value })
    else setCardQuery(value)
  }
  // Keep the original sublink mounted so toggling it off preserves keyboard focus.
  const visibleShortcuts = shortcuts.filter((m) =>
    metrics.includes(m) || m.shortcut === 'Decisions' || m.shortcut === destination?.key)
  const { rows, filters, active, searching } = cardBoard(cards, view.filters, {
    project: projectScope, shortcut, query, boardQuery,
  })
  const onListFocus = useFocusFallback(searching ? toolbarSearch : filterButton)
  const columns = columnKeys.filter((key) => !view.hidden.includes(key))
  function applyToolbarSearch(value, target = toolbarSearch) {
    // The action button disappears when the results change.
    target.current.focus()
    setBoardQuery(value)
  }
  function update(patch) {
    const next = { ...view, ...patch }
    setView(next)
    ctx.storage.set(storageKey, next)
  }
  function selectFacts(filters, text = query) {
    setCardQuery(text)
    choose(null)
    update({ filters })
  }
  const newCard = () => {
    const project = state.projects.length === 1 ? state.project.id : projectScope
    if (project && state.boards[project]) open('edit', { project })
    else open('chooseProject')
  }
  const tree = !!view.tree
  const span = columns.length + 3
  const entries = tree ? cardTree(cards, rows) : rows.map((row) => ({ row }))
  // Allow one more level for a filtered or shared dependent below the deepest card.
  const levels = tree ? entries.reduce((max, entry) => Math.max(max, entry.depth + 1), 1) : 1
  return (
    <>
      <Heading
        name="Cards"
        note={
          <>
            Open a card to check its <Doc topic="status">workflow</Doc> or{' '}
            <Doc topic="conversation">talk to a Worker</Doc>.{' '}
            {tree ? 'Branches show plan items under umbrellas and dependents under prerequisites.' : 'Higher priorities run first.'}
          </>
        }
      >
        <div className="gl-switch" role="group" aria-label="Cards view">
          <button autoFocus={!!destination && !tree} aria-pressed={!tree} onClick={() => update({ tree: false })}>
            List
          </button>
          <button autoFocus={!!destination && tree} aria-pressed={tree} onClick={() => update({ tree: true })}>
            Tree
          </button>
        </div>
        <input
          type="search"
          ref={toolbarSearch}
          size={17}
          aria-label="Search all cards"
          placeholder="Search all cards"
          title="Search this board by name, issue number, title, ID or link, ignoring filters"
          value={boardQuery}
          onChange={(event) => setBoardQuery(event.target.value)}
        />
        <ListDialog
          buttonRef={filterButton}
          active={active}
          summary={
            <>
              {rows.length} of {cards.length} cards
              {searching && <><br />Filters paused</>}
            </>
          }
          clear={() => selectFacts({ scope: [] }, '')}
          selectAll={() => selectFacts(allFilters)}
          restore={() => selectFacts(defaultFilters, '')}
        >
          {searching && (
            <div className="gl-row">
              <p>Clear the toolbar search to apply these filters.</p>
              <Button onClick={() => applyToolbarSearch('', filterSearch)}>Clear toolbar search</Button>
            </div>
          )}
          <Input
            type="search"
            ref={filterSearch}
            label="Search cards"
            placeholder="Name, title, ID or link"
            value={query}
            onChange={search}
          />
          <div className="gl-row gl-list-shortcuts">
            {visibleShortcuts.map(({ shortcut: key, label: name }) => (
              <Button
                key={key}
                aria-pressed={shortcut?.key === key}
                onClick={() => choose(shortcut?.key === key ? null : { key, query })}
              >
                {name}
              </Button>
            ))}
          </div>
          <p>Press a shortcut again to return to saved filters. Changing a filter replaces the shortcut and saves your choices on this device.</p>
          <FactFilters filters={filters} change={selectFacts} cards={cards} />
        </ListDialog>
        <ListDialog
          name="Columns"
          active={columnKeys.some((key) => view.hidden.includes(key))}
          clear={() => update({ hidden: columnKeys })}
          selectAll={() => update({ hidden: [] })}
          restore={() => update({ hidden: defaultView.hidden })}
        >
          <p>Choose optional columns for this view on this device.</p>
          <CardChoices
            options={Object.entries(cardColumns)}
            selected={columns}
            change={(shown) => update({ hidden: columnKeys.filter((key) => !shown.includes(key)) })}
          />
        </ListDialog>
        <Button tone="primary" icon="plus" onClick={newCard}>
          New card
        </Button>
      </Heading>
      <Panel>
        {rows.length ? (
          <ListTable
            name="Cards"
            onFocus={onListFocus}
            region={tree ? 'Cards by dependency' : 'Cards by priority'}
            className={tree ? 'gl-card-table gl-card-tree' : 'gl-card-table'}
            style={tree ? { '--columns': span - 1, '--levels': levels } : undefined}
            rows={entries}
            rowKey={({ row }) => row.id}
            activate={({ row }) => open('card', { card: row.id })}
            rowStyle={({ depth }) => tree ? { '--depth': depth } : undefined}
            after={tree ? ({ children, ...entry }) => (
              <CardReferences {...entry} span={span} hasChildren={children.length > 0} />
            ) : undefined}
            columns={[
              { label: 'Card', render: ({ row, label, depth, needs, guides, umbrellas, planItem }) => (
                <>
                  {tree && <TreeLines depth={depth} guides={guides} />}
                  <button
                    className="gl-name"
                    onClick={() => open('card', { card: row.id })}
                    aria-label={'Open card ' + (label ? label + ' ' : '') + row.title}
                    aria-description={tree ? relationshipDescription(row, umbrellas, needs) : undefined}
                  >
                    {label && <span className="gl-issue-number">{label} </span>}
                    {row.title}
                  </button>
                  <p>
                    {row.decision_read != null && <b>{row.decision_read ? 'Read · ' : 'Unread · '}</b>}
                    {projectName(state, row.project)} · <CardRef name={row.name} /> · Disk {cardDisk(disk, row.id)}
                    {isGoal(row) ? ' · Umbrella' : !tree && row.position ? ' · Plan item ' + row.position : ''}
                    {planItem && <> · Plan item {planItem.position} of {planItem.umbrella.name}</>}
                    {tree && needs.length > 0 && <> · Depends on {needs.map((ref) => ref.row.name).join(', ')}</>}
                    {!tree && row.dependencies.length
                      ? ' · ' +
                        row.dependencies.length +
                        (row.dependencies.length === 1 ? ' prerequisite' : ' prerequisites')
                      : ''}
                  </p>
                </>
              ) },
              ...columns.map((key) => ({
                key, label: columnTitle(key), narrow: true, render: ({ row }) => (
                  <>
                  {key === 'run' && (row.run_state
                    ? <Tag value={row.run_state}>{runTitle(row)}</Tag>
                    : <small>No active run</small>)}
                  {key === 'outcome' && <CardStep row={row} outcome />}
                  {key === 'destination' && <CardStep row={row} />}
                  {key === 'hold' && (row.hold ? <Tag value={row.hold} /> : '—')}
                  {key === 'unmet' && (row.unmet.length ? row.unmet.map((p) => (
                    <div key={p.id}>
                      {p.url ? (
                        <><Link url={p.url}>{p.name}</Link> · {p.title}</>
                      ) : (
                        <button className="gl-text-btn" onClick={(event) => {
                          event.stopPropagation()
                          open('card', { card: p.id })
                        }}>
                          {p.title} · {p.name}
                        </button>
                      )}
                    </div>
                  )) : '—')}
                  </>
                ),
              })),
              { label: 'Priority', narrow: true, render: ({ row }) => (
                <>
                  <Button
                    tone="small"
                    icon="edit"
                    aria-label={`Edit priority for ${row.title}, effective priority ${row.effective}`}
                    title="Edit priority"
                    onClick={(event) => {
                      event.stopPropagation()
                      open('priority', { row })
                    }}
                  >
                    {row.effective}
                  </Button>
                  {hasPlanPriority(row) ? (
                    <small> · plan</small>
                  ) : row.effective !== row.priority ? (
                    <small> (base {row.priority})</small>
                  ) : null}
                </>
              ) },
              { label: 'Updated', narrow: true, render: ({ row }) => <small>{format(row.changed, true)}</small> },
            ]}
          />
        ) : !cards.length ? (
          <div className="gl-pad">
            {state.projects.length === 1 && <Intake />}
            <p>For work outside GitHub, create a card manually with one or more links to the task.</p>
          </div>
        ) : searching ? (
          <Empty>
            <div className="gl-stack">
              <b>No cards match this search.</b>
              <Button onClick={() => applyToolbarSearch('')}>Clear search</Button>
            </div>
          </Empty>
        ) : (
          <Empty>
            <div className="gl-stack">
              <b>No cards match this view.</b>
              {query.trim() && (
                <Button onClick={() => applyToolbarSearch(query)}>Search without filters</Button>
              )}
              <Button onClick={() => choose({ key: 'All' })}>Show all cards</Button>
            </div>
          </Empty>
        )}
      </Panel>
      {!!cards.length && (
        <Help title="How do priority and dependencies work?">
          <p>
            Open cards exclude parked and closed work. A <Doc topic="priority">prerequisite</Doc> inherits the
            highest priority of cards that need it. Work normally starts when the prerequisite reaches
            approval. Choose <b>Wait for closure</b> if you need its integrated result. Delivery always waits
            for closure.
          </p>
          {state.projects.length === 1 && <Intake />}
        </Help>
      )}
    </>
  )
}

const hasPlanPriority = (row) => row?.plan?.priority != null || !!row?.parents?.length

const validPriority = (value) => Number.isInteger(value) && Math.abs(value) <= 9999
const priorityError = 'Use a whole number from −9999 to 9999.'

function PriorityField({ row, ...props }) {
  return (
    <Input
      label="Priority"
      type="number"
      min={-9999}
      max={9999}
      note={
        <>
          Higher runs first. Zero is normal. <Doc topic="priority">Effective priority</Doc>
          {row && (
            <>
              {' '}is currently {row.effective}.{' '}
              {hasPlanPriority(row)
                ? 'The plan sets the order. Changing the base priority leaves the plan in place.'
                : 'A prerequisite can inherit a higher priority from cards that need it.'}
            </>
          )}
        </>
      }
      {...props}
    />
  )
}

export function PriorityEditor({ row }) {
  const { state, act, close, focusInvalid } = useApp()
  const [priority, setPriority] = useState(row.priority)
  const [error, setError] = useState('')
  const dirty = priority !== row.priority
  const save = () => {
    if (!validPriority(priority)) {
      setError(priorityError)
      focusInvalid()
      return
    }
    act('card.edit', { project: row.project, card: row.id, priority }, close)
  }
  return (
    <EditSheet
      name="Edit priority"
      action="Save priority"
      dirty={dirty}
      close={close}
      disabled={!dirty}
      save={save}
    >
      <h3>{cardLabel(row)}</h3>
      <PriorityField
        row={state.cards.find((card) => card.id === row.id) || row}
        value={priority}
        error={error}
        onChange={(value) => {
          setPriority(value)
          setError('')
        }}
      />
    </EditSheet>
  )
}

export function CardEditor({ row }) {
  const { project, close, act, state, open, focusInvalid } = useApp()
  const [base] = useState(() =>
    row
      ? { ...row, pipeline: row.selection?.manual === false ? '' : row.pipeline }
      : {
          title: '',
          name: '',
          priority: 0,
          links: { task: '' },
          pipeline: '',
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
  const bind = (key) => ({
    value: data[key],
    error: errors[key],
    onChange: (v) => {
      mark({ ...errors, [key]: null })
      set({ ...data, [key]: v })
    },
  })
  const latest = state.cards.find((c) => c.id === row?.id) || row
  const locked = !!(latest?.run || latest?.acceptance || isReport(latest))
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
  for (const [url, edge] of Object.entries(row?.issue_dependencies || {}))
    choices.push({ id: url, name: url, title: edge.status, external: true, dependencies: [] })
  const available = choices.filter((c) => (cardLabel(c) + ' ' + c.id).toLowerCase().includes(query.toLowerCase()))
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
    if (!validPriority(data.priority)) problems.priority = priorityError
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
      ...(row || data.name.trim() ? { name: data.name.trim() } : {}),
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
    act(row ? 'card.edit' : 'card.create', { project: project.id, card: row?.id, ...fields }, (created) => {
      close()
      if (!row) open('card', { card: created, project: project.id })
    })
  }
  const pipelines = Object.keys(project.config.pipelines).filter(
    (key) => inputOf(project.config.pipelines[key]) === (isGoal(row) ? 'objective' : 'task'),
  )
  const automatic = latest?.automatic_pipeline || project.config.default_pipeline
  const method = isGoal(row) ? 'Umbrella pipeline' : 'Project default'
  return (
    <EditSheet
      name={row ? 'Edit card' : 'New card'}
      action="Save card"
      dirty={dirty}
      close={close}
      disabled={!!existing || (!!row && !dirty)}
      save={save}
      wide
    >
      {!row && (
        <p>
          <b>{projectName(state, project.id)}</b> · Give the Worker links to the original instructions. A GitHub issue marked with{' '}
          <b>{project.config.label}</b> normally gets a card automatically. Manual work can start as soon as
          the project is running.
        </p>
      )}
      <div className="gl-form">
        <Input label="Title" note="A short description for the board." {...bind('title')} />
        <Input
          label="Card name"
          {...bind('name')}
          note={
            <>
              {row ? 'Renaming keeps the same ID and history.' : 'Leave blank for the issue or local number.'}{' '}
              Galère adds <b>{state.project.card_prefix}-</b> if missing.
            </>
          }
        />
      </div>
      <div className="gl-form">
        <PriorityField row={latest} {...bind('priority')} />
        <Input
          label="Pipeline"
          note={
            <>
              {data.pipeline ? 'Keep this pipeline name. ' : 'Use the current default. '}
              {row?.snapshot ? (
                <>
                  Changes apply on <Doc topic="snapshot">restart</Doc>.
                </>
              ) : (
                <>
                  Galère captures the latest <Doc topic="pipeline">workflow</Doc> when work starts.
                </>
              )}
            </>
          }
          options={[
            ['', method + ' · ' + automatic],
            ...(data.pipeline && !pipelines.includes(data.pipeline)
              ? [[data.pipeline, data.pipeline + ' · removed']]
              : []),
            ...pipelines,
          ]}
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
            {isReport(latest)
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
            Open {cardLabel(existing)}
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
            change while it awaits approval. Choose <b>Wait for closure</b> to require the merged result
            first, for example to measure performance on the target branch. Delivery always waits for closure.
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
                  dependencies: v
                    ? [...data.dependencies, c.id]
                    : data.dependencies.filter((x) => x !== c.id),
                  require_closed: v ? data.require_closed : data.require_closed.filter((x) => x !== c.id),
                })
              }
            >
              {cardLabel(c)}{!c.external && (' · ' + (blocked.has(c.id) ? 'Would create a cycle' : cardSummary(c, state.catalog)))}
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
                  {c.external ? 'Wait for merge' : 'Wait for closure'}<span className="gl-sr"> of {c.external ? c.name : c.title}</span>
                </Check>
              </div>
            )}
          </div>
        ))}
        {!!choices.length && !available.length && <p>No matching cards. Try another name, title or ID.</p>}
      </div>
    </EditSheet>
  )
}

function assigned(row, cfg, publication, signal) {
  const pipe = definition(row, cfg)
  const current = currentNode(row, cfg)
  if (publishes(current, publication)) return current.worker
  const route = current?.on[signal]
  const transfer = boundPipe(row.snapshot?.pipelines?.[route?.pipeline], row.snapshot?.steps)
  const next = transfer ? transfer.states[transfer.entry] : pipe?.states[route?.to]
  if (publishes(next, publication)) return next.worker
  const names = new Set(
    Object.values(pipe?.states || {})
      .filter((s) => publishes(s, publication))
      .map((s) => s.worker),
  )
  return names.size === 1 ? [...names][0] : 'the assigned Worker'
}

function ApprovalReply({ url, text, pull }) {
  const { announce } = useApp()
  const field = useRef()
  async function copyApproval() {
    try {
      await navigator.clipboard.writeText(text)
      announce({ text: 'Approval copied. Post it as a new comment on GitHub.' })
    } catch {
      field.current.focus()
      window.getSelection()?.selectAllChildren(field.current)
      announce({ text: 'Approval selected. Press Ctrl+C or ⌘C to copy.' })
    }
  }
  return (
    <div className="gl-stack gl-approval-reply">
      <div className="gl-row">
        <Button tone="small" onClick={copyApproval}>Copy approval</Button>
        <span>Post as a new comment on <Link url={url}>{pull ? url.split('github.com/')[1] : 'the issue'}</Link>.</span>
      </div>
      <code ref={field} tabIndex={0}>{text}</code>
    </div>
  )
}

function NextAction({ row, queued, terminal }) {
  const { project, state, live } = useApp()
  const owner = state.projects.find((p) => p.id === row.project)
  const node = currentNode(row, project.config)
  const step = node?.worker || row.active_pipeline || row.pipeline
  const report = isReport(row)
  const proposer = assigned(row, project.config, 'proposal', 'revise')
  const applying = assigned(row, project.config, 'plan', 'approve')
  const assessor = assigned(row, project.config, 'assessment', 'done')
  const { wait, operation } = row.destination || {}
  const proposing = publishes(node, 'proposal')
  const integrating = operation === 'merge'
  function advice() {
    if (row.closed)
      return report
        ? 'After ' + applying + ' recorded your decision in the linked plans, Galère closed this investigation. Each umbrella stays open for its own verification.'
        : 'Work is complete and local working directories are released. Restart only if you intend to run this card again.'
    if (row.hold === 'parked')
      return 'The card keeps its issue and available harness history. Unpark to rebuild clean checkouts when work resumes.'
    if (row.hold === 'controlled') {
      if (terminal) return label(terminal) + ' has a terminal open. Exit the CLI before choosing Return to workflow.'
      if (row.run || queued)
        return 'Wait for this turn and any queued messages to finish. Open a session to check the conversation.'
      if (report)
        return 'Automation is frozen. Return the card to the workflow to ' + (proposing
          ? 'let ' + proposer + ' review the report and propose a plan.'
          : 'resume the discussion of this report.')
      return 'Automation is frozen. Open a session to talk to a Worker or return the card to the workflow.'
    }
    if (row.run_state === 'verifying')
      return 'Galère saved the Worker’s reply. It will check the evidence again automatically when GitHub is available. The Worker slot is free. See the run log for details.'
    if (integrating && row.run) return 'The merge queue is checking the approved delivery. Open the run log to follow its progress.'
    if (row.run_state === 'reserved') return 'A slot has been reserved for ' + row.run_worker + '.'
    if (row.run) return 'A turn is in progress. View the session to follow the work without interrupting it.'
    if (row.stop === 'invalid')
      return 'This step cannot run. Check its evidence and Worker instructions. The Technician can repair the route, or you can select a valid pipeline and restart.'
    if (row.stop === 'stalled' && row.provider_rejection)
      return 'Only the operator can resume this card. Leave it stalled while the provider restriction applies.'
    if (row.stop === 'stalled')
      return row.loop ? (
        <>
          Inspect the repeated route and latest replies. After resolving the cause, choose Retry step to reset
          the count. If you edited the workflow, use Restart card to apply it.{' '}
          <Doc topic="loops">Visit limits</Doc>
        </>
      ) : 'Automatic retries stopped. Inspect the last run. Retry keeps the saved workflow. Restart to pick up changed Worker settings, or have the Technician repair this card.'
    if (row.quiet_host) {
      const { limits, reading } = row.quiet_host
      const selected = limits.per_cpu
      return (
        <>
          The Worker slot is free. Galère checks CPU use for two seconds before resuming {step}.
          {' '}Host limit · {limits.max_busy_cpus} busy {limits.max_busy_cpus === 1 ? 'CPU' : 'CPUs'}.
          {selected && <> Logical CPUs {selected.ids.join(', ')} · at most {selected.max_percent}% each.</>}
          {reading && <> Last sample · {reading}.</>}
          {' '}Retry step skips this wait. The benchmark still has to verify its own conditions.
        </>
      )
    }
    if (row.stop === 'blocked')
      return 'Review the reason and any linked question. Resolve it at the source, then choose Retry step to resume with ' + step + '.'
    if (wait === 'proposal')
      return 'Reply on the original issue as @' + project.config.operator +
        '. Approve the proposed plan, reject it or explain what to change. Send questions and corrections to ' +
        proposer + ' there. Final approval authorizes the plan updates and closes this investigation once they are recorded.'
    if (wait === 'objective') {
      const closure = row.objective_closure
      const operator = '@' + project.config.operator
      if (closure?.reason)
        return closure.reason + ' To approve the whole goal, read the latest review and post a fresh approval comment as ' +
          operator + '. You can leave the issue closed.'
      if (closure)
        return '@' + closure.closed_by + ' closed the umbrella as completed after the latest review. The GitHub Manager will verify the result and closure. No comment is needed.'
      return 'Read the latest independent review. To approve the whole goal as ' + operator +
        ', close the umbrella as completed on GitHub or post an approval comment on the issue.'
    }
    if (wait === 'delivery')
      return row.source
        ? 'On GitHub, approve the current pull request or confirm agreement in the linked discussion as @' +
          project.config.operator + '. The GitHub Manager checks for that decision.'
        : 'Review the linked result. A local approval cannot authorize a remote merge.'
    if (row.waiting.some((id) => row.issue_dependencies?.[id]))
      return 'Check the GitHub prerequisites below. The Manager rechecks them on each scan. This wait uses no Worker slot.'
    if (operation === 'subtasks')
      return row.unfinished.length
        ? 'This card uses no Worker slot while waiting. After the last subtask closes or is deleted, ' +
          assessor + ' checks the whole goal.'
        : 'The list is complete. Assessment starts automatically on the next scheduler pass and uses no Worker slot while waiting.'
    if (operation === 'prerequisites')
      return (row.acceptance ? 'Approval is recorded. ' : '') + 'Work will continue when the last prerequisite closes.'
    if (operation === 'close')
      return isGoal(row)
        ? 'The GitHub Manager will confirm that the goal, review, integrated revisions and your agreement are still current.'
        : row.source
          ? 'The GitHub Manager will check delivery and your approval before closing this card.'
          : 'Check the linked result and close this card when satisfied.'
    if (row.waiting.length)
      return node?.requires_closed
        ? 'Delivery waits until every prerequisite is closed.'
        : row.waiting.some((id) => row.require_closed.includes(id))
          ? 'Work resumes automatically when the marked prerequisites close and the others reach approval.'
          : 'Check the waiting prerequisites below. Work can build on them once they reach approval.'
    if (proposing)
      return step + ' will review the report and propose what to change in the project plan. Wait for a comment on the issue.'
    if (publishes(node, 'plan'))
      return 'You approved the proposal. ' + step +
        ' will update the affected plans and return links to the signed comments. Galère checks those links and your approval before closing this investigation.'
    if (integrating) return 'Approval recorded. See Merge Queues for the destination order and current checks.'
    if (publishes(node, 'findings'))
      return step + ' will independently verify the entire goal against the integrated project, including requirements shared by several subtasks.'
    if (publishes(node, 'assessment'))
      return step + ' will check the integrated goal, add missing work or submit evidence for independent review.'
    return row.destination?.worker
      ? 'Assigned to ' + step + '. Eligible work starts automatically as capacity becomes available.'
      : 'Check the current pipeline and its step definition.'
  }
  return (
    <div className="gl-stack gl-advice">
      <h4>What happens next</h4>
      <div>
        {advice()}{' '}
        {(wait === 'delivery' || wait === 'objective' || integrating || operation === 'close') && (
          <Doc topic="approval">Approval and delivery rules</Doc>
        )}
        {(row.stop || row.hold === 'parked' || row.closed) && (
          <Doc topic="restart">When to retry, park or restart</Doc>
        )}
        {row.waiting.length > 0 && <Doc topic="priority">How dependencies work</Doc>}
        {operation === 'subtasks' && <Doc topic="planning">Planning and independent review</Doc>}
        {report && <Doc topic="reports">How report decisions work</Doc>}
      </div>
      {(!row.objective_closure || row.objective_closure.reason) &&
        Object.entries(row.approval_replies || {}).map(([url, text]) => (
          <ApprovalReply key={url} url={url} text={text} pull={wait === 'delivery'} />
        ))}
      {wait === 'objective' && (
        <div className="gl-row">
          <Link url={row.source}>Open umbrella issue</Link>
          <Link url={row.links.report}>Read latest review</Link>
          <Link url={row.links.plan}>Read plan</Link>
        </div>
      )}
      {report && (
        <div className="gl-row">
          <Link url={row.links.report}>Read report</Link>
          {row.links.proposal && (
            <Link url={row.links.proposal}>
              {wait === 'proposal' ? 'Read proposal and reply' : 'Read proposal'}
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
      {row.waiting.length > 0 && (wait || operation || row.hold || row.stop || row.run) && !row.closed && (
        <p>Some prerequisites are still unresolved. Check them below before delivery or closure.</p>
      )}
      {row.eligible && (owner?.paused || !live) && (
        <p>
          {owner?.paused
            ? 'Start this project from Overview to run new work.'
            : 'Check the shared scheduler in Settings → System.'}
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

export function QuietHost({ row, run }) {
  const { act, close } = useApp()
  const [busy, setBusy] = useState('')
  const [pinned, setPinned] = useState(false)
  const [cpus, setCpus] = useState('')
  const [peak, setPeak] = useState('')
  const ids = cpus.split(',').map((part) => part.trim())
  const validIds = ids.length <= 64 && ids.every((id) => /^\d+$/.test(id) && Number(id) <= 65535)
  const validBusy = busy > 0 && busy <= 65536
  const validPeak = peak !== '' && peak >= 0 && peak < 100
  const submit = () => {
    const limits = { max_busy_cpus: busy }
    if (pinned) limits.per_cpu = { ids: ids.map(Number), max_percent: peak }
    act('card.quiet_host', { project: row.project, card: row.id, run, limits }, close)
  }
  return (
    <Sheet
      name="Wait for a quiet host"
      close={close}
      footer={
        <>
          <Button onClick={close}>Cancel</Button>
          <Button tone="primary" disabled={!validBusy || (pinned && (!validIds || !validPeak))} onClick={submit}>
            Start waiting
          </Button>
        </>
      }
    >
      <div className="gl-stack">
        <b>{cardLabel(row)}</b>
        <p>{row.reason}</p>
        <p>
          Use this only when CPU load is the sole blocker. After a quiet two-second sample, Galère
          resumes the same session with its saved work. The original benchmark rules still apply.
        </p>
        <Input
          label="Maximum busy CPUs"
          note="Use the total across the host. For example, 1 means 12.5% overall on eight logical CPUs."
          type="number" step="any" min={0} max={65536} value={busy} onChange={setBusy}
          error={busy !== '' && !validBusy && 'Enter a value above 0 and at most 65536.'}
        />
        <Check checked={pinned} onChange={setPinned}>Also check individual CPUs</Check>
        {pinned && (
          <>
            <Input
              label="Logical CPU IDs"
              note="Enter up to 64 IDs separated by commas."
              value={cpus} onChange={setCpus}
              error={cpus && !validIds && 'Use up to 64 whole numbers from 0 to 65535.'}
            />
            <Input
              label="Maximum use per selected CPU (%)"
              type="number" step="any" min={0} max={100} value={peak} onChange={setPeak}
              error={peak !== '' && !validPeak && 'Enter a percentage from 0 up to but excluding 100.'}
            />
          </>
        )}
      </div>
    </Sheet>
  )
}

export function RestartCard({ row, restart }) {
  const { act, close } = useApp()
  const [step, setStep] = useState('')
  const { pipeline, entry, steps } = restart
  const options = Object.keys(steps)
    .filter((key) => key !== entry)
    .map((key) => [key, key + ' · ' + steps[key]])
  const submit = () => {
    const target = step ? { pipeline, step } : {}
    act('card.restart', { project: row.project, card: row.id, ...target }, close)
  }
  return (
    <Sheet
      name="Restart card"
      close={close}
      footer={
        <>
          <Button onClick={close}>Cancel</Button>
          <Button tone="danger" disabled={!steps[entry]} onClick={submit}>
            Restart card
          </Button>
        </>
      }
    >
      <div className="gl-stack">
        <p>
          Stop work on <b>{cardLabel(row)}</b> and return it to the queue. When work starts, Galère loads the
          latest version of <b>{pipeline}</b>{row.selection?.manual === false && ' (project default)'}.
        </p>
        {steps[entry] ? (
          <Input
            label="Starting step"
            options={[['', entry + ' · ' + steps[entry] + ' (default)'], ...options]}
            value={step}
            onChange={setStep}
            note="Steps that require prior approval or evidence are unavailable."
          />
        ) : (
          <p>Edit the card to select an existing pipeline before restarting.</p>
        )}
        <p>
          Restart clears approval, queued messages, operator control and sessions.{' '}
          {row.source
            ? 'Only the task link stays on the card. GitHub history is preserved.'
            : 'The card keeps its links.'}
        </p>
        <p>
          Galère saves the entire card scratch directory on disk, including clean checkouts. Review the saved
          folder on the card and remove it when safe.
        </p>
      </div>
    </Sheet>
  )
}

function decisionFields(data) {
  return { generation: data.card.generation, decision_revision: data.decision_revision }
}

function CardLinks({ data, send }) {
  const { ask } = useApp()
  const row = data.card
  const entries = Object.entries(row.links)
  const isPull = ([name, url]) => !['feedback', 'question'].includes(name) &&
    /^https:\/\/github\.com\/[\w.-]+\/[\w.-]+\/pull\/[1-9]\d*\/?(?:#.*)?$/.test(url)
  const pulls = entries.filter(isPull)
  const others = entries.filter((entry) => !isPull(entry))
  const results = useQuery(pulls.length ? 'delivery_ci' : null, { card: row.id, ...decisionFields(data), pulls }, 60000)
  const policy = data.project_ignore_failed_ci ? 'Ignore failures' : 'Require passing CI'
  const merging = !!row.run && row.destination?.operation === 'merge'
  function markSuite(result, problem) {
    if (!data.ci_choice || !problem.empty_suite || problem.marked_dormant || result.state === 'Unknown') return null
    const { url, head, branch } = result
    const label = 'Mark suite dormant'
    const submit = () => send('dormant_suite', { ...decisionFields(data), url, head, branch, suite: problem.empty_suite, dormant: true })
    return (
      <> <Button disabled={merging} aria-label={label + ' · ' + problem.name} onClick={() =>
        ask(label, `Confirm that ${problem.name} is from an inactive integration and you expect it to run no jobs for ${result.pull} at ${head.slice(0, 8)}. Galère will check the suite and the ${branch} branch rules again before merging.`, submit, 'primary')
      }>{label}</Button></>
    )
  }
  return (
    <div className="gl-stack">
      {!!pulls.length && (
        <div className="gl-card-pulls">
          <h3>Pull requests</h3>
          {!results?.length && pulls.map(([key, url]) => <Link key={key} url={url} />)}
          <DeliveryChecks results={results} suiteControl={markSuite} />
          {!!data.dormant_suites?.length && (
            <ul>
              {data.dormant_suites.map(({ url, head, branch, id, app, updated_at }) => (
                <li key={url + '#' + id}>
                  <Link inline url={url}>{url.slice('https://github.com/'.length).replace('/pull/', '#')}</Link>
                  {' · '}<Link inline url={url + '/checks'}>Suite #{id}</Link> · <code>{head.slice(0, 8)}</code>{' '}
                  <Button
                    disabled={merging}
                    aria-label={'Wait for suite · Suite #' + id}
                    onClick={() => send('dormant_suite', {
                      ...decisionFields(data), url, head, branch, suite: { id, app, updated_at }, dormant: false,
                    })}
                  >Wait for suite</Button>
                </li>
              ))}
            </ul>
          )}
          {data.ci_choice && (
            <Input
              label="Failed CI at merge"
              value={data.ignore_failed_ci == null ? 'default' : String(data.ignore_failed_ci)}
              options={[['default', 'Project default · ' + policy], ['false', 'Require passing CI'], ['true', 'Ignore failures']]}
              disabled={merging}
              onChange={(v) => send('ci', { ...decisionFields(data), ignore_failed_ci: v === 'default' ? null : v === 'true' })}
              note="Applies to this delivery. Pending checks, required approvals and branch protection still apply."
            />
          )}
        </div>
      )}
      {!!others.length && (
        <>
          <h3>Task and results</h3>
          <Pairs items={others.map(([k, url]) => [k, <Link url={url} />])} />
        </>
      )}
    </div>
  )
}

export function CardSheet({ card, target }) {
  const [selected, selectStep] = useState(target)
  const { state, open, close, act, ask, go } = useApp()
  const sessions = useRef()
  const data = useQuery('detail', { card }, 3500)
  const disk = useQuery('workspace_usage', { card }, 15000)
  const opened = useRef()
  useEffect(() => {
    if (!data || opened.current === card) return
    opened.current = card
    if (data.card.decision_read) {
      act('card.read', { project: data.card.project, card, ...decisionFields(data), read: false })
    }
  }, [card, data])
  if (!data) return <Sheet name="Loading card" close={close} />
  const row = data.card
  const forumLink = { card, project: row.project, cardName: row.name }
  const saved = data.saved_workspaces || []
  const evidence = data.saved_evidence || []
  const send = (action, extra = {}, done) =>
    act('card.' + action, { project: row.project, card, ...extra }, done)
  const confirm = (name, note, action) =>
    ask(name, note, () => send(action, {}, action === 'delete' ? close : undefined))
  const live = row.hold === 'controlled'
  const held = !!row.hold
  return (
    <Sheet
      name={'Card ' + row.name}
      heading={<>Card <CardRef name={row.name} /></>}
      close={close}
      wide
      footer={
        <>
          <Button
            tone="dangerText"
            disabled={!!data.terminal}
            onClick={() =>
              confirm(
                'Delete card',
                'Stop any work and remove this card, its dependencies, local sessions and local checkouts. A labeled open issue may return as a new card. To prevent that, park the card instead.',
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
                disabled={!!data.terminal}
                onClick={() =>
                  confirm(
                    'Park card',
                    'Stop work, discard queued messages and remove the entire card scratch directory, including unpublished files. The card still reserves the issue. Unpark to rebuild clean directories and reuse any available harness history.',
                    'park',
                  )
                }
              >
                Park
              </Button>
            )
          )}
          <Button
            disabled={!!data.terminal}
            onClick={() => open('restart', { row, restart: data.restart })}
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
        <span>
          Priority {row.priority} · <Doc topic="priority">effective priority</Doc> {row.effective}
          {hasPlanPriority(row) && (
            <>
              {' '}· <Doc topic="planning">Plan priority</Doc>
            </>
          )}
        </span>
        <Button tone="small" icon="edit" onClick={() => open('priority', { row })}>
          Edit priority
        </Button>
        {data.runs.length > 0 && (
          <Button
            tone="small"
            onClick={() => {
              sessions.current?.focus({ preventScroll: true })
              sessions.current?.scrollIntoView({ block: 'start' })
            }}
          >
            Sessions and runs ↓
          </Button>
        )}
      </div>
      <div className="gl-row">
        <h2 className="gl-grow">{row.title}</h2>
        {row.decision_read != null && (
          <>
            <Tag>{row.decision_read ? 'Read' : 'Unread'}</Tag>
            <Button tone="small" onClick={() => send('read', { ...decisionFields(data), read: !row.decision_read })}>
              {row.decision_read ? 'Mark unread' : 'Mark read'}
            </Button>
          </>
        )}
      </div>
      <CardLinks data={data} send={send} />
      <p>Card ID · <CardRef id={row.id} /></p>
      <p>
        {projectName(state, row.project)} · Card disk now · {cardDisk(disk, card)}
        {data.cleanup_pending && ' · Cleanup pending. Galère retries after work stops on the next scheduler check.'}
      </p>
      {evidence.length > 0 && (
        <details>
          <summary>Saved review evidence ({evidence.length})</summary>
          {evidence.map(({ seq, at, details }) => (
            <p key={seq}>
              {format(at, true)} · {details.worker} · {details.files} {details.files === 1 ? 'file' : 'files'} ·{' '}
              {formatBytes(details.size)}
              <br />
              <code>{details.folder}</code>
            </p>
          ))}
          <p>
            Find each folder under the project scratch directory used for that review. These files stay
            on disk after card cleanup. Remove them when you no longer need them.
          </p>
        </details>
      )}
      {saved.length > 0 && (
        <details>
          <summary>Card scratch directories saved on restart ({saved.length})</summary>
          {saved.map((event) => (
            <p key={event.seq}>{event.message}</p>
          ))}
          <p>
            Saved folders are separate from the disk usage above. Check for unpublished work before
            removing them. <Doc topic="restart">Recover local work</Doc>
          </p>
        </details>
      )}
      <div className="gl-row">
        <div>
          <small>Current step · Route / step</small>
          <CardStep row={row} onStep={selectStep} />
        </div>
        {row.run_state ? <Tag value={row.run_state}>{runTitle(row)}</Tag> : <small>No active run</small>}
        <div>
          <small>Last outcome · Route / step</small>
          <CardStep row={row} outcome onStep={selectStep} />
        </div>
        {row.hold && <Tag value={row.hold} />}
      </div>
      <Captured
        row={row}
        events={data.events}
        target={selected?.generation === row.generation ? selected : undefined}
      />
      <NextAction row={row} queued={data.queued.length} terminal={data.terminal} />
      {!!row.plan?.children?.length && (
        <div className="gl-stack">
          <h3>Required work in priority order</h3>
          <p>
            Each item shows its current workflow details. Check the latest <Doc topic="planning">plan</Doc> after
            reassessment.
          </p>
          <SubtaskIntake row={row} />
          <ol className="gl-stack">
            {row.plan.children.map((url) => {
              const child = state.cards.find((r) => r.source === url)
              return (
                <li key={url}>
                  {child ? (
                    <>
                      <button className="gl-text-btn" onClick={() => open('card', { card: child.id })}>
                        {cardLabel(child)}
                      </button>{' '}
                      <small>{cardSummary(child, state.catalog)}</small>
                    </>
                  ) : (
                    <>
                      <Link url={url} /> <Tag>{title(row.subtasks[url] || 'awaiting intake')}</Tag>
                    </>
                  )}
                </li>
              )
            })}
          </ol>
        </div>
      )}
      {row.parents?.map((key) => (
        <div key={key} className="gl-row">
          <CardRef name={state.cards.find((r) => r.id === key)?.name} />
          <button className="gl-text-btn" onClick={() => open('card', { card: key })}>
            Umbrella · {state.cards.find((r) => r.id === key)?.title || 'Open umbrella'}
          </button>
        </div>
      ))}
      {row.dependencies.length > 0 && (
        <div className="gl-stack">
          <h3>Prerequisites</h3>
          {Object.entries(row.issue_dependencies || {}).map(([url, edge]) => (
            <div key={url}>
              <div className="gl-row">
                <Link url={url} />
                <Tag tone={edge.verified ? 'good' : 'dim'}>{edge.merge ? 'Wait for merge' : 'Issue'}</Tag>
              </div>
              <p>{edge.status}</p>
              {edge.pulls.map((link) => (
                <div key={link}>
                  <Link url={link} />{edge.obstacle === link && ' · needs attention'}
                </div>
              ))}
            </div>
          ))}
          {row.dependencies.filter((d) => !row.issue_dependencies?.[d]).map((d) => (
            <div key={d} className="gl-row">
              <CardRef name={state.cards.find((c) => c.id === d)?.name} />
              <button className="gl-text-btn" onClick={() => open('card', { card: d })}>
                {state.cards.find((c) => c.id === d)?.title || 'Open prerequisite'}
                {row.waiting.includes(d)
                  ? row.require_closed.includes(d) || currentNode(row, state.project.config)?.requires_closed
                    ? ' · waiting for closure'
                    : ' · waiting'
                  : row.require_closed.includes(d) ? ' · closed' : ''}
              </button>
            </div>
          ))}
        </div>
      )}
      <div className="gl-row">
        {live ? (
          <Button
            disabled={!!data.terminal || !!row.run || data.queued.length > 0}
            onClick={() => send('release')}
          >
            Return to workflow
          </Button>
        ) : (
          !held &&
          !row.closed &&
          data.sessions.length > 0 && <Button onClick={() => send('take')}>Take control</Button>
        )}
        {!held && !row.run && row.stop && (
          <Button onClick={() => send('retry')}>Retry step</Button>
        )}
        {data.quiet_host_run && (
          <Button onClick={() => open('quietHost', { row, run: data.quiet_host_run })}>
            Wait for a quiet host
          </Button>
        )}
        {!held && !row.source && !row.stop && row.destination?.wait === 'delivery' && (
          <>
            <Button
              onClick={() =>
                ask(
                  'Approve without delivery',
                  'Record your approval without merging. You’ll still need to close the card after checking the result.',
                  () => send('accept', { delivery: false }),
                  'primary',
                )
              }
            >
              Approve without delivery
            </Button>
          </>
        )}
        {!held && !row.source && !row.stop && row.destination?.operation === 'close' && (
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
          !isGoal(row) &&
          !isReport(row) && (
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
        {!held && !row.run && !row.closed && isGoal(row) && (
          <Button
            onClick={() =>
              confirm(
                'Request reassessment',
                'Clear the current closure decision and reassess this objective after outstanding subtasks finish. This works even if project-wide planning is off.',
                'route',
              )
            }
          >
            Request reassessment
          </Button>
        )}
      </div>
      <Panel
        name="Forum"
        sub="Discuss this card with Staff. Keep delivery approvals on GitHub."
        action={
          <Button
            tone="small"
            icon="plus"
            onClick={() => go('Forum', { ...forumLink, create: true })}
          >
            New topic
          </Button>
        }
      >
        <Topics rows={data.topics.rows} compact />
        {data.topics.before && (
          <div className="gl-line">
            <Button tone="small" onClick={() => go('Forum', forumLink)}>
              All topics for this card
            </Button>
          </div>
        )}
      </Panel>
      <div ref={sessions} tabIndex={-1} aria-label="Sessions and runs" role="region">
        <Panel
          name="Sessions and runs"
          sub={
            row.closed || row.hold === 'parked'
              ? 'Available history is read-only.'
              : data.terminal
                ? 'You can still read previous run logs here.'
                : live
                  ? 'The card is on hold. Open a session to chat here or open the Worker’s CLI in a terminal.'
                  : 'View a run without pausing. Take control to freeze this card after the current turn.'
          }
        >
          <WorkerTerminal detail={data} />
          {data.runs.length ? <Runs runs={data.runs} row={row} /> : <Empty>No Worker has started.</Empty>}
        </Panel>
      </div>
      <Panel name="History">
        <EventList events={data.events} />
      </Panel>
    </Sheet>
  )
}

export function Session({ run, card, info }) {
  const { state, project, close, act, read, ask, live, go, open } = useApp()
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
  const detail = useQuery(card ? 'detail' : null, { card }, 2400)
  const disk = useQuery(card ? 'workspace_usage' : null, { card }, 60000)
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
        update((old) => ({ ...old, ...data.run, events: data.events }))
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
  // Forum and retained logs can belong to a different project than the selected board.
  const owner = state.projects.find((p) => p.id === meta?.project)
  const prompt = lines
    .filter((x) => x.run === active && x.kind === 'prompt')
    .map((x) => x.text)
    .join('')
  const output = lines.filter((x) => x.kind !== 'prompt')
  return (
    <Sheet name={label(meta?.worker || 'Session') + ' · ' + id(active)} close={dismiss} wide>
      {row ? <h3>{cardLabel(row)}</h3> : meta?.card_name && <h3>{meta.card_name}</h3>}
      {session && <WorkerTerminal detail={detail} selected={session} />}
      {meta && (
        <>
          <div className="gl-row">
            <Tag value={runState(meta)} />
            {!!meta.awaiting_collection && <span>Reply received · awaiting scheduler</span>}
            {meta.result && <b>{meta.result}</b>}
            {format(meta.start, true)}
            <small>{runDuration(meta, state.now)}</small>
          </div>
          {cfg && (
            <Pairs
              items={[
                [
                  'Trigger',
                  meta.purpose === 'dialogue'
                    ? 'Operator chat'
                    : meta.card
                      ? 'Card · ' + (meta.purpose === 'resend' ? 'Retry' : 'Pipeline')
                      : cfg.topic
                        ? 'Forum mention'
                        : cfg.trigger || 'Job',
                ],
                ['Scheduled job', !cfg.topic && meta.job],
                ['Due', !cfg.topic && meta.due && format(meta.due, true)],
                ['Project', projectName(state, meta.project)],
                ['Pipeline', cfg.pipeline],
                ['Position', cfg.step],
                ['Operation', cfg.definition || cfg.assignment || cfg.template_file],
                ['Captured revision', cfg.graph_revision],
                ['Harness', harnessNames[cfg.harness] || cfg.harness],
                ['Provider', cfg.provider || null],
                [
                  'Model',
                  meta.kind === 'merge' ? null : (cfg.model || (cfg.harness === 'hermes' ? 'Model not recorded' : 'CLI default')) +
                    ' · ' +
                    cfg.effort,
                ],
                ['Revision', cfg.version],
                ['Identity', Object.values(cfg.identity || {}).join(', ') || 'Hermes profile'],
                ['Session', session?.thread || meta.session],
                ['Tokens', tokenText(tokenReport(meta))],
                ['Card disk now', card ? cardDisk(disk, card) : null],
              ].filter(([, v]) => v != null)}
            />
          )}
          {(meta.message || meta.metrics?.detail) && <div className="gl-callout">{meta.message || meta.metrics.detail}</div>}
          <div className="gl-row">
            {row && (
              <Button tone="small" onClick={() => open('card', { card })}>
                Open card
              </Button>
            )}
            {cfg?.pipeline && owner?.pipelines.includes(cfg.pipeline) && (
              <Button tone="small" onClick={() => go('Workflow', { pipeline: cfg.pipeline }, owner.id)}>
                Current pipeline
              </Button>
            )}
            {meta.job &&
              project &&
              Object.hasOwn(project.config.schedules, meta.job) &&
              meta.project === project.id && (
                <Button tone="small" onClick={() => go('Workflow', 'Schedules')}>
                  Current schedule
                </Button>
              )}
          </div>
          {prompt && (
            <Help title="Prompt sent to the agent">
              <pre className="gl-run-prompt" tabIndex={0}>
                {prompt}
              </pre>
            </Help>
          )}
          {meta.events?.length > 0 && (
            <Help title="Run events">
              <EventList events={meta.events.map((x) => ({ ...x, run: null }))} />
            </Help>
          )}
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
        {output.length ? (
          output.map((x, i) => (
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
      {meta?.config?.topic ? (
        <div className="gl-row">
          <Button onClick={() => go('Forum', { topic: meta.config.topic })}>Open Forum topic</Button>
          <Doc topic="retention">How long logs are kept</Doc>
        </div>
      ) : (
        !card && (
          <p>
            {meta?.job && 'Scheduled runs start a new session each time. '}This view is read-only.{' '}
            <Doc topic="retention">How long logs are kept</Doc>
          </p>
        )
      )}
      {meta &&
        !cfg?.topic &&
        !text.trim() &&
        (!meta.project || owner) && (
          <div className="gl-row">
            <Button
              tone="small"
              icon="Forum"
              onClick={() =>
                go('Forum', {
                  create: true,
                  to: 'Technician',
                  run: meta.id,
                  card: row?.id,
                  cardName: row?.name,
                  project: meta.project,
                })
              }
            >
              Ask Technician about this run
            </Button>
          </div>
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
        !detail.terminal &&
        row.hold !== 'parked' &&
        (held ? (
          <>
            <p>
              <Doc topic="conversation">Operator control</Doc> freezes automatic progression.{' '}
              {!live
                ? 'Check Settings → System. An active scheduler delivers queued messages.'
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
              note="The Worker uses the same local checkouts and can make changes. Keep credentials out of messages."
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
