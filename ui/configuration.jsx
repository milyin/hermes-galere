import React, { useState } from 'react'
import { host } from '@hermes/plugin-sdk'
import {
  Button,
  Check,
  Empty,
  Field,
  Heading,
  Icon,
  ImportKey,
  Input,
  Pairs,
  Panel,
  Sheet,
  Tag,
  VerifiedApps,
  copy,
  format,
  id,
  label,
  paint,
  useApp,
  useQuery,
} from './common'

function useConfig() {
  const { project, act } = useApp()
  const [draft, setDraft] = useState()
  const edit = (key, name, value, installation = false) =>
    setDraft({
      name,
      key,
      existing: !!name,
      installation,
      value: copy(value),
      cfg: copy(project.config),
      revision: project.revision,
    })
  const close = () => setDraft()
  const save = (value, done = close) =>
    act('configure', { config: value, revision: draft?.revision || project.revision }, done)
  return { cfg: project.config, draft, edit, save, close, setDraft }
}
function editMap(model) {
  const { draft: d, setDraft, save } = model
  const update = (patch) => setDraft({ ...d, value: { ...d.value, ...patch } })
  const bind = (key) => ({ value: d.value[key], onChange: (v) => update({ [key]: v }) })
  const keyField = (
    <Input label="Name" value={d.name} disabled={d.existing} onChange={(v) => setDraft({ ...d, name: v })} />
  )
  const commit = (remove = false) => {
    if (!d.name || (!d.existing && Object.hasOwn(d.cfg[d.key], d.name)))
      throw new Error('Choose a unique name')
    const cfg = copy(d.cfg)
    if (remove) delete cfg[d.key][d.name]
    else cfg[d.key] = { ...cfg[d.key], [d.name]: d.value }
    save(cfg)
  }
  return { d, update, bind, keyField, commit }
}
function EditActions({ model, commit, allowDelete = true }) {
  const { ask, fail } = useApp()
  const { draft: d, close } = model
  return (
    <>
      {d.existing && allowDelete && (
        <Button
          tone="dangerText"
          onClick={() =>
            ask(
              'Delete ' + d.name,
              'Update any references before deleting. Existing pipeline snapshots stay on their cards.',
              () => commit(true),
            )
          }
        >
          Delete
        </Button>
      )}
      <span className="gl-spacer" />
      <Button onClick={close}>Cancel</Button>
      <Button
        tone="primary"
        onClick={() => {
          try {
            commit(false)
          } catch (e) {
            fail(e)
          }
        }}
      >
        Save changes
      </Button>
    </>
  )
}

function AgentForm({ model }) {
  const { act, state } = useApp()
  const { d, bind, commit, keyField, update } = editMap(model)
  const isStaff = d.key === 'staff'
  const save = d.installation
    ? () =>
        act(
          'settings',
          { settings: { ...state.settings, staff: { ...state.settings.staff, [d.name]: d.value } } },
          model.close,
        )
    : commit
  return (
    <Sheet
      name={d.existing ? label(d.name) : 'Add Worker'}
      close={model.close}
      footer={<EditActions model={model} commit={save} allowDelete={!isStaff} />}
    >
      <div className="gl-form">
        {!isStaff && keyField}
        {!isStaff && (
          <Input
            label="Role"
            {...bind('role')}
            options={['Developer', 'Reviewer', 'Merger', 'Architect', 'QA', 'Custom']}
          />
        )}
        {isStaff ? (
          <Input label="Hermes provider" {...bind('provider')} placeholder="Profile default" />
        ) : (
          <Input label="Harness" options={['codex']} {...bind('harness')} />
        )}
        <Input label="Model" placeholder={isStaff ? 'Profile default' : 'Codex default'} {...bind('model')} />
        <Input
          label="Reasoning"
          options={['none', 'minimal', 'low', 'medium', 'high', 'xhigh']}
          {...bind('effort')}
        />
        {!isStaff && (
          <Input
            label="App identity"
            options={[['', 'Repository default'], ...Object.keys(d.cfg.apps)]}
            value={d.value.app}
            onChange={(v) => update({ app: v || null })}
          />
        )}
      </div>
      <Input
        label="Prompt override"
        rows={10}
        {...bind('prompt')}
        note="Applied over the base instructions for this role."
      />
      <p>
        {d.installation
          ? 'These settings apply across all projects.'
          : 'The next invocation picks up saved changes. Existing runs retain their settings.'}
      </p>
    </Sheet>
  )
}
function Memory({ name, close }) {
  const { project } = useApp()
  const text = useQuery('memory', { project: project.id, worker: name })
  return text === undefined ? null : <MemoryEdit name={name} close={close} text={text} />
}
function MemoryEdit({ text, name, close }) {
  const { act } = useApp()
  const [value, set] = useState(text)
  return (
    <Sheet
      name={name + ' memory'}
      close={close}
      footer={
        <Button tone="primary" onClick={() => act('memory', { worker: name, text: value }, close)}>
          Save to Git
        </Button>
      }
    >
      <Input
        label="Project notes"
        rows={18}
        value={value}
        onChange={set}
        note="The latest 12,000 characters are included in each invocation. Keep secrets out of memory."
      />
    </Sheet>
  )
}

