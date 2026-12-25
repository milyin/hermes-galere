import React, { useState, useEffect } from 'react'
import {
  Button,
  CardId,
  Doc,
  Empty,
  Heading,
  Input,
  LogLink,
  Panel,
  Tag,
  age,
  format,
  label,
  paint,
  skipReason,
  useApp,
  useQuery,
} from './common'
import { Events } from './work'

export function Runs() {
  const { destination, project, runFilters } = useApp()
  const previous = !destination && runFilters.current.get(project.id)
  const [journal, setJournal] = useState(previous?.journal || destination === 'Events')
  const filters = useState(previous?.filters || { job: destination?.job || '' })
  const pages = useState(previous?.pages || [])
  const eventFilter = useState(previous?.eventFilter || '')
  const eventLimit = useState(previous?.eventLimit || 80)
  // Preserve a project's search across a trip to Stats or a Forum conversation.
  useEffect(() => {
    runFilters.current.set(project.id, {
      journal,
      filters: filters[0],
      pages: pages[0],
      eventFilter: eventFilter[0],
      eventLimit: eventLimit[0],
    })
  }, [project.id, journal, filters[0], pages[0], eventFilter[0], eventLimit[0]])
  return (
    <>
      <div className="gl-switch" role="group" aria-label="Run history view">
        <button aria-pressed={!journal} onClick={() => setJournal(false)}>
          Runs and skips
        </button>
        <button aria-pressed={journal} onClick={() => setJournal(true)}>
          Event journal
        </button>
      </div>
      {journal ? (
        <Events search={eventFilter} windowSize={eventLimit} />
      ) : (
        <RunHistory search={filters} pagination={pages} />
      )}
    </>
  )
}

const causes = {
  card: 'Card',
  dialogue: 'Operator chat',
  schedule: 'Schedule',
  manual: 'Run now',
  idle: 'Idle queue',
  evidence: 'New evidence',
  incident: 'Incident',
  forum: 'Forum mention',
  repair: 'Repair reassessment',
  template: 'Template merge',
  job: 'Earlier job',
}

