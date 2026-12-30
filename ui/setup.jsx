import React, { useEffect, useId, useLayoutEffect, useRef, useState } from 'react'
import {
  Button,
  Check,
  Doc,
  HarnessGuide,
  Help,
  Icon,
  ImportKey,
  Input,
  IntakeOff,
  hasIntake,
  harnessNames,
  IssueList,
  Link,
  Pairs,
  Problem,
  Sheet,
  Tag,
  LogLink,
  label,
  useApp,
  useDismiss,
  validId,
} from './common'

import { Prerequisites, ProjectChecks, projectReady } from './prerequisites'
import { traceId } from './diagnostics'

const github = 'https://github.com/'
export const repoName = (text) =>
  text
    .trim()
    .replace(/^(https?:\/\/github\.com\/|git@github\.com:)/i, '')
    .replace(/\/$/, '')
    .replace(/\.git$/i, '')
export const validRepo = (name) =>
  /^[\w-]+\/[\w.-]+$/.test(name) &&
  !name.split('/')[0].includes('_') &&
  !['.', '..'].includes(name.split('/')[1]) &&
  name.length <= 160
export const validLabel = (text) => /^[^\r\n,]{1,50}$/.test(text.trim())
export const validBranch = (branch) =>
  /^[a-zA-Z0-9_][a-zA-Z0-9._/-]{0,199}$/.test(branch) &&
  !branch.includes('..') &&
  !branch.includes('//') &&
  !/[./]$/.test(branch) &&
  branch !== 'HEAD' &&
  !branch.split('/').some((part) => part.startsWith('.') || part.endsWith('.lock'))