export function Team() {
  const { state, project, act } = useApp()
  const model = useConfig()
  const { cfg, edit, draft } = model
  const [memory, view] = useState()
  const fresh = { harness: 'codex', role: 'Custom', model: '', effort: 'high', prompt: '', app: null }
  const agents = (group, staff, global = false) =>
    Object.entries(group).map(([name, value]) => {
      const profile =
        staff &&
        state.profiles.find((p) => p.role === name && p.project === (global ? '' : project.id) && p.managed)
      return (
        <div key={name} className="gl-line">
          <div className="gl-grow">
            <div className="gl-worker">
              <i style={{ background: paint(name) }} />
              {label(name)}
            </div>
            <p>
              {staff ? profile?.name || 'Profile not created' : value.role + ' · codex'} ·{' '}
              {value.model || 'Default model'} · {value.effort}
            </p>
            {!!value.prompt && <small>Custom instructions</small>}
          </div>
          {!staff && (
            <Button tone="small" onClick={() => view(name)}>
              Memory
            </Button>
          )}
          {staff &&
            (profile ? (
              <Button tone="small" onClick={() => host.newChat(profile.name)}>
                Chat
              </Button>
            ) : (
              <Button tone="small" onClick={() => act('profile', { role: name })}>
                Create profile
              </Button>
            ))}
          <Button
            tone="small"
            icon="edit"
            onClick={() => edit(staff ? 'staff' : 'workers', name, value, global)}
          >
            Edit
          </Button>
        </div>
      )
    })
  return (
    <>
      <Heading name="Team" note="Workers deliver project work. Staff manage the workflow.">
        <Button tone="primary" icon="plus" onClick={() => edit('workers', '', fresh)}>
          Add Worker
        </Button>
      </Heading>
      <Panel name="Workers" sub="One workspace for each card and Worker">
        {agents(cfg.workers, false)}
      </Panel>
      <Panel name="Project Staff" sub="Managed Hermes profiles">
        {agents(cfg.staff, true)}
      </Panel>
      <Panel name="Installation Staff" sub="Shared by every project">
        {agents(state.settings.staff, true, true)}
      </Panel>
      {draft && <AgentForm model={model} />}
      {memory && <Memory name={memory} close={() => view()} />}
    </>
  )
}

