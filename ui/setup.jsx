import React, { useId, useLayoutEffect, useRef, useState } from 'react'
import {
  Button,
  Check,
  Doc,
  Help,
  Icon,
  ImportKey,
  Input,
  IntakeOff,
  hasIntake,
  IssueList,
  Link,
  Pairs,
  Panel,
  Problem,
  Sheet,
  Tag,
  VerifiedApps,
  label,
  useApp,
  useDismiss,
  validId,
} from './common'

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

const how = {
  hermes: ['Hermes', 'https://hermesagent.com/docs/'],
  gh: ['GitHub CLI', 'https://cli.github.com/'],
  git: ['Git', 'https://git-scm.com/downloads'],
  codex: ['Codex CLI', 'https://developers.openai.com/codex/cli/'],
}
export function Tools() {
  const { state, perform, write } = useApp()
  const [result, set] = useState()
  const [running, check] = useState(false)
  const missing = Object.entries(state.prerequisites)
    .filter(([, ok]) => !ok)
    .map(([name]) => name)
  return (
    <Panel
      name="Gateway tools"
      sub={
        <>
          The <Doc topic="gateway">gateway</Doc> is where Hermes runs. These checks use its system account.
          You can connect a repository before finishing them.
        </>
      }
    >
      <div className="gl-line">
        <div className="gl-stack">
          <div className="gl-row">
            {Object.entries(state.prerequisites).map(([name, ok]) => (
              <Tag key={name} tone={ok ? 'good' : 'amber'}>
                {name} {ok ? 'found' : 'missing'}
              </Tag>
            ))}
          </div>
          {missing.length > 0 ? (
            <p>
              Install{' '}
              {missing.map((name) => (
                <React.Fragment key={name}>
                  <Link url={how[name]?.[1]}>{how[name]?.[0] || name}</Link>{' '}
                </React.Fragment>
              ))}
              on the gateway, check its PATH and refresh this page.
            </p>
          ) : (
            <p>
              Check Codex sign-in and <Doc topic="codex">permissions for unattended work</Doc> without calling
              a model.
            </p>
          )}
          {result && (
            <div className="gl-stack" role="status">
              {result.error ? (
                <p>
                  {result.error} <Doc topic="codex">Check Codex settings</Doc>
                </p>
              ) : (
                <>
                  <p>Codex access checked{result.model ? ' · ' + result.model : ''}</p>
                  {result.approval !== 'never' && (
                    <p className="gl-advice">
                      {result.approval
                        ? 'Codex may ask for approval.'
                        : 'Codex did not report an approval policy.'}{' '}
                      An interactive request stops the Worker. Review{' '}
                      <Doc topic="codex">unattended access</Doc> before starting.
                    </p>
                  )}
                </>
              )}
            </div>
          )}
        </div>
        <Button
          icon="check"
          disabled={!!missing.length}
          onClick={() =>
            perform(async () => {
              check(true)
              set()
              try {
                set(await write('check_tools'))
              } catch (e) {
                set({ error: e.message })
              } finally {
                check(false)
              }
            })
          }
        >
          {running ? 'Checking…' : 'Check Codex'}
        </Button>
      </div>
      <div className="gl-line">
        <div className="gl-stack">
          <p>
            <Doc topic="staff">Staff</Doc> are Hermes profiles that manage tasks and schedules. Check that you
            can chat in Hermes.
          </p>
          <p>
            <Doc topic="workers">Workers</Doc> are Codex agents that write and review code. Run{' '}
            <code>codex login</code> as the system user that runs Hermes.
          </p>
          <Help title="Which accounts and permissions do I need?">
            <p>
              Codex needs to edit its local copies of the code, run tests and reach GitHub without interactive
              approval. Check <Doc topic="tools">gateway tools and permissions</Doc> before starting.
            </p>
            <p>
              A <Doc topic="app">GitHub App</Doc> lets agents publish as a bot. Galère supplies access to{' '}
              <code>gh</code> for each run. You can skip <code>gh auth login</code>. Use your own GitHub
              account to approve changes.
            </p>
            <p>
              <Doc topic="accounts">Compare accounts</Doc> ·{' '}
              <Doc topic="troubleshooting">Troubleshoot setup</Doc>
            </p>
          </Help>
        </div>
      </div>
    </Panel>
  )
}

