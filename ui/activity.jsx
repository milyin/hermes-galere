import React, { useState } from 'react'
import {
  Button,
  Doc,
  Empty,
  Heading,
  Input,
  LogLink,
  Panel,
  Tabs,
  Tag,
  age,
  format,
  id,
  label,
  paint,
  skipReason,
  useApp,
  useQuery,
} from './common'
import { Stats } from './stats'
import { Events } from './work'

export function Activity() {
  const { destination } = useApp()
  const [section, show] = useState(destination === 'Stats' ? 'Stats' : 'Runs')
  const [journal, setJournal] = useState(destination === 'Events')
  // Keep the search and page while comparing a run with its events or stats.
  // Mount only the active view so the others don't poll in the background.
  const filters = useState({ job: destination?.job || '' })
  const pages = useState([])
  const eventFilter = useState('')
  const eventLimit = useState(80)
  return (
    <Tabs items={['Runs', 'Stats']} label="Activity" selected={section} choose={show}>
      {section === 'Stats' ? (
        <Stats />
      ) : (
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
            <Runs search={filters} pagination={pages} />
          )}
        </>
      )}
    </Tabs>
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
  template: 'Template merge',
  job: 'Earlier job',
}

function Runs({ search: [filters, set], pagination: [pages, page] }) {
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
                        {card ? (
                          <button className="gl-text-btn" onClick={() => open('card', { card })}>
                            {r.title}
                          </button>
                        ) : (
                          r.title || r.job || id(r.card)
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
