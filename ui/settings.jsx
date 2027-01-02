import React, { useEffect, useRef, useState, useSyncExternalStore } from 'react'
import { ToggleRow } from '@hermes/plugin-sdk'
import {
  Button,
  Doc,
  Check,
  Empty,
  Heading,
  Help,
  ImportKey,
  Input,
  Link,
  Pairs,
  Panel,
  Problem,
  EditSheet,
  Tag,
  LogLink,
  copy,
  format,
  id,
  label,
  title,
  Tabs,
  useApp,
  useDirty,
  useQuery,
  validId,
} from './common'
import { projectOptions } from './lists'
import { Cron, Team, validName } from './configuration'
import { useDocument, SaveBar } from './document-draft'
import { YamlEditor } from './yaml-editor'
import { InstallationInstructions } from './instruction-preview'
import { Updates } from './updates'
import { Prerequisites, ProjectChecks, projectReady } from './prerequisites'
import {
  AccessGuide,
  KeyGuide,
  KeyNote,
  Registration,
  appSlug,
  installId,
  repoName,
  validRepo,
  validSlug,
} from './setup'

const tabs = ['General', 'GitHub access', 'Backup', 'project.yaml']
const scopes = {
  General: 'Project resources, operator and issue selection for this project.',
  'GitHub access':
    'Choose the bot that acts for each repository. Private keys are shared by App ID on this installation.',
  Backup: 'Sync this project’s settings and Worker notes with a dedicated GitHub repository.',
  Services: 'Manage the Technician and Repair Service for all projects.',
  System: 'Shared by all projects on this Hermes installation.',
  GitHub: 'Manage GitHub Apps and assign them to Staff profiles.',
  Repairs: 'Local reports from the Repair Service across all projects.',
  'Developer settings': 'Applies immediately to all Galère projects in this browser.',
}
const numeric = (value) => (validId(String(value)) ? Number(value) : value)
const same = (a, b) => JSON.stringify(a) === JSON.stringify(b)

const globalTabs = ['System', 'Services', 'GitHub', 'Repairs', 'Updates', 'Developer settings']

export function Settings() {
  const { state, selection, destination, guard, defaultProfile } = useApp()
  const [section, show] = useState(
    destination?.repair ? 'Repairs' : destination?.instruction ? 'Services' : globalTabs.includes(destination) ? destination : 'System',
  )
  const scope =
    section === 'Repairs' && !defaultProfile
      ? 'Open the default Hermes profile to manage repairs.'
      : section === 'Repairs' && !state.service_apps.RepairService
        ? 'Assign the Repair Service App in Settings → GitHub before enabling publication.'
        : scopes[section]
  return (
    <Tabs
      items={globalTabs}
      selected={section}
      label="Settings"
      choose={(tab) => guard(() => show(tab))}
    >
      {section !== 'Updates' && <Heading name={section} note={scope + ' Galère ' + state.version} />}
      {section === 'System' && (
        <>
          <Scheduler />
          <Prerequisites />
          <Limits />
        </>
      )}
      {section === 'Services' && (
        <>
          <Team installation />
          {defaultProfile && <InstallationInstructions destination={destination?.instruction} />}
        </>
      )}
      {section === 'GitHub' && <GitHubSettings />}
      {section === 'Repairs' && (
        <>
          <RepairAccess />
          <Repairs />
        </>
      )}
      {section === 'Developer settings' && <DeveloperSettings selection={selection} />}
      {section === 'Updates' && <Updates />}
    </Tabs>
  )
}

export function DeveloperSettings({ selection, native = false }) {
  const enabled = useSyncExternalStore(selection.subscribe, selection.get)
  const label = 'Allow text selection'
  const hint = 'Drag across text, including button labels and messages. Press Ctrl+C or ⌘C to copy.'
  if (native)
    return (
      <section data-selectable-text={enabled || undefined}>
        <h3>Developer settings</h3>
        <ToggleRow
          label={label}
          description={hint + ' ' + scopes['Developer settings']}
          checked={enabled}
          onChange={selection.set}
        />
      </section>
    )
  return (
    <Panel name="Developer settings">
      <div className="gl-pad gl-stack">
        <Check checked={enabled} onChange={selection.set}>
          {label}
        </Check>
        <p>
          {hint} <Doc topic="developer">Text selection settings</Doc>
        </p>
        <p>
          With a form open, press Ctrl+K or ⌘K and search for “text selection” to switch without losing your
          draft.
        </p>
      </div>
    </Panel>
  )
}

function normalize(cfg) {
  const next = copy(cfg)
  next.name = next.name.trim()
  next.operator = next.operator.trim().replace(/^@/, '')
  next.label = next.label.trim()
  for (const repo of [...next.resources, ...(next.backup ? [next.backup] : [])]) {
    repo.name = repoName(repo.name)
    repo.branch = repo.branch.trim()
  }
  if (next.backup) next.backup.backup = next.backup.backup.trim()
  for (const app of Object.values(next.apps)) {
    app.slug = appSlug(app.slug)
    app.id = numeric(String(app.id).trim())
    app.installation = numeric(installId(String(app.installation)))
  }
  return next
}