export function Welcome() {
  const { open, state } = useApp()
  return (
    <div className="gl-welcome">
      <div>
        <span className="gl-eyebrow">Get started</span>
        <h1>Connect your first repository</h1>
        <p>
          Choose which GitHub issues to hand to coding agents. Galère tracks development and review, then
          waits for your approval before merging.
        </p>
        <div className="gl-row">
          <Button tone="primary" icon="plus" onClick={() => open('wizard')}>
            Connect a project
          </Button>
          <Button onClick={() => open('wizard', { restore: true })}>Restore backup</Button>
          <Doc topic="setup" standalone>
            Setup guide
          </Doc>
        </div>
      </div>
      {state.staff && (
        <Problem>
          You’re viewing Galère from a Staff profile. Switch to the default Hermes profile to import a new App
          key.
        </Problem>
      )}
      <section className="gl-steps" aria-label="What happens next">
        {[
          [
            'Choose a repository',
            <>
              Use a trusted project. Pick the branch and the <Doc topic="intake">intake label</Doc> that sends
              issues to Galère.
            </>,
          ],
          [
            'Give agents a bot identity',
            <>
              Use an existing <Doc topic="app">GitHub App</Doc> or register one with a prefilled form. You’ll
              need access to its settings.
            </>,
          ],
          [
            'Decide when to start',
            <>
              Projects start paused. Review the team and schedule before{' '}
              <Doc topic="start">starting automation</Doc> that can use model credits.
            </>,
          ],
        ].map(([name, note], i) => (
          <div className="gl-stack" key={name}>
            <span className="gl-step-num" aria-hidden="true">
              {i + 1}
            </span>
            <h3>{name}</h3>
            <p>{note}</p>
          </div>
        ))}
      </section>
      <Tools />
    </div>
  )
}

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
    ...(restore ? {} : { issues: 'write', pull_requests: 'write' }),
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
            : 'lets Workers read code, push changes and merge approved work.'}
        </li>
        {!backup && (
          <>
            <li>
              <b>Issues</b> lets the GitHub Manager track issues and lets Workers post updates.
            </li>
            <li>
              <b>Pull requests</b> lets Workers open changes and publish reviews.
            </li>
          </>
        )}
      </ul>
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
        <code>hermes galere-import-key</code> in the default profile, then verify access here.
      </p>
    </Help>
  )
}
export function Registration({ owner, org, change, existing, choose, restore, children }) {
  const settings = appSettings(owner, org)
  return (
    <>
      <p>
        A <Doc topic="app">GitHub App</Doc> lets the agents publish as a bot. You approve changes from your
        own account.{' '}
        {restore ? 'This App needs access to the backup repository.' : 'One App can serve the entire team.'}
      </p>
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
            : 'Register under ' +
              owner +
              ', the repository owner. A private App works only on its owner’s repositories.'
        }
        options={[
          ['self', 'My personal account'],
          ['org', 'Organization · ' + owner],
        ]}
      />
      {existing ? (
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
      )}
      {children}
    </>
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
const stepLabels = ['Repository', 'GitHub App', 'Access', 'Review']
const fieldFor = {
  'backup.name': 'repo',
  'backup.backup': 'backup',
  'repositories.0.name': 'repo',
  'repositories.0.branch': 'branch',
  'apps.default.id': 'app',
  'apps.default.slug': 'slug',
  'apps.default.installation': 'install',
}
export function Wizard({ restore = false }) {
  const { state, write, perform, pending, open, close, select, focusInvalid } = useApp()
  const formId = useId()
  const [values, set] = useState(initial)
  const [step, advance] = useState(0)
  const [existing, choose] = useState(restore || !!state.project)
  const [organization, selectOrg] = useState()
  const [imported, remember] = useState([])
  const [manual, enter] = useState(false)
  const [errors, mark] = useState({})
  const [failure, explain] = useState('')
  const [app, identify] = useState()
  const [checks, record] = useState()
  const [phase, setPhase] = useState('')
  const heading = useRef()
  const name = repoName(values.repo)
  const owner = name.split('/')[0]
  const operator = values.operator.trim().replace(/^@/, '')
  const org = organization ?? (!restore && !!operator && owner.toLowerCase() !== operator.toLowerCase())
  const id = values.app.trim()
  const settings = appSettings(owner, org)
  const dismiss = useDismiss(
    JSON.stringify(values) !== JSON.stringify(initial),
    close,
    'This discards the project details. Any key already imported stays in Hermes. Cancel to continue setup.',
  )
  const focusStep = () => {
    heading.current?.closest('.gl-sheet-body')?.scrollTo(0, 0)
    heading.current?.focus({ preventScroll: true })
  }
  useLayoutEffect(focusStep, [step])
  useLayoutEffect(() => {
    if (failure) focusStep()
  }, [failure])
  const input = (key, label, note, placeholder, extra = {}) => (
    <Input
      {...{ label, note, placeholder }}
      {...extra}
      value={values[key]}
      error={errors[key]}
      autoCapitalize="none"
      spellCheck={false}
      onChange={(v) => {
        if (key === 'repo') selectOrg(undefined)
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
          repositories: [{ name, branch: values.branch.trim() }],
          label: values.label.trim(),
          apps: { default: app },
        }
  const jump = (n) => {
    mark({})
    explain('')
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
        if (values.name.trim().length > 100 || (!values.name.trim() && name.split('/')[1]?.length > 100))
          problems.name = 'Enter a project name of up to 100 characters.'
      }
    }
    if (step === 1 && !validId(id))
      problems.app =
        'Use the positive number next to App ID on the GitHub App’s General page. Client IDs contain letters.'
    if (step === 2 && manual) {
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
    const fields = Object.entries(e.fields || {})
      .map(([field, msg]) => [fieldFor[field] || field, msg])
      .filter(([k]) => Object.hasOwn(initial, k))
    if (fields.length) {
      const first = fields[0][0]
      advance(first === 'app' ? 1 : ['install', 'slug'].includes(first) ? 2 : 0)
      mark(Object.fromEntries(fields))
      focusInvalid()
    } else {
      explain(e.message)
    }
    return true
  }
  const verify = (skip = false) => {
    if (skip && !validate()) return
    explain('')
    perform(async () => {
      setPhase('Looking up the App…')
      const details = manual
        ? { id: Number(id), slug: appSlug(values.slug), installation: Number(installId(values.install)) }
        : await write('discover_app', { app_id: Number(id), repository: name })
      identify(details)
      if (!manual) set({ ...values, slug: details.slug, install: String(details.installation) })
      setPhase('Checking access…')
      record(restore || skip ? null : await write('verify', { config: config(details), check_label: true }))
      setPhase('')
      jump(3)
    }, failed)
  }
  const next = () => {
    if (pending || !validate()) return
    if (step < 2) jump(step + 1)
    else if (step === 2) verify()
    else
      perform(async () => {
        explain('')
        setPhase(restore ? 'Restoring…' : 'Creating project…')
        const project = await write(restore ? 'restore' : 'create', { config: config(app) })
        select(project)
        open('activation', { project, created: true, restore })
      }, failed)
  }
  const titles = [
    restore ? 'Find your configuration backup' : 'Where should Galère work?',
    'Give agents a GitHub identity',
    'Grant repository access',
    restore ? 'Restore a paused copy' : 'Check your project',
  ]
  const actions = [
    'Continue to GitHub App',
    'Continue to access',
    restore ? 'Find installation' : 'Verify access',
    restore ? 'Restore project' : 'Create project',
  ]
  const known = Object.values(state.project?.config.apps || {})
  return (
    <Sheet
      name={restore ? 'Restore from GitHub' : 'Connect a project'}
      close={dismiss}
      wide
      footer={
        <>
          <Button onClick={() => (step === 0 ? dismiss() : jump(step - 1))}>
            {step === 0 ? 'Cancel' : 'Back'}
          </Button>
          <Button tone="primary" icon={step < 2 ? 'arrow' : 'check'} type="submit" form={formId}>
            {phase || actions[step]}
          </Button>
        </>
      }
    >
      <ol className="gl-setup-progress" aria-label="Setup progress">
        {stepLabels.map((s, i) => (
          <li key={s} aria-current={i === step ? 'step' : undefined} className={i <= step ? 'done' : ''}>
            <span>{i < step ? <Icon size={13} name="check" /> : i + 1}</span> <span>{s}</span>
          </li>
        ))}
      </ol>
      <form
        noValidate
        id={formId}
        onSubmit={(e) => {
          e.preventDefault()
          next()
        }}
      >
        <fieldset className={'gl-fields' + (step === 1 ? ' gl-registration' : '')} disabled={pending}>
          <h3 ref={heading} tabIndex={-1} className="gl-step-title">
            {titles[step]}
          </h3>
          <Problem>{failure}</Problem>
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
                  : 'Paste a GitHub URL or enter owner/repository. You can add other repositories later.',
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
                      Galère checks all open issues with this label. Outside issues also need your
                      authorization in a comment by default. <Doc topic="intake">Intake rules</Doc>{' '}
                      {validRepo(name) && <Link url={github + name + '/labels'}>Find or create a label</Link>}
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
              <div className="gl-callout">
                The project stays paused until you start it. Use a trusted repository.{' '}
                <Doc topic="workers">Workers</Doc> use Codex to run its code on the gateway.
              </div>
            </>
          )}
          {step === 1 && (
            <Registration {...{ owner, org, existing, choose, restore }} change={selectOrg}>
              {existing && known.length > 0 && (
                <div className="gl-stack">
                  <p>
                    Reuse an App from {state.project.config.name} if it also has access to {name}.
                  </p>
                  <div className="gl-row">
                    {known.map((item, i) => (
                      <Button
                        key={i}
                        tone="small"
                        onClick={() => {
                          mark({})
                          set({ ...values, app: String(item.id) })
                        }}
                      >
                        Use {item.slug} · {item.id}
                      </Button>
                    ))}
                  </div>
                </div>
              )}
              {input(
                'app',
                'App ID',
                <>
                  Copy the numeric <Doc topic="app">App ID</Doc> from General. Client ID and Installation ID
                  are different.
                </>,
                '123456',
                { inputMode: 'numeric' },
              )}
            </Registration>
          )}
          {step === 2 && (
            <>
              <div className="gl-stack">
                <h4>1. Install the App on {name}</h4>
                <p>
                  In <Link url={settings}>GitHub Apps</Link> choose <b>Edit → Install App</b>, then{' '}
                  <b>Install</b> beside <b>{owner}</b>. Choose <b>Only select repositories</b>, add{' '}
                  <b>{name}</b> and confirm. For an existing installation, use <b>Configure</b> to check
                  access. <Doc topic="grant">Repository access guide</Doc>
                </p>
              </div>
              <div className="gl-stack">
                <h4>2. Import the private key for App {id}</h4>
                <p>
                  This lets Hermes request short-lived GitHub access for the bot.{' '}
                  {imported.includes(id)
                    ? 'Your key is ready to check.'
                    : 'If you already imported this key, skip to the next step.'}
                </p>
                {!imported.includes(id) && <KeyGuide settings={settings} />}
                <ImportKey
                  appId={id}
                  imported={imported.includes(id)}
                  onSaved={() => {
                    remember([...new Set([...imported, id])])
                    explain('')
                    record()
                  }}
                />
                <KeyNote />
              </div>
              <div className="gl-stack">
                <h4>3. {restore ? 'Find the installation' : 'Verify the connection'}</h4>
                <p>
                  {restore ? (
                    'Galère will look up the App and its installation. It will download the backup only after you confirm.'
                  ) : (
                    <>
                      Galère <Doc topic="verify">checks access</Doc> to the repository, branch, operator and
                      label. This won’t change GitHub or start any jobs.
                    </>
                  )}
                </p>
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
                    {!restore && (
                      <div>
                        <Button onClick={() => verify(true)}>Review without checking access</Button>
                      </div>
                    )}
                  </>
                )}
              </div>
            </>
          )}
          {step === 3 && (
            <>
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
              {restore ? (
                <>
                  <p>
                    Galère will fetch the backup and load its saved settings into a new local project. Import
                    any other required App keys under Settings → GitHub access.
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
              ) : (
                <>
                  {checks ? (
                    <VerifiedApps checks={checks} />
                  ) : (
                    <p>Access hasn’t been checked. Galère will check again before starting.</p>
                  )}
                  <p>
                    The <Doc topic="manager">GitHub Manager</Doc> checks for issues every 10 minutes by
                    default. It creates a <Doc topic="cards">card</Doc> to track each task. A Developer and a
                    Reviewer handle the work. The Merger waits for{' '}
                    <Doc topic="approval">your approval on GitHub</Doc>.
                  </p>
                </>
              )}
              <div className="gl-callout">
                This creates a paused project. You can review or change its settings before starting
                automation.
              </div>
            </>
          )}
        </fieldset>
      </form>
    </Sheet>
  )
}

