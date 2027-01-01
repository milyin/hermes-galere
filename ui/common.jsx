import React, { createContext, useContext, useEffect, useId, useLayoutEffect, useRef, useState } from 'react'
import { documentation, topics } from './docs.mjs'

export const Context = createContext(null)
export const useApp = () => useContext(Context)
export const harnessNames = { codex: 'Codex', copilot: 'Copilot', ollama: 'Ollama' }
export const roles = {
  GitHubManager: 'GitHub Manager',
  ProjectManager: 'Project Manager',
  Technician: 'Technician',
  RepairService: 'Repair Service',
}
export const label = (name) => (Object.hasOwn(roles, name) ? roles[name] : name)
export const copy = (obj) => JSON.parse(JSON.stringify(obj))
export const id = (value) => (value ? value.slice(0, 7) : '—')
export const cardLabel = (row) => row && row.name + ' · ' + row.title
export function CardRef({ name, id }) {
  const value = name || id
  const label = name ? 'Card name' : 'Card ID'
  const { announce } = useApp()
  if (!value) return null
  async function copyReference(event) {
    event.stopPropagation()
    window.getSelection()?.selectAllChildren(event.currentTarget)
    try {
      await navigator.clipboard.writeText(value)
      announce({ text: label + ' copied.' })
    } catch {
      announce({ text: label + ' selected. Use Copy to copy it to the clipboard.' })
    }
  }
  return (
    <button
      type="button"
      className="gl-card-id"
      aria-label={'Copy ' + label.toLowerCase() + ' ' + value}
      title={'Copy ' + label.toLowerCase() + ' · ' + value}
      onClick={copyReference}
    >
      {value}
    </button>
  )
}

export function projectName(state, key) {
  if (!key) return 'Installation'
  const project = state.projects.find((p) => p.id === key)
  if (!project) return 'Removed project · ' + id(key)
  return state.projects.some((p) => p.id !== key && p.name === project.name)
    ? project.name + ' · ' + id(key)
    : project.name
}
export const format = (at, full = false) =>
  at
    ? new Date(at * 1000).toLocaleString(
        undefined,
        full
          ? { dateStyle: 'medium', timeStyle: 'short' }
          : { hour: '2-digit', minute: '2-digit', second: '2-digit' },
      )
    : '—'
export const age = (sec) =>
  sec == null
    ? '—'
    : sec < 60
      ? Math.round(sec) + 's'
      : sec < 3600
        ? Math.floor(sec / 60) + 'm ' + Math.floor(sec % 60) + 's'
        : Math.floor(sec / 3600) + 'h ' + Math.floor((sec / 60) % 60) + 'm'
export function cardDisk(readings, id) {
  if (!readings) return 'Measuring…'
  const bytes = readings[id]
  if (bytes == null) return 'Unavailable'
  return formatBytes(bytes)
}
export function formatBytes(bytes) {
  const units = ['B', 'KiB', 'MiB', 'GiB', 'TiB']
  let unit = 0
  while (unit < units.length - 1 && bytes >= 1024 ** (unit + 1)) unit++
  return Number((bytes / 1024 ** unit).toFixed(1)) + ' ' + units[unit]
}
export const count = (n) => new Intl.NumberFormat().format(n)
export const title = (code) => code.replaceAll(/[._-]/g, ' ').replace(/^\w/, (l) => l.toUpperCase())
const tags = {
  running: ['Running', 'good'],
  verifying: ['Verifying reply', 'amber'],
  reserved: ['Reserved', 'blue'],
  controlled: ['Operator control', 'amber'],
  blocked: ['Blocked', 'amber'],
  quiet_host: ['Waiting for quiet host', 'amber'],
  stalled: ['Stalled', 'red'],
  invalid: ['Invalid pipeline', 'red'],
  parked: ['Parked', 'dim'],
  failed: ['Failed', 'red'],
  finished: ['Finished', 'good'],
  skipped: ['Skipped', 'amber'],
}
export const tagLabel = (key) => tags[key]?.[0] || title(key)
// A saved reply can be reserved or claimed again without another Worker turn.
// Keep the supervisor state intact for polling and show the original work interval.
export function runState(run) {
  return !run.handled && run.metrics?.worker_finished != null ? 'verifying' : run.state
}
export function runDuration(run, now) {
  return age((run.metrics?.worker_finished ?? run.finish ?? now) - run.start)
}
export const names = {
  GitHubManager: 'indigo',
  Architect: 'teal',
  Developer: 'blue',
  Reviewer: 'purple',
  Technician: 'brown',
  RepairService: 'red',
}
export const paint = (name) => 'var(--gl-' + (Object.hasOwn(names, name) ? names[name] : 'teal') + ')'