export function ProjectPage() {
  const { project, act, ask, perform, write, select, pending, focusInvalid, open, destination } = useApp()
  const [section, show] = useState(
    tabs.includes(destination) && destination !== 'project.yaml' ? destination : 'General',
  )
  const [verified, check] = useState()
  const [errors, mark] = useState({})
  const [issue, explain] = useState('')
  const [working, status] = useState('')
  useEffect(() => check(), [project.id, project.revision])
  const clear = () => {
    check()
    mark({})
    explain('')
  }
  const error = (e) => {
    if (e.checks) {
      check(e.checks)
      show('GitHub access')
    } else if (e.fields) {
      const k = Object.keys(e.fields)[0] || ''
      show(k.startsWith('apps.') ? 'GitHub access' : k.startsWith('backup') ? 'Backup' : 'General')
      mark(e.fields)
    }
    explain(e.message)
    focusInvalid()
    return true
  }
  const editor = useDocument({
    file: 'project',
    view: section,
    show: (next) => show(next || 'General'),
    start: (config) => config,
    prepare: (config) => ({ config: normalize(config) }),
    clear,
    failure: error,
    afterSave: clear,
  })
  useEffect(() => {
    if (destination === 'project.yaml') editor.changeView(destination, true)
  }, [])
  const cfg = editor.form
  const scratch = useQuery(
    section === 'General' && cfg.project_scratch_directory ? 'check_scratch' : null,
    { project_scratch_directory: cfg.project_scratch_directory },
    0,
    350,
  )
  const patch = (changes) => editor.update({ ...cfg, ...changes })
  const verify = () => {
    const config = normalize(cfg)
    perform(async () => {
      status('Verifying…')
      clear()
      try {
        check(await write('verify', { project: project.id, config }))
      } finally {
        status('')
      }
    }, error)
  }
  const model = {
    cfg,
    patch,
    errors: { ...errors, project_scratch_directory: scratch?.error || errors.project_scratch_directory },
    dirty: editor.dirty,
    check,
    verify,
    verified,
    working,
  }
  return (
    <div className="gl-designer" {...editor.bind}>
      <Tabs
        label="Project"
        items={tabs}
        selected={section}
        choose={(next) => editor.changeView(next, next === 'project.yaml')}
      >
        {editor.raw ? (
          <YamlEditor editor={editor} />
        ) : (
          <>
            <Heading name={section} note={scopes[section]}>
              {section === 'General' && (
                <>
                  <Button icon="plus" onClick={() => open('wizard')}>
                    Connect a project
                  </Button>
                  <Button onClick={() => open('wizard', { restore: true })}>Restore backup</Button>
                </>
              )}
            </Heading>
            {issue && (
              <div tabIndex={-1} className="gl-form-error">
                <Problem>{issue}</Problem>
              </div>
            )}
            {section === 'General' && <Project {...model} />}
            {section === 'GitHub access' && <GitHub {...model} />}
            {section === 'Backup' && <Backup {...model} />}
            {verified && !projectReady(verified, normalize(cfg)) && (
              <Problem>Fix project prerequisites in GitHub access and verify again before saving.</Problem>
            )}
            {section === 'General' && (
              <div className="gl-row">
                <small>Project Git · {id(editor.revision)} · Worker memory is saved separately.</small>
                <span className="gl-spacer" />
                <Button
                  tone="dangerText"
                  disabled={pending || editor.dirty}
                  onClick={() =>
                    ask(
                      'Remove project',
                      'Stop work on ' +
                        project.config.name +
                        ' and remove its cards, checkouts, local settings, Worker notes and project Staff profiles. Verify your backup first. Remote repositories, shared Staff and imported keys stay in place.',
                      () => act('remove', {}, () => select('')),
                    )
                  }
                >
                  Remove project
                </Button>
              </div>
            )}
          </>
        )}
      </Tabs>
      <SaveBar
        editor={editor}
        disabled={!!scratch?.error || !!(verified && !projectReady(verified, normalize(cfg)))}
      />
    </div>
  )
}