function PipelineEdit({ model }) {
  const { d, bind, commit, keyField, update } = editMap(model)
  const workers = Object.keys(d.cfg.workers)
  const normal = workers.filter((x) => d.cfg.workers[x].role !== 'Merger')
  const steps = d.value.steps
  return (
    <Sheet
      name={d.existing ? 'Edit pipeline' : 'New pipeline'}
      close={model.close}
      footer={<EditActions model={model} commit={commit} />}
    >
      {keyField}
      <h3>Steps</h3>
      {steps.map((s, i) => (
        <div className="gl-row" key={i}>
          <span>{i + 1}</span>
          <select
            className="gl-grow"
            aria-label={'Step ' + (i + 1)}
            value={s}
            onChange={(e) => update({ steps: steps.map((x, j) => (j === i ? e.target.value : x)) })}
          >
            {normal.map((w) => (
              <option key={w}>{w}</option>
            ))}
          </select>
          <Button
            disabled={i === 0}
            onClick={() => {
              const a = [...steps]
              ;[a[i - 1], a[i]] = [a[i], a[i - 1]]
              update({ steps: a })
            }}
          >
            Move up
          </Button>
          <Button
            icon="close"
            aria-label="Remove step"
            disabled={steps.length === 1}
            onClick={() => update({ steps: steps.filter((x, j) => j !== i) })}
          />
        </div>
      ))}
      <div>
        <Button icon="plus" onClick={() => update({ steps: [...steps, normal[0]] })}>
          Step
        </Button>
      </div>
      <Input
        label="After operator approval"
        note="Runs only for code deliveries, once all dependencies are closed."
        {...bind('delivery')}
        options={workers.filter((x) => !normal.includes(x))}
      />
    </Sheet>
  )
}
function Routes({ model }) {
  const { cfg, save } = model
  const [routes, set] = useState(Object.entries(cfg.routes))
  const [defaultName, choose] = useState(cfg.default_pipeline)
  return (
    <Panel
      name="Issue routing"
      sub="The first matching label selects the pipeline. The default covers the rest."
    >
      <div className="gl-pad">
        <Input
          label="Default pipeline"
          options={Object.keys(cfg.pipelines)}
          value={defaultName}
          onChange={choose}
        />
        {routes.map(([tag, v], i) => (
          <div key={i} className="gl-row">
            <input
              aria-label="Issue label"
              placeholder="Issue label"
              value={tag}
              onChange={(e) => {
                const a = copy(routes)
                a[i][0] = e.target.value
                set(a)
              }}
            />
            <Icon name="arrow" />
            <select
              aria-label="Pipeline"
              value={v}
              onChange={(e) => {
                const a = copy(routes)
                a[i][1] = e.target.value
                set(a)
              }}
            >
              {Object.keys(cfg.pipelines).map((k) => (
                <option key={k}>{k}</option>
              ))}
            </select>
            <Button
              icon="close"
              aria-label="Remove rule"
              onClick={() => set(routes.filter((_, k) => k !== i))}
            />
          </div>
        ))}
        <div className="gl-row">
          <Button icon="plus" onClick={() => set([...routes, ['', defaultName]])}>
            Rule
          </Button>
          <Button
            onClick={() =>
              save({ ...cfg, routes: Object.fromEntries(routes), default_pipeline: defaultName })
            }
          >
            Save routing
          </Button>
        </div>
      </div>
    </Panel>
  )
}
export function Pipelines() {
  const model = useConfig()
  const { project } = useApp()
  const { cfg, draft, edit } = model
  return (
    <>
      <Heading name="Pipelines" note="Cards capture the sequence on first start and on restart.">
        <Button
          tone="primary"
          icon="plus"
          onClick={() => edit('pipelines', '', cfg.pipelines[cfg.default_pipeline])}
        >
          New pipeline
        </Button>
      </Heading>
      {Object.entries(cfg.pipelines).map(([name, p]) => (
        <Panel
          key={name}
          name={name}
          action={
            <Button tone="small" icon="edit" onClick={() => edit('pipelines', name, p)}>
              Edit
            </Button>
          }
        >
          <div className="gl-flow">
            {[...p.steps, 'Operator', p.delivery].map((x, i) => (
              <React.Fragment key={i}>
                {i > 0 && <Icon name="arrow" />}
                <span style={{ borderBottomColor: paint(x) }}>{x}</span>
              </React.Fragment>
            ))}
          </div>
        </Panel>
      ))}
      <Routes key={project.revision} model={model} />
      {draft && <PipelineEdit model={model} />}
    </>
  )
}

