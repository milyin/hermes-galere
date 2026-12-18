import React, { useCallback, useEffect, useRef, useState } from 'react'
import { ROUTES_AREA, SIDEBAR_NAV_AREA } from '@hermes/plugin-sdk'
import {
  Brand,
  Button,
  Context,
  Heading,
  Icon,
  ImportKey,
  Input,
  Link,
  Panel,
  Sheet,
  Tag,
  VerifiedApps,
  kinds,
  useApp,
} from './common'
import { Activity, CardEditor, CardSheet, Cards, Overview, Session } from './work'
import { Pipelines, Schedules, Settings, Team } from './configuration'
import { Stats } from './stats'
import styles from './styles.css'

const pages = { Overview, Cards, Team, Pipelines, Schedules, Activity, Stats, Settings }

function Guide() {
  const { close, state } = useApp()
  return (
    <Sheet name="Set up your first repository" close={close} footer={<Button onClick={close}>Back</Button>}>
      <div className="gl-row">
        {Object.entries(state.prerequisites).map(([name, ok]) => (
          <Tag key={name} tone={ok ? 'good' : 'amber'}>
            {name} {ok ? 'found' : 'missing'}
          </Tag>
        ))}
      </div>
      <ol className="gl-list">
        <li>
          <b>Prepare the gateway account</b>
          <p>
            Check that Hermes chat works and run <code>codex login status</code> as the gateway user. Codex
            needs permission to write its checkouts, run tests and reach GitHub without interactive approval.
            Use trusted repositories. Staff and Worker calls can incur charges.
          </p>
        </li>
        <li>
          <b>Register one GitHub App</b>
          <p>
            The App gives Galère a bot identity for issues, comments and pull requests. Your approvals come
            from your own GitHub account. One App can serve the whole team.
          </p>
          <p>
            Open <Link url="https://github.com/settings/apps">GitHub Apps</Link> in your personal or
            organization settings under Developer settings. Choose <b>New GitHub App</b>. Give it a unique
            name and use your project URL as the homepage. Turn off <b>Webhook → Active</b>. Galère checks
            GitHub on a schedule.
          </p>
          <p>
            Under Repository permissions, give Contents, Issues and Pull requests <b>Read and write</b>{' '}
            access. Choose <b>Only on this account</b> if it owns the repositories, then create the App.
            Save the numeric <b>App ID</b> and the slug after <code>github.com/apps/</code>.
          </p>
        </li>
        <li>
          <b>Install it on selected repositories</b>
          <p>
            Open <b>Install App</b>, choose the repository owner and pick <b>Only select repositories</b>.
            Select the repositories Galère will use and confirm. On the installation's Configure page, the
            number after <code>/settings/installations/</code> is the <b>Installation ID</b>.
          </p>
        </li>
        <li>
          <b>Download the App private key</b>
          <p>
            Return to <Link url="https://github.com/settings/apps">GitHub Apps</Link>, choose <b>Edit</b>{' '}
            next to your App, then <b>Credentials → Key pairs → New key</b>. If you see <b>Private keys</b>,
            choose <b>Generate a private key</b>. GitHub downloads a <code>.pem</code> file. Keep it private.
          </p>
        </li>
        <li>
          <b>Import the key into Hermes</b>
          <p>
            In the default profile, open <b>Connect a project</b>, enter the App ID and choose <b>Import .pem</b>.
            Select the download on this device. Use localhost or HTTPS. You can also run{' '}
            <code>hermes galere-import-key</code> on the gateway. Hermes saves the key as a secret for that
            App. After import you can delete the download. Never paste the key into a chat or project files.
          </p>
        </li>
        <li>
          <b>Choose an intake label</b>
          <p>
            Create a label such as <code>galere-main</code> in GitHub. Connect the repository, specify a human
            operator and the target branch, then verify access. The project starts paused. Review any existing
            issues carrying that label, the team and the schedules before enabling automation.
          </p>
        </li>
        <li>
          <b>Follow the first delivery</b>
          <p>
            Check the Staff profiles' model access in Team. Label a small issue written by the operator. Run
            intake from Schedules or wait for the next pass. After review, approve the current PR head on
            GitHub. The Merger integrates it and the Manager verifies closure.
          </p>
        </li>
      </ol>
      <p>
        See <code>docs/SETUP.md</code> for key storage, multiple Apps, Codex settings and recovery.{' '}
        <Link url="https://github.com/milyin/hermes-galere/blob/main/docs/SETUP.md">Online guide</Link>
      </p>
    </Sheet>
  )
}