function Project({ cfg, patch, errors }) {
  const bind = (k) => ({ value: cfg[k], onChange: (v) => patch({ [k]: v }), error: errors[k] })
  const aliases = Object.keys(cfg.apps)
  return (
    <>
      <Panel name="Project and intake">
        <div className="gl-pad">
          <div className="gl-form">
            <Input label="Project name" note="Shown in Projects and on cards." {...bind('name')} />
            <Input
              label="Operator account"
              note={
                <>
                  The <Doc topic="operator">GitHub account</Doc> that can approve work.
                </>
              }
              {...bind('operator')}
            />
            <Input
              label="Intake label"
              note={
                <>
                  Must exist in every project repository. Selects{' '}
                  <Doc topic="intake">eligible open issues</Doc>. Also create the separate{' '}
                  <Doc topic="planning">umbrella label</Doc> for project plans.
                </>
              }
              {...bind('label')}
            />
          </div>
          <div className="gl-form">
            <Input
              label="Worker slots"
              note={
                <>
                  Each <Doc topic="slots">slot</Doc> lets one Worker run at a time in this project. Choose
                  1–128. Staff run separately.
                </>
              }
              {...bind('slots')}
              type="number"
              min={1}
              max={128}
            />
            <Input
              label="Project priority"
              note="Choose 1–9999. With priorities of 9 and 1, two eligible projects have a 90% and 10% chance of the next card start."
              {...bind('priority')}
              value={cfg.priority ?? 1}
              type="number"
              min={1}
              max={9999}
            />
            <Input
              label="Outside contributions"
              {...bind('external_issues')}
              note="For labeled issues from people other than the operator or the configured bots."
              options={[
                ['authorize', 'Require an operator comment authorizing work'],
                ['allow', 'Accept all labeled issues'],
              ]}
            />
          </div>
          {cfg.external_issues === 'allow' && (
            <div className="gl-callout">
              Anyone who can get an issue labeled can submit tasks. Workers can run code on the gateway. Use
              this only with trusted contributors.
            </div>
          )}
          <div className="gl-form">
            <Input
              label="Card prefix"
              {...bind('card_prefix')}
              maxLength={8}
              note="Up to 8 letters or digits. Leave blank for the first 4 letters or digits of the project name. Existing names stay unchanged."
            />
            <Input
              label="GitHub card names"
              {...bind('github_card_name')}
              options={[
                ['issue', 'Issue number'],
                ['repository-issue', 'Repository and issue number'],
              ]}
              note="Galère adds the prefix and a dash. Duplicate names get _1, _2 and so on."
            />
          </div>
          <Check
            checked={!!cfg.ignore_failed_ci}
            onChange={(ignore_failed_ci) => patch({ ignore_failed_ci })}
          >
            Ignore failed CI by default when merging
          </Check>
          <p>Each card can override this setting. The queue still waits for pending checks and respects branch protection.</p>
          <Check
            checked={!!cfg.mergeability_analysis}
            onChange={(mergeability_analysis) => patch({ mergeability_analysis })}
          >
            Analyze recurring merge conflicts
          </Check>
          <p>
            The GitHub Manager can open an unlabeled issue in the affected repository when repeated
            returns to the Developer suggest a change to file layout or generation.
          </p>
          <Input
            label="Project scratch directory"
            {...bind('project_scratch_directory')}
            note="Local root for all card scratch directories. Use an existing, writable absolute directory on the gateway without symbolic links. Loss of access pauses the project. Leave blank for Hermes storage. Applies when cards first start or restart. Saved in project Git."
          />
          <Input
            label="Project instructions"
            rows={4}
            maxLength={32000}
            {...bind('instructions')}
            note={
              <>
                Add shared guidance to <Doc topic="model">Worker prompts</Doc>, such as a test command. Keep
                task details in the linked source and credentials out of Git.
              </>
            }
          />
        </div>
      </Panel>
      <Panel
        name="Project resources"
        sub={
          <>
            The <Doc topic="manager">GitHub Manager</Doc> checks each remote repository. Choose a destination branch
            and a <Doc topic="repositories">default bot</Doc> for each.
          </>
        }
      >
        {cfg.resources.map((repo, i) => {
          const change = (key, value) =>
            patch({ resources: cfg.resources.map((r, j) => (i === j ? { ...repo, [key]: value } : r)) })
          const field = (key) => ({
            value: repo[key],
            onChange: (v) => change(key, v),
            error: errors['resources.' + i + '.' + key],
          })
          const assignment = repo.identities || {}
          const suffix = cfg.resources.length === 1 ? '' : ' ' + (i + 1)
          return (
            <div key={i} className="gl-pad gl-rule">
              <div className="gl-form">
                <Input
                  label={'GitHub repository' + suffix}
                  placeholder="octocat/widgets"
                  note="GitHub URL or owner/repo"
                  {...field('name')}
                />
                <Input
                  label={'Destination branch' + suffix}
                  note="Existing branch for delivery"
                  {...field('branch')}
                />
                <Input
                  label={'Default App' + suffix}
                  note="Manage bots in GitHub access"
                  options={aliases}
                  {...field('app')}
                />
              </div>
              <div className="gl-row">
                {validRepo(repoName(repo.name)) && (
                  <Link url={'https://github.com/' + repoName(repo.name) + '/labels'}>
                    Check project labels
                  </Link>
                )}
                <span className="gl-spacer" />
                {cfg.resources.length > 1 && (
                  <Button
                    tone="dangerText small"
                    aria-label={'Remove repository ' + (i + 1)}
                    onClick={() => patch({ resources: cfg.resources.filter((_, k) => k !== i) })}
                  >
                    Remove repository
                  </Button>
                )}
              </div>
              {(aliases.length > 1 || !!Object.keys(assignment).length) && (
                <Help title={'Assign Apps by agent · ' + Object.keys(assignment).length + ' overrides'}>
                  <p>
                    These choices take precedence over the Worker’s App and the repository default. Each
                    selected App needs access to this repository.
                  </p>
                  <div className="gl-form">
                    {[...Object.keys(cfg.staff), ...Object.keys(cfg.workers), 'MergeQueue'].map((agent) => (
                      <Input
                        key={agent}
                        label={(agent === 'MergeQueue' ? 'Merge queue' : label(agent)) + ' identity' + suffix}
                        options={[['', 'Use ' + (cfg.workers[agent]?.app || repo.app)], ...aliases]}
                        value={assignment[agent] || ''}
                        onChange={(v) => {
                          const next = { ...assignment }
                          if (v) next[agent] = v
                          else delete next[agent]
                          change('identities', next)
                        }}
                      />
                    ))}
                  </div>
                </Help>
              )}
            </div>
          )
        })}
        <div className="gl-line">
          <Button
            icon="plus"
            disabled={cfg.resources.length >= 50}
            onClick={() =>
              patch({
                resources: [
                  ...cfg.resources,
                  { type: 'github_repository', name: '', branch: 'main', app: aliases[0], identities: {} },
                ],
              })
            }
          >
            Add GitHub repository
          </Button>
          <small>Verify access in GitHub access before starting new work.</small>
        </div>
      </Panel>
      <Panel
        name="Worker identities"
        sub="Choose a default GitHub App for a Worker across repositories. An assignment on a specific repository takes precedence."
      >
        <div className="gl-pad gl-form">
          {Object.entries(cfg.workers).map(([name, value]) => (
            <Input
              key={name}
              label={name + ' App'}
              options={[['', 'Repository default'], ...aliases]}
              value={value.app || ''}
              onChange={(v) => patch({ workers: { ...cfg.workers, [name]: { ...value, app: v || null } } })}
            />
          ))}
        </div>
      </Panel>
    </>
  )
}