export function Activation({ project, created = false, restore = false }) {
  const { state, perform, write, read, close, go, announce, refresh } = useApp()
  const [phase, set] = useState('')
  const [limits, warn] = useState([])
  const [failure, explain] = useState('')
  const [destination, setDestination] = useState('')
  const current = state.project?.id === project ? state.project : null
  const config = current?.config
  const scheduler = !!state.cron.enabled
  const affected = state.projects.filter((p) => p.id !== project && !p.paused)
  const enabled = Object.values(config?.schedules || {})
    .filter((x) => x.enabled)
    .map((x) => label(x.agent))
  const activate = () =>
    perform(async () => {
      let action = 'Checking gateway tools'
      let target = 'Installation'
      explain('')
      try {
        set(action)
        await write('check_tools')
        set((action = 'Checking GitHub access'))
        target = 'GitHub access'
        const warnings = (await write('verify', { project, check_label: true })).filter(
          (x) => x.warning || ['missing', 'unknown'].includes(x.label_status),
        )
        if (warnings.length && JSON.stringify(warnings) !== JSON.stringify(limits)) {
          warn(warnings)
          return
        }
        target = 'Team'
        for (const role of ['GitHubManager', 'ProjectManager', 'Technician', 'RepairService']) {
          set((action = 'Preparing ' + label(role)))
          await write('profile', { project, role })
        }
        set((action = 'Checking project settings'))
        const latest = await read('overview', { project })
        if (
          !latest.project.paused ||
          latest.project.revision !== current.revision ||
          latest.hermes_paused ||
          !!latest.cron.enabled !== scheduler ||
          (!scheduler &&
            latest.projects.filter((p) => !p.paused).some((x) => !affected.some((p) => p.id === x.id)))
        ) {
          target = ''
          throw new Error(
            'Settings changed during setup. Review the current project and scheduler before starting.',
          )
        }
        if (!scheduler) {
          set((action = 'Enabling the shared scheduler'))
          target = 'Installation'
          await write('scheduler', { enabled: true, minutes: 1 })
        }
        target = ''
        set((action = 'Starting the project'))
        await write('resume', { project })
        close()
        announce({ text: config.name + ' started · follow the first run in Activity' })
      } catch (e) {
        explain(action + ' failed. ' + e.message)
        setDestination(target)
        await refresh()
      } finally {
        set('')
      }
    })
  return (
    <Sheet
      name="Start automation"
      close={close}
      footer={
        <>
          <Button onClick={close}>{current?.paused ? 'Keep paused' : 'Close'}</Button>
          {!!current?.paused ? (
            <Button tone="primary" icon="play" disabled={state.hermes_paused} onClick={activate}>
              {phase
                ? phase + '…'
                : limits.length
                  ? 'Start with warnings'
                  : scheduler
                    ? 'Start project'
                    : 'Enable scheduler and start'}
            </Button>
          ) : null}
        </>
      }
    >
      {!config ? (
        <p role="status">Opening the saved project…</p>
      ) : (
        <>
          <div className="gl-row">
            <h3>{config.name}</h3>
            <Tag tone={current.paused ? 'amber' : 'good'}>{current.paused ? 'Paused' : 'Running'}</Tag>
            {created && <span>{restore ? 'Backup restored' : 'Project created'}</span>}
          </div>
          {state.hermes_paused && (
            <Problem>
              Hermes is paused for this installation. Resume Hermes before starting the project.
            </Problem>
          )}
          {failure && (
            <Problem>
              {failure}
              {destination === 'Installation' && (
                <p>
                  <Doc topic="troubleshooting">Troubleshoot startup</Doc>
                </p>
              )}
              {destination && (
                <div>
                  <Button onClick={() => go(destination === 'Team' ? 'Team' : 'Settings', destination)}>
                    Review {destination}
                  </Button>
                </div>
              )}
            </Problem>
          )}
          {phase && <div role="status">{phase}…</div>}
          {!!limits.length && !phase && (
            <div className="gl-stack" role="alert">
              <h3>Check GitHub before starting</h3>
              <VerifiedApps checks={limits} />
              <p>
                Fix this in GitHub or continue if these limits are intentional. Starting always rechecks
                access.
              </p>
            </div>
          )}
          <div className="gl-stack">
            <h4>Check which issues are eligible</h4>
            <p>
              Open issues labeled <b>{config.label}</b> can enter the queue.{' '}
              <Doc topic="workers">Workers</Doc> run code on this machine, post comments and open pull
              requests. The Merger waits for <b>@{config.operator}</b> to approve.
            </p>
            {!hasIntake(config) && (
              <div className="gl-advice">
                <IntakeOff />
              </div>
            )}
            <div className="gl-row">
              {config.repositories.map((r) => (
                <IssueList key={r.name} repository={r.name} intake={config.label} />
              ))}
            </div>
          </div>
          <div className="gl-stack">
            <h4>What starts on this machine</h4>
            <p>
              {enabled.length
                ? 'Scheduled agents in this project include ' + enabled.join(', ') + '.'
                : 'No project schedules are enabled.'}{' '}
              Staff and Worker runs can incur charges, including after you close this page.
            </p>
            <p>
              Check <Doc topic="codex">Codex permissions</Doc> for unattended work. A request for interactive
              approval stops the Worker.
            </p>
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
              Galère checks Codex and GitHub, then prepares the <Doc topic="staff">Staff profiles</Doc> that
              manage this workflow. If your provider needs a key per profile,{' '}
              <Doc topic="profiles">check model access in Team</Doc>.
            </p>
          </div>
          <p>Keep this project paused to edit its team and schedules. Start it later from Overview.</p>
        </>
      )}
    </Sheet>
  )
}