function Wizard() {
  const { close, perform, write, select, open, pending } = useApp()
  const [values, set] = useState({
    name: '',
    repo: '',
    branch: 'main',
    operator: '',
    label: 'galere',
    slug: '',
    app: '',
    install: '',
    remote: '',
    base: 'main',
    backup: 'galere/active',
  })
  const [restore, setRestore] = useState(false)
  const [verified, check] = useState()
  const input = (key, label, placeholder, type) => (
    <Input
      {...{ type, label, placeholder }}
      value={values[key]}
      onChange={(v) => {
        check(null)
        set({ ...values, [key]: v })
      }}
    />
  )
  const config = () => ({
    name: values.name.trim() || values.repo.split('/').pop(),
    operator: values.operator.trim().replace(/^@/, ''),
    repositories: [{ name: values.repo.trim(), branch: values.branch.trim() }],
    label: values.label.trim(),
    apps: {
      default: { id: Number(values.app), installation: Number(values.install), slug: values.slug.trim() },
    },
    backup: restore
      ? { name: values.remote.trim(), branch: values.base.trim(), backup: values.backup.trim() }
      : null,
  })
  const save = () =>
    perform(async () => {
      const project = await write(restore ? 'restore' : 'create', { config: config() })
      select(project)
      close()
      open('activation', { project })
    })
  return (
    <Sheet
      name={restore ? 'Restore from GitHub' : 'Connect a project'}
      close={close}
      footer={
        <>
          <Button onClick={close}>Cancel</Button>
          <Button tone="primary" icon="arrow" onClick={save}>
            {restore ? 'Restore project' : 'Create project'}
          </Button>
        </>
      }
    >
      <div className="gl-switch">
        {['Existing repository', 'Restore backup'].map((name, i) => (
          <button key={i} aria-pressed={restore === !!i} onClick={() => setRestore(!!i)}>
            {name}
          </button>
        ))}
      </div>
      <p>
        {restore
          ? 'Restore the project configuration and Worker memory. Local cards and history stay on the original installation.'
          : 'Start with one repository and one GitHub App. The new project stays paused until you start it.'}
      </p>
      {!restore && (
        <div className="gl-form">
          {input('name', 'Project name', 'Defaults to the repository name')}
          {input('operator', 'Operator account', 'GitHub username')}
          {input('repo', 'Repository', 'owner/repository')}
          {input('branch', 'Target branch', 'main')}
          {input('label', 'Intake label', 'galere')}
        </div>
      )}
      <h3>GitHub App</h3>
      <p>
        Enter the App details and import its private key once per App. Use localhost or HTTPS for the upload.{' '}
        <button className="gl-text-btn" onClick={() => open('guide')}>
          Setup guide
        </button>
      </p>
      <div className="gl-form">
        {input('slug', 'App slug', 'team-galere')}
        {input('app', 'App ID', '123456', 'number')}
        {input('install', 'Installation ID', '987654', 'number')}
      </div>
      <ImportKey appId={values.app} onSaved={() => check(null)} />
      {restore && (
        <div className="gl-form">
          {input('remote', 'Configuration repository', 'owner/config')}
          {input('backup', 'Backup branch', 'galere/active')}
        </div>
      )}
      {!restore && (
        <div className="gl-row">
          <Button
            disabled={pending}
            icon="check"
            onClick={() => perform(async () => check(await write('verify', { config: config() })))}
          >
            Verify access
          </Button>
          <VerifiedApps checks={verified} />
        </div>
      )}
    </Sheet>
  )
}

