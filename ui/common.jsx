import React, { createContext, useContext, useEffect, useRef, useState } from 'react'

export const Context = createContext(null)
export const useApp = () => useContext(Context)
export const roles = {
  GitHubManager: 'GitHub Manager',
  ProjectManager: 'Project Manager',
  Technician: 'Technician',
  RepairService: 'Repair Service',
  QA: 'QA Engineer',
}
export const label = (name) => roles[name] || name
export const copy = (obj) => JSON.parse(JSON.stringify(obj))
export const id = (value) => (value ? value.slice(0, 7) : '—')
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
export const count = (n) => new Intl.NumberFormat().format(n)
export const title = (code) => code.replaceAll(/[._-]/g, ' ').replace(/^\w/, (l) => l.toUpperCase())
export const tones = {
  running: 'good',
  work: 'blue',
  delivery: 'blue',
  waiting: 'amber',
  blocked: 'amber',
  stalled: 'red',
  approval: 'purple',
  verify: 'purple',
  failed: 'red',
  closed: 'dim',
  parked: 'dim',
  controlled: 'amber',
  invalid: 'red',
  finished: 'good',
  skipped: 'amber',
}
export const states = {
  work: 'Ready',
  approval: 'Needs approval',
  delivery: 'Merge queued',
  verify: 'Verifying',
  controlled: 'Operator control',
  waiting: 'Dependency',
  invalid: 'Invalid pipeline',
}
export const names = {
  GitHubManager: 'indigo',
  Architect: 'teal',
  QA: 'orange',
  Developer: 'blue',
  Reviewer: 'purple',
  Merger: 'green',
  Technician: 'brown',
  RepairService: 'red',
}
export const paint = (name) => 'var(--gl-' + (names[name] || 'teal') + ')'
export const kinds = ['Overview', 'Cards', 'Team', 'Pipelines', 'Schedules', 'Activity', 'Stats', 'Settings']