function RunHistory({ search: [filters, set], pagination: [pages, page] }) {
  const { project, state, go, showLogs, open } = useApp()
  const before = pages.at(-1)
  const result = useQuery(
    'runs',
    { project: project.id, ...filters, before, limit: 60 },
    before ? 0 : 6000,
    filters.query ? 180 : 0,
  )
  const update = (patch) => {
    set(patch)
    page([])
  }
  const bind = (k) => ({ value: filters[k] || '', onChange: (v) => update({ ...filters, [k]: v }) })
  const agents = [
    ...Object.keys(project.config.workers),
    ...Object.keys(project.config.staff),
    ...Object.keys(state.settings.staff),
  ]
  const jobs = Object.keys(project.config.schedules)
  const active = new Set(state.cards.map((c) => c.id))
  const filtering = Object.values(filters).some(Boolean)
  const move = (next) => {
    page(next)
    document.querySelector('.gl-run-feed')?.scrollIntoView({ block: 'start' })
  }
  return (
    <div className="gl-run-feed gl-stack">
      <Heading
        name="Runs"
        note={
          <>
            One row per turn or skipped start. Times are local. <Doc topic="runs">Find a run</Doc> ·{' '}
            <Doc topic="retention">Log retention</Doc>
          </>
        }
      >
        <LogLink action="pulse">View scheduler log</LogLink>
        <Button onClick={() => go('Workflow', 'Schedules')}>Check schedules</Button>
      </Heading>
      <div className="gl-run-filters">
        <Input
          type="search"
          maxLength={200}
          label="Find runs"
          placeholder="Card, result, job or reason"
          {...bind('query')}
        />
        <Input
          label="Agent"
          options={[['', 'All agents'], ...agents.map((k) => [k, label(k)])]}
          {...bind('worker')}
        />
        <Input
          label="Trigger"
          options={[['', 'All triggers'], ...Object.entries(causes)]}
          {...bind('cause')}
        />
        <Input
          label="Status"
          options={[
            ['', 'All statuses'],
            ['active', 'Active'],
            ['finished', 'Finished'],
            ['failed', 'Failed'],
            ['cancelled', 'Cancelled'],
            ['skipped', 'Skipped'],
          ]}
          {...bind('state')}
        />
        <Input
          label="Scope"
          options={[
            ['', 'All scopes'],
            ['project', 'This project'],
            ['installation', 'Installation jobs'],
          ]}
          {...bind('scope')}
        />
        <Input label="Scheduled job" options={[['', 'All work'], ...jobs]} {...bind('job')} />
      </div>
      <div className="gl-row">
        <small role="status">
          {!result
            ? 'Loading runs…'
            : result.rows.length +
              (result.rows.length === 1 ? ' entry · ' : ' entries · ') +
              (before ? 'earlier history' : 'latest first · updates automatically')}
        </small>
        {filtering && (
          <Button tone="small ghost" onClick={() => update({})}>
            Clear filters
          </Button>
        )}
        <span className="gl-spacer" />
        {before && (
          <Button tone="small" onClick={() => move([])}>
            Latest
          </Button>
        )}
      </div>
      <Panel>
        {result?.rows.length > 0 ? (
          <div role="region" aria-label="Run history" className="gl-scroll" tabIndex={0}>
            <table className="gl-history-table" aria-label="Runs and skipped starts">
              <thead>
                <tr>
                  <th>Time</th>
                  <th>Agent</th>
                  <th>Card or job</th>
                  <th>Duration</th>
                  <th>Outcome</th>
                  <th>Details</th>
                </tr>
              </thead>
              <tbody>
                {result.rows.map((r) => {
                  const card = active.has(r.card) ? r.card : undefined
                  const skipped = r.state === 'skipped'
                  const reason = skipped ? skipReason(r.reason) : r.reason
                  return (
                    <tr key={r.cursor}>
                      <td>
                        <time dateTime={new Date(r.at * 1000).toISOString()}>{format(r.at)}</time>
                        <small>{new Date(r.at * 1000).toLocaleDateString()}</small>
                      </td>
                      <td>
                        <div className="gl-worker">
                          {r.worker && <i style={{ background: paint(r.worker) }} />}
                          {label(r.worker) || 'Unknown'}
                        </div>
                        <small>
                          {causes[r.cause] || r.cause}
                          {!r.project ? ' · Installation' : ''}
                        </small>
                      </td>
                      <td>
                        {r.topic ? (
                          <button className="gl-text-btn" onClick={() => go('Forum', { topic: r.topic })}>
                            {r.title || 'Open topic'}
                          </button>
                        ) : card ? (
                          <button className="gl-text-btn" onClick={() => open('card', { card })}>
                            {r.title}
                          </button>
                        ) : (
                          r.title || r.job || (r.card && <CardId card={r.card} />)
                        )}
                        {r.operation && (r.pipeline || r.operation !== r.job) && (
                          <small>
                            {r.pipeline ? 'Pipeline ' + r.pipeline + ' · Operation ' : ''}
                            {r.operation}
                            {r.step && r.step !== r.operation ? ' · Step ' + r.step : ''}
                          </small>
                        )}
                      </td>
                      <td>{skipped ? '—' : age((r.finish || state.now) - r.at)}</td>
                      <td>
                        <Tag
                          value={r.state}
                          tone={
                            r.state === 'finished' &&
                            ['blocked', 'decline', 'stale', 'more_work', 'held'].includes(r.result)
                              ? 'amber'
                              : undefined
                          }
                        >
                          {r.awaiting_collection
                            ? 'Reply received'
                            : r.result && r.state === 'finished'
                              ? r.result
                              : null}
                        </Tag>
                        {reason && <small>{reason}</small>}
                      </td>
                      <td>
                        {r.id ? (
                          <Button tone="small" onClick={() => open('session', { run: r.id, card })}>
                            View run
                          </Button>
                        ) : r.log_id ? (
                          <button
                            className="gl-text-btn"
                            onClick={() => showLogs({ entry: r.log_id, filter: r.log_action })}
                          >
                            View log
                          </button>
                        ) : (
                          <small>Log unavailable</small>
                        )}
                      </td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </div>
        ) : (
          <Empty>
            {!result
              ? 'Loading history…'
              : filtering
                ? 'No runs match these filters.'
                : 'No runs yet. Scheduled jobs and card turns will appear here.'}
          </Empty>
        )}
      </Panel>
      <div className="gl-row">
        {before && <Button onClick={() => move(pages.slice(0, -1))}>Newer runs</Button>}
        {result?.before && <Button onClick={() => move([...pages, result.before])}>Earlier runs</Button>}
      </div>
    </div>
  )
}