export const validLogin = (name) => /^[a-zA-Z0-9][a-zA-Z0-9-]{0,38}$/.test(name)
export const appSlug = (text) =>
  text
    .trim()
    .replace(/^https:\/\/github\.com\/apps\//i, '')
    .replace(/\/$/, '')
    .replace(/\[bot\]$/i, '')
export const installId = (text) =>
  text
    .trim()
    .replace(/^https:\/\/github\.com\/(?:organizations\/[^/]+\/)?settings\/installations\//i, '')
    .replace(/\/$/, '')
export const validSlug = (text) => /^[a-zA-Z0-9][a-zA-Z0-9_-]{0,99}$/.test(text)

export function appSettings(owner, org) {
  return github + (org ? 'organizations/' + owner + '/' : '') + 'settings/apps'
}
function registration(owner, org, restore) {
  const params = new URLSearchParams({
    name: ('galere-' + owner).slice(0, 34).replace(/-$/, ''),
    url: github + owner,
    description: 'Run Galère on selected repositories and keep automated work separate from human approvals.',
    public: 'false',
    webhook_active: 'false',
    request_oauth_on_install: 'false',
    contents: 'write',
    ...(restore ? {} : { issues: 'write', pull_requests: 'write', checks: 'read', statuses: 'read' }),
  })
  return appSettings(owner, org) + '/new?' + params
}
export function AccessGuide({ backup = false }) {
  return (
    <div className="gl-stack">
      <h4>Repository permissions · Read and write</h4>
      <ul className="gl-bullets">
        <li>
          <b>Contents</b>{' '}
          {backup
            ? 'lets Galère fetch and update the backup branch.'
            : 'allows code changes and approved merges.'}
        </li>
        {!backup && (
          <>
            <li>
              <b>Issues</b> allows Galère to track tasks and post updates.
            </li>
            <li>
              <b>Pull requests</b> allows Galère to propose changes and post reviews.
            </li>
          </>
        )}
      </ul>
      {!backup && <p>Set <b>Checks</b> and <b>Commit statuses</b> to read access for CI.</p>}
      <p>GitHub also grants read access to metadata. Leave other permissions at their defaults.</p>
    </div>
  )
}
export function KeyGuide({ settings }) {
  return (
    <p>
      In <Link url={settings || appSettings()}>GitHub Apps</Link> choose <b>Edit</b> next to the App, then{' '}
      <b>Credentials → Key pairs → New key</b>. If you see <b>Private keys</b>, choose{' '}
      <b>Generate a private key</b>. GitHub downloads a <Doc topic="download">private key file</Doc> (
      <code>.pem</code>).
    </p>
  )
}
export function KeyNote() {
  return (
    <Help title="Where is the key stored?">
      <p>
        Use localhost or HTTPS. Hermes saves the key contents in the{' '}
        <Doc topic="rotation">default profile’s secret settings</Doc>, separate from project Git. The file
        path stays on your device. Keep the key out of chats and project files.
      </p>
      <p>
        To <Doc topic="terminal">import from a terminal</Doc> on the gateway, run{' '}
        <code>hermes galere-import-key</code> in the default profile, then check the App here.
      </p>
    </Help>
  )
}
export function Registration({
  owner,
  org,
  change,
  existing,
  choose,
  restore,
  setBackup,
  ownerField,
  children,
}) {
  const settings = appSettings(owner, org)
  return (
    <>
      <p>
        A <Doc topic="app">GitHub App</Doc> gives Galère its own bot identity. You approve changes from your{' '}
        <Doc topic="accounts">personal account</Doc>.{' '}
        {restore ? 'This App needs access to the backup repository.' : 'One App can serve the entire team.'}
      </p>
      {setBackup && (
        <Help title="Restoring a configuration backup?">
          <Check checked={restore} onChange={setBackup}>
            Request only Contents access for backups
          </Check>
          <p>
            With this permission alone, you can restore a backup. To connect a project, also grant Issues and
            Pull requests access.
          </p>
        </Help>
      )}
      <div className="gl-switch" role="group" aria-label="App registration">
        {['Register a new App', 'Use existing App'].map((name, i) => (
          <button key={i} type="button" aria-pressed={existing === !!i} onClick={() => choose(!!i)}>
            {name}
          </button>
        ))}
      </div>
      <Input
        label="App owner"
        value={org ? 'org' : 'self'}
        onChange={(v) => change(v === 'org')}
        note={
          existing
            ? 'Choose where the App was registered to open the right GitHub settings.'
            : 'Choose the account that owns the repository. A private App works only on its owner’s repositories.'
        }
        options={[
          ['self', 'My personal account'],
          ['org', ownerField !== undefined || !owner ? 'Organization' : 'Organization · ' + owner],
        ]}
      />
      {ownerField}
      {(validLogin(owner) || (existing && !org)) &&
        (existing ? (
          <>
            <div className="gl-stack">
              <h3>Find your App on GitHub</h3>
              <p>
                Open <Link url={settings}>GitHub Apps</Link> and choose <b>Edit</b> beside the App. Ask the
                owner for access if you can’t see it. <Doc topic="existing">Check an existing App</Doc>
              </p>
              <Help title="Which permissions does the App need?">
                <AccessGuide backup={restore} />
              </Help>
            </div>
          </>
        ) : (
          <>
            <div className="gl-stack">
              <h4>Check these values on GitHub</h4>
              <p>
                Pick a unique name. For the homepage use <code>{github + owner}</code>. Leave{' '}
                <b>Webhook → Active</b> off for scheduled checks. Choose <b>Only on this account</b>.
              </p>
              <AccessGuide backup={restore} />
              <Help title="What can I leave blank?">
                <p>
                  Skip the callback and setup URLs, user authorization, device flow, webhook URL and secret.
                  Leave event subscriptions empty. If a browser drops a preset, use the values above.
                </p>
                <p>
                  If GitHub says the name is taken, add a short suffix. Use at most 34 characters. Keep the
                  homepage a public URL and leave any private repository details out of the description.
                </p>
              </Help>
            </div>
            <div className="gl-row">
              <Link button url={registration(owner, org, restore)}>
                Open prefilled GitHub form
              </Link>
              <Doc topic="register" standalone>
                GitHub form field guide
              </Doc>
              <p className="gl-grow">
                Choose <b>Create GitHub App</b>, then return here.
              </p>
            </div>
          </>
        ))}
      {children}
    </>
  )
}

function Progress({ labels, step }) {
  return (
    <ol className="gl-setup-progress" aria-label="Setup progress">
      {labels.map((s, i) => (
        <li key={s} aria-current={i === step ? 'step' : undefined} className={i <= step ? 'done' : ''}>
          <span>{i < step ? <Icon size={13} name="check" /> : i + 1}</span> <span>{s}</span>
        </li>
      ))}
    </ol>
  )
}

function useStepHeading(step, failure) {
  const ref = useRef()
  const focus = () => {
    ref.current?.closest('.gl-sheet-body')?.scrollTo(0, 0)
    ref.current?.focus({ preventScroll: true })
  }
  useLayoutEffect(focus, [step])
  useLayoutEffect(() => {
    if (failure) focus()
  }, [failure])
  return ref
}

export function AppSetup({
  onVerified,
  restore = false,
  allowBackup = false,
  initialOwner = '',
  organization = false,
}) {
  const { setup, perform, pending, recovery, close, focusInvalid } = useApp()
  const formId = useId()
  const [known] = useState(() => setup.report?.apps || [])
  const [existing, choose] = useState(() => !!setup.report?.checks.github.available)
  const [org, change] = useState(organization)
  const [account, edit] = useState(initialOwner)
  const [backup, setBackup] = useState(restore)
  const [app, setApp] = useState('')
  const [imported, remember] = useState([])
  const [step, advance] = useState(0)
  const [errors, mark] = useState({})
  const [failure, explain] = useState('')
  const heading = useStepHeading(step, failure)
  const id = app.trim()
  const owner = account.trim().replace(/^@/, '')
  const needOwner = org || !existing
  const settings = appSettings(owner, org)
  const dismiss = useDismiss(
    !imported.includes(id) && (!!id || account !== initialOwner),
    () => {
      if (!setup.report && !setup.checking) setup.retry()
      close()
    },
    'This discards the App details. Any imported key stays in Hermes.',
  )
  const next = () => {
    if (pending) return
    if (!step) {
      const problems = {}
      if (needOwner && !validLogin(owner))
        problems.owner = 'Enter the account name from github.com/account, without a URL.'
      if (!problems.owner && !validId(id))
        problems.id =
          'Use the number next to App ID on the GitHub App’s General page. Client IDs contain letters.'
      mark(problems)
      if (Object.keys(problems).length) return focusInvalid()
      advance(1)
      return
    }
    explain('')
    perform(
      async () => {
        const result = await setup.check(id)
        const checked = result?.apps.find((a) => a.id === Number(id))
        if (!checked) {
          // A different saved App may have failed independently.
          explain(
            (!result?.apps.length && result?.checks.github.error) ||
              'Import the private key for App ' + id + ', then choose Check App.',
          )
          return
        }
        if (!checked.slug || (backup ? !checked.backup : checked.error)) {
          explain(
            (backup && checked.backup_error) ||
              checked.error ||
              'Check the App installation and repository permissions on GitHub.',
          )
          return
        }
        onVerified?.(id)
        close()
      },
      (e) => {
        explain(e.message)
        return true
      },
    )
  }
  return (
    <Sheet
      name="Set up GitHub App"
      close={dismiss}
      wide
      footer={
        <>
          <Button
            onClick={() => {
              if (!step) return dismiss()
              explain('')
              advance(0)
            }}
          >
            {step ? 'Back' : 'Cancel'}
          </Button>
          <Button tone="primary" icon={step ? 'check' : 'arrow'} type="submit" form={formId}>
            {step ? (setup.checking ? 'Checking App…' : 'Check App') : 'Continue to access'}
          </Button>
        </>
      }
    >
      <Progress labels={['GitHub App', 'Installation and key']} step={step} />
      <form
        noValidate
        id={formId}
        onSubmit={(e) => {
          e.preventDefault()
          next()
        }}
      >
        <fieldset className="gl-fields gl-registration" disabled={pending && !recovery}>
          <h3 ref={heading} tabIndex={-1} className="gl-step-title">
            {step ? 'Give App ' + id + ' access to your repository' : 'Choose a GitHub App'}
          </h3>
          <Problem>{failure}</Problem>
          {step === 1 && failure && (
            <div>
              <LogLink action="check_prerequisites">View App check log</LogLink>
            </div>
          )}
          {!step ? (
            <>
              <Registration
                {...{ owner, org, existing, change, choose }}
                restore={backup}
                setBackup={allowBackup && setBackup}
                ownerField={
                  needOwner && (
                    <Input
                      label={org ? 'Organization name' : 'GitHub username'}
                      value={account}
                      onChange={(v) => {
                        edit(v)
                        mark({ ...errors, owner: null })
                      }}
                      error={errors.owner}
                      autoCapitalize="none"
                      spellCheck={false}
                      placeholder={org ? 'acme' : 'octocat'}
                      note={
                        existing
                          ? 'Used to open the organization’s App settings.'
                          : 'Enter the owner’s GitHub login to get a prefilled registration form. GitHub will give you an App ID.'
                      }
                    />
                  )
                }
              >
                {existing && known.length > 0 && (
                  <div className="gl-row">
                    <small>Saved keys</small>
                    {known.map((a) => (
                      <Button
                        key={a.id}
                        tone="small"
                        onClick={() => {
                          setApp(String(a.id))
                          mark({})
                        }}
                      >
                        {a.slug ? a.slug + ' · ' + a.id : 'App ' + a.id}
                      </Button>
                    ))}
                  </div>
                )}
                {(existing || validLogin(owner)) && (
                  <Input
                    label="App ID"
                    inputMode="numeric"
                    value={app}
                    onChange={(v) => {
                      setApp(v)
                      mark({ ...errors, id: null })
                    }}
                    error={errors.id}
                    note="Copy the number next to App ID on the App’s General page. Leave out the Client ID and Installation ID."
                    placeholder="123456"
                  />
                )}
              </Registration>
            </>
          ) : (
            <>
              <div className="gl-stack">
                <h4>1. Install the App</h4>
                <p>
                  In <Link url={settings}>GitHub Apps</Link> choose <b>Edit → Install App</b>, then{' '}
                  <b>Install</b> beside the repository owner. Choose <b>Only select repositories</b>, select{' '}
                  {backup ? 'your backup repository' : 'the repositories Galère will work on'} and confirm.
                  For an existing installation, use <b>Configure</b> to check access.{' '}
                  <Doc topic="grant">Repository access guide</Doc>
                </p>
                <Help title="Which permissions does the App need?">
                  <AccessGuide backup={backup} />
                </Help>
              </div>
              <div className="gl-stack">
                <h4>2. Import the private key</h4>
                <p>
                  Hermes uses this key to request short-lived access for the bot.{' '}
                  {known.some((a) => String(a.id) === id) || imported.includes(id)
                    ? 'A key is saved for this App. Skip this step unless you want to replace it.'
                    : 'If you already imported the key, skip this step.'}
                </p>
                <KeyGuide settings={settings} />
                <ImportKey
                  appId={id}
                  imported={imported.includes(id)}
                  onSaved={() => {
                    remember([...new Set([...imported, id])])
                    explain('')
                    setup.invalidate()
                  }}
                />
                <KeyNote />
              </div>
              <p>
                Choose <b>Check App</b> to test the key and installation permissions. You’ll verify access to
                a specific repository when you connect it.
              </p>
            </>
          )}
        </fieldset>
      </form>
    </Sheet>
  )
}

const initial = {
  repo: '',
  operator: '',
  branch: 'main',
  label: 'galere',
  name: '',
  backup: 'galere/active',
  app: '',
  slug: '',
  install: '',
}
const fieldFor = {
  'backup.name': 'repo',
  'backup.backup': 'backup',
  'resources.0.name': 'repo',
  'resources.0.branch': 'branch',
  'apps.default.id': 'app',
  'apps.default.slug': 'slug',
  'apps.default.installation': 'install',
}
function InitialWorkflow({ config, value, change }) {
  const { perform, read } = useApp()
  const picker = useRef()
  const [busy, checking] = useState(false)
  const { enabled, text, preview, error } = value
  const edit = (text) => change({ enabled: true, text })
  const load = async (file) => {
    if (!file) return
    edit(text)
    checking(true)
    try {
      if (!file.size || file.size > 2000000) throw new Error()
      const bytes = await file.arrayBuffer()
      edit(new TextDecoder('utf-8', { fatal: true }).decode(bytes))
    } catch {
      change({
        enabled: true,
        text,
        error: 'Choose a UTF-8 workflow.yaml file up to 2 MB, or paste its text.',
      })
    } finally {
      checking(false)
    }
  }
  const validate = () =>
    perform(
      async () => {
        checking(true)
        try {
          const cfg = await read('template', { config, workflow: text })
          change({
            enabled: true,
            text,
            preview: {
              pipeline: cfg.default_pipeline,
              workers: Object.keys(cfg.workers).length,
              jobs: Object.values(cfg.schedules).filter((job) => job.enabled).length,
            },
          })
        } finally {
          checking(false)
        }
      },
      (e) => {
        change({ enabled: true, text, error: e.message })
        return true
      },
    )
  return (
    <div className="gl-stack">
      <Check disabled={busy} checked={enabled} onChange={(enabled) => change({ enabled, text })}>
        Use an existing workflow.yaml
      </Check>
      {enabled && (
        <>
          <p>
            Choose a file or paste the text from another project’s <Doc topic="config">workflow.yaml</Doc>.
            Review the prompts and schedules before starting. Use only a workflow you trust. Keep keys and
            repository settings out of this file.
          </p>
          <div>
            <input
              hidden
              ref={picker}
              type="file"
              aria-label="Workflow file"
              accept=".yaml,.yml"
              onChange={(event) => {
                const file = event.target.files?.[0]
                event.target.value = ''
                load(file)
              }}
            />
            <Button disabled={busy} onClick={() => picker.current.click()}>
              Choose workflow.yaml
            </Button>
          </div>
          <Input
            label="Workflow YAML"
            rows={7}
            className="gl-config-text"
            spellCheck={false}
            autoCorrect="off"
            autoCapitalize="off"
            value={text}
            error={error}
            readOnly={busy}
            onChange={edit}
          />
          <div className="gl-row">
            <Button disabled={!text.trim() || busy} onClick={validate}>
              Validate workflow
            </Button>
            <span role="status">
              {busy ? (
                'Checking workflow…'
              ) : preview ? (
                <>
                  <Tag tone="good">Valid workflow</Tag> Default pipeline {preview.pipeline} · Workers{' '}
                  {preview.workers} · Enabled schedules {preview.jobs}
                </>
              ) : (
                'Validate the workflow to enable Create project.'
              )}
            </span>
          </div>
        </>
      )}
    </div>
  )
}

export function Wizard({ restore = false, checked = false }) {
  const { setup, write, perform, pending, recovery, open, close, select, focusInvalid } = useApp()
  const formId = useId()
  const [values, set] = useState(initial)
  const [workflow, changeWorkflow] = useState({ enabled: false, text: '' })
  const [choices, choose] = useState({})
  const [step, advance] = useState(0)
  const [manual, enter] = useState(false)
  const [errors, mark] = useState({})
  const [failure, explain] = useState('')
  const [app, identify] = useState()
  const [checks, record] = useState()
  const [phase, setPhase] = useState('')
  const [last, remember] = useState('discover_app')
  const [opening, wait] = useState(!checked)
  const { report, check } = setup
  useEffect(() => {
    if (!checked)
      check()
        .catch(() => {})
        .finally(() => wait(false))
  }, [checked, check])
  const available = Object.keys(harnessNames).filter((key) => report?.checks[key]?.configured)
  const starters = (report?.starter_workers || []).map((name) => [name, choices[name] || available[0]])
  const ready = !opening && (restore ? report?.can_restore : report?.ready)
  const heading = useStepHeading(ready ? step : -1, failure)
  const name = repoName(values.repo)
  const owner = validRepo(name) ? name.split('/')[0] : ''
  const operator = values.operator.trim().replace(/^@/, '')
  const org = !restore && !!operator && owner.toLowerCase() !== operator.toLowerCase()
  const apps = report?.apps || []
  const preferred = apps.find((a) => (restore ? a.backup : a.slug && !a.error))
  const id = values.app || String(preferred?.id || '')
  const dismiss = useDismiss(
    JSON.stringify(values) !== JSON.stringify(initial),
    close,
    'This discards the project details. Any key already imported stays in Hermes. Cancel to continue setup.',
  )
  const chooseApp = (v) => {
    identify()
    record()
    enter(false)
    explain('')
    mark({})
    set({ ...values, app: v, slug: '', install: '' })
  }
  const input = (key, label, note, placeholder, extra = {}) => (
    <Input
      {...{ label, note, placeholder }}
      {...extra}
      value={values[key]}
      error={errors[key]}
      autoCapitalize="none"
      spellCheck={false}
      onChange={(v) => {
        mark({ ...errors, [key]: null })
        explain('')
        record()
        set({ ...values, [key]: v })
      }}
    />
  )
  const config = (app) =>
    restore
      ? {
          apps: { default: app },
          backup: { name, backup: values.backup.trim() },
        }
      : {
          name: values.name.trim() || name.split('/')[1],
          operator,
          resources: [{ type: 'github_repository', name, branch: values.branch.trim() }],
          label: values.label.trim(),
          apps: { default: app },
        }
  const jump = (n) => {
    mark({})
    explain('')
    if (!n) changeWorkflow(({ enabled, text }) => ({ enabled, text }))
    advance(n)
  }
  const validate = () => {
    const problems = {}
    if (step === 0) {
      if (!validRepo(name))
        problems.repo =
          'Use owner/repository or paste the GitHub repository URL, for example https://github.com/octocat/widgets.'
      if (!restore && !validLogin(operator))
        problems.operator =
          'Enter your personal GitHub username, for example octocat. Leave out email addresses and URLs.'
      if (!restore && !validBranch(values.branch.trim()))
        problems.branch = 'Use an existing Git branch name, for example main or release/2.'
      if (restore) {
        if (!validBranch(values.backup.trim()))
          problems.backup = 'Enter the branch Galère pushes to, for example galere/active.'
      } else {
        if (!validLabel(values.label))
          problems.label = 'Choose a GitHub label of 1–50 characters without commas.'
        else if (values.label.trim().toLowerCase() === 'umbrella')
          problems.label = 'Reserve umbrella for project plans. Choose another intake label.'
        if (values.name.trim().length > 100 || (!values.name.trim() && name.split('/')[1]?.length > 100))
          problems.name = 'Enter a project name of up to 100 characters.'
      }
    }
    if (!step && (!validId(id) || !apps.some((a) => String(a.id) === id)))
      problems.app = 'Choose a saved GitHub App.'
    if (!step && manual) {
      if (!validSlug(appSlug(values.slug)))
        problems.slug = 'Use the name after github.com/apps/ in the public App URL.'
      if (!validId(installId(values.install)))
        problems.install = 'Enter the number at the end of the installation’s Configure URL.'
    }
    mark(problems)
    if (Object.keys(problems).length) {
      focusInvalid()
      return false
    }
    return true
  }
  const failed = (e) => {
    setPhase('')
    if (e.checks) {
      record(e.checks)
      advance(1)
      explain(e.message)
      return true
    }
    const fields = Object.entries(e.fields || {})
      .map(([field, msg]) => [fieldFor[field] || field, msg])
      .filter(([k]) => Object.hasOwn(initial, k))
    if (fields.length) {
      advance(0)
      mark(Object.fromEntries(fields))
      focusInvalid()
    } else if (!restore && e.log?.action === 'discover_app') {
      const selected = apps.find((a) => a.id === Number(id))
      const waiting = { status: 'blocked' }
      identify()
      record([
        {
          repository: name,
          identity: selected?.slug ? selected.slug + '[bot]' : 'App ' + id,
          checks: {
            app: { status: 'unknown', message: e.message },
            permissions: waiting,
            branch: waiting,
            operator: waiting,
            label: waiting,
            umbrella: waiting,
          },
          ready: false,
        },
      ])
      advance(1)
    } else {
      explain(e.message)
      if (e.fields?.prerequisites) {
        advance(0)
        setup.retry()
      }
    }
    return true
  }
  const canCreate = restore || projectReady(checks, config(app))
  const readyToSave =
    canCreate &&
    (restore ||
      (workflow.enabled
        ? !!workflow.preview
        : starters.length > 0 && starters.every(([, key]) => available.includes(key))))
  const verifyProject = async (details) => {
    setPhase('Checking access…')
    remember('verify')
    record()
    const result = await write('verify', { config: config(details) })
    if (!Array.isArray(result) || !result.length || result.some((item) => !item?.checks))
      throw new Error('Some project checks are missing. Check again before creating the project.')
    record(result)
    setPhase('')
    jump(1)
  }
  const lookup = async () => {
    setPhase('Looking up the App…')
    remember('discover_app')
    record()
    const details = manual
      ? { id: Number(id), slug: appSlug(values.slug), installation: Number(installId(values.install)) }
      : await write('discover_app', { app_id: Number(id), repository: name })
    identify(details)
    if (!restore) return verifyProject(details)
    setPhase('')
    jump(1)
  }
  const recheck = () => {
    explain('')
    perform(lookup, failed)
  }
  const next = () => {
    if (!ready || pending || !validate() || (step === 1 && !readyToSave)) return
    explain('')
    perform(async () => {
      if (step === 0) return lookup()
      else {
        remember(restore ? 'restore' : 'create')
        setPhase(restore ? 'Restoring…' : 'Creating project…')
        const project = await write(restore ? 'restore' : 'create', {
          config:
            restore || workflow.enabled
              ? config(app)
              : {
                  ...config(app),
                  workers: Object.fromEntries(starters.map(([role, harness]) => [role, { role, harness }])),
                },
          workflow: workflow.enabled ? workflow.text : undefined,
        })
        select(project)
        open('activation', { project, created: true, restore })
      }
    }, failed)
  }
  const titles = [
    restore ? 'Find your configuration backup' : 'Where should Galère work?',
    restore ? 'Restore a paused copy' : canCreate ? 'Check your project' : 'Check repository access',
  ]
  const actions = [
    restore ? 'Find installation' : 'Verify access',
    restore ? 'Restore project' : 'Create project',
  ]
  return (
    <Sheet
      name={restore ? 'Restore from GitHub' : 'Connect a project'}
      close={dismiss}
      wide
      footer={
        <>
          <Button onClick={() => (step === 0 || !ready ? dismiss() : jump(step - 1))}>
            {step === 0 || !ready ? 'Cancel' : 'Back'}
          </Button>
          {ready && (
            <Button
              tone="primary"
              icon="check"
              type="submit"
              form={formId}
              disabled={step === 1 && !readyToSave}
            >
              {phase && !(step === 1 && last === 'verify') ? phase : actions[step]}
            </Button>
          )}
        </>
      }
    >
      {!ready ? (
        <>
          <Problem>{failure}</Problem>
          <Prerequisites inWizard restore={restore} />
        </>
      ) : (
        <>
          <Progress labels={['Repository', 'Review']} step={step} />
          <form
            noValidate
            id={formId}
            onSubmit={(e) => {
              e.preventDefault()
              next()
            }}
          >
            <fieldset className="gl-fields" disabled={pending && !recovery}>
              <h3 ref={heading} tabIndex={-1} className="gl-step-title">
                {titles[step]}
              </h3>
              <Problem>{failure}</Problem>
              {failure && (step === 0 || restore) && (
                <div className="gl-row">
                  {last === 'discover_app' && <Doc topic="grant">Check the App installation</Doc>}
                  <LogLink action={last} />
                </div>
              )}
              {step === 0 && (
                <>
                  {restore && (
                    <p>
                      <Doc topic="backup">Restore a backup</Doc> to recover the team, schedules, settings and
                      Worker memory from Git. Cards, session history, Staff memory and secrets stay on the
                      original machine.
                    </p>
                  )}
                  {input(
                    'repo',
                    restore ? 'Configuration repository' : 'Repository',
                    restore
                      ? 'Use the repository that stores your Galère backup.'
                      : 'Enter owner/repo or a GitHub URL. Add more project resources later in project Settings → General.',
                    restore ? 'octocat/galere-config' : 'octocat/widgets',
                  )}
                  {restore ? (
                    <>
                      {input(
                        'backup',
                        'Backup branch',
                        'The branch Galère pushed the project to. Check the original project’s Backup settings.',
                        'galere/active',
                      )}
                      <p>The backup includes the base branch used for future updates.</p>
                    </>
                  ) : (
                    <>
                      {input(
                        'operator',
                        'Operator account',
                        <>
                          Your personal GitHub login. As the <Doc topic="operator">operator</Doc>, you approve
                          work from this account.
                        </>,
                        'octocat',
                      )}
                      {input(
                        'branch',
                        'Target branch',
                        'The existing branch that should receive approved changes. Check the branch selector in your repository.',
                        'main',
                      )}
                      {input(
                        'label',
                        'Intake label',
                        <>
                          Create two labels on GitHub. This label selects issues for Galère. Add{' '}
                          <code>umbrella</code> as a second label to track a project goal. Both labels must
                          exist before you connect. <Doc topic="intake">Intake rules</Doc>{' '}
                          <Doc topic="planning">Planning a project</Doc>{' '}
                          {validRepo(name) && (
                            <Link url={github + name + '/labels'}>Find or create a label</Link>
                          )}
                        </>,
                        'galere',
                      )}
                      {input(
                        'name',
                        'Project name (optional)',
                        'Shown in Galère. Defaults to the repository name.',
                        validRepo(name) ? name.split('/')[1] : 'widgets',
                      )}
                    </>
                  )}
                  <div className="gl-stack">
                    <Input
                      label="GitHub App"
                      value={id}
                      onChange={chooseApp}
                      error={errors.app}
                      note={
                        <>
                          Choose an App installed on this repository.{' '}
                          <Doc topic="grant">Change repository access</Doc>
                        </>
                      }
                      options={apps.map((a) => [
                        String(a.id),
                        (a.slug ? a.slug + '[bot] · ' : 'App ') +
                          a.id +
                          (a.error && !(restore && a.backup) ? ' · Check access' : ''),
                      ])}
                    />
                    <div className="gl-row">
                      <Button
                        onClick={() =>
                          open('appSetup', {
                            onVerified: chooseApp,
                            initialOwner: owner,
                            organization: org,
                            restore,
                          })
                        }
                      >
                        Set up another App
                      </Button>
                    </div>
                    <Check
                      checked={manual}
                      onChange={(v) => {
                        enter(v)
                        mark({})
                        explain('')
                      }}
                    >
                      Enter App details manually
                    </Check>
                    {manual && (
                      <>
                        {input(
                          'slug',
                          'App slug',
                          'Paste the public App URL or the part after github.com/apps/.',
                          'galere-octocat',
                        )}
                        {input(
                          'install',
                          'Installation ID',
                          'In GitHub open Install App → Configure. Paste the URL or the number after /settings/installations/.',
                          '987654',
                          { inputMode: 'url' },
                        )}
                      </>
                    )}
                  </div>
                  <div className="gl-callout">
                    {restore ? (
                      <>Galère will download the backup only after you confirm.</>
                    ) : (
                      <>
                        Galère <Doc topic="verify">checks access</Doc> without changing GitHub. Use a trusted
                        repository. After you <Doc topic="start">start automation</Doc>, coding agents can run
                        its code on this computer and use model credits.
                      </>
                    )}
                  </div>
                </>
              )}
              {step === 1 && (
                <>
                  {!restore && (
                    <ProjectChecks
                      groups={checks}
                      cfg={config(app)}
                      busy={last !== 'create' && !!phase}
                      retry={recheck}
                      action={last}
                    />
                  )}
                  {canCreate && (
                    <Pairs
                      items={[
                        ...(restore
                          ? [
                              ['Backup', name],
                              ['Read from', values.backup.trim()],
                            ]
                          : [
                              ['Project', config(app).name],
                              ['Repository', name],
                              ['Target branch', values.branch.trim()],
                              ['Approvals', '@' + operator],
                              [
                                'Intake',
                                <IssueList repository={name} intake={values.label.trim()}>
                                  Open issues labeled {values.label.trim()}
                                </IssueList>,
                              ],
                            ]),
                        ['Bot', app.slug + '[bot]'],
                        ['App ID', app.id],
                        ['Installation ID', app.installation],
                      ]}
                    />
                  )}
                  {restore ? (
                    <>
                      <p>
                        Galère will fetch the backup and load its saved settings into a new local project.
                        Import any other required App keys under project Settings → GitHub access.
                      </p>
                      <div className="gl-advice">
                        <h4>Check which installation will sync this backup</h4>
                        <p>
                          The shared scheduler can sync settings even while automation is paused. Stop the old
                          installation from writing to this branch before restoring. To keep both copies, give
                          them separate backup branches.
                        </p>
                      </div>
                    </>
                  ) : canCreate ? (
                    <>
                      {!workflow.enabled && (
                        <>
                          <p>
                            Galère checks for labeled issues every 10 minutes by default. It creates a{' '}
                            <Doc topic="cards">card</Doc> for each task and waits for{' '}
                            <Doc topic="approval">your approval on GitHub</Doc> before merging.
                          </p>
                          <h4>Coding tools</h4>
                          {starters.some(([, key]) => key === 'ollama') && (
                            <p>
                              <Doc topic="ollama">Ollama Workers</Doc> start read-only. For development or
                              publishing, enable shell commands in Workflow → Team before starting.
                            </p>
                          )}
                          {available.length === 1 && starters.every(([, key]) => available.includes(key)) ? (
                            <p>
                              {harnessNames[available[0]]} will run each <Doc topic="workers">Worker</Doc>.
                              You can change them individually in Workflow → Team.
                            </p>
                          ) : (
                            <>
                              <p>
                                Choose a CLI for each <Doc topic="workers">Worker</Doc>. You can set models
                                and reasoning levels in Workflow → Team before starting.
                              </p>
                              <div className="gl-form">
                                {starters.map(([name, value]) => (
                                  <Input
                                    key={name}
                                    label={name + ' CLI'}
                                    value={value}
                                    options={Object.entries(harnessNames)}
                                    error={
                                      !available.includes(value)
                                        ? 'Set up this CLI or choose a ready one.'
                                        : undefined
                                    }
                                    onChange={(v) => choose({ ...choices, [name]: v })}
                                  />
                                ))}
                              </div>
                            </>
                          )}
                        </>
                      )}
                      <InitialWorkflow config={config(app)} value={workflow} change={changeWorkflow} />
                    </>
                  ) : (
                    <p>Use Back to change the repository, branch, operator, intake label or App.</p>
                  )}
                  {canCreate && (
                    <div className="gl-callout">
                      This creates a paused project. You can review or change its settings before starting
                      automation.
                    </div>
                  )}
                </>
              )}
            </fieldset>
          </form>
        </>
      )}
    </Sheet>
  )
}

const staffRoles = ['GitHubManager', 'ProjectManager', 'Technician', 'RepairService']

function StartupProgress({ attempt, review }) {
  const { steps, index, state, error, target, groups, config } = attempt
  const heading = useRef()
  const current = useRef()
  useLayoutEffect(() => {
    heading.current?.closest('.gl-sheet-body')?.scrollTo(0, 0)
    heading.current?.focus({ preventScroll: true })
  }, [state])
  useLayoutEffect(() => {
    if (state === 'running') current.current?.scrollIntoView({ block: 'nearest' })
  }, [index, state])
  const running = state === 'running'
  const failed = state === 'failed'
  return (
    <div className="gl-stack gl-start-progress">
      <div className="gl-row">
        <h3 ref={heading} className="gl-step-title gl-grow" tabIndex={-1}>
          {running ? 'Starting automation' : failed ? 'Startup stopped' : 'Automation started'}
        </h3>
        {!running && <LogLink action="startup" trace={attempt.trace} />}
      </div>
      <p role="status">
        {running
          ? 'Step ' + (index + 1) + ' of ' + steps.length + ' · ' + steps[index]
          : failed
            ? index + ' of ' + steps.length + ' steps completed.'
            : 'All ' + steps.length + ' steps completed. Track progress in Stats → Runs and skips.'}
      </p>
      {failed && (
        <>
          <Problem>
            {steps[index]} failed. {error}
          </Problem>
          <div className="gl-row">
            {target && <Button onClick={review}>Review {target}</Button>}
            {target === 'Team' ? (
              <Doc topic="profiles">Check model access</Doc>
            ) : target === 'GitHub access' ? (
              <Doc topic="verify">Repository setup guide</Doc>
            ) : (
              <Doc topic="troubleshooting">Troubleshoot startup</Doc>
            )}
          </div>
        </>
      )}
      {failed && groups && <ProjectChecks groups={groups} cfg={config} action="startup" />}
      <ol aria-label="Startup steps" className="gl-start-steps">
        {steps.map((name, i) => {
          const done = i < index || state === 'done'
          const active = !done && i === index
          const status = done
            ? 'Done'
            : active
              ? failed
                ? 'Failed'
                : 'In progress'
              : failed
                ? 'Not run'
                : 'Waiting'
          return (
            <li
              key={name}
              ref={active ? current : null}
              aria-current={active && running ? 'step' : undefined}
            >
              <span className="gl-step-index">{done ? <Icon name="check" size={15} /> : i + 1}</span>
              <span className="gl-grow">{name}</span>
              <Tag tone={done ? 'good' : active ? (failed ? 'red' : 'blue') : 'dim'}>{status}</Tag>
            </li>
          )
        })}
      </ol>
      {!failed && groups && (
        <Help title="Repository checks">
          <ProjectChecks groups={groups} cfg={config} action="startup" />
        </Help>
      )}
    </div>
  )
}

export function Activation({ project, created = false, restore = false }) {
  const { state, perform, write, close, go, refresh } = useApp()
  const [attempt, update] = useState()
  const current = state.project?.id === project ? state.project : null
  const config = current?.config
  const workers = Object.values(config?.workers || {})
  const commands = config?.resources.filter((r) => r.merge?.checks?.length || Object.keys(r.merge?.generators || {}).length) || []
  const harnesses = [
    ...new Set(workers.filter((w) => w.harness !== 'ollama' || w.ollama_shell).map((w) => w.harness)),
  ]
  const cliNames = harnesses.map((key) => harnessNames[key]).join(' and ')
  const accessLabel = 'full file and network access'
  const scheduler = !!state.cron.enabled
  const affected = state.projects.filter((p) => p.id !== project && !p.paused)
  const enabled = Object.values(config?.schedules || {})
    .filter((x) => x.enabled)
    .map((x) => label(x.agent))
  const running = attempt?.state === 'running'
  const done = attempt?.state === 'done'
  const activate = () =>
    perform(async () => {
      const trace = traceId()
      const task = (action, data) => write(action, { project, ...data }, trace)
      const tasks = [
        ['Checking local tools', 'System', () => task('check_tools')],
        [
          'Checking repository access',
          'GitHub access',
          async () => {
            const groups = await task('verify')
            progress.groups = groups
            if (!projectReady(groups, config))
              throw new Error('All repository prerequisites must pass. Fix the items below and retry.')
          },
        ],
        ...staffRoles.map((role) => [
          'Preparing ' + label(role),
          ['RepairService', 'Technician'].includes(role) ? 'Services' : 'Team',
          () => task('profile', { role }),
        ]),
        [
          'Checking project settings',
          '',
          () =>
            task('check_start', {
              revision: current.revision,
              enabled: scheduler,
              affected: affected.map((p) => p.id),
            }),
        ],
        ...(!scheduler
          ? [
              [
                'Enabling the shared scheduler',
                'System',
                () => task('scheduler', { enabled: true, minutes: 1 }),
              ],
            ]
          : []),
        [
          'Confirming access and starting the project',
          '',
          () => task('resume', { revision: current.revision, require_scheduler: true }),
        ],
      ]
      const progress = { steps: tasks.map(([name]) => name), state: 'running', config, trace }
      try {
        for (const [index, [, target, run]] of tasks.entries()) {
          Object.assign(progress, { index, target })
          update({ ...progress })
          await run()
        }
        update({ ...progress, state: 'done' })
      } catch (e) {
        if (e.checks) Object.assign(progress, { groups: e.checks, target: 'GitHub access' })
        else if (progress.target !== 'GitHub access') progress.groups = null
        update({ ...progress, state: 'failed', error: e.message })
      }
      await refresh()
    })
  return (
    <Sheet
      name="Start automation"
      close={close}
      wide
      quiet
      footer={
        running ? (
          <div className="gl-row gl-start-footer">
            <span className="gl-grow" role="status">
              {attempt.steps[attempt.index]}…
            </span>
            <LogLink action="startup" trace={attempt.trace} />
          </div>
        ) : (
          <>
            <Button onClick={close}>{done ? 'Done' : current?.paused ? 'Keep paused' : 'Close'}</Button>
            {done ? (
              <Button tone="primary" onClick={() => go('Stats', { tab: 'Runs and skips', project })}>
                View runs
              </Button>
            ) : (
              !!current?.paused && (
                <Button tone="primary" icon="play" disabled={state.hermes_paused} onClick={activate}>
                  {attempt ? 'Retry startup' : scheduler ? 'Start project' : 'Enable scheduler and start'}
                </Button>
              )
            )}
          </>
        )
      }
    >
      {!config ? (
        <p role="status">Opening the saved project…</p>
      ) : (
        <>
          <div className="gl-row">
            <h3>{config.name}</h3>
            <Tag tone={current.paused ? 'amber' : 'good'}>{current.paused ? 'Paused' : 'Running'}</Tag>
            {created && !attempt && <span>{restore ? 'Backup restored' : 'Project created'}</span>}
          </div>
          {state.hermes_paused && (
            <Problem>
              Hermes is paused for this installation. Resume Hermes before starting the project.
            </Problem>
          )}
          {attempt && (
            <StartupProgress
              attempt={attempt}
              review={() =>
                go(
                  attempt.target === 'Team'
                    ? 'Workflow'
                    : ['System', 'Services'].includes(attempt.target)
                      ? 'Settings'
                      : 'Project',
                  attempt.target,
                )
              }
            />
          )}
          {attempt?.state === 'failed' && current.paused && (
            <p>
              This project is paused. Completed setup steps are kept.{' '}
              {scheduler ? 'The shared scheduler is enabled.' : 'The shared scheduler is off.'}
            </p>
          )}
          {!running && !done && (
            <>
              <div className="gl-stack">
                <h4>Check which issues are eligible</h4>
                <p>
                  Open issues labeled <b>{config.label}</b> can enter the queue. Issues also labeled{' '}
                  <b>umbrella</b> become <Doc topic="planning">project plans</Doc>.{' '}
                  <Doc topic="workers">Workers</Doc> run code on this machine, post comments and open pull
                  requests. The merge queue waits for <b>@{config.operator}</b> to approve.
                </p>
                {!hasIntake(config) && (
                  <div className="gl-advice">
                    <IntakeOff />
                  </div>
                )}
                <div className="gl-row">
                  {config.resources.map((r) => (
                    <IssueList key={r.name} repository={r.name} intake={config.label} />
                  ))}
                </div>
              </div>
              <div className="gl-stack">
                <h4>What starts on this machine</h4>
                {Object.values(config.schedules).some(
                  (j) => j.enabled && config.workers[j.agent]?.role === 'Architect',
                ) && (
                  <p>
                    The Architect can publish plans, prioritize work and open follow-up issues. It runs on
                    schedule and when new evidence arrives or the queue becomes idle.
                  </p>
                )}
                <p>
                  {enabled.length
                    ? 'Scheduled agents in this project include ' + enabled.join(', ') + '.'
                    : 'No project schedules are enabled.'}{' '}
                  Staff and Worker runs can incur charges, including after you close this page.
                </p>
                {!!commands.length && (
                  <div className="gl-advice">
                    <b>Review merge commands before starting</b>
                    <p>
                      These commands run on approved code with the Hermes account’s file and network access.
                      A generator can publish rebuilt files directly to an unprotected destination.
                    </p>
                    {commands.map((r) => (
                      <details key={r.name} open={restore}>
                        <summary>{r.name} → {r.branch}</summary>
                        <pre>{JSON.stringify(r.merge, null, 2)}</pre>
                      </details>
                    ))}
                  </div>
                )}
                {!!harnesses.length && (
                  <p>
                    {cliNames} can run commands without asking, with the Hermes account’s{' '}
                    <HarnessGuide harness={harnesses.length === 1 ? harnesses[0] : null}>
                      {accessLabel}
                    </HarnessGuide>.
                    Start only with repositories you trust.
                  </p>
                )}
                {workers.some((w) => w.harness === 'ollama' && !w.ollama_shell) && (
                  <p>
                    Read-only <Doc topic="ollama">Ollama Workers</Doc> can analyze text and recent commits.
                    They cannot publish or merge changes.
                  </p>
                )}
                {scheduler ? (
                  <p>
                    Galère will use the existing <Doc topic="scheduler">shared scheduler</Doc>. Other projects
                    keep their current state.
                  </p>
                ) : (
                  <p>
                    Galère will enable one <Doc topic="scheduler">shared Hermes cron job</Doc> every minute.{' '}
                    {affected.length
                      ? 'Scheduling will also restart for ' + affected.map((x) => x.name).join(', ') + '.'
                      : 'Other paused projects stay paused.'}
                  </p>
                )}
                <p>
                  Galère checks the selected tools and GitHub, then prepares the{' '}
                  <Doc topic="staff">Staff profiles</Doc> that manage this workflow. If your provider needs a
                  key per profile, <Doc topic="profiles">check model access in Team</Doc>.
                </p>
              </div>
              <p>Keep this project paused to edit its team and schedules. Start it later from Overview.</p>
            </>
          )}
        </>
      )}
    </Sheet>
  )
}