function AddApp({ cfg, patch, close }) {
  const { focusInvalid } = useApp()
  const [alias, set] = useState('')
  const repos = [...cfg.resources, cfg.backup]
    .filter(Boolean)
    .map((r) => repoName(r.name))
    .filter(validRepo)
  const [target, pick] = useState('')
  const repo = target || repos[0]
  const owner = repo?.split('/')[0]
  const [org, selectOrg] = useState()
  const [existing, choose] = useState(true)
  const backupOnly =
    cfg.backup &&
    repo === repoName(cfg.backup.name) &&
    !cfg.resources.some((r) => repoName(r.name) === repo)
  const [id, enter] = useState('')
  const [error, warn] = useState({})
  const add = () => {
    const name = alias.trim()
    const issues = {}
    if (!validName(name))
      issues.name = 'Start with a letter. Use up to 48 letters, digits, hyphens or underscores.'
    else if (Object.hasOwn(cfg.apps, name))
      issues.name = 'Use a different name. This alias is already in use.'
    if (!validId(id.trim())) issues.id = 'Enter the number next to App ID on the General page.'
    if (Object.keys(issues).length) {
      warn(issues)
      focusInvalid()
      return
    }
    patch({ apps: { ...cfg.apps, [name]: { id: Number(id), slug: '', installation: '' } } })
    close(name, repo)
  }
  return (
    <EditSheet
      name="Add GitHub App"
      action="Add to draft"
      dirty={!!alias || !!id}
      close={close}
      save={add}
      wide
    >
      <p>
        Use another bot for a repository, a Worker or the backup. A new alias can also point to a different
        installation of the same App.
      </p>
      <Input
        label="App alias"
        note="Local name in project settings, for example review."
        value={alias}
        error={error.name}
        onChange={set}
      />
      {!!repo && (
        <>
          {repos.length > 1 && (
            <Input
              label="Repository for lookup"
              note="Sets the owner and permissions in the registration guide. Assign the App after adding it."
              options={repos}
              value={repo}
              onChange={(v) => {
                pick(v)
                selectOrg(undefined)
              }}
            />
          )}
          <Registration
            owner={owner}
            org={org ?? owner.toLowerCase() !== cfg.operator.trim().replace(/^@/, '').toLowerCase()}
            change={selectOrg}
            existing={existing}
            choose={choose}
            restore={backupOnly}
          />
        </>
      )}
      <Input
        label="App ID"
        note="In GitHub Apps choose Edit and copy the number next to App ID on the General page."
        inputMode="numeric"
        value={id}
        error={error.id}
        onChange={enter}
      />
      <p>
        Next, import a key if needed and find the installation. Assign the alias in General or Backup before
        verifying.
      </p>
    </EditSheet>
  )
}

function AppIdentity({ model, name, added, initialRepo }) {
  const { cfg, patch, errors, check } = model
  const { perform, write } = useApp()
  const ref = useRef()
  const app = cfg.apps[name]
  const choices = [
    ...new Set(
      [...cfg.resources, cfg.backup]
        .filter(Boolean)
        .map((r) => repoName(r.name))
        .filter(validRepo),
    ),
  ]
  const uses = cfg.resources.filter(
    (r) => r.app === name || Object.values(r.identities || {}).includes(name),
  )
  const backup = cfg.backup?.app === name
  const agents = Object.entries(cfg.workers)
    .filter(([, w]) => w.app === name)
    .map(([k]) => k)
  const used = !!uses.length || agents.length > 0 || backup
  const [repo, choose] = useState(
    initialRepo || uses[0]?.name || (backup ? cfg.backup.name : choices[0]) || '',
  )
  const [result, display] = useState('')
  const [issue, warn] = useState('')
  const [busy, lookup] = useState(false)
  const target = repoName(repo)
  const change = (values) => {
    warn('')
    display('')
    patch({ apps: { ...cfg.apps, [name]: { ...app, ...values } } })
  }
  useEffect(() => {
    if (added) {
      ref.current?.scrollIntoView({ block: 'center' })
      ref.current?.querySelector('input:not([type=file])')?.focus({ preventScroll: true })
    }
  }, [added])
  const discover = () => {
    if (!validId(String(app.id).trim()) || !validRepo(target)) {
      warn('Enter the numeric App ID and one repository this App can access.')
      return
    }
    perform(async () => {
      lookup(true)
      try {
        const details = await write('discover_app', { app_id: Number(app.id), repository: target })
        change(details)
        display(
          'Found ' + details.slug + ' on ' + target + '. Check the details below, then save any changes.',
        )
      } catch (e) {
        warn(e.message)
      } finally {
        lookup(false)
      }
    })
  }
  const input = (key, caption, note) => (
    <Input
      label={name + ' · ' + caption}
      note={note}
      value={app[key]}
      onChange={(v) => change({ [key]: key === 'slug' ? v : numeric(v) })}
      error={errors['apps.' + name + '.' + key]}
      inputMode={key === 'id' ? 'numeric' : 'text'}
    />
  )
  return (
    <section className="gl-pad gl-rule" ref={ref}>
      <div className="gl-row">
        <h3>{name}</h3>
        {used ? <Tag tone="good">Assigned</Tag> : <Tag>Unassigned</Tag>}
        {!used && Object.keys(cfg.apps).length > 1 && (
          <>
            <span className="gl-spacer" />
            <Button
              tone="dangerText small"
              onClick={() => {
                const apps = { ...cfg.apps }
                delete apps[name]
                patch({ apps })
              }}
            >
              Remove alias
            </Button>
          </>
        )}
      </div>
      <p>
        {used
          ? 'Used by ' +
            [...uses.map((r) => r.name), ...agents, ...(backup ? ['configuration backup'] : [])].join(', ') +
            '. To remove this alias, change its assignments first.'
          : 'Choose this alias in General or Backup. Removing an alias leaves the key in Hermes.'}
      </p>
      <div className="gl-form">
        {input('id', 'App ID', 'Number next to App ID in the App’s General settings.')}
        <ImportKey appId={app.id} onSaved={() => check()} />
      </div>
      <div className="gl-row gl-filters">
        <Input
          label={name + ' · Lookup repository'}
          value={repo}
          onChange={(v) => {
            choose(v)
            warn('')
            display('')
          }}
          note="Use owner/repository to find the two values below. This lookup value is temporary."
        />
        <Button onClick={discover}>{busy ? 'Looking up…' : 'Find installation'}</Button>
      </div>
      <Problem>{issue}</Problem>
      {result && <div role="status">{result}</div>}
      {(issue || result) && (
        <div>
          <LogLink action="discover_app">View lookup log</LogLink>
        </div>
      )}
      <div className="gl-form">
        {input('slug', 'App slug', 'Public App URL or name after github.com/apps/.')}
        {input(
          'installation',
          'Installation ID',
          'Use Install App → Configure. Paste the URL or its final number.',
        )}
      </div>
    </section>
  )
}