export function Activation({ project }) {
  const { close, state, perform, write, open } = useApp()
  const [phase, set] = useState('')
  const [limits, showLimits] = useState([])
  const config = state.project?.id === project ? state.project.config : null
  const activate = () =>
    perform(
      async () => {
        set('Checking Codex and Git')
        await write('check_tools')
        set('Checking GitHub access')
        const warnings = (await write('verify', { project })).filter((x) => x.warning)
        if (warnings.length && JSON.stringify(warnings) !== JSON.stringify(limits)) {
          showLimits(warnings)
          set('')
          return
        }
        for (const role of ['GitHubManager', 'ProjectManager', 'Technician', 'RepairService']) {
          set('Preparing ' + role)
          await write('profile', { project, role })
        }
        set('Enabling Hermes cron')
        await write('scheduler', { enabled: true, minutes: 1 })
        set('Starting the project')
        await write('resume', { project })
        close()
      },
      () => set(''),
    )
  return (
    <Sheet
      name="Start automation"
      close={close}
      footer={
        <>
          <Button onClick={close}>Keep paused</Button>
          <Button tone="primary" icon="play" onClick={activate}>
            {phase || (limits.length ? 'Start with these permissions' : 'Enable and start')}
          </Button>
        </>
      }
    >
      {!!limits.length && (
        <div role="alert">
          <h3>Some GitHub actions may fail</h3>
          <VerifiedApps checks={limits} />
          <p>Review the App installation or continue if these limits are intentional.</p>
        </div>
      )}
      <h3>What will run</h3>
      <ol className="gl-list">
        <li>
          <b>Managed Staff profiles</b>
          <p>
            Galère creates the GitHub Manager and Project Manager for this project and shares a Technician and
            Repair Service across projects. If you use provider keys stored in the owner's environment,
            configure model access for each new profile.
          </p>
        </li>
        <li>
          <b>One Hermes cron job</b>
          <p>
            The gateway checks work every minute, including when you close the WebApp. Staff turns and Codex
            runs can incur model charges.
          </p>
        </li>
        <li>
          <b>GitHub and local workspaces</b>
          <p>
            Workers clone repositories, run tools with your Codex permissions, post comments and open PRs as
            the selected App. The Merger integrates work after operator approval.
          </p>
        </li>
      </ol>
      {config && (
        <p>
          Open issues with the <b>{config.label}</b> label are eligible. You can adjust schedules, prompts and
          pipelines before starting.
        </p>
      )}
      <p>
        Check that the gateway can run Git, gh and a signed-in Codex CLI.{' '}
        <button className="gl-text-btn" onClick={() => open('guide')}>
          Read the install guide
        </button>
      </p>
    </Sheet>
  )
}

function Welcome() {
  const { open, state } = useApp()
  return (
    <div className="gl-welcome">
      <div>
        <span className="gl-eyebrow">Project setup</span>
        <h1>Connect your first repository</h1>
        <p>
          Galère assigns work to coding agents, keeps track of reviews and waits for your approval before
          merging.
        </p>
        <div className="gl-row">
          <Button tone="primary" icon="plus" onClick={() => open('wizard')}>
            Connect a project
          </Button>
          <button className="gl-text-btn" onClick={() => open('guide')}>
            Read the setup guide
          </button>
        </div>
      </div>
      <Panel name="Before you start">
        <div className="gl-line">
          <div>
            <b>Local tools</b>
            <p>Available to the Hermes process</p>
          </div>
          <div className="gl-row">
            {Object.entries(state.prerequisites).map(([k, v]) => (
              <Tag key={k} tone={v ? 'good' : 'amber'}>
                {k}
                {v ? '' : ' missing'}
              </Tag>
            ))}
          </div>
        </div>
        <div className="gl-line">
          <div>
            <b>GitHub App</b>
            <p>Install the App on your repository. Import its .pem file when you connect the project.</p>
          </div>
          <Link url="https://github.com/settings/apps/new">Create App</Link>
        </div>
        <div className="gl-line">
          <div>
            <b>Operator approval</b>
            <p>Use a separate human GitHub account to authorize delivery.</p>
          </div>
        </div>
      </Panel>
      <div className="gl-flow">
        {['Labeled issue', 'Developer', 'Reviewer', 'Your approval', 'Merger'].map((name, i) => (
          <React.Fragment key={name}>
            {i > 0 && <Icon name="arrow" />}
            <span>{name}</span>
          </React.Fragment>
        ))}
      </div>
    </div>
  )
}

