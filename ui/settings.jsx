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
  Sheet,
  Tag,
  LogLink,
  copy,
  format,
  id,
  label,
  title,
  useApp,
  useDirty,
  useDismiss,
  validId,
} from './common'
import { Cron, validName } from './configuration'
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

const tabs = ['Project', 'GitHub access', 'Backup']
const sections = [...tabs, 'Installation', 'Repairs', 'Developer settings']
const scopes = {
  Project: 'Repository, operator and issue selection for this project.',
  'GitHub access':
    'Choose the bot that acts for each repository. Private keys are shared by App ID on this installation.',
  Backup: 'Sync this project’s settings and Worker notes with a dedicated GitHub repository.',
  Installation: 'Shared by all projects on this Hermes installation.',
  Repairs: 'Local reports from the Repair Service across all projects.',
  'Developer settings': 'Applies immediately to all Galère projects in this browser.',
}
const numeric = (value) => (validId(String(value)) ? Number(value) : value)
const same = (a, b) => JSON.stringify(a) === JSON.stringify(b)

export function Settings() {
  const { state, project, open, guard, destination, selection } = useApp()
  const [section, show] = useState(destination || (project ? 'Project' : 'Installation'))
  const [raw, editJSON] = useState(null)
  const projectTab = tabs.includes(section)
  const choose = (next) => {
    if (next === section) return
    if (projectTab && tabs.includes(next)) show(next)
    else
      guard(() => {
        editJSON(null)
        show(next)
      })
  }
  return (
    <>
      <Heading
        name="Settings"
        note={'Galère ' + state.version + (project ? ' · ' + project.config.name : '')}
      >
        {project && section !== 'Installation' && (
          <>
            <Button icon="plus" onClick={() => open('wizard')}>
              Connect a project
            </Button>
            <Button onClick={() => open('wizard', { restore: true })}>Restore backup</Button>
          </>
        )}
      </Heading>
      <div className="gl-switch gl-settings" role="group" aria-label="Settings section">
        {sections
          .filter((s) => project || !tabs.includes(s))
          .map((s) => (
            <button
              key={s}
              disabled={raw !== null && tabs.includes(s)}
              onClick={() => choose(s)}
              aria-pressed={section === s}
            >
              {s}
            </button>
          ))}
      </div>
      <p>
        {raw === null
          ? scopes[section]
          : 'Editing all project sections. Choose Back to form to return to individual fields.'}
      </p>
      {project && projectTab && <ProjectSettings {...{ section, show, raw, editJSON }} />}
      {section === 'Installation' && (
        <>
          <Prerequisites />
          <Help title="Verify a Galère update">
            <p>
              This tab loaded Galère {state.version}, build <code>{state.build}</code>. Compare it with the
              build reported by <code>hermes galere-check</code> on the gateway machine.{' '}
              <Doc topic="update">How to verify an update</Doc>
            </p>
            <p>
              The scheduler reloads Galère in idle Staff profiles after an update. Let active turns finish. If
              scheduling is off, run <code>hermes galere-check --refresh-staff</code>.{' '}
              <LogLink action="refresh_staff">View profile reloads</LogLink>
            </p>
            <p>
              If the check reports an older HTTP API, the WebApp can still use the gateway. For scripts that
              call the API directly, run <code>hermes galere-check --refresh-http</code>.{' '}
              <LogLink action="refresh_http">View API reloads</LogLink>
            </p>
          </Help>
          <Scheduler />
          <Limits />
        </>
      )}
      {section === 'Repairs' && <Repairs />}
      {section === 'Developer settings' && <DeveloperSettings selection={selection} />}
    </>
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
    <Panel name="Interface text">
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
  for (const repo of [...next.repositories, ...(next.backup ? [next.backup] : [])]) {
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

function ProjectSettings({ section, show, raw, editJSON }) {
  const { project, act, ask, read, perform, write, select, announce, pending, focusInvalid } = useApp()
  const [draft, set] = useState()
  const [verified, check] = useState()
  const [errors, mark] = useState({})
  const [issue, explain] = useState('')
  const [working, status] = useState('')
  const cfg = draft?.config || project.config
  const revision = draft?.revision || project.revision
  const stale = revision !== project.revision
  useEffect(() => check(), [project.id, project.revision])
  const advanced = raw !== null
  const dirty = !same(cfg, project.config) || (advanced && raw !== JSON.stringify(cfg, null, 2))
  useDirty(dirty)
  const clear = () => {
    check()
    mark({})
    explain('')
  }
  const patch = (changes) => {
    clear()
    set({ config: { ...cfg, ...changes }, revision })
  }
  const reset = () => {
    clear()
    set()
    editJSON(null)
  }
  const error = (e) => {
    if (e.checks && !advanced) {
      check(e.checks)
      show('GitHub access')
      explain(e.message)
      focusInvalid()
      return true
    }
    const fields = e.fields || {}
    if (!advanced && Object.keys(fields).length) {
      const k = Object.keys(fields)[0]
      show(k.startsWith('apps.') ? 'GitHub access' : k.startsWith('backup') ? 'Backup' : 'Project')
      mark(fields)
    }
    const field = advanced ? Object.keys(fields)[0] : null
    explain((field ? field + ' · ' : '') + e.message)
    focusInvalid()
    return true
  }
  const saveConfig = (fromJSON = false) =>
    perform(async () => {
      status(fromJSON ? 'Checking JSON…' : 'Saving…')
      clear()
      try {
        let next
        if (advanced) {
          try {
            next = JSON.parse(raw)
          } catch (e) {
            const position = e.message.match(/line \d+ column \d+|position \d+/)?.[0]
            throw new Error(
              'Invalid JSON' +
                (position ? ' at ' + position : '') +
                '. Check quotes, commas and matching brackets. Your draft is still here.',
            )
          }
          next = await read('template', { config: next })
        } else next = normalize(cfg)
        if (fromJSON) {
          set({ config: next, revision })
          editJSON(null)
          announce({ text: 'Applied JSON to the draft. Save to Git to activate changes.' })
        } else {
          await write('configure', { project: project.id, config: next, revision })
          reset()
          announce({ text: 'Saved to project Git', log: { action: 'configure' } })
        }
      } finally {
        status('')
      }
    }, error)
  const verify = () =>
    perform(async () => {
      status('Verifying…')
      clear()
      try {
        check(await write('verify', { project: project.id, config: normalize(cfg) }))
      } finally {
        status('')
      }
    }, error)
  const model = { cfg, patch, errors, dirty, check, verify, verified, working }
  return (
    <>
      <div className="gl-row">
        <small>
          {dirty ? 'Unsaved changes · all three project sections' : 'Project Git · ' + id(revision)}
        </small>
        <span className="gl-spacer" />
        <Button
          tone="small"
          onClick={() => {
            if (advanced) saveConfig(true)
            else {
              clear()
              set({ config: cfg, revision })
              editJSON(JSON.stringify(cfg, null, 2))
            }
          }}
        >
          {advanced ? 'Back to form' : 'Edit JSON'}
        </Button>
      </div>
      {stale && (
        <Problem>
          Project settings changed while you were editing. Keep a copy of your draft before reloading. Your
          changes have not been saved.
        </Problem>
      )}
      {issue && !advanced && (
        <div tabIndex={-1} className="gl-form-error">
          <Problem>{issue}</Problem>
        </div>
      )}
      {advanced ? (
        <Panel
          name="Advanced project settings"
          sub={
            <>
              JSON covers the <Doc topic="config">complete project configuration</Doc>. Back to form validates
              and applies edits to the draft.
            </>
          }
        >
          <div className="gl-pad">
            <Input
              rows={20}
              className="gl-mono"
              label="Full project document"
              spellCheck={false}
              value={raw}
              onChange={(v) => {
                editJSON(v)
                explain('')
              }}
              error={issue}
              note="Use double quotes and no comments. Keep keys, tokens and credentials out of this file."
            />
            <Help title="How do I coordinate two installations?">
              <p>
                Map each other intake label to its target branch in <code>peers</code>. For example, use{' '}
                <code>{'{"galere-lts":"release/1.x"}'}</code>. When both labels are present, GitHub Manager
                checks both deliveries before closing the issue.
              </p>
            </Help>
          </div>
        </Panel>
      ) : (
        <>
          {section === 'Project' && <Project {...model} />}
          {section === 'GitHub access' && <GitHub {...model} />}
          {section === 'Backup' && <Backup {...model} />}
        </>
      )}
      <div className={'gl-row gl-save' + (dirty ? ' gl-saving' : '')}>
        <Button
          tone="primary"
          disabled={!dirty || stale || !!(verified && !projectReady(verified, normalize(cfg)))}
          onClick={() => saveConfig()}
        >
          {working && working !== 'Verifying…' ? working : 'Save to Git'}
        </Button>
        {(dirty || stale || advanced) && (
          <Button
            onClick={() =>
              dirty
                ? ask(
                    'Discard edits',
                    'Reload the project from local Git? This discards all unsaved changes in Project, GitHub access and Backup. Imported keys stay in Hermes.',
                    reset,
                  )
                : reset()
            }
          >
            {stale ? 'Reload project' : 'Discard edits'}
          </Button>
        )}
        <small>
          {stale
            ? 'Settings changed elsewhere. Copy your edits before reloading.'
            : verified && !projectReady(verified, normalize(cfg))
              ? 'Fix project prerequisites in GitHub access and verify again before saving.'
              : 'Changes apply to future turns. Configured backups sync separately.'}
        </small>
      </div>
      {section === 'Project' && !advanced && (
        <div className="gl-row">
          <span className="gl-spacer" />
          <Button
            tone="dangerText"
            disabled={pending}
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
            <Input label="Project name" note="Shown in the project selector." {...bind('name')} />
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
        name="Repositories"
        sub={
          <>
            The <Doc topic="manager">GitHub Manager</Doc> checks all repositories here. Choose a target branch
            and a <Doc topic="repositories">default bot</Doc> for each.
          </>
        }
      >
        {cfg.repositories.map((repo, i) => {
          const change = (key, value) =>
            patch({ repositories: cfg.repositories.map((r, j) => (i === j ? { ...repo, [key]: value } : r)) })
          const field = (key) => ({
            value: repo[key],
            onChange: (v) => change(key, v),
            error: errors['repositories.' + i + '.' + key],
          })
          const assignment = repo.identities || {}
          const suffix = cfg.repositories.length === 1 ? '' : ' ' + (i + 1)
          return (
            <div key={i} className="gl-pad gl-rule">
              <div className="gl-form">
                <Input
                  label={'Repository' + suffix}
                  placeholder="octocat/widgets"
                  note="GitHub URL or owner/repository"
                  {...field('name')}
                />
                <Input
                  label={'Target branch' + suffix}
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
                {cfg.repositories.length > 1 && (
                  <Button
                    tone="dangerText small"
                    aria-label={'Remove repository ' + (i + 1)}
                    onClick={() => patch({ repositories: cfg.repositories.filter((_, k) => k !== i) })}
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
                    {[...Object.keys(cfg.staff), ...Object.keys(cfg.workers)].map((agent) => (
                      <Input
                        key={agent}
                        label={label(agent) + ' identity' + suffix}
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
            disabled={cfg.repositories.length >= 50}
            onClick={() =>
              patch({
                repositories: [
                  ...cfg.repositories,
                  { name: '', branch: 'main', app: aliases[0], identities: {} },
                ],
              })
            }
          >
            Add repository
          </Button>
          <small>Verify access in GitHub access before starting new work.</small>
        </div>
      </Panel>
      <Help title="Sharing a repository with another installation?">
        <p>
          Give each installation a distinct intake label. Removing one leaves existing cards intact but can
          change the checks before closing an issue. Set up <Doc topic="peers">peer labels</Doc> (
          <code>peers</code>) in Edit JSON to coordinate delivery across branches.
        </p>
      </Help>
    </>
  )
}

function AddApp({ cfg, patch, close }) {
  const { focusInvalid } = useApp()
  const [alias, set] = useState('')
  const repos = [...cfg.repositories, cfg.backup]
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
    !cfg.repositories.some((r) => repoName(r.name) === repo)
  const [id, enter] = useState('')
  const [error, warn] = useState({})
  const dismiss = useDismiss(!!alias || !!id, close)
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
    <Sheet
      name="Add GitHub App"
      wide
      close={dismiss}
      footer={
        <>
          <Button onClick={dismiss}>Cancel</Button>
          <Button tone="primary" onClick={add}>
            Add to draft
          </Button>
        </>
      }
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
        Next, import a key if needed and find the installation. Assign the alias in Project, Team or Backup
        before verifying.
      </p>
    </Sheet>
  )
}

function AppIdentity({ model, name, added, initialRepo }) {
  const { cfg, patch, errors, check } = model
  const { perform, write } = useApp()
  const ref = useRef()
  const app = cfg.apps[name]
  const choices = [
    ...new Set(
      [...cfg.repositories, cfg.backup]
        .filter(Boolean)
        .map((r) => repoName(r.name))
        .filter(validRepo),
    ),
  ]
  const uses = cfg.repositories.filter(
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
          : 'Choose this alias in Project, Team or Backup. Removing an alias leaves the key in Hermes.'}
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
  const job = enabled ? 'Disable scheduler' : 'Enable scheduler'
  return (
    <Panel
      name="Hermes scheduler"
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
                ? 'Remove the shared Hermes cron job for every project. Current turns can finish. Results, schedules, maintenance and automatic backups may wait until you enable it again.'
                : 'Create a shared check every minute. ' +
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
  memory_mib: ['Available memory minimum (MiB)', 0, null, 'Free memory required before starting work.'],
  disk_mib: ['Free disk minimum (MiB)', 0, null, 'Space available where Galère stores data.'],
  cpu_percent: ['CPU limit (%)', 0, 100, 'Wait when measured use reaches this percentage.'],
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
    'Skipped or failed jobs across services. Paused jobs are excluded.',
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
        {fields('memory_mib', 'disk_mib', 'cpu_percent')}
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

function Repairs() {
  const { state } = useApp()
  return (
    <Panel
      name="Repair notebook"
      sub="Proposals are local. Only the operator can choose to replace the installed plugin."
    >
      <div className="gl-pad">
        <p>
          The <Doc topic="technician">Technician</Doc> can stop stalled work and call the Repair Service.
          Review the diagnosis and patch, repeat the reported test and check the rollback instructions before
          installing any change.
        </p>
        <div>
          <Doc topic="repair" standalone>
            Review, install or roll back a repair
          </Doc>
        </div>
      </div>
      {!state.repairs.length && <Empty>No local repairs recorded.</Empty>}
      {state.repairs.map((x) => (
        <div key={x.id} className="gl-pad gl-rule">
          <Help title={x.title + ' · ' + title(x.status) + ' · ' + format(x.created, true)}>
            <p>
              {state.projects.find((p) => p.id === x.project)?.name || 'Installation'} · Galère {x.version}
            </p>
            <Pairs
              items={Object.entries(x.details).map(([k, v]) => [
                k === 'path' ? 'Local candidate' : title(k),
                String(v),
              ])}
            />
            {x.history?.map((row, i) => (
              <p key={i}>
                {format(row.at, true)} · {row.version} · {row.status} {row.assessment}
              </p>
            ))}
          </Help>
        </div>
      ))}
    </Panel>
  )
}