function JobEdit({ model }) {
  const { d, bind, commit, keyField, update } = editMap(model)
  return (
    <Sheet
      name={d.existing ? 'Edit schedule' : 'New schedule'}
      close={model.close}
      footer={<EditActions model={model} commit={commit} />}
    >
      {keyField}
      <Input
        label="Agent"
        {...bind('agent')}
        options={[
          'GitHubManager',
          ...Object.keys(d.cfg.workers).filter((k) => d.cfg.workers[k].role !== 'Merger'),
        ]}
      />
      <Input
        label="Cron in UTC"
        {...bind('cron')}
        note="Five fields for minute, hour, day of month, month and day of week."
      />
      <Input label="Scheduled prompt" rows={8} {...bind('prompt')} />
      <Check checked={d.value.enabled} onChange={(v) => update({ enabled: v })}>
        Enabled
      </Check>
    </Sheet>
  )
}
export function Schedules() {
  const { state, project, act, ask } = useApp()
  const model = useConfig()
  const { cfg, draft, edit } = model
  return (
    <>
      <Heading name="Schedules" note="UTC cron expressions. Missed and overlapping occurrences are skipped.">
        <Button
          tone="primary"
          icon="plus"
          onClick={() =>
            edit('schedules', '', { agent: 'Architect', enabled: true, cron: '0 8 * * 1-5', prompt: '' })
          }
        >
          New schedule
        </Button>
      </Heading>
      <Panel name="Project jobs">
        {Object.entries(cfg.schedules).map(([name, value]) => {
          const due = state.schedules.find((x) => x.job === name && x.project === project.id)
          return (
            <div key={name} className="gl-line">
              <div className="gl-grow">
                <h4>
                  {name} · {label(value.agent)}
                </h4>
                <p>
                  <code>{value.cron}</code> UTC{due && ' · Next ' + format(due.due, true)}
                </p>
              </div>
              <Tag tone={value.enabled ? 'good' : 'dim'}>{value.enabled ? 'Enabled' : 'Off'}</Tag>
              <Button
                tone="small"
                disabled={!!project.paused || !state.cron.enabled}
                icon="play"
                onClick={() =>
                  ask(
                    'Run ' + name,
                    'Start one scheduled turn now. This can consume model credits and publish external changes.',
                    () => act('run', { job: name }),
                  )
                }
              >
                Run now
              </Button>
              <Button tone="small" icon="edit" onClick={() => edit('schedules', name, value)}>
                Edit
              </Button>
            </div>
          )
        })}
      </Panel>
      <Panel name="Recent occurrences">
        {state.occurrences.map((x) => (
          <div key={x.project + x.job + x.at} className="gl-line">
            <time>{format(x.at, true)}</time>
            <b className="gl-grow">{x.job}</b>
            <Tag value={x.outcome} />
            <small>{x.reason}</small>
          </div>
        ))}
        {!state.occurrences.length && <Empty>No occurrences yet.</Empty>}
      </Panel>
      {draft && <JobEdit model={model} />}
    </>
  )
}