function GitHub(model) {
  const { cfg, patch, verify, verified, working } = model
  const [adding, add] = useState(false)
  const [latest, scroll] = useState({})
  return (
    <>
      <Panel
        name="GitHub Apps"
        sub={
          <>
            One <Doc topic="app">GitHub App</Doc> can serve the entire project. Import a key once per App.
            Imports take effect immediately across projects, even if you discard the draft.
          </>
        }
        action={
          <Button icon="plus" onClick={() => add(true)} disabled={Object.keys(cfg.apps).length >= 100}>
            Add App
          </Button>
        }
      >
        <div className="gl-pad">
          <Help title="How do I install an App or rotate a key?">
            <p>
              Register the App under the repository owner. From GitHub Apps choose Edit → Install App and
              select only the repositories you need. For organizations, use the organization’s Developer
              settings.
            </p>
            <AccessGuide />
            <KeyGuide />
            <p>
              To <Doc topic="rotation">rotate the key</Doc>, import the new file under the same ID. Verify all
              affected projects before deleting the old key on GitHub.
            </p>
          </Help>
          <KeyNote />
        </div>
        {Object.keys(cfg.apps).map((name) => (
          <AppIdentity
            key={name}
            name={name}
            model={model}
            added={name === latest.name}
            initialRepo={name === latest.name ? latest.repo : undefined}
          />
        ))}
      </Panel>
      <Panel
        name="Test repository access"
        sub="Checks Apps, branches, operator, intake and umbrella labels using this draft. Every required item must pass. Backup access is separate. No changes are published."
      >
        <div className="gl-pad">
          <div>
            <Button icon="check" onClick={verify}>
              {working === 'Verifying…' ? working : 'Verify access'}
            </Button>
          </div>
          {(verified || working === 'Verifying…') && (
            <ProjectChecks groups={verified} cfg={normalize(cfg)} busy={working === 'Verifying…'} />
          )}
        </div>
      </Panel>
      {adding && (
        <AddApp
          cfg={cfg}
          patch={patch}
          close={(name, repo) => {
            add(false)
            scroll({ name, repo })
          }}
        />
      )}
    </>
  )
}

function Backup({ cfg, patch, errors, dirty }) {
  const { project, act, ask, state } = useApp()
  const b = cfg.backup
  const [last, remember] = useState()
  const change = (key) => ({
    value: b[key],
    onChange: (v) => patch({ backup: { ...b, [key]: v } }),
    error: errors['backup.' + key] || (key === 'backup' ? errors.backup : undefined),
  })
  return (
    <>
      <Panel
        name="Configuration backup"
        sub={
          <>
            Galère already keeps local Git history. A <Doc topic="backup">remote backup</Doc> of the project
            settings and Worker notes is optional.
          </>
        }
      >
        <div className="gl-pad">
          <Check
            checked={!!b}
            onChange={(enabled) => {
              if (!enabled) remember(b)
              patch({
                backup: enabled
                  ? last ||
                    project.config.backup || {
                      name: '',
                      branch: 'main',
                      backup: 'galere/active',
                      app: Object.keys(cfg.apps)[0],
                      identities: {},
                    }
                  : null,
              })
            }}
          >
            Sync this project with GitHub
          </Check>
          <p>
            Includes the team, prompts, pipelines, schedules and Worker memory. Cards, session logs, Staff
            memory, repair notes and private keys stay on this machine.
          </p>
          {b ? (
            <>
              <div className="gl-advice">
                <h4>Use a dedicated private repository</h4>
                <p>
                  Initialize it with a README and restrict who can update the base branch. Merged changes can
                  replace your operator, prompts and schedules. Saving enables sync even while the project is
                  paused.
                </p>
              </div>
              <div className="gl-form">
                <Input
                  label="Configuration repository"
                  placeholder="octocat/galere-config"
                  note="Use a GitHub URL or owner/repository."
                  {...change('name')}
                />
                <Input
                  label="Backup App"
                  note="Grant Contents read and write on this repository."
                  options={Object.keys(cfg.apps)}
                  {...change('app')}
                />
              </div>
              <div className="gl-form">
                <Input
                  label="Back up to"
                  note="Use a fresh branch. Galère pushes here. Avoid editing this branch."
                  {...change('backup')}
                />
                <Input
                  label="Merge from"
                  note="Existing base branch for incoming changes. Often main."
                  {...change('branch')}
                />
              </div>
              <Help title="How does synchronization work?">
                <p>
                  Galère pushes local commits to the backup branch, merges the base into local settings and
                  pushes the merged revision to the backup. It never force-pushes. Change App and backup
                  connections locally.
                </p>
                <p>
                  Conflicts leave local settings active. Reconcile changes in the base branch, then sync
                  again. If someone edited the backup branch, preserve its history and choose a fresh branch.
                </p>
              </Help>
            </>
          ) : project.config.backup ? (
            <p>Save to stop syncing. Your existing GitHub backup stays in place.</p>
          ) : (
            <p>
              Enable this option to choose a repository and separate branches for backups and incoming
              changes.
            </p>
          )}
        </div>
      </Panel>
      {b && (
        <Panel name="Sync status">
          <div className="gl-line">
            <div className="gl-grow gl-stack">
              <p>
                {project.last_sync
                  ? 'Last attempt · ' + format(project.last_sync, true)
                  : 'No sync recorded yet.'}
              </p>
              {project.sync_message && <Problem>{project.sync_message}</Problem>}
              <div>
                <LogLink action="sync">View sync log</LogLink>
              </div>
              <p>
                {state.cron.enabled
                  ? 'The scheduler checks for backups due about every ten minutes.'
                  : 'Automatic sync needs the shared scheduler. You can still sync manually.'}
              </p>
              {dirty && <p>Save the project or discard pending changes before syncing.</p>}
            </div>
            <Button
              icon="refresh"
              disabled={dirty}
              onClick={() =>
                ask(
                  'Sync now',
                  'Push local settings and notes to ' +
                    b.name +
                    ' on ' +
                    b.backup +
                    ', then apply compatible changes from ' +
                    b.branch +
                    ' to this project.',
                  () => act('sync'),
                  'primary',
                )
              }
            >
              Sync now
            </Button>
          </div>
        </Panel>
      )}
    </>
  )
}

