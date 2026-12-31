import React, { useCallback, useEffect, useRef, useState, useSyncExternalStore } from 'react'
import { host, PALETTE_AREA, ROUTES_AREA, SIDEBAR_NAV_AREA } from '@hermes/plugin-sdk'
import {
  Brand,
  Button,
  Context,
  Doc,
  Icon,
  Message,
  Problem,
  Sheet,
  Tabs,
  projectName,
  revealFocus,
  useInvalidFocus,
  useApp,
} from './common'
import { Activation, AppSetup, Wizard } from './setup'
import { usePrerequisites, Welcome } from './prerequisites'
import { CardEditor, CardSheet, Cards, Overview, PriorityEditor, QuietHost, RestartCard, Session } from './work'
import { projectOptions } from './lists'
import { Projects, ChooseProject } from './projects'
import { Stats } from './stats'
import { Forum } from './forum'
import { Workflow } from './pipeline-editor'
import { DeveloperSettings, ProjectPage, Settings } from './settings'
import { Diagnostics, operationName, traceId } from './diagnostics'
import { MergeQueues } from './merge-queues'
import styles from './styles.css'

const pages = { Projects, Cards, 'Merge Queues': MergeQueues, Stats, Forum, Settings }
const boardPages = ['Cards', 'Merge Queues', 'Stats']
const projectPages = {
  Overview: { label: 'Overview', component: Overview },
  Workflow: { label: 'Workflow', component: Workflow },
  Project: { label: 'Settings', component: ProjectPage },
}
const projectTabs = Object.fromEntries(Object.entries(projectPages).map(([id, page]) => [page.label, id]))

function ProjectView({ page, visit, projectId }) {
  const { state, go } = useApp()
  const { label, component: Page } = projectPages[page]
  return (
    <Tabs
      label="Project pages"
      context={
        <div className="gl-row gl-breadcrumb">
          <Button tone="ghost" icon="left" onClick={() => go('Projects')}>All projects</Button>
          <strong>{projectName(state, projectId)}</strong>
        </div>
      }
      focusOnMount
      items={Object.keys(projectTabs)}
      selected={label}
      choose={(next) => go(projectTabs[next])}
    >
      <Page key={visit} />
    </Tabs>
  )
}

function recoveryFor(overview) {
  if (!overview?.build || !overview.installed_build) return 'incomplete'
  if (overview.build !== overview.installed_build) return 'restart'
  return overview.build !== GALERE_BUILD ? 'reload' : ''
}

// An old dashboard can reject new settings before it builds the overview.
// Its separate status read doesn't parse those settings. A failed request or
// an ordinary application error alone is never evidence of a stale API.
async function staleDashboard(ctx, reply, timeoutMs) {
  let dashboard = reply?.value
  if (reply?.ok === false && !reply.recovery) {
    try {
      dashboard = await ctx.rest('/status', { method: 'GET', timeoutMs })
    } catch {
      return
    }
    const valid = (id) => typeof id === 'string' && /^[0-9a-f]{16}$/.test(id)
    if (dashboard?.ok === false || !valid(dashboard?.build) || !valid(dashboard.installed_build)) return
  } else if (!reply?.ok) return
  if (recoveryFor(dashboard) === 'restart') return dashboard
}

// ctx.rest follows the focused chat, which may have no Galère plugin.
// Address the installation owner on that same connection without changing chats.
async function ownerRequest(route, body, timeoutMs) {
  if (
    route === 'github-key' ||
    [
      'check_update',
      'update_plugin',
      'assign_app',
      'remove_app',
      'github_apps',
      'repair_access',
      'repair_apply',
      'repair_publish',
    ].includes(body.action)
  )
    return { ok: false, error: 'Switch to the default Hermes profile to do this.' }
  const connection = host.state.focusedSessionOwner.get()?.connectionId || host.state.connectionId.get()
  const routes = connection ? await host.profileRoutes(connection) : []
  const owner = routes.find((r) => r.connectionId === connection && r.targetProfile === 'default')
  if (!owner) return { ok: false, error: 'Open Galère in the default Hermes profile on this connection.' }
  return host.requestProfile(owner, 'plugin.galere.webapp', { route, body }, timeoutMs)
}