function ProjectSettings() {
  const { project, act, perform, write, ask, select, announce, fail } = useApp()
  const [cfg, setConfig] = useState(copy(project.config))
  const patch = (value) => {
    check(null)
    setConfig(value)
  }
  const [raw, setRaw] = useState('')
  const [advanced, toggle] = useState(false)
  const bind = (key) => ({ value: cfg[key], onChange: (v) => patch({ ...cfg, [key]: v }) })
  const [verified, check] = useState(null)
  const setRepo = (i, key, v) => {
    const a = copy(cfg.repositories)
    a[i][key] = v
    patch({ ...cfg, repositories: a })
  }
  const backup = cfg.backup
  const setBackup = (key, v) => patch({ ...cfg, backup: { ...backup, [key]: v } })
  const save = () => {
    try {
      const data = advanced ? JSON.parse(raw) : cfg
      act('configure', { config: data, revision: project.revision })
    } catch (e) {
      fail(e)
    }
  }
  return (
    <Panel
      name="Project configuration"
      sub={'Committed to project Git · ' + id(project.revision)}
      action={
        <Button
          tone="small"
          onClick={() => {
            if (!advanced) setRaw(JSON.stringify(cfg, null, 2))
            toggle(!advanced)
          }}
        >
          {advanced ? 'Back to form' : 'Edit JSON'}
        </Button>
      }
    >
      <div className="gl-pad">
        {advanced ? (
          <Input
            rows={24}
            className="gl-mono"
            label="Full project document"
            value={raw}
            onChange={setRaw}
            note="Use JSON for additional App IDs, per-repository identities and other installations’ label-to-branch mappings in peers. Exclude credentials."
          />
        ) : (
          <>
            <div className="gl-form">
              <Input label="Project name" {...bind('name')} />
              <Input label="Operator account" {...bind('operator')} />
              <Input label="Intake label" {...bind('label')} />
              <Input label="Worker slots" type="number" min={1} {...bind('slots')} />
              <Input
                label="Outside contributions"
                {...bind('external_issues')}
                options={[
                  ['authorize', 'Require operator authorization'],
                  ['allow', 'Allow labeled issues'],
                ]}
              />
            </div>
            <Input label="Project instructions" rows={5} {...bind('instructions')} />
            <h3>Repositories</h3>
            {cfg.repositories.map((repo, i) => (
              <div className="gl-form" key={i}>
                <Input label="Repository" value={repo.name} onChange={(v) => setRepo(i, 'name', v)} />
                <Input label="Target branch" value={repo.branch} onChange={(v) => setRepo(i, 'branch', v)} />
                <Input
                  label="Default App"
                  value={repo.app}
                  options={Object.keys(cfg.apps)}
                  onChange={(v) => setRepo(i, 'app', v)}
                />
                <div className="gl-row">
                  <Button
                    tone="small"
                    disabled={cfg.repositories.length === 1}
                    onClick={() =>
                      patch({ ...cfg, repositories: cfg.repositories.filter((_, k) => k !== i) })
                    }
                  >
                    Remove
                  </Button>
                </div>
              </div>
            ))}
            <div>
              <Button
                icon="plus"
                tone="small"
                onClick={() =>
                  patch({
                    ...cfg,
                    repositories: [
                      ...cfg.repositories,
                      { name: '', branch: 'main', app: Object.keys(cfg.apps)[0] },
                    ],
                  })
                }
              >
                Repository
              </Button>
            </div>
            <h3>GitHub Apps</h3>
            <p>
              Imported keys go directly to Hermes and apply to every project using that App ID. Use
              localhost or HTTPS for the upload. Edit JSON to assign additional Apps.
            </p>
            {Object.entries(cfg.apps).map(([name, app]) => (
              <div className="gl-form" key={name}>
                {['slug', 'id', 'installation'].map((key) => (
                  <Input
                    key={key}
                    label={name + ' · ' + titleFor(key)}
                    type={key === 'slug' ? 'text' : 'number'}
                    value={app[key]}
                    onChange={(v) => patch({ ...cfg, apps: { ...cfg.apps, [name]: { ...app, [key]: v } } })}
                  />
                ))}
                <ImportKey appId={app.id} onSaved={() => check(null)} />
              </div>
            ))}
            <div className="gl-row">
              <Button
                icon="check"
                onClick={() => perform(async () => check(await write('verify', { config: cfg })))}
              >
                Verify access
              </Button>
              <VerifiedApps checks={verified} />
            </div>
            <h3>Configuration backup</h3>
            <Check
              checked={!!backup}
              onChange={(v) =>
                patch({
                  ...cfg,
                  backup: v
                    ? { name: '', app: Object.keys(cfg.apps)[0], branch: 'main', backup: 'galere/active' }
                    : null,
                })
              }
            >
              Back up configuration and Worker memory in a dedicated GitHub repository
            </Check>
            {backup && (
              <div className="gl-form">
                <Input
                  label="Configuration repository"
                  placeholder="owner/config"
                  value={backup.name}
                  onChange={(v) => setBackup('name', v)}
                />
                <Input
                  label="App"
                  options={Object.keys(cfg.apps)}
                  value={backup.app}
                  onChange={(v) => setBackup('app', v)}
                />
                <Input label="Merge from" value={backup.branch} onChange={(v) => setBackup('branch', v)} />
                <Input label="Back up to" value={backup.backup} onChange={(v) => setBackup('backup', v)} />
              </div>
            )}
          </>
        )}
        <div className="gl-row">
          <Button tone="primary" onClick={save}>
            Save to Git
          </Button>
          {project.config.backup && (
            <Button
              onClick={() =>
                perform(async () => {
                  const error = await write('sync', { project: project.id })
                  announce({ text: error || 'Synchronized with GitHub', error: !!error })
                })
              }
            >
              Sync now
            </Button>
          )}
          <span className="gl-spacer" />
          <Button
            tone="dangerText"
            onClick={() =>
              ask(
                'Remove project',
                'Stop work, delete managed project profiles and release local files. Back up your configuration first. Remote repositories stay untouched.',
                () => act('remove', {}, () => select('')),
              )
            }
          >
            Remove project
          </Button>
        </div>
        {project.sync_message && <div className="gl-callout">{project.sync_message}</div>}
      </div>
    </Panel>
  )
}
function titleFor(key) {
  return { slug: 'App slug', id: 'App ID', installation: 'Installation ID' }[key]
}