function Scheduler() {
  const { state, act, ask, status, live } = useApp()
  const { enabled, minutes } = state.cron
  const unpaused = state.projects.filter((p) => !p.paused).map((p) => p.name)
  const backups = state.projects.filter((p) => p.backup).map((p) => p.name)
  const effect = unpaused.length
    ? 'Unpaused projects · ' + unpaused.join(', ') + '.'
    : 'No project is currently unpaused.'
  const job = enabled ? 'Stop Galère' : 'Start Galère'
  return (
    <Panel
      name="System automation"
      sub={
        <>
          The <Doc topic="scheduler">scheduler</Doc> checks for work, collects results and syncs backups even
          after you close the WebApp. <Doc topic="maintenance">Pause or update Galère</Doc>
        </>
      }
    >
      <div className="gl-line">
        <div className="gl-grow gl-stack">
          <div className="gl-row">
            <Tag tone={live ? 'good' : 'amber'}>{status}</Tag>
            {enabled && <span>{minutes > 1 ? 'Every ' + minutes + ' minutes' : 'Every minute'}</span>}
            <small>
              {state.pulse ? 'Last check · ' + format(state.pulse, true) : 'No checks recorded yet'}
            </small>
            <LogLink action="pulse">View scheduler log</LogLink>
          </div>
          <p>
            {effect} {backups.length > 0 && 'Automatic backups · ' + backups.join(', ') + '.'}
          </p>
          {state.hermes_paused ? (
            <p>Hermes has stopped new work. Resume Hermes separately before expecting any runs.</p>
          ) : enabled && !live ? (
            <p>
              Allow two checks after enabling. If none arrive, run <code>hermes gateway status</code> and{' '}
              <code>hermes cron list</code> in the default profile.
            </p>
          ) : !enabled ? (
            <p>
              Enabling adds one shared cron job. Paused projects stay paused. Start projects from Overview.
            </p>
          ) : null}
        </div>
        <Button
          onClick={() =>
            ask(
              job,
              enabled
                ? 'Stop automation for every project and remove the shared Hermes cron job. Keep individual project settings. Current turns can finish. Results, schedules, maintenance and automatic backups may wait until you enable it again.'
                : 'Check prerequisites and start the shared scheduler every minute. ' +
                    effect +
                    ' Paused projects stay paused. Configured backups can sync and active jobs can incur model charges.',
              () => act('scheduler', { enabled: !enabled, minutes: 1 }),
              enabled ? 'danger' : 'primary',
            )
          }
        >
          {job}
        </Button>
      </div>
    </Panel>
  )
}

