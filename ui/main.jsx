import React, { useCallback, useEffect, useRef, useState, useSyncExternalStore } from 'react'
import { PALETTE_AREA, ROUTES_AREA, SIDEBAR_NAV_AREA } from '@hermes/plugin-sdk'
import { Brand, Button, Context, Doc, Icon, Message, Problem, Sheet, kinds, useInvalidFocus } from './common'
import { Activation, AppSetup, Wizard } from './setup'
import { usePrerequisites, Welcome } from './prerequisites'
import { Activity, CardEditor, CardSheet, Cards, Overview, Session } from './work'
import { Pipelines, Schedules, Team } from './configuration'
import { DeveloperSettings, Settings } from './settings'
import { Stats } from './stats'
import styles from './styles.css'

const pages = { Overview, Cards, Team, Pipelines, Schedules, Activity, Stats, Settings }

const sheets = {
  wizard: Wizard,
  appSetup: AppSetup,
  activation: Activation,
  card: CardSheet,
  edit: CardEditor,
  session: Session,
}

// The command palette can change the preference while a Galère form is open.
function textSelectionPreference(storage) {
  const key = 'allowTextSelection'
  let enabled = storage.get(key, false) === true
  const listeners = new Set()
  return {
    get: () => enabled,
    set(value) {
      storage.set(key, value)
      enabled = value
      for (const update of listeners) update()
    },
    subscribe(update) {
      listeners.add(update)
      return () => listeners.delete(update)
    },
  }
}