const shapes = {
  Overview: 'M3 3h7v7H3z M14 3h7v7h-7z M3 14h7v7H3z M14 14h7v7h-7z',
  Cards: 'M4 5h16v15H4z M8 2v5m8-5v5M7 11h10M7 15h7',
  Team: 'M16 21v-2a5 5 0 0 0-5-5H7a5 5 0 0 0-5 5v2 M9 3a4 4 0 1 1 0 8a4 4 0 0 1 0-8 M16 4a4 4 0 0 1 0 7m2 3q4 1 4 6',
  Pipelines: 'M4 5h6v6H4zM14 13h6v6h-6zM10 8h7v5M7 11v5h7',
  Schedules: 'M12 3a9 9 0 1 1 0 18a9 9 0 1 1 0-18M12 7v5l4 2',
  Activity: 'M2 12h5l3-8 4 16 3-8h5',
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
      Galère
    </div>
  )
}
export function Button({ children, icon, tone = '', ...props }) {
  const { pending } = useApp()
  return (
    <button type="button" className={'gl-btn ' + tone} {...props} disabled={props.disabled || pending}>
      {icon && <Icon name={icon} />}
      {children}
    </button>
  )
}
export function Link({ url, children }) {
  const { ctx } = useApp()
  if (!/^https?:\/\//i.test(url || '')) return <span className="gl-mono">{children || url}</span>
  return (
    <a
      className="gl-link"
      href={url}
      target="_blank"
      rel="noopener noreferrer"
      onClick={(e) => {
        if (ctx.os?.openExternal) {
          e.preventDefault()
          ctx.os.openExternal(url)
        }
      }}
    >
      {children || url}
      <Icon size={13} name="link" />
    </a>
  )
}
export function Tag({ value, children, tone }) {
  return (
    <span className={'gl-tag ' + (tone || tones[value] || 'dim')}>
      {children || states[value] || title(value)}
    </span>
  )
}
export function VerifiedApps({ checks }) {
  return checks?.map((x) => (
    <div key={x.identity + x.repository}>
      <Tag tone={x.warning ? 'amber' : 'good'}>
        {x.identity} · {x.repository}
      </Tag>
      {x.warning && <p>{x.warning}</p>}
    </div>
  ))
}
export function ImportKey({ appId, onSaved }) {
  const { ctx, state, perform, ask } = useApp()
  const picker = useRef()
  const [saved, setSaved] = useState('')
  const id = String(appId || '').trim()
  if (state.staff) return <p>Switch to the default Hermes profile to import private keys.</p>
  const valid = /^[1-9][0-9]*$/.test(id)
  const upload = (file, replace = false) =>
    perform(async () => {
      setSaved('')
      if (!file.size || file.size > 65536) throw new Error('Choose a GitHub App .pem file up to 64 KiB.')
      let reply
      try {
        // Send only the file contents to the dedicated credential route. Never put
        // the key, filename or local path in the project document or WebApp state.
        reply = await ctx.rest('/github-key', {
          method: 'POST',
          body: { app_id: id, pem: await file.text(), replace },
        })
      } catch {
        throw new Error('Key import failed. Check the file and your connection to Hermes.')
      }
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
      onSaved()
    })
  return (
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
        Import .pem
      </Button>
      {saved && saved === id ? (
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
export function Panel({ name, action, children, sub }) {
  return (
    <section className="gl-panel">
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
export function Field({ label: caption, note, children }) {
  return (
    <label className="gl-field">
      <span>{caption}</span>
      {children}
      {note && <small>{note}</small>}
    </label>
  )
}
export function Input({ value, onChange, label: caption, note, options, rows, type, ...props }) {
  const bind = {
    ...props,
    value: value ?? '',
    onChange: (e) => onChange(type === 'number' ? Number(e.target.value) : e.target.value),
  }
  return (
    <Field label={caption} note={note}>
      {options ? (
        <select {...bind}>
          {options.map((v) =>
            Array.isArray(v) ? (
              <option key={v[0]} value={v[0]}>
                {v[1]}
              </option>
            ) : (
              <option key={v}>{v}</option>
            ),
          )}
        </select>
      ) : rows ? (
        <textarea rows={rows} {...bind} />
      ) : (
        <input type={type || 'text'} {...bind} />
      )}
    </Field>
  )
}
export function Check({ checked, onChange, children }) {
  return (
    <label className="gl-check">
      <input type="checkbox" checked={!!checked} onChange={(e) => onChange(e.target.checked)} />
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
export function Sheet({ name, close, children, footer, wide = false }) {
  const ref = useRef()
  const { pending } = useApp()
  useEffect(() => {
    const previous = document.activeElement
    ref.current?.focus({ preventScroll: true })
    return () => {
      if (previous?.isConnected) previous.focus({ preventScroll: true })
    }
  }, [])
  return (
    <div
      className="gl-overlay"
      onKeyDown={(e) => {
        if (e.key === 'Escape') {
          e.stopPropagation()
          if (!pending) close()
        }
        if (e.key === 'Tab') {
          const controls = [...ref.current.querySelectorAll('button,a[href],input,textarea,select')].filter(
            (el) => !el.disabled && el.tabIndex >= 0 && el.getClientRects().length,
          )
          const first = controls[0],
            last = controls.at(-1)
          if (
            !first ||
            (e.shiftKey && (e.target === first || e.target === ref.current)) ||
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
        tabIndex={-1}
      >
        <div className="gl-sheet-top">
          <h2>{name}</h2>
          <Button tone="ghost" aria-label="Close" icon="close" onClick={close} />
        </div>
        <div className="gl-sheet-body">{children}</div>
        {footer && <footer>{footer}</footer>}
      </section>
    </div>
  )
}
export function useQuery(action, params, interval = 0) {
  const { read, revision, fail } = useApp()
  const [data, setData] = useState()
  const key = JSON.stringify(params)
  useEffect(() => {
    let timer,
      alive = true
    const load = async () => {
      try {
        const x = await read(action, JSON.parse(key))
        if (alive) setData(x)
      } catch (e) {
        if (alive) fail(e)
      }
      if (alive && interval) timer = setTimeout(load, interval)
    }
    load()
    return () => {
      alive = false
      clearTimeout(timer)
    }
  }, [key, action, interval, revision])
  return data
}