const limits = {
  global_slots: [
    'Global Worker slots',
    0,
    null,
    'Includes project Workers and one-off local tasks. Zero disables the global limit. Staff use no slots.',
  ],
  memory_mib: ['Available memory minimum (MiB)', 0, null, 'Free memory required before starting work.'],
  disk_mib: [
    'Free disk minimum (MiB)',
    0,
    null,
    'Applies to Hermes and project scratch disks. Below this limit, each check can park one waiting card idle for at least 7 days on the affected disk and remove its checkouts, including unpublished changes.',
  ],
  cpu_percent: ['CPU limit (%)', 0, 100, 'Wait when measured use reaches this percentage.'],
  cpu_temperature_c: [
    'CPU temperature limit (°C)',
    0,
    null,
    'Wait when any CPU sensor reaches this temperature. Without readings, this check is skipped.',
  ],
  codex_allowance_percent: [
    'Codex quota allowance (%)',
    0,
    null,
    'Workers get priority over routine Staff checks on the same Codex subscription. At 100%, usage must be below the elapsed share of each measured window. Higher values allow earlier starts. Zero turns pacing off.',
  ],
  codex_recheck_minutes: [
    'Codex quota recheck (minutes)',
    1,
    null,
    'Refresh usage every 15 minutes by default. If quota is expected sooner, Galère checks on the first scheduler pass at or after that time. See Stats for the expected pickup.',
  ],
  retries: [
    'Resend attempts',
    0,
    10,
    'Retries for missing or invalid Worker replies before the card stalls.',
  ],
  run_minutes: ['Turn timeout (minutes)', 1, 1440, 'Maximum time for a run before recovery.'],
  miss_limit: [
    'Misses before repair',
    2,
    null,
    'Skipped or failed jobs across services. Pauses and waits for Codex quota or Worker priority are excluded.',
  ],
  miss_minutes: [
    'Count misses over (minutes)',
    1,
    null,
    'Look back this far when deciding whether to call the Repair Service.',
  ],
  detail_days: [
    'Detail retention (days)',
    1,
    3650,
    'Age limit on saved session output and resource samples.',
  ],
  detail_mib: [
    'Detail storage (MiB)',
    1,
    null,
    'Shared budget for details. Galère removes the oldest first.',
  ],
}
function Limits() {
  const { state, act, ask, focusInvalid } = useApp()
  const [draft, set] = useState()
  const [errors, mark] = useState({})
  const base = draft?.base || state.settings
  const value = draft?.value || base
  const stale = !same(base, state.settings)
  const dirty = !same(value, base)
  useDirty(dirty)
  const update = (change) => {
    set({ base, value: { ...value, ...change } })
    mark({})
  }
  const tech = value.technician
  const changeTech = (fields) => update({ technician: { ...tech, ...fields } })
  const reset = () => {
    set()
    mark({})
  }
  const save = () => {
    const issues = {}
    for (const [k, [, min, max]] of Object.entries(limits)) {
      if (!Number.isSafeInteger(value[k]) || value[k] < min || (max !== null && value[k] > max))
        issues[k] = max
          ? 'Enter a whole number from ' + min + ' to ' + max + '.'
          : 'Enter a whole number of at least ' + min + '.'
    }
    if (Object.keys(issues).length) {
      mark(issues)
      focusInvalid()
      return
    }
    const commit = () => act('settings', { settings: value, expected: base }, reset)
    if (value.detail_days < base.detail_days || value.detail_mib < base.detail_mib)
      ask(
        'Reduce retention',
        'Older session output and samples across all projects may be permanently deleted on the next cleanup.',
        commit,
      )
    else commit()
  }
  const fields = (...names) => (
    <div className="gl-form">
      {names.map((k) => {
        const [label, min, max, note] = limits[k]
        return (
          <Input
            key={k}
            type="number"
            label={label}
            min={min}
            max={max ?? undefined}
            note={note}
            value={value[k]}
            error={errors[k]}
            onChange={(v) => update({ [k]: v })}
          />
        )
      })}
    </div>
  )
  return (
    <Panel
      name="Machine limits and recovery"
      sub={
        <>
          <Doc topic="limits">Machine limits</Doc> and <Doc topic="retention">log retention</Doc> apply to all
          projects. Active work can finish when the machine is busy.
        </>
      }
    >
      <div className="gl-pad">
        {stale && <Problem>Installation settings changed. Reload them before saving a new value.</Problem>}
        <div>
          <h4>Before starting work</h4>
          <p>Set a resource threshold to zero to disable that check. See Stats for machine readings.</p>
        </div>
        {fields('global_slots', 'memory_mib', 'disk_mib')}
        {fields('cpu_percent', 'cpu_temperature_c')}
        {fields('codex_allowance_percent', 'codex_recheck_minutes')}
        <h4>Recovery</h4>
        {fields('retries', 'run_minutes', 'miss_limit', 'miss_minutes')}
        {value.run_minutes > 55 && (
          <p>Long runs may lose repository access when the GitHub App token expires after one hour.</p>
        )}
        <Check checked={tech.enabled} onChange={(enabled) => changeTech({ enabled })}>
          Run periodic Technician checks in addition to incident recovery
        </Check>
        {tech.enabled && (
          <>
            <Cron value={tech.cron} onChange={(cron) => changeTech({ cron })} />
            <Input
              label="Technician scheduled prompt"
              note="Extra instructions for these checks across all projects."
              rows={3}
              maxLength={32000}
              value={tech.prompt}
              onChange={(prompt) => changeTech({ prompt })}
            />
          </>
        )}
        <h4>Session output and resource samples</h4>
        {fields('detail_days', 'detail_mib')}
        <div className="gl-row">
          <Button tone="primary" disabled={!dirty || stale} onClick={save}>
            Save installation settings
          </Button>
          {(dirty || stale) && (
            <Button onClick={reset}>{stale ? 'Reload installation settings' : 'Discard edits'}</Button>
          )}
        </div>
      </div>
    </Panel>
  )
}

function GitHubSettings() {
  const { state, act, ask, open, defaultProfile, setup } = useApp()
  const [selected, choose] = useState('')
  const owner = state.projects.find((p) => p.id === selected) || state.project
  const local = owner?.id === state.project?.id
  const other = useQuery(defaultProfile && !local ? 'overview' : null,
    { project: owner?.id, compact: true, revision: owner?.revision })
  const project = local ? state.project : other?.project
  const apps = useQuery(defaultProfile ? 'github_apps' : null, {})
  if (!defaultProfile) return <p>Open the default Hermes profile to manage GitHub Apps.</p>
  if (!apps) return <p role="status">Loading GitHub Apps…</p>

  const cfg = project?.config
  const choices = apps.map(({ id, slug }) => {
    const name = slug || setup.report?.apps.find((a) => a.id === id)?.slug
    return [id, name ? name + '[bot] · App ' + id : 'App ' + id]
  })
  const select = (role, repo) => {
    const app = repo ? cfg.apps[repo.identities[role] || '']?.id : state.service_apps[role]
    const fallback = repo ? 'Repository default · App ' + cfg.apps[repo.app].id : 'Unassigned'
    const options = [['', fallback], ...choices]
    if (app && !apps.some((a) => a.id === app)) options.push([app, 'App ' + app + ' · missing key'])
    return (
      <Input
        key={role}
        label={repo && cfg.resources.length > 1 ? label(role) + ' · ' + repo.name : label(role)}
        value={app || ''}
        options={options}
        onChange={(v) =>
          act('assign_app', {
            role,
            app_id: v ? Number(v) : null,
            ...(repo ? { project: project.id, repository: repo.name, revision: project.revision } : { expected: app ?? null }),
          })
        }
      />
    )
  }
  return (
    <>
      <Panel
        name="GitHub Apps"
        sub="Keys are shared across projects. Reassign an App before removing its key from Hermes."
        action={
          <Button icon="plus" onClick={() => open('appSetup', { allowBackup: true })}>
            Add App
          </Button>
        }
      >
        {!apps.length && <Empty>No GitHub Apps saved.</Empty>}
        {apps.map(({ id, used_by: uses }, i) => (
          <div className="gl-line" key={id}>
            <strong>{choices[i][1]}</strong>
            <small>{uses.length ? 'Used by ' + uses.join(', ') : 'Unassigned'}</small>
            <span className="gl-spacer" />
            <Button
              tone="dangerText small"
              aria-label={'Remove App ' + id}
              disabled={!!uses.length}
              onClick={() =>
                ask(
                  'Remove App',
                  'Delete the private key for App ' + id +
                    ' from Hermes? Keep a backup if you plan to use it again. The GitHub registration and installations stay in place.',
                  () => act('remove_app', { app_id: id }, setup.invalidate),
                )
              }
            >
              Remove
            </Button>
          </div>
        ))}
      </Panel>
      <Panel
        name="Service profiles"
        sub="Changes apply immediately across projects. Changing the Repair Service App turns off publication. Enable it separately in Settings → Repairs."
      >
        <div className="gl-pad gl-stack">
          <div className="gl-form">
            {select('RepairService')}
            {select('Technician')}
          </div>
          <small>
            For Galère repairs, the App needs write access to issues, contents and pull requests on
            milyin/hermes-galere. Each publication requires confirmation. The Technician has no GitHub actions.
          </small>
        </div>
      </Panel>
      {owner && (
        <Panel
          name="Project profiles"
          action={<Input label="Project" options={projectOptions(state)} value={owner.id} onChange={choose} />}
          sub="Each choice saves a repository assignment to project Git. Manage Worker and repository defaults in project Settings → General."
        >
          {!cfg && <Empty>Loading project…</Empty>}
          {cfg?.resources.map((repo) => (
            <div className="gl-pad gl-rule gl-stack" key={repo.name}>
              <strong>{repo.name}</strong>
              <div className="gl-form">
                {select('GitHubManager', repo)}
                {select('ProjectManager', repo)}
              </div>
            </div>
          ))}
        </Panel>
      )}
    </>
  )
}

