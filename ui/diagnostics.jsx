import React, { useEffect, useState } from 'react'
import { Doc, Sheet, Tag, format, id, label, title, useApp } from './common'

export const traceId = () =>
  Array.from(crypto.getRandomValues(new Uint8Array(10)), (b) => b.toString(16).padStart(2, '0')).join('')

const names = {
  'card.track': 'Checking and tracking an umbrella issue',
  check_update: 'Checking for Galère updates',
  update_plugin: 'Updating Galère',
  assign_app: 'Updating the profile’s GitHub App',
  remove_app: 'Removing a GitHub App key',
  repair_access: 'Checking Repair Service publication access',
  repair_apply: 'Applying a local Galère patch',
  repair_publish: 'Publishing a Galère issue and pull request',
  check_prerequisites: 'Checking prerequisites',
  check_tools: 'Checking local tools',
  check_start: 'Checking project settings',
  discover_app: 'Looking up the GitHub App',
  verify: 'Checking repository access',
  'github-key': 'Importing the private key',
  profile: 'Preparing the Hermes profile',
  refresh_staff: 'Reloading Galère in Hermes',
  refresh_http: 'Reloading the Galère HTTP API',
  scheduler: 'Updating the shared scheduler',
  resume: 'Rechecking access and starting automation',
  pause: 'Pausing automation',
  restore: 'Restoring the backup',
  create: 'Creating a paused project',
  configure: 'Saving configuration to project Git',
  request_merge: 'Requesting a template merge proposal',
  sync: 'Synchronizing the backup',
  memory: 'Saving Worker notes',
  settings: 'Saving installation settings',
  run: 'Starting a scheduled job',
  remove: 'Removing the project',
  pulse: 'Scheduler check',
  say: 'Queuing the message',
  discard: 'Removing the queued message',
  'forum.create': 'Opening a Forum topic',
  'forum.reply': 'Posting a Forum reply',
  'forum.join': 'Joining a Forum topic',
  'forum.close': 'Closing a Forum topic',
}
export const operationName = (action, role) => {
  if (role && action === 'profile') return 'Preparing ' + label(role)
  if (role && action === 'refresh_staff') return 'Reloading Galère for ' + label(role)
  return names[action] || title(action)
}

const states = {
  done: ['Done', 'good'],
  running: ['In progress', 'blue'],
  attention: ['Action needed', 'amber'],
  failed: ['Failed', 'red'],
  skipped: ['Skipped', 'dim'],
  unconfirmed: ['No confirmation', 'amber'],
}
const startup = ['check_tools', 'verify', 'profile', 'check_start', 'scheduler', 'resume']
const duration = (row) => {
  const ms = Math.max(0, Math.round(1000 * (row.finish - row.start)))
  return ms < 1000 ? ms + ' ms' : (ms / 1000).toFixed(1) + ' s'
}

function LogRow({ row }) {
  const { state, open, showLogs, pending } = useApp()
  const [text, tone] = states[row.state]
  const project = state.projects.find((x) => x.id === row.project)
  return (
    <li>
      <div className="gl-row">
        <strong className="gl-grow">{operationName(row.action, row.role)}</strong>
        <Tag tone={tone}>{text}</Tag>
      </div>
      <small>
        {new Date(row.start * 1000).toLocaleString()} {row.finish && ' · ' + duration(row)}
        {project && ' · ' + project.name}
        {row.id && ' · ' + id(row.id)}
      </small>
      {row.steps?.length > 0 && (
        <ol className="gl-log-steps">
          {row.steps.map((step, index) => (
            <li key={index}>
              <time>{format(step.at)}</time> {step.name}
            </li>
          ))}
        </ol>
      )}
      {row.issues?.length > 0 && <p>Check {row.issues.join(', ')}.</p>}
      {row.reason ? (
        <p className="gl-problem">{row.reason}</p>
      ) : row.error && ['check_update', 'update_plugin'].includes(row.action) ? (
        <p>The log has no further details. Check the installed revision with <code>hermes galere-check</code> and the source with <code>hermes plugins doctor galere</code>.</p>
      ) : row.error && (
        <p>{row.error} · Review the failed step and its instructions before trying again.</p>
      )}
      {row.state === 'unconfirmed' && <p>Check the project’s current state before repeating the action.</p>}
      {row.build && row.build !== state.build && <small>Earlier build · {row.build}</small>}
      {row.run && (
        <button
          type="button"
          className="gl-text-btn"
          disabled={pending}
          onClick={() => {
            showLogs('')
            open('session', { run: row.run })
          }}
        >
          View run log
        </button>
      )}
    </li>
  )
}

export function Diagnostics({ filter, trace, entry }) {
  const { state, read, showLogs, operation, revision } = useApp()
  const [rows, setRows] = useState()
  const [offline, warning] = useState(false)
  const [all, expand] = useState(filter === 'all')
  useEffect(() => {
    let alive = true,
      timer
    const refresh = async () => {
      try {
        const result = await read('diagnostics')
        if (alive) {
          setRows(result)
          warning(false)
        }
      } catch {
        if (alive) warning(true)
      } finally {
        if (alive) timer = setTimeout(refresh, 1500)
      }
    }
    refresh()
    return () => {
      alive = false
      clearTimeout(timer)
    }
  }, [revision, operation])
  const matches = (row) =>
    all ||
    ((!entry || row.id === entry) &&
      (!trace || row.trace === trace) &&
      (filter === 'startup' ? startup.includes(row.action) : row.action === filter))
  const visible = rows?.filter(matches)
  const local =
    operation &&
    matches(operation) &&
    (operation.action === 'github-key' ||
      operation.state === 'unconfirmed' ||
      (['running', 'failed'].includes(operation.state) &&
        !visible?.some(
          (row) =>
            row.trace === operation.trace &&
            row.action === operation.action &&
            row.role === operation.role &&
            row.state === operation.state,
        )))
  return (
    <Sheet name="Diagnostic log" wide inspecting close={() => showLogs('')}>
      <div className="gl-stack">
        <div className="gl-row">
          <h3 className="gl-grow">
            {all ? 'All operations' : filter === 'startup' ? 'Start automation' : operationName(filter)}
          </h3>
          {filter !== 'all' && (
            <button type="button" className="gl-text-btn" onClick={() => expand(!all)}>
              {all ? 'Show related operations' : 'Show all operations'}
            </button>
          )}
        </div>
        <p>
          Latest first · local time · Galère {state.version} · build <code>{state.build}</code>
        </p>
        <p>
          Refreshes automatically. Go to Stats → Runs and skips for agent output. <Doc topic="logs">Using these logs</Doc>
        </p>
      </div>
      {offline && (
        <div role="alert" className="gl-problem">
          Can’t refresh the log. Retrying…
        </div>
      )}
      {local && (
        <div className="gl-stack">
          <h4>In this tab</h4>
          <ol className="gl-log">
            <LogRow row={operation} />
          </ol>
        </div>
      )}
      {!rows && !offline && <p role="status">Loading the log…</p>}
      {visible && !visible.length && !local && <p>No matching operations in recent history.</p>}
      <ol className="gl-log">
        {visible?.map((row) => (
          <LogRow row={row} key={row.id} />
        ))}
      </ol>
    </Sheet>
  )
}