function Limits() {
  const { state, act } = useApp()
  const [value, set] = useState(copy(state.settings))
  const fields = {
    memory_mib: 'Available memory floor (MiB)',
    disk_mib: 'Free disk floor (MiB)',
    cpu_percent: 'CPU ceiling (%)',
    retries: 'Resend attempts',
    run_minutes: 'Run timeout (min)',
    miss_limit: 'Misses before repair',
    miss_minutes: 'Miss window (min)',
    detail_days: 'Detail retention (days)',
    detail_mib: 'Detail budget (MiB)',
  }
  const tech = value.technician
  const update = (patch) => set({ ...value, technician: { ...tech, ...patch } })
  return (
    <Panel
      name="Machine and retention"
      sub="Across all projects. A zero resource threshold disables that check."
    >
      <div className="gl-pad">
        <div className="gl-form">
          {Object.entries(fields).map(([k, name]) => (
            <Input
              key={k}
              label={name}
              type="number"
              min={0}
              value={value[k]}
              onChange={(v) => set({ ...value, [k]: v })}
            />
          ))}
        </div>
        {value.run_minutes > 55 && (
          <p>GitHub App tokens expire after one hour. Long turns may lose repository access.</p>
        )}
        <Check checked={tech.enabled} onChange={(enabled) => update({ enabled })}>
          Run periodic Technician checks in addition to incident recovery
        </Check>
        <Input label="Technician cron in UTC" value={tech.cron} onChange={(cron) => update({ cron })} />
        <Input
          label="Technician scheduled prompt"
          rows={3}
          value={tech.prompt}
          onChange={(prompt) => update({ prompt })}
        />
        <div>
          <Button
            tone="primary"
            onClick={() => act('settings', { settings: { ...value, staff: state.settings.staff } })}
          >
            Save installation settings
          </Button>
        </div>
      </div>
    </Panel>
  )
}

export function Settings() {
  const { state, project, act, open, ask } = useApp()
  const enabled = state.cron.enabled
  return (
    <>
      <Heading name="Settings" note={'Galère ' + state.version + ' · shared Hermes installation'}>
        <Button icon="plus" onClick={() => open('wizard')}>
          Connect a project
        </Button>
      </Heading>
      <Panel name="Hermes scheduler" sub={'Last pulse ' + format(state.pulse, true)}>
        <div className="gl-line">
          <div className="gl-grow">
            <b>{enabled ? 'Checking every minute' : 'Scheduling disabled'}</b>
            <p>Runs while the Hermes gateway is active. Closing this page has no effect.</p>
          </div>
          {enabled ? (
            <Button
              onClick={() =>
                ask(
                  'Disable scheduler',
                  'This removes the installation cron job. Running Workers can finish. No new work starts until you re-enable scheduling.',
                  () => act('scheduler', { enabled: false }),
                )
              }
            >
              Disable
            </Button>
          ) : (
            project && <Button onClick={() => open('activation', { project: project.id })}>Enable</Button>
          )}
        </div>
        <div className="gl-line">
          {Object.entries(state.prerequisites).map(([name, ok]) => (
            <Tag key={name} tone={ok ? 'good' : 'red'}>
              {name}
              {ok ? '' : ' missing'}
            </Tag>
          ))}
          <Button onClick={() => act('check_tools')}>Check Codex</Button>
          <button className="gl-text-btn" onClick={() => open('guide')}>
            Setup guide
          </button>
        </div>
      </Panel>
      {project && <ProjectSettings key={project.revision} />}
      <Limits key={JSON.stringify(state.settings)} />
      <Panel name="Repair notebook" sub="Local proposals stay separate from the installed plugin.">
        {!state.repairs.length && <Empty>No repairs recorded.</Empty>}
        {state.repairs.map((x) => (
          <details key={x.id} className="gl-pad">
            <summary>
              {x.title} · {x.status} · {format(x.created, true)}
            </summary>
            <Pairs items={Object.entries(x.details).map(([k, v]) => [k, String(v)])} />
          </details>
        ))}
      </Panel>
    </>
  )
}