function App({ ctx, selection }) {
  const selectable = useSyncExternalStore(selection.subscribe, selection.get)
  const pointer = useRef()
  const [state, setState] = useState()
  const [project, setProject] = useState('')
  const [page, setPage] = useState('Overview')
  const [{ destination, visit }, jump] = useState({ destination: '', visit: 0 })
  const [stack, setStack] = useState([])
  const [pending, busy] = useState(false)
  const [revision, reload] = useState(0)
  const [notice, announce] = useState()
  const [unreachable, warn] = useState('')
  const [confirmation, confirm] = useState()
  const drafts = useRef(new Set())
  const writing = useRef(false)
  const seq = useRef(0)
  const frame = useRef()
  const root = useRef()
  const focusInvalid = useInvalidFocus(root, pending)
  const call = useCallback(
    async (route, action, data) => {
      let res
      try {
        res = await ctx.rest('/' + route, { method: 'POST', body: { action, data }, timeoutMs: 120000 })
      } catch {
        throw new Error('No response from Galère. Check the Hermes connection and refresh before retrying.')
      }
      if (!res?.ok)
        throw Object.assign(new Error(res?.error || 'Hermes could not reach Galère. Refresh and retry.'), {
          fields: res?.fields,
        })
      return res.value
    },
    [ctx],
  )
  const setup = usePrerequisites(call)
  const read = (action, data = {}) => call('view', action, data)
  const write = (action, data = {}) => call('action', action, data)
  const fail = (e, retry) => announce({ error: true, text: e.message || String(e), retry })
  const retryRead = () => {
    announce()
    if (root.current?.querySelector('.gl-checklist') && !setup.checking) setup.retry()
    reload((n) => n + 1)
  }
  // A previous save must never look like confirmation of a new, unsaved draft.
  const clearSuccess = () => {
    if (notice && !notice.error) announce()
  }
  const refresh = async () => {
    const n = ++seq.current
    const slow = setTimeout(() => {
      if (n === seq.current)
        warn('Waiting for updated data from Hermes. Check your connection if this continues.')
    }, 5000)
    try {
      const data = await read('overview', { project })
      if (seq.current === n) {
        warn('')
        setState(data)
      }
    } catch (e) {
      if (n === seq.current) warn(e.message)
    } finally {
      clearTimeout(slow)
    }
  }
  useEffect(() => {
    // Let even a slow gateway finish. Starting another poll while the previous
    // one is outstanding would mark every response older than five seconds stale.
    let active = true
    let timer
    const poll = async () => {
      await refresh()
      if (active) timer = setTimeout(poll, 5000)
    }
    poll()
    return () => {
      active = false
      ++seq.current
      clearTimeout(timer)
    }
  }, [project, revision])
  useEffect(() => {
    if (!notice || notice.error) return
    const t = setTimeout(() => announce(), 5000)
    return () => clearTimeout(t)
  }, [notice])
  const ask = (name, note, work, tone = 'danger') => confirm({ name, note, work, tone })
  const guard = (work) => {
    if (writing.current) return
    if (drafts.current.size)
      ask('Discard changes', 'You’ll lose your unsaved changes. Cancel to continue editing.', work)
    else work()
  }
  const go = (next, target = '') => {
    if (page === next && !target) return
    guard(() => {
      announce()
      setPage(next)
      jump({ destination: target, visit: visit + 1 })
      setStack([])
    })
  }
  const select = (id) => {
    announce()
    setProject(id)
    setPage('Overview')
    jump({ destination: '', visit: visit + 1 })
    setStack([])
  }
  const open = (kind, data = {}) => {
    const show = () => {
      announce()
      if (kind === 'wizard' && drafts.current.size) {
        setPage('Overview')
        jump({ destination: '', visit: visit + 1 })
      }
      setStack((s) => [...s, { kind, ...data }])
    }
    if (kind === 'wizard') guard(show)
    else show()
  }
  const close = () => {
    announce()
    setStack((s) => s.slice(0, -1))
  }
  const perform = async (fn, onError) => {
    if (writing.current) return
    writing.current = true
    busy(true)
    announce()
    try {
      await fn()
      reload((n) => n + 1)
    } catch (e) {
      if (!onError?.(e)) fail(e)
    } finally {
      writing.current = false
      busy(false)
    }
  }
  const act = (action, data = {}, then, onError) =>
    perform(async () => {
      const reply = await write(action, { project: state.project?.id, ...data })
      then?.(reply)
      const messages = {
        check_tools: 'Codex ready · ' + reply?.model,
        run: reply ? 'Run started · follow it in Activity' : 'Run skipped · see Schedules for the reason',
        sync: reply || 'Configuration synchronized',
        configure: 'Saved to project Git',
        say: 'Message queued · the card stays under your control',
        pause: 'Project paused · current work can finish',
        resume: 'Project started',
        scheduler: data.enabled ? 'Scheduler enabled' : 'Scheduler disabled',
        memory: 'Memory saved to project Git',
        discard: 'Queued message removed',
        resolve: 'Marked as handled',
        'card.create': 'Card created',
        'card.edit': 'Card updated',
        'card.park': 'Card parked',
        'card.delete': 'Card deleted',
        'card.restart': 'Card restarted',
        'card.release': 'Card returned to automation',
        remove: 'Project removed',
      }
      announce({ text: messages[action] || 'Changes saved', error: action === 'sync' && !!reply })
    }, onError)
  const Page = pages[page]
  const current = state?.project
  useEffect(() => {
    frame.current?.scrollTo(0, 0)
  }, [page, current?.id])
  const live = !!(
    state?.cron.enabled &&
    !state.hermes_paused &&
    state.pulse &&
    state.now - state.pulse < Math.max(150, (state.cron.minutes || 1) * 125)
  )
  const status = state?.hermes_paused
    ? 'Hermes paused'
    : live
      ? 'Scheduler active'
      : state?.cron.enabled
        ? 'Waiting for gateway'
        : 'Scheduling off'
  const api = {
    ctx,
    setup,
    selection,
    selectable,
    state,
    project: current,
    destination,
    drafts,
    guard,
    focusInvalid,
    notice,
    live,
    status,
    revision,
    read,
    write,
    refresh,
    go,
    select,
    open,
    close,
    perform,
    pending,
    act,
    ask,
    fail,
    retryRead,
    announce,
  }
  return (
    <Context.Provider value={api}>
      <div
        ref={root}
        className="gl-root"
        data-selectable-text={selectable || undefined}
        onPointerDownCapture={(e) => {
          if (selectable) pointer.current = { x: e.clientX, y: e.clientY }
        }}
        onChangeCapture={clearSuccess}
        onClickCapture={(e) => {
          // A drag over a button, link or card can end with a click. Keep
          // keyboard and ordinary clicks working even with an old selection.
          const start = pointer.current
          pointer.current = null
          if (
            selectable &&
            e.detail &&
            start &&
            Math.hypot(start.x - e.clientX, start.y - e.clientY) > 2 &&
            window.getSelection()?.isCollapsed === false
          ) {
            e.preventDefault()
            e.stopPropagation()
            return
          }
          if (e.target.closest('button, a, summary')) clearSuccess()
        }}
      >
        <style>{styles}</style>
        <Message />
        {unreachable && (
          <Problem>
            <div className="gl-row">
              <span>
                {state ? 'Showing the last available data. ' : ''}
                {unreachable}
              </span>
              <Button onClick={() => reload((v) => v + 1)}>Try again</Button>
              <Doc topic="troubleshooting" standalone>
                Troubleshooting
              </Doc>
              {project && <Button onClick={() => guard(() => select(''))}>Open first project</Button>}
            </div>
          </Problem>
        )}
        {state ? (
          <div className="gl-frame" ref={frame}>
            <div className="gl-head">
              <Brand />
              {current && (
                <>
                  <span className="gl-divider" />
                  <select
                    aria-label="Project"
                    className="gl-project"
                    value={current.id}
                    disabled={pending}
                    onChange={(e) => {
                      const id = e.target.value
                      guard(() => select(id))
                    }}
                  >
                    {state.projects.map((x) => (
                      <option key={x.id} value={x.id}>
                        {x.name}
                        {state.projects.some((p) => p.id !== x.id && p.name === x.name) &&
                          ' · ' + x.id.slice(0, 7)}
                      </option>
                    ))}
                  </select>
                  <Button
                    tone="ghost"
                    title="Add project"
                    aria-label="Add project"
                    icon="plus"
                    onClick={() => open('wizard')}
                  />
                </>
              )}
              <span className="gl-spacer" />
              <Doc topic="home" standalone>
                Docs
              </Doc>
              <button
                className="gl-signal"
                title="View scheduling for this installation"
                onClick={() => go('Settings', 'Installation')}
              >
                <i className={live ? 'on' : ''} />
                <span>{status}</span>
              </button>
              <Button
                tone="ghost"
                icon="refresh"
                aria-label="Refresh"
                title="Refresh current data"
                onClick={retryRead}
              />
            </div>
            <nav className="gl-nav" aria-label="Galère">
              {kinds
                .filter((k) => current || ['Overview', 'Settings'].includes(k))
                .map((k) => (
                  <button key={k} aria-current={page === k ? 'page' : undefined} onClick={() => go(k)}>
                    <Icon name={k} />
                    <span>{k}</span>
                    {k === 'Overview' && state.notices.length > 0 && (
                      <span className="gl-nav-count">
                        {state.notices.length}
                        <i className="gl-sr">
                          {state.notices.length === 1 ? ' pending decision' : ' pending decisions'}
                        </i>
                      </span>
                    )}
                  </button>
                ))}
            </nav>
            <main className="gl-body" key={visit + '-' + page + current?.id}>
              {project && current?.id !== project ? (
                <p role="status">Opening project…</p>
              ) : !current && page !== 'Settings' ? (
                <Welcome />
              ) : (
                <Page />
              )}
            </main>
          </div>
        ) : (
          !unreachable && (
            <div role="status" className="gl-empty">
              Connecting to Hermes…
            </div>
          )
        )}
        {stack.map(({ kind, ...props }, index) => {
          const Component = sheets[kind]
          return <Component key={kind + index} {...props} />
        })}
        {confirmation && (
          <Sheet
            name={confirmation.name}
            close={() => confirm()}
            footer={
              <>
                <Button onClick={() => confirm()}>Cancel</Button>
                <Button
                  tone={confirmation.tone}
                  onClick={() => {
                    confirm()
                    confirmation.work()
                  }}
                >
                  {confirmation.name}
                </Button>
              </>
            }
          >
            <div>{confirmation.note}</div>
          </Sheet>
        )}
      </div>
    </Context.Provider>
  )
}
export default {
  id: 'galere',
  name: 'Galère',
  register(ctx) {
    const selection = textSelectionPreference(ctx.storage)
    ctx.registerSettingsPage?.({
      id: 'preferences',
      title: 'Galère',
      render: () => <DeveloperSettings selection={selection} native />,
    })
    // Keep the trailing slash. Without it Hermes can mistake a direct page
    // reload for a chat session ID before plugin routes have been registered.
    const path = '/galere/'
    ctx.registerMany([
      {
        id: 'page',
        area: ROUTES_AREA,
        data: { path },
        render: () => <App ctx={ctx} selection={selection} />,
      },
      { id: 'nav', area: SIDEBAR_NAV_AREA, data: { path, label: 'Galère', codicon: 'project' } },
      {
        id: 'text-selection',
        area: PALETTE_AREA,
        data: {
          id: 'galere.toggleTextSelection',
          label: 'Toggle Galère text selection',
          keywords: ['galere', 'copy', 'select text', 'user-select'],
          detail: () => (selection.get() ? 'on' : 'off'),
          detailVariant: 'state',
          run: () => selection.set(!selection.get()),
        },
      },
    ])
  },
}
