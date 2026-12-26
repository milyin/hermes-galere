import React, { useState, useEffect } from 'react'
import {
  Button,
  CardRef,
  Doc,
  Empty,
  projectName,
  ListDialog,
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
import { FilterFields, ListTable, ListPages } from './lists'
import { Events } from './work'

export function Runs({ scope, journal }) {
  const { runFilters } = useApp()
  const previous = runFilters.current.get(scope)
  const filters = useState(previous?.filters || {})
  const pages = useState(previous?.pages || [])
  const eventFilter = useState(previous?.eventFilter || '')
  const eventLimit = useState(previous?.eventLimit || 80)
  useEffect(() => {
    runFilters.current.set(scope, {
      filters: filters[0],
      pages: pages[0],
      eventFilter: eventFilter[0],
      eventLimit: eventLimit[0],
    })
  }, [scope, filters[0], pages[0], eventFilter[0], eventLimit[0]])
  return journal ? (
    <Events scope={scope} search={eventFilter} windowSize={eventLimit} />
  ) : (
    <RunHistory scope={scope} search={filters} pagination={pages} />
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

function RunHistory({ scope, search: [filters, set], pagination: [pages, page] }) {
  const { state, go, showLogs, open } = useApp()
  const before = pages.at(-1)
  const result = useQuery(
    'runs',
    { project: scope, ...filters, before, limit: 60 },
    before ? 0 : 6000,
    filters.query ? 180 : 0,
  )
  const update = (patch) => {
    set(patch)
    page([])
  }
  const boards = scope ? [state.boards[scope]] : Object.values(state.boards)
  const agents = [...new Set([
    ...boards.flatMap((b) => [...b.workers, ...b.staff]),
    ...Object.keys(state.settings.staff),
  ])]
  const jobs = [...new Set(boards.flatMap((b) => b.jobs))]
  const active = new Set(state.allCards.map((c) => c.id))
  const filtering = Object.values(filters).some(Boolean)
  const move = (next) => {
    page(next)
    document.querySelector('.gl-run-feed')?.scrollIntoView({ block: 'start' })
  }
  return (
    <div className="gl-run-feed gl-stack">
      <div className="gl-row gl-history-tools">
        <ListDialog
          active={filtering}
          summary={
            !result
              ? 'Loading runs…'
              : result.rows.length +
                (result.rows.length === 1 ? ' entry · ' : ' entries · ') +
                (before ? 'earlier history' : 'latest first')
          }
          clear={() => update({})}
        >
          <FilterFields values={filters} change={update} fields={[
            { key: 'query', label: 'Find runs', type: 'search', maxLength: 200, placeholder: 'Card, result, job or reason' },
            { key: 'worker', label: 'Agent', options: [['', 'All agents'], ...agents.map((k) => [k, label(k)])] },
            { key: 'cause', label: 'Trigger', options: [['', 'All triggers'], ...Object.entries(causes)] },
            { key: 'state', label: 'Status', options: [
              ['', 'All statuses'], ['active', 'Active'], ['finished', 'Finished'], ['failed', 'Failed'],
              ['cancelled', 'Cancelled'], ['skipped', 'Skipped'],
            ] },
            { key: 'scope', label: 'Scope', options: [
              ['', 'All scopes'], ['project', scope ? 'This project' : 'Project jobs'], ['installation', 'Installation jobs'],
            ] },
            { key: 'job', label: 'Scheduled job', options: [['', 'All work'], ...jobs] },
          ]} />
        </ListDialog>
        {before && <Button onClick={() => move([])}>Latest</Button>}
        <LogLink action="pulse">View scheduler log</LogLink>
        {scope && <Button onClick={() => go('Workflow', 'Schedules', scope)}>Check schedules</Button>}
        <div className="gl-row gl-toolbar-links">
          <Doc topic="runs">Find a run</Doc>
          <Doc topic="retention">Log retention</Doc>
        </div>
      </div>
      <Panel>
        {result?.rows.length > 0 ? (
          <ListTable
            region="Run history"
            name="Runs and skipped starts"
            className="gl-history-table"
            rows={result.rows.map((r) => ({
              ...r,
              available: active.has(r.card) ? r.card : undefined,
              skipped: r.state === 'skipped',
              explanation: r.state === 'skipped' ? skipReason(r.reason) : r.reason,
            }))}
            rowKey={(r) => r.cursor}
            columns={[
              { label: 'Time', render: (r) => (
                <>
                  <time dateTime={new Date(r.at * 1000).toISOString()}>{format(r.at)}</time>
                  <small>{new Date(r.at * 1000).toLocaleDateString()}</small>
                </>
              ) },
              { label: 'Agent', render: (r) => (
                <>
                  <div className="gl-worker">
                    {r.worker && <i style={{ background: paint(r.worker) }} />}
                    {label(r.worker) || 'Unknown'}
                  </div>
                  <small>
                    {causes[r.cause] || r.cause}
                    {!scope || !r.project ? ' · ' + projectName(state, r.project) : ''}
                  </small>
                </>
              ) },
              { label: 'Card or job', render: (r) => (
                <>
                  {r.card_name && <><CardRef name={r.card_name} /> </>}
                  {r.topic ? (
                    <button className="gl-text-btn" onClick={() => go('Forum', { topic: r.topic })}>
                      {r.title || 'Open topic'}
                    </button>
                  ) : r.available ? (
                    <button className="gl-text-btn" onClick={() => open('card', { card: r.card })}>
                      {r.title}
                    </button>
                  ) : (
                    r.title || r.job
                  )}
                  {r.operation && (r.pipeline || r.operation !== r.job) && (
                    <small>
                      {r.pipeline ? 'Pipeline ' + r.pipeline + ' · Operation ' : ''}
                      {r.operation}
                      {r.step && r.step !== r.operation ? ' · Step ' + r.step : ''}
                    </small>
                  )}
                </>
              ) },
              { label: 'Duration', render: (r) => (
                <>
                  {r.skipped ? '—' : age((r.finish || state.now) - r.at)}
                </>
              ) },
              { label: 'Outcome', render: (r) => (
                <>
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
                  {r.explanation && <small>{r.explanation}</small>}
                </>
              ) },
              { label: 'Details', render: (r) => (
                <>
                  {r.id ? (
                    <Button tone="small" onClick={() => open('session', { run: r.id, project: r.project, card: r.available })}>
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
                </>
              ) },
            ]}
          />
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
      <p>Times are local. The latest page updates automatically.</p>
      <ListPages noun="runs" pages={pages} move={move} next={result?.before} />
    </div>
  )
}