function RepairAccess() {
  const { state, act, defaultProfile } = useApp()
  const id = state.service_apps.RepairService
  return (
    <Panel name="Repair Service GitHub access">
      <div className="gl-pad gl-repair-access">
        <Check
          checked={!!state.repair_app}
          disabled={!defaultProfile || !id}
          onChange={(enabled) => act('repair_access', { enabled, app_id: id, expected: state.repair_app })}
        >
          Allow Repair Service to publish issues and pull requests
        </Check>
      </div>
    </Panel>
  )
}

function RepairActions({ record }) {
  const { state, ask, act, defaultProfile } = useApp()
  const { id, details, status } = record
  const app = state.repair_app
  const request = { id, revision: details.revision }
  const busy = state.cron.enabled || state.active.length > 0
  const canAct = defaultProfile && !details.repository && ['proposed', 'applied'].includes(status)
  const draft = canAct && status === 'proposed' && !details.applied_build
  return (
    <>
      {draft && busy && <p>For a manual draft, let current runs finish and stop Galère in System.</p>}
      <div className="gl-row">
        {draft && (
          <Button
            disabled={busy}
            onClick={() =>
              ask(
                'Apply local patch',
                'Activate “' + record.title + '” at ' + details.revision +
                  ' for this upstream revision. The next update will reassess it. Reload Galère after applying.',
                () => act('repair_apply', request),
              )
            }
          >
            Apply local patch
          </Button>
        )}
        {details.issue && <Link url={details.issue}>View issue</Link>}
        {details.pull_request ? (
          <Link url={details.pull_request}>View pull request</Link>
        ) : canAct && app && (
          <Button
            onClick={() =>
              ask(
                'Create issue and PR',
                'Publish “' + record.title + '” to milyin/hermes-galere as ' + app.slug +
                  '[bot]. Check the title, diagnosis, test, before and after results and complete patch at ' +
                  details.revision + ' for private data. This creates a public issue, branch and pull request.',
                () => act('repair_publish', { ...request, app }),
              )
            }
          >
            Create issue and PR
          </Button>
        )}
      </div>
    </>
  )
}

function Repairs() {
  const { state, go, destination } = useApp()
  const records = [...state.repairs].sort(
    (a, b) => Number(b.id === destination?.repair) - Number(a.id === destination?.repair),
  )
  return (
    <Panel
      name="Repair notebook"
      sub="Repair Service records each patch, its tests and every decision after an update."
    >
      <div className="gl-pad">
        <p>
          The <Doc topic="technician">Technician</Doc> reports faults to Repair Service. Verified fixes
          apply locally. Each update starts with the upstream release. Repair Service retests earlier fixes
          automatically. Publishing to GitHub always requires your confirmation.
        </p>
        <div>
          <Doc topic="repair" standalone>
            How local repairs and updates work
          </Doc>
        </div>
      </div>
      {!state.repairs.length && <Empty>No local repairs recorded.</Empty>}
      {records.map((x) => (
        <div key={x.id} className="gl-pad gl-rule gl-stack">
          <Help
            expanded={x.id === destination?.repair}
            title={x.title + ' · ' + title(x.status) + ' · ' + id(x.id)}
          >
            <p>
              {state.projects.find((p) => p.id === x.project)?.name || 'Installation'} · Galère {x.version}
              {' · '}{format(x.created, true)} · <code>{x.id}</code>
            </p>
            <RepairActions record={x} />
            {!!x.history?.length && (
              <>
                <strong>History</strong>
                {x.history.map((row, i) => (
                  <div key={i} className="gl-row">
                    <small>{format(row.at, true)} · {row.version}</small>
                    <Tag tone={repairTones[row.status]}>{title(row.status)}</Tag>
                    <span>{row.assessment}</span>
                  </div>
                ))}
              </>
            )}
            <Pairs
              items={Object.entries(x.details)
                .filter(([k, v]) => v && !['assessment', 'review_after', 'issue', 'pull_request'].includes(k))
                .map(([k, v]) => [k === 'path' ? 'Local candidate' : title(k), String(v)])}
            />
            <div className="gl-row">
              <Button tone="small" onClick={() => go('Forum', { repair: x.id })}>
                Related topics
              </Button>
              <Button
                tone="small"
                onClick={() => go('Forum', { create: true, repair: x.id, project: x.project })}
              >
                Ask Repair Service
              </Button>
            </div>
          </Help>
          {x.details.assessment && <p>{x.details.assessment}</p>}
        </div>
      ))}
    </Panel>
  )
}

const repairTones = { applied: 'good', closed: 'good', reassessing: 'blue', postponed: 'amber' }