export function skipReason(reason) {
  const reasons = {
    paused: 'The project was paused.',
    running: 'A previous turn was still running. Check Stats → Runs and skips.',
    missed: 'The scheduler missed this time. Check gateway status in Settings → System.',
    slots: 'All Worker slots were in use. Wait for a slot or review the project limit.',
    global_slots: 'All global Worker slots were in use. Review the limit in Settings → System.',
    memory: 'Available memory was below the installation minimum.',
    disk: 'Free disk space was below the installation minimum.',
    workspace_disk: 'Free space on the project scratch disk was below the installation minimum.',
    workspace_unavailable: 'Check the project scratch directory, mount and write permissions on the gateway.',
    cpu: 'CPU usage reached the installation limit.',
    cpu_temperature: 'CPU temperature reached the installation limit.',
    codex_quota: 'Codex usage reached the current allowance. Check Shared statistics in Stats.',
    codex_priority: 'Codex Workers had priority. This check can run at its next scheduled time.',
  }
  return Object.hasOwn(reasons, reason) ? reasons[reason] : reason
}

const shapes = {
  Overview: 'M3 3h7v7H3z M14 3h7v7h-7z M3 14h7v7H3z M14 14h7v7h-7z',
  'Merge Queues': 'M6 8a3 3 0 1 0 0-6 3 3 0 0 0 0 6ZM6 8v8m0 6a3 3 0 1 0 0-6 3 3 0 0 0 0 6ZM18 8a3 3 0 1 0 0-6 3 3 0 0 0 0 6ZM18 8q0 5-6 5t-6 4',
  Cards: 'M4 5h16v15H4z M8 2v5m8-5v5M7 11h10M7 15h7',
  Team: 'M16 21v-2a5 5 0 0 0-5-5H7a5 5 0 0 0-5 5v2 M9 3a4 4 0 1 1 0 8a4 4 0 0 1 0-8 M16 4a4 4 0 0 1 0 7m2 3q4 1 4 6',
  Projects: 'M3 5h7l2 3h9v12H3z M3 11h18',
  Workflow: 'M4 5h6v6H4zM14 13h6v6h-6zM10 8h7v5M7 11v5h7',
  Pipelines: 'M4 5h6v6H4zM14 13h6v6h-6zM10 8h7v5M7 11v5h7',
  Schedules: 'M12 3a9 9 0 1 1 0 18a9 9 0 1 1 0-18M12 7v5l4 2',
  Forum:
    'M4 3h12a1 1 0 0 1 1 1v9a1 1 0 0 1-1 1H9l-5 4v-4H3V4a1 1 0 0 1 1-1z M20 7h1v12h-2v3l-5-3h-4 M7 7h6M7 10h4',
  Stats: 'M4 3v18h17M8 6h7M12 11h8M8 16h10',
  Settings: 'M3 6h5m5 0h8M3 12h11m5 0h2M3 18h3m5 0h10 M8 4h5v4H8z M14 10h5v4h-5z M6 16h5v4H6z',
  plus: 'M12 5v14M5 12h14',
  close: 'M6 6l12 12M6 18L18 6',
  arrow: 'M4 12h15m-6-6 6 6-6 6',
  link: 'M14 4h6v6M20 4 10 14M10 5H4v15h15v-6',
  refresh: 'M20 10a8 8 0 1 0-2 8 M20 4v6h-6',
  play: 'M7 4v16l13-8z',
  pause: 'M8 5v14M16 5v14',
  search: 'M10 3a7 7 0 1 1 0 14a7 7 0 1 1 0-14M15 15l6 6',
  check: 'M4 12l5 5L20 6',
  left: 'M14 6l-6 6 6 6',
  right: 'M10 6l6 6-6 6',
  undo: 'M9 5l-6 6 6 6M3 11h11a6 6 0 0 1 6 6v2',
  redo: 'M15 5l6 6-6 6M21 11H10a6 6 0 0 0-6 6v2',
  edit: 'M4 20l5-1L21 7l-4-4L5 15zM14 6l4 4',
}
export function Icon({ name, size = 16 }) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.7"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
    >
      <path d={shapes[name]} />
    </svg>
  )
}
export function Brand() {
  return (
    <div className="gl-brand">
      <svg width="32" height="32" viewBox="0 0 36 36" aria-hidden="true">
        <rect width="36" height="36" rx="9" fill="#115c55" />
        <path d="M17 5 7 19h10zm3 3v11h8z" fill="#d5efdc" />
        <path d="M5 21h26l-6 6H11z" fill="#fff" />
        <path d="m8 31 8-8m0 8 8-8" stroke="#e9b65d" strokeWidth="2" strokeLinecap="round" />
      </svg>
      <span>Galère</span>
    </div>
  )
}
export function Button({ children, icon, tone = '', ...props }) {
  const { pending } = useApp()
  return (
    <button
      type="button"
      className={'gl-btn ' + tone}
      {...props}
      aria-disabled={pending || undefined}
      onClick={pending ? (e) => e.preventDefault() : props.onClick}
    >
      {icon && <Icon name={icon} />}
      {/* Firefox needs an element around text inside a flex button to select it. */}
      {children != null && <span>{children}</span>}
    </button>
  )
}
export function HarnessGuide({ harness, children }) {
  if (harness === 'ollama') return <Doc topic="ollama">{children}</Doc>
  if (harness === 'copilot') return <Doc topic="copilot">{children}</Doc>
  if (harness === 'codex') return <Doc topic="codex">{children}</Doc>
  return <Doc topic="tools">{children}</Doc>
}