function App({ ctx }) {
  const [state, setState] = useState()
  const [project, setProject] = useState('')
  const [page, go] = useState('Overview')
  const [stack, setStack] = useState([])
  const [pending, busy] = useState(false)
  const [revision, reload] = useState(0)
  const [notice, announce] = useState()
  const [confirmation, confirm] = useState()
  const seq = useRef(0)
  const frame = useRef()
  const call = useCallback(
    async (route, action, data) => {
      const res = await ctx.rest('/' + route, { method: 'POST', body: { action, data }, timeoutMs: 120000 })
      if (!res?.ok) throw new Error(res?.error || 'Hermes could not reach Galère.')
      return res.value
    },
    [ctx],
  )
  const read = (action, data = {}) => call('view', action, data)
  const write = (action, data = {}) => call('action', action, data)
  const fail = (e) => announce({ error: true, text: e.message || String(e) })
  const refresh = async () => {
    const n = ++seq.current
    try {
      const data = await read('overview', { project })
      if (seq.current === n) setState(data)
    } catch (e) {
      if (n === seq.current) fail(e)
    }
  }
  useEffect(() => {
    refresh()
    const timer = setInterval(refresh, 5000)
    return () => {
      ++seq.current
      clearInterval(timer)
    }
  }, [project, revision])
  useEffect(() => {
    if (!notice || notice.error) return
    const t = setTimeout(() => announce(), 4000)
    return () => clearTimeout(t)
  }, [notice])
  const select = (id) => {
    setProject(id)
    go('Overview')
    setStack([])
  }
  const open = (kind, data = {}) => setStack((s) => [...s, { kind, ...data }])
  const close = () => setStack((s) => s.slice(0, -1))
  const perform = async (fn, reset) => {
    if (pending) return
    busy(true)
    announce()
    try {
      await fn()
      reload((n) => n + 1)
    } catch (e) {
      fail(e)
      reset?.()
    } finally {
      busy(false)
    }
  }
  const act = (action, data = {}, then) =>
    perform(async () => {
      const reply = await write(action, { project: state.project?.id, ...data })
      then?.(reply)
      const text =
        action === 'check_tools'
          ? 'Codex ready · ' + reply.model
          : action === 'run'
            ? reply
              ? 'Invocation started'
              : 'Skipped · see Schedules for the reason'
            : action === 'sync'
              ? reply || 'Configuration synchronized'
              : action === 'configure'
                ? 'Saved to project Git'
                : action === 'say'
                  ? 'Message queued'
                  : 'Changes saved'
      announce({ text, error: action === 'sync' && !!reply })
    })
  const ask = (name, note, work) => confirm({ name, note, work })
  const Page = pages[page]
  const sheets = {
    guide: Guide,
    wizard: Wizard,
    activation: Activation,
    card: CardSheet,
    edit: CardEditor,
    session: Session,
  }
  const current = state?.project
  useEffect(() => {
    frame.current?.scrollTo(0, 0)
  }, [page, current?.id])
  const live =
    state?.cron.enabled && state.pulse && state.now - state.pulse < Math.max(150, state.cron.minutes * 125)
  const api = {
    ctx,
    state,
    project: current,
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
    announce,
  }
  return (
    <Context.Provider value={api}>
      <div className="gl-root">
        <style>{styles}</style>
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
                    onChange={(e) => select(e.target.value)}
                  >
                    {state.projects.map((x) => (
                      <option key={x.id} value={x.id}>
                        {x.name}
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
              <button className="gl-signal" onClick={() => go('Settings')}>
                <i className={live ? 'on' : ''} />
                {live ? 'Gateway active' : state.cron.enabled ? 'Awaiting pulse' : 'Scheduling off'}
              </button>
              <Button tone="ghost" icon="refresh" aria-label="Refresh" onClick={() => reload((v) => v + 1)} />
            </div>
            <nav className="gl-nav" aria-label="Galère">
              {kinds
                .filter((k) => current || ['Overview', 'Settings'].includes(k))
                .map((k) => (
                  <button
                    key={k}
                    aria-label={k}
                    aria-current={page === k ? 'page' : undefined}
                    onClick={() => go(k)}
                  >
                    <Icon name={k} />
                    {k}
                    {k === 'Overview' && state.notices.length > 0 && <span>{state.notices.length}</span>}
                  </button>
                ))}
            </nav>
            <main className="gl-body" key={page + current?.id}>
              {!current && page !== 'Settings' ? <Welcome /> : <Page />}
            </main>
          </div>
        ) : (
          <div className="gl-empty">Connecting to Hermes…</div>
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
                  tone="danger"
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
            <p>{confirmation.note}</p>
          </Sheet>
        )}
        {notice && (
          <div className={'gl-toast ' + (notice.error ? 'error' : '')} role="alert">
            {notice.text}
            <button aria-label="Dismiss" onClick={() => announce()}>
              <Icon name="close" />
            </button>
          </div>
        )}
      </div>
    </Context.Provider>
  )
}
export default {
  id: 'galere',
  name: 'Galère',
  register(ctx) {
    // Keep the trailing slash. Without it Hermes can mistake a direct page
    // reload for a chat session ID before plugin routes have been registered.
    const path = '/galere/'
    ctx.registerMany([
      { id: 'page', area: ROUTES_AREA, data: { path }, render: () => <App ctx={ctx} /> },
      { id: 'nav', area: SIDEBAR_NAV_AREA, data: { path, label: 'Galère', codicon: 'project' } },
    ])
  },
}