const sheets = {
  wizard: Wizard,
  chooseProject: ChooseProject,
  appSetup: AppSetup,
  activation: Activation,
  card: CardSheet,
  restart: RestartCard,
  quietHost: QuietHost,
  edit: CardEditor,
  priority: PriorityEditor,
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
  const [page, setPage] = useState('Projects')
  const installation = page === 'Projects' || boardPages.includes(page)
  const [{ destination, visit }, jump] = useState({ destination: '', visit: 0 })
  const [stack, setStack] = useState([])
  // Installation pages already have every board. Only a sheet needs the
  // owner's full workflow, which can differ from the visible project filter.
  const sheetOwner = installation && stack[0]?.owner
  const overviewProject = sheetOwner || project
  const projectSelector = useRef()
  const [pending, busy] = useState(false)
  const [revision, reload] = useState(0)
  const [notice, announce] = useState()
  const [operation, showOperation] = useState()
  const [log, showLogs] = useState('')
  const [unreachable, warn] = useState('')
  const [recovery, setRecovery] = useState('')
  const blocked = useRef(false)
  const update = useCallback((reason) => {
    blocked.current = !!reason
    setRecovery(reason)
  }, [])
  const [confirmation, confirm] = useState()
  const drafts = useRef(new Set())
  const pipelineSelection = useRef(new Map())
  const [cardQuery, setCardQuery] = useState('')
  const runFilters = useRef(new Map())
  const writing = useRef(false)
  const seq = useRef(0)
  const frame = useRef()
  const root = useRef()
  const focusInvalid = useInvalidFocus(root, pending)
  // A CLI install can reload the plugin while the gateway keeps the old
  // dashboard routes. Negotiate on the read-only overview before any action.
  // Never resend a write or change transport on an authorization/network error.
  const direct = useRef(false)
  const transport = useCallback(
    async (route, payload) => {
      const body = { ...payload, build: GALERE_BUILD }
      // A fresh profile can spend up to two minutes installing Hermes defaults.
      const timeoutMs = { profile: 210000, update_plugin: 240000 }[payload.action] || 120000
      if (host.state.profile.get() !== 'default') return ownerRequest(route, body, timeoutMs)
      const gateway = () => host.request('plugin.galere.webapp', { route, body }, timeoutMs)
      if (direct.current) return gateway()
      const reply = await ctx.rest('/' + route, { method: 'POST', body, timeoutMs })
      if (route !== 'view' || body.action !== 'overview') return reply
      const dashboard = await staleDashboard(ctx, reply, timeoutMs)
      if (!dashboard) return reply
      const installed = dashboard.installed_build
      try {
        const live = await gateway()
        if (live?.ok && live.value?.build === installed && live.value.installed_build === installed) {
          direct.current = installed === GALERE_BUILD
          return live
        }
      } catch {
        // We know which HTTP build answered, but can't assume the gateway is old.
      }
      return {
        ok: false,
        error: 'The Galère HTTP API differs from the installed build.',
        recovery: { httpBuild: dashboard.build, installedBuild: installed },
      }
    },
    [ctx],
  )
  // Track only the label and timing. Never retain the key, filename or request body.
  const send = useCallback(
    async (route, payload, trace) => {
      if (route === 'view' || payload.action === 'forum.seen') return transport(route, payload)
      trace ||= traceId()
      const action = route === 'github-key' ? route : payload.action
      const role = action === 'profile' ? payload.data?.role : ''
      const item = {
        action,
        role,
        trace,
        name: operationName(action, role),
        state: 'running',
        start: Date.now() / 1000,
      }
      showOperation(item)
      let reply
      try {
        reply = await transport(route, route === 'action' ? { ...payload, trace } : payload)
        return reply
      } finally {
        const state = !reply
          ? 'unconfirmed'
          : !reply.ok
            ? 'failed'
            : reply.saved === false
              ? 'attention'
              : 'done'
        showOperation((old) => (old === item ? { ...item, state, finish: Date.now() / 1000 } : old))
      }
    },
    [transport],
  )
  const call = useCallback(
    async (route, action, data, trace) => {
      if (route === 'action' && blocked.current)
        throw new Error('Finish the Galère update before continuing.')
      const log = route === 'action' ? { action, trace: trace || traceId() } : undefined
      let res
      try {
        res = await send(route, { action, data }, log?.trace)
      } catch {
        throw Object.assign(
          new Error('No response from Galère. Check the Hermes connection and refresh before retrying.'),
          { log },
        )
      }
      if (res?.recovery && action !== 'overview') update(res.recovery)
      if (!res?.ok)
        throw Object.assign(new Error(res?.error || 'Hermes could not reach Galère. Refresh and retry.'), {
          recovery: res?.recovery,
          fields: res?.fields,
          checks: res?.checks,
          log,
        })
      return res.value
    },
    [send, update],
  )
  const setup = usePrerequisites(call)
  const read = (action, data = {}) => call('view', action, data)
  const write = (action, data = {}, trace) => call('action', action, data, trace)
  const fail = (e, retry) => announce({ error: true, text: e.message || String(e), retry, log: e.log })
  const retryRead = () => {
    announce()
    // Explicit Refresh supersedes an in-flight check. Only the newest reply is applied.
    if (!blocked.current && root.current?.querySelector('.gl-checklist table[aria-label="Prerequisites"]'))
      setup.retry()
    reload((n) => n + 1)
  }
  // A previous save must never look like confirmation of a new, unsaved draft.
  const clearSuccess = () => {
    if (notice && !notice.error) announce()
  }
  const refresh = async () => {
    const n = ++seq.current
    const slow = setTimeout(() => {
      if (n === seq.current && !blocked.current)
        warn('Waiting for updated data from Hermes. Check your connection if this continues.')
    }, 5000)
    try {
      const data = await read('overview', { project: overviewProject, compact: true, installation })
      if (seq.current === n) {
        warn('')
        const reason = recoveryFor(data)
        const wasBlocked = blocked.current
        update(reason)
        if (reason) return
        if (wasBlocked) announce()
        if (data.workflows)
          for (const card of data.cards) {
            const position = card.snapshot
            if (position?.prepared) card.snapshot = { ...data.workflows[position.revision], ...position }
          }
        if (data.boards) {
          if (data.project) data.boards[data.project.id].cards = data.cards
          setProject((id) => id && !data.boards[id] ? '' : id)
          data.allCards = Object.values(data.boards).flatMap((board) => board.cards)
        }
        setState(data)
      }
    } catch (e) {
      if (n === seq.current) {
        // A new error supersedes the earlier build diagnosis. Only a
        // compatible overview can lift the write block, even if status matches.
        if (e.recovery || blocked.current) {
          update(e.recovery || { overviewError: e.message })
          warn('')
        } else warn(e.message)
      }
    } finally {
      clearTimeout(slow)
    }
  }
  useEffect(() => {
    // Let even a slow gateway finish. Starting another poll while the previous
    // one is outstanding would mark every response older than five seconds stale.
    let active = true
    let timer
    let polling = false
    const poll = async () => {
      if (!active || polling) return
      clearTimeout(timer)
      polling = true
      await refresh()
      polling = false
      if (active) timer = setTimeout(poll, 5000)
    }
    const resume = () => {
      if (document.visibilityState === 'visible') poll()
    }
    document.addEventListener('visibilitychange', resume)
    poll()
    return () => {
      active = false
      document.removeEventListener('visibilitychange', resume)
      ++seq.current
      clearTimeout(timer)
    }
  }, [overviewProject, revision, installation])
  useEffect(() => {
    if (!notice || notice.error) return
    const t = setTimeout(() => announce(), 5000)
    return () => clearTimeout(t)
  }, [notice])
  const ask = (name, note, work, tone = 'danger') => confirm({ name, note, work, tone })
  const guard = (work) => {
    if (writing.current || blocked.current) return
    if (drafts.current.size)
      ask('Discard changes', 'You’ll lose your unsaved changes. Cancel to continue editing.', work)
    else work()
  }
  const go = (next, target = '', projectId) => {
    if (page === next && !target && !projectId) return
    guard(() => {
      announce()
      if (next === 'Projects') setProject('')
      else if (projectPages[next]) setProject(projectId || sheetOwner || project || state.project.id)
      else if (boardPages.includes(next) && target.project !== undefined)
        setProject(target.project)
      if (next === 'Stats' && target.tab) {
        const scope = target.project ?? project
        const saved = runFilters.current.get(scope)
        runFilters.current.set(scope, target.tab === 'Event journal'
          ? { ...saved, eventFilter: '', eventLimit: 80 }
          : { ...saved, filters: { job: target.job || '' }, pages: [] })
      }
      setPage(next)
      jump({ destination: target, visit: visit + 1 })
      setStack([])
    })
  }
  const select = (id) => {
    announce()
    setProject(id)
    setPage(id ? 'Overview' : 'Projects')
    jump({ destination: '', visit: visit + 1 })
    setStack([])
  }
  const open = (kind, data = {}) => {
    const show = () => {
      announce()
      if (kind === 'wizard' && drafts.current.size) {
        setProject('')
        setPage('Projects')
        jump({ destination: '', visit: visit + 1 })
      }
      // A global list stays mounted while a sheet loads the owning project.
      // Nested editors then use the same local config and dependency choices as Overview.
      const owner = data.project || data.row?.project ||
        (data.card && state.allCards?.find((row) => row.id === data.card)?.project)
      // Historical runs can outlive their project. The run log is still available.
      const removed = kind === 'session' && page !== 'Merge Queues' && !state.boards?.[owner]
      setStack((s) => [...s, { kind, ...data, owner: removed ? undefined : owner }])
    }
    if (kind === 'wizard') guard(show)
    else show()
  }
  const close = () => {
    announce()
    setStack((s) => s.slice(0, -1))
  }
  const perform = async (fn, onError) => {
    if (writing.current || blocked.current) return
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
      const trace = traceId()
      const reply = await write(action, { project: state.project?.id || '', ...data }, trace)
      then?.(reply)
      const messages = {
        check_tools: reply?.model ? 'CLI ready · ' + reply.model : 'Project tools are ready',
        run: reply ? 'Run started · follow it in Stats → Runs and skips' : 'Run skipped · see Stats → Runs and skips for the reason',
        sync: reply || 'Configuration synchronized',
        configure: 'Saved to project Git',
        say: 'Message queued · the card stays under your control',
        pause: 'Project paused · current work can finish',
        resume: 'Project started',
        scheduler: data.enabled ? 'Galère started' : 'Galère stopped',
        remove_app: 'App key removed from Hermes',
        assign_app: data.repository ? 'Profile assignment saved to project Git' : 'Service assignment saved',
        repair_access: data.enabled ? 'Repair publication access verified' : 'Repair publication disabled',
        repair_apply: 'Patch applied. Reload Galère and verify the installed build.',
        repair_publish: 'Verified the issue and pull request',
        memory: 'Memory saved to project Git',
        discard: 'Queued message removed',
        'forum.create': 'Topic opened',
        'forum.reply': 'Reply posted',
        'forum.close': 'Topic closed',
        'forum.join': 'You joined the topic',
        'merge.pause': data.paused ? 'Merge queue paused' : 'Merge queue resumed',
        'card.create': 'Card created',
        'card.edit': 'Card updated',
        'card.park': 'Card parked',
        'card.delete': 'Card deleted',
        'card.restart': 'Card restarted',
        'card.quiet_host': 'Waiting for a quiet host',
        'card.release': 'Card returned to automation',
        remove: 'Project removed',
      }
      announce({
        text: messages[action] || 'Changes saved',
        log: { action, trace },
        error: action === 'sync' && !!reply,
        run: action === 'run' ? reply : undefined,
      })
    }, onError)
  const Page = pages[page]
  const activePage = projectPages[page] ? 'Projects' : page
  const current = state?.project
  const pageProject = project || current?.id
  const projectScope = state?.boards?.[project] ? project : ''
  const chooseProject = (id) => guard(() => {
    if (activePage === 'Projects') select(id)
    else setProject(id)
  })
  useEffect(() => {
    frame.current?.scrollTo(0, 0)
    if ((page === 'Merge Queues' && destination.project) || (page === 'Projects' && visit))
      projectSelector.current?.focus()
  }, [page, visit])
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
    defaultProfile: !state?.staff && host.state.profile.get() === 'default',
    state,
    project: current,
    projectScope,
    destination,
    pipelineSelection,
    cardQuery,
    setCardQuery,
    runFilters,
    drafts,
    guard,
    focusInvalid,
    notice,
    operation,
    showLogs,
    recovery,
    update,
    send,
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
    pending: pending || !!recovery,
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
          // A notice can itself contain a log or session link. Removing it
          // during capture drops the button before its click handler runs.
          if (!e.target.closest('.gl-message') && e.target.closest('button, a, summary')) clearSuccess()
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
              {project && <Button onClick={() => guard(() => select(''))}>All projects</Button>}
            </div>
          </Problem>
        )}
        {state ? (
          <div className="gl-frame" ref={frame} onFocus={revealFocus}>
            <div className="gl-head">
              <Brand />
              <select
                ref={projectSelector}
                className="gl-project-selector"
                aria-label="Project"
                value={project}
                title={project ? projectName(state, project) : 'All projects'}
                disabled={pending || !state.projects.length || (!installation && !projectPages[page])}
                onChange={(e) => chooseProject(e.target.value)}
              >
                <option value="">All projects</option>
                {projectOptions(state).map(([id, name]) => (
                  <option key={id} value={id}>{name}</option>
                ))}
              </select>
              <nav className="gl-nav" aria-label="Galère">
                {Object.keys(pages).map((k) => (
                  <button
                    key={k}
                    aria-current={activePage === k ? 'page' : undefined}
                    disabled={pending}
                    onClick={() => go(k === 'Projects' && project ? 'Overview' : k)}
                  >
                    <Icon name={k} />
                    <span>{k}</span>
                    {k === 'Forum' && state.forum.unread > 0 && (
                      <span className="gl-nav-count">
                        {state.forum.unread}
                        <i className="gl-sr">
                          {state.forum.unread === 1 ? ' unread topic' : ' unread topics'}
                        </i>
                      </span>
                    )}
                    {k === 'Projects' && state.notices.length > 0 && (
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
              <div className="gl-head-tools">
                <button type="button" className="gl-text-btn" onClick={() => showLogs({ filter: 'all' })}>
                  Logs
                </button>
                <Doc topic="home" standalone>
                  Docs
                </Doc>
                <button
                  className="gl-signal"
                  disabled={pending}
                  title={status + ' · View scheduling for this installation'}
                  onClick={() => go('Settings', 'System')}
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
            </div>
            <main className="gl-body">
              {(!installation && project && current?.id !== project) || (installation && !state.boards) ? (
                <p role="status">Loading…</p>
              ) : !current && (projectPages[page] || page === 'Projects' || page === 'Cards') ? (
                <Welcome />
              ) : projectPages[page] ? (
                <ProjectView key={pageProject} projectId={pageProject} page={page} visit={visit} />
              ) : (
                <Page key={visit} />
              )}
            </main>
          </div>
        ) : (
          !unreachable &&
          !recovery && (
            <div role="status" className="gl-empty">
              Connecting to Hermes…
            </div>
          )
        )}
        {stack.length > 0 && overviewProject && current?.id !== overviewProject ? (
          <Sheet name="Opening project" close={sheetOwner ? close : () => select('')}>
            {unreachable ? <Problem>{unreachable}</Problem> : <p role="status">Loading…</p>}
          </Sheet>
        ) : stack.map(({ kind, ...props }, index) => {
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
        {log && <Diagnostics {...log} />}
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