export function Doc({ topic, children, standalone = false }) {
  return (
    <Link url={documentation + topics[topic]} inline={!standalone}>
      {children}
    </Link>
  )
}
export function Link({ url, children, button = false, inline = false }) {
  const { ctx, selectable } = useApp()
  if (!/^https?:\/\//i.test(url || '')) return <span className="gl-mono">{children || url}</span>
  return (
    <a
      className={button ? 'gl-btn gl-link' : inline ? 'gl-link gl-doc' : 'gl-link'}
      title="Opens outside Galère"
      href={url}
      draggable={selectable ? false : undefined}
      target="_blank"
      rel="noopener noreferrer"
      onClick={(e) => {
        if (ctx.os?.openExternal) {
          e.preventDefault()
          ctx.os.openExternal(url)
        }
      }}
    >
      <span>{children || url}</span>
      {!inline && <Icon size={13} name="link" />}
    </a>
  )
}
export function Tag({ value, children, tone }) {
  return (
    <span className={'gl-tag ' + (tone || tags[value]?.[1] || 'dim')}>
      {children || tagLabel(value)}
    </span>
  )
}
export const hasIntake = (cfg) =>
  Object.values(cfg.schedules).some((job) => job.enabled && job.agent === 'GitHubManager')
export function IntakeOff() {
  return (
    <div className="gl-stack" role="status">
      <h4>Automatic GitHub checks are off</h4>
      <p>
        Enable or add a GitHub Manager schedule to pick up issues and approvals. Use Run now on a Manager job
        for a single check.
      </p>
    </div>
  )
}
export function IssueList({ repository, intake, children }) {
  const params = new URLSearchParams({ q: 'is:issue is:open label:"' + intake.replaceAll('"', '\\"') + '"' })
  return (
    <Link url={'https://github.com/' + repository + '/issues?' + params}>
      {children || repository + ' issues'}
    </Link>
  )
}
export function LogLink({ action, trace, children = 'View diagnostic log' }) {
  const { showLogs, operation } = useApp()
  const current = trace || (action && operation?.action === action ? operation.trace : undefined)
  return (
    <button
      className="gl-text-btn gl-log-link"
      type="button"
      onClick={() => showLogs({ filter: action || 'all', trace: current })}
    >
      {children}
    </button>
  )
}
export function RunLink({ run, card, project, children = 'View run log' }) {
  const { open } = useApp()
  return (
    <Button tone="small" onClick={() => open('session', { run, card, project })}>
      {children}
    </Button>
  )
}
export function Help({ title, children, expanded }) {
  return (
    <details className="gl-help" open={expanded || undefined}>
      <summary>{title}</summary>
      <div className="gl-stack">{children}</div>
    </details>
  )
}
export function Problem({ children }) {
  return children ? (
    <div className="gl-problem" role="alert">
      {children}
    </div>
  ) : null
}
export function Message({ quiet = false }) {
  const { notice, announce, recovery, state, retryRead, operation, pending } = useApp()
  if (recovery)
    return (
      <div className={'gl-update' + (state ? '' : ' gl-update-start')} role="alert">
        <div className="gl-stack">
          {!state && <Brand />}
          <strong>{recovery.overviewError ? 'Couldn’t load the overview' : 'Finish updating Galère'}</strong>
          {recovery.overviewError ? (
            <p>{recovery.overviewError}</p>
          ) : recovery === 'reload' ? (
            <p>This tab is using the previous version. Reload the tab to continue.</p>
          ) : recovery.httpBuild ? (
            <>
              <p>
                The HTTP API is running build <code>{recovery.httpBuild}</code>. Galère has build{' '}
                <code>{recovery.installedBuild}</code> installed. The gateway couldn’t load a matching overview.
              </p>
              <p>Run this command in the default Hermes profile, then choose Check again.</p>
              <code>hermes galere-check <span className="gl-flags">--refresh-http --require-http</span></code>
              <p>
                If the gateway itself is out of date, run <code>hermes gateway restart</code> when safe and
                reload this tab.
              </p>
            </>
          ) : recovery === 'incomplete' ? (
            <p>
              Wait for the installation to finish. If this message stays, check the installed files with{' '}
              <code>hermes galere-check</code>.
            </p>
          ) : (
            <p>
              The Hermes gateway is still serving an older Galère API. If it stays on this version, wait until
              it’s safe to interrupt other work. Run <code>hermes gateway restart</code> on the gateway
              machine, then reload this tab.
            </p>
          )}
          {state && <p>Changes are paused. Copy any unsaved edits before reloading.</p>}
          <div className="gl-row">
            <button type="button" className="gl-btn" onClick={retryRead}>
              {recovery.overviewError ? 'Try again' : 'Check again'}
            </button>
            {recovery.overviewError ? (
              <Doc topic="troubleshooting">Troubleshooting</Doc>
            ) : (
              <Doc topic="update">How to verify an update</Doc>
            )}
          </div>
        </div>
      </div>
    )
  if (!quiet && pending && operation?.state === 'running')
    return (
      <div className="gl-message gl-running">
        <span className="gl-grow" role="status">
          {operation.name}…
        </span>
        <LogLink action={operation.action} />
      </div>
    )
  if (!notice) return null
  return (
    <div
      className={'gl-message' + (notice.error ? ' gl-problem' : '')}
      role={notice.error ? 'alert' : 'status'}
    >
      <span className="gl-grow">{notice.text}</span>
      {notice.run && <RunLink run={notice.run} />}
      {!notice.run && notice.log && <LogLink {...notice.log} />}
      {notice.retry && <Button onClick={notice.retry}>Try again</Button>}
      <button type="button" aria-label="Dismiss" onClick={() => announce()}>
        <Icon name="close" />
      </button>
    </div>
  )
}
// Page drafts can outlive a refresh, but cannot outlive navigation.
export function useDirty(changed) {
  const { drafts } = useApp()
  const id = useId()
  useEffect(() => {
    if (!changed) return
    drafts.current.add(id)
    const warn = (event) => {
      event.preventDefault()
      event.returnValue = ''
    }
    window.addEventListener('beforeunload', warn)
    return () => {
      drafts.current.delete(id)
      window.removeEventListener('beforeunload', warn)
    }
  }, [changed, drafts, id])
}
export function useDismiss(
  changed,
  close,
  note = 'You’ll lose your unsaved edits. Cancel to continue editing.',
) {
  const { ask } = useApp()
  useDirty(changed)
  return () => (changed ? ask('Discard changes', note, close) : close())
}
// Focus after React has committed the new step and re-enabled its fields.
// An animation frame can arrive before an asynchronous validation result renders.
export function useInvalidFocus(root, pending) {
  const [request, move] = useState(0)
  const applied = useRef(0)
  useLayoutEffect(() => {
    if (pending || applied.current === request) return
    applied.current = request
    const scope = root.current
    const element =
      scope.querySelector('[aria-invalid="true"]:enabled:not([inert] *)') ||
      scope.querySelector('.gl-form-error:not([inert] *)')
    if (!element) return
    element.closest('details')?.setAttribute('open', '')
    element.focus()
    const field = element.closest('.gl-field')
    if (field && field.clientHeight <= (field.closest('.gl-sheet-body, .gl-frame')?.clientHeight || 0))
      field.scrollIntoView({ block: 'nearest' })
  }, [root, pending, request])
  return () => move((n) => n + 1)
}
export function ImportKey({ appId, onSaved, imported = false }) {
  const { send, defaultProfile, perform, ask, update, operation } = useApp()
  const picker = useRef()
  const [issue, setIssue] = useState('')
  const [saved, setSaved] = useState('')
  const id = String(appId || '').trim()
  const valid = validId(id)
  const [busy, checking] = useState(false)
  useEffect(() => {
    setIssue('')
  }, [id])
  if (!defaultProfile)
    return (
      <p>
        Switch to the default Hermes profile to import private keys. You can still check access with keys
        already in Hermes.
      </p>
    )
  const upload = (file, replace = false) =>
    perform(
      async () => {
        setSaved('')
        setIssue('')
        checking(true)
        if (!file.size || file.size > 65536) throw new Error('Choose a GitHub App .pem file up to 64 KiB.')
        let reply
        try {
          // Send only the file contents to the dedicated credential route. Never put
          // the key, filename or local path in the project document or WebApp state.
          reply = await send('github-key', { app_id: id, pem: await file.text(), replace })
        } catch {
          throw new Error('Key import failed. Check the file and your connection to Hermes.')
        }
        checking(false)
        if (reply?.recovery) update(reply.recovery)
        if (!reply?.ok) throw new Error(reply?.error || 'Hermes could not import this key.')
        if (!reply.saved) {
          ask(
            'Replace key',
            'Hermes already has a key for App ' + id + '. Replacing it affects every project using this App.',
            () => upload(file, true),
          )
          return
        }
        setSaved(id)
        onSaved?.()
      },
      (e) => {
        checking(false)
        setIssue(e.message)
        return true
      },
    )
  return (
    <div className="gl-stack">
      <div className="gl-row">
        <input
          hidden
          type="file"
          accept=".pem"
          aria-label="GitHub App private key"
          ref={picker}
          onChange={(event) => {
            const file = event.target.files[0]
            event.target.value = ''
            if (file && valid) upload(file)
          }}
        />
        <Button disabled={!valid} onClick={() => picker.current.click()}>
          {busy ? 'Importing…' : 'Import .pem'}
        </Button>
        {(saved && saved === id) || imported ? (
          <div role="status">
            <Tag tone="good">Key imported for App {id}</Tag>
            <div>
              <small>You can delete the download.</small>
            </div>
          </div>
        ) : (
          <small>{valid ? 'Saves immediately in Hermes for App ' + id : 'Enter an App ID first'}</small>
        )}
      </div>
      <Problem>{issue}</Problem>
      {(issue || saved === id) && operation?.action === 'github-key' && (
        <div>
          <LogLink action="github-key">View import log</LogLink>
        </div>
      )}
    </div>
  )
}
export function Heading({ name, note, children }) {
  return (
    <div className="gl-heading">
      <div>
        <h2>{name}</h2>
        {note && <p>{note}</p>}
      </div>
      <div className="gl-row">{children}</div>
    </div>
  )
}
export function Panel({ name, action, children, sub, onFocus }) {
  return (
    <section className="gl-panel" onFocus={onFocus}>
      {name && (
        <div className="gl-panel-title">
          <div>
            <h3>{name}</h3>
            {sub && <p>{sub}</p>}
          </div>
          {action}
        </div>
      )}
      {children}
    </section>
  )
}
export function Empty({ children }) {
  return <div className="gl-empty">{children}</div>
}
export const validId = (value) => /^[1-9][0-9]*$/.test(value) && Number.isSafeInteger(Number(value))
export function Input({ value, onChange, label: caption, note, error, options, rows, type, ...props }) {
  const id = useId()
  const { pending, recovery } = useApp()
  // Keep draft text focusable and copyable while the gateway catches up.
  const copyOnly = !!recovery && !options
  const bind = {
    ...props,
    disabled: (pending && !copyOnly) || props.disabled,
    readOnly: copyOnly || props.readOnly,
    id,
    value: value ?? '',
    'aria-invalid': error ? true : undefined,
    'aria-describedby': [error && id + '-error', note && id + '-note'].filter(Boolean).join(' ') || undefined,
    onChange: (e) =>
      onChange(type === 'number' && e.target.value !== '' ? Number(e.target.value) : e.target.value),
  }
  return (
    <div className="gl-field">
      <label htmlFor={id}>{caption}</label>
      {note && <small id={id + '-note'}>{note}</small>}
      {error && (
        <span className="gl-invalid" id={id + '-error'} role="alert">
          {error}
        </span>
      )}
      {options ? (
        <select {...bind}>
          {options.map((v, i) =>
            Array.isArray(v) ? (
              <option key={i} value={v[0]}>
                {v[1]}
              </option>
            ) : (
              <option key={i}>{v}</option>
            ),
          )}
        </select>
      ) : rows ? (
        <textarea rows={rows} {...bind} />
      ) : (
        <input type={type || 'text'} {...bind} />
      )}
    </div>
  )
}
export function Check({ checked, onChange, children, disabled = false, inputRef }) {
  const { pending } = useApp()
  return (
    <label className="gl-check">
      <input
        type="checkbox"
        ref={inputRef}
        disabled={disabled || pending}
        checked={!!checked}
        onChange={(e) => onChange(e.target.checked)}
      />
      {children}
    </label>
  )
}
export function Pairs({ items }) {
  return (
    <dl className="gl-pairs">
      {items.map(([name, value]) => (
        <React.Fragment key={name}>
          <dt>{name}</dt>
          <dd>{value ?? '—'}</dd>
        </React.Fragment>
      ))}
    </dl>
  )
}
export function revealFocus(event) {
  // When the first line was already visible, Firefox can leave the rest
  // of a multi-line link or input below the edge after a keyboard Tab.
  const field = event.target
  const area = event.currentTarget
  if (field === area || !area.contains(field) || !field.matches(':focus-visible')) return
  const box = field.getBoundingClientRect()
  const panel = area.getBoundingClientRect()
  if (box.height <= panel.height && (box.top < panel.top || box.bottom > panel.bottom))
    field.scrollIntoView({ block: 'nearest', inline: 'nearest', behavior: 'instant' })
}

export function Sheet({ name, heading, close, children, footer, wide = false, inspecting = false, quiet = false }) {
  const ref = useRef()
  const closeButton = useRef()
  const onSheetFocus = useFocusFallback(closeButton)
  const { pending, recovery } = useApp()
  useLayoutEffect(() => {
    const previous = document.activeElement
    const dialog = ref.current
    dialog.focus({ preventScroll: true })
    // Some editors are rendered inside the page, others are stacked by App.
    // Keep siblings out of the accessibility tree while this sheet is on top.
    const muted = []
    let child = dialog.parentElement
    while (child && !child.classList.contains('gl-root')) {
      for (const other of child.parentElement.children) {
        if (other !== child && !other.inert && !other.classList.contains('gl-overlay')) {
          other.inert = true
          muted.push(other)
        }
        // A list dialog can open from a heading before the list. Only the
        // root stacks later dialogs above this one.
        if (other === child && child.parentElement.classList.contains('gl-root')) break
      }
      // Deactivate an older sheet when a confirmation opens.
      if (child.classList.contains('gl-overlay')) {
        for (const other of child.closest('.gl-root').querySelectorAll('.gl-overlay')) {
          if (other === child) break
          if (!other.inert && !other.contains(child)) {
            other.inert = true
            muted.push(other)
          }
        }
      }
      child = child.parentElement
    }
    return () => {
      for (const node of muted) node.inert = false
      if (previous?.isConnected) previous.focus({ preventScroll: true })
    }
  }, [])
  return (
    <div
      className="gl-overlay"
      onKeyDown={(e) => {
        if (e.key === 'Escape') {
          e.stopPropagation()
          if (!pending || inspecting) close()
        }
        if (e.key === 'Tab') {
          e.stopPropagation()
          const controls = [
            ...ref.current.querySelectorAll('button,a[href],input,textarea,select,summary,[tabindex]'),
          ].filter(
            (el) => !el.disabled && !el.closest('[inert]') && el.tabIndex >= 0 && el.getClientRects().length,
          )
          const first = controls[0],
            last = controls.at(-1)
          if (
            !first ||
            (e.shiftKey && (e.target === first || !controls.includes(e.target))) ||
            (!e.shiftKey && e.target === last)
          ) {
            e.preventDefault()
            const target = e.shiftKey ? last : first
            target?.focus()
          }
        }
      }}
    >
      <section
        className={'gl-sheet ' + (wide ? 'wide' : '')}
        role="dialog"
        aria-modal="true"
        aria-label={name}
        ref={ref}
        onFocus={onSheetFocus}
        tabIndex={-1}
      >
        <div className="gl-sheet-top">
          <h2>{heading || name}</h2>
          {inspecting ? (
            <button ref={closeButton} type="button" className="gl-btn ghost" aria-label="Close log" onClick={close}>
              <Icon name="close" />
            </button>
          ) : (
            <Button ref={closeButton} tone="ghost" aria-label="Close" icon="close" onClick={close} />
          )}
        </div>
        {!inspecting && <Message quiet={quiet} />}
        <div className="gl-sheet-body" tabIndex={recovery ? 0 : undefined} onFocus={revealFocus}>
          {children}
        </div>
        {footer && <footer>{footer}</footer>}
      </section>
    </div>
  )
}
// Keep draft dismissal, focus restoration and primary actions identical across editors.
export function EditSheet({ name, dirty, close, save, action, disabled, wide, children }) {
  const dismiss = useDismiss(dirty, close)
  return (
    <Sheet
      name={name}
      close={dismiss}
      wide={wide}
      footer={
        <>
          <Button onClick={dismiss}>Cancel</Button>
          <Button tone="primary" disabled={disabled} onClick={save}>{action}</Button>
        </>
      }
    >
      {children}
    </Sheet>
  )
}

// A refresh can remove a focused action or row, even while another sheet
// covers it. Wait until this surface is active and respect any new focus.
export function useFocusFallback(fallback) {
  const focused = useRef()
  useLayoutEffect(() => {
    if (!focused.current || focused.current.isConnected) return
    if (fallback.current?.closest('[inert]')) return
    focused.current = null
    if (document.activeElement === document.body) fallback.current?.focus()
  })
  return (event) => {
    focused.current = event.target
  }
}

// Keep the list mounted and apply changes immediately. Repeat the result
// count inside the sheet for narrow screens and assistive technology.
export function ListDialog({
  name = 'Filter', active, summary, clear, selectAll, restore, buttonRef, children,
}) {
  const [visible, show] = useState(false)
  const close = () => show(false)
  return (
    <>
      {summary && <small className="gl-list-count" role="status">{summary}</small>}
      <Button
        ref={buttonRef}
        aria-haspopup="dialog"
        aria-description={active ? 'Custom settings active' : undefined}
        tone={active ? 'gl-list-custom' : ''}
        onClick={() => show(true)}
      >
        {name}
      </Button>
      {visible && (
        <Sheet
          name={name}
          close={close}
          footer={
            <>
              {summary && <small role="status" className="gl-grow">{summary}</small>}
              <Button tone="primary" onClick={close}>Done</Button>
            </>
          }
        >
          {children}
          <div className="gl-row">
            <Button onClick={clear}>Clear</Button>
            {selectAll && <Button onClick={selectAll}>Select all</Button>}
            {restore && <Button onClick={restore}>Restore defaults</Button>}
          </div>
        </Sheet>
      )}
    </>
  )
}

export function useQuery(action, params, interval = 0, delay = 0) {
  const { read, revision, fail, retryRead } = useApp()
  const [data, setData] = useState()
  const key = JSON.stringify(params)
  useEffect(() => {
    if (!action) return
    let timer,
      alive = true
    const load = async () => {
      try {
        const x = await read(action, JSON.parse(key))
        if (alive) setData({ key, action, value: x })
      } catch (e) {
        if (alive) fail(e, retryRead)
      }
      if (alive && interval) timer = setTimeout(load, interval)
    }
    if (delay) timer = setTimeout(load, delay)
    else load()
    return () => {
      alive = false
      clearTimeout(timer)
    }
  }, [key, action, interval, delay, revision])
  return data?.key === key && data.action === action ? data.value : undefined
}

export function Tabs({ label, items, selected, choose, context, focusOnMount = false, children }) {
  const key = useId()
  return (
    <>
      <div className="gl-tab-bar">
        {context}
        <div className="gl-subtabs" role="tablist" aria-label={label}>
          {items.map((item, i) => (
            <Button
              key={item}
              id={key + i}
              role="tab"
              autoFocus={focusOnMount && item === selected}
              tone="ghost"
              aria-selected={item === selected}
              aria-controls={key + 'panel'}
              tabIndex={item === selected ? 0 : -1}
              onClick={() => {
                if (item !== selected) choose(item)
              }}
              onKeyDown={(e) => {
                let n = {
                  Home: 0,
                  End: items.length - 1,
                  ArrowRight: (i + 1) % items.length,
                  ArrowLeft: (i + items.length - 1) % items.length,
                }[e.key]
                if (n === undefined) return
                e.preventDefault()
                document.getElementById(key + n)?.focus()
                if (items[n] !== selected) choose(items[n])
              }}
            >
              {item}
            </Button>
          ))}
        </div>
      </div>
      <div
        role="tabpanel"
        className="gl-stack"
        id={key + 'panel'}
        aria-labelledby={key + items.indexOf(selected)}
      >
        {children}
      </div>
    </>
  )
}

export function DeliveryChecks({ results, compact = false, suiteControl }) {
  if (results?.unavailable) return <p>CI unavailable. Check every delivery on GitHub.</p>
  if (!results?.length) return null
  return (
    <div className="gl-stack gl-delivery-checks">
      {results.map((result) => (
        <div key={result.url}>
          <div className="gl-row">
            <Link url={result.url}>{result.pull}</Link>
            <Tag>{result.draft == null ? 'Readiness unknown' : result.draft ? 'Draft' : 'Ready'}</Tag>
            <Tag tone={result.state === 'Passed' ? 'good' : result.state === 'Failed' ? 'red' : 'dim'}>CI · {result.state}</Tag>
            {!compact && result.head && <code>{result.head.slice(0, 8)}</code>}
          </div>
          {result.problems.length > 0 && (
            <ul>
              {result.problems.map((problem, i) => (
                <li key={i}>
                  <Link inline url={problem.url}>{problem.name}</Link> · {problem.state.replaceAll('_', ' ')}
                  {problem.dormant_blocked && <> · {problem.dormant_blocked}</>}
                  {suiteControl?.(result, problem)}
                </li>
              ))}
            </ul>
          )}
        </div>
      ))}
    </div>
  )
}
