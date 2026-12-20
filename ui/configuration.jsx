import React, { useEffect, useState } from 'react'
import { host } from '@hermes/plugin-sdk'
import {
  Button,
  Check,
  Doc,
  Empty,
  Heading,
  Help,
  Icon,
  Input,
  IntakeOff,
  hasIntake,
  LogLink,
  RunLink,
  Panel,
  Problem,
  Sheet,
  Tag,
  copy,
  format,
  label,
  paint,
  roles,
  useApp,
  useQuery,
  useDirty,
  useDismiss,
  skipReason,
} from './common'
import { validLabel } from './setup'
import { PipelineList, refactorWorker, inputOf } from './pipelines'

const description = {
  GitHubManager: 'Checks issues, comments and approvals. Creates cards and keeps them aligned with GitHub.',
  ProjectManager: 'Discuss team settings, prompts and pipelines in chat. Has no scheduled turn.',
  Technician: 'Checks system health, recovers stalled work and calls the Repair Service when needed.',
  RepairService: 'Investigates failures and records local fixes for this installation.',
  Developer: 'Publishes a change for review or sends a report to the Architect.',
  Reviewer: 'Checks a delivery or challenges the Architect’s assessment of the whole goal.',
  Merger: 'Merges approved changes in dependency order.',
  Architect: 'Orders objectives, discusses reports with you and updates the project plan.',
  Custom: 'Define the work in this Worker’s prompt and assign it to a pipeline or schedule.',
}
export const validName = (name) => /^[a-zA-Z][a-zA-Z0-9_-]{0,47}$/.test(name)
const nameHelp = 'Start with a letter. Use up to 48 letters, digits, underscores or hyphens.'

function useConfig() {
  const { project, state, act } = useApp()
  const [draft, setDraft] = useState()
  const edit = (key, name, value, installation = false) =>
    setDraft({
      name,
      key,
      existing: !!name,
      original: name,
      installation,
      value: copy(value),
      initial: value,
      cfg: project.config,
      revision: project.revision,
      settings: state.settings,
    })
  const close = () => setDraft()
  const changed =
    !!draft &&
    (draft.original !== draft.name || JSON.stringify(draft.initial) !== JSON.stringify(draft.value))
  const dismiss = useDismiss(changed, close)
  const save = (value, done = close, revision = draft?.revision || project.revision, onError) =>
    act('configure', { config: value, revision }, done, onError)
  return { cfg: project.config, draft, edit, save, close, setDraft, dismiss }
}

function useEditMap(model) {
  const { focusInvalid, state } = useApp()
  const { draft: d, setDraft, save } = model
  const pinned =
    d.existing && d.key === 'workers'
      ? state.cards.filter(
          (row) =>
            !row.closed &&
            Object.values(row.snapshot?.pipelines || {}).some((p) =>
              Object.values(p.states).some((s) => s.worker === d.original),
            ),
        )
      : []
  const [error, setError] = useState('')
  const [issues, mark] = useState({})
  const update = (patch) => {
    mark({})
    setDraft({ ...d, value: { ...d.value, ...patch } })
  }
  const bind = (key) => ({ value: d.value[key], error: issues[key], onChange: (v) => update({ [key]: v }) })
  const showFields = (e) => {
    const prefix = d.key + '.' + d.name.trim() + '.'
    const fields = Object.entries(e.fields || {}).filter(([k]) => k.startsWith(prefix))
    if (!fields.length) return false
    mark(Object.fromEntries(fields.map(([k, v]) => [k.slice(prefix.length), v])))
    focusInvalid()
    return true
  }
  const keyField = (
    <Input
      label="Name"
      note={
        d.existing
          ? d.key === 'workers'
            ? 'Renaming updates pipelines, schedules and App assignments. Started cards and memory keep the previous name.'
            : 'Names are fixed because other settings refer to them.'
          : nameHelp
      }
      value={d.name}
      disabled={d.existing && d.key !== 'workers'}
      onChange={(v) => {
        setError('')
        setDraft({ ...d, name: v })
      }}
      error={error}
    />
  )
  const commit = (remove = false) => {
    const name = d.name.trim()
    if ((!d.existing || name !== d.original) && !remove) {
      const error = !validName(name)
        ? nameHelp
        : Object.hasOwn(d.cfg[d.key], name)
          ? 'This name is in use. Choose a different name.'
          : d.key === 'workers' && Object.hasOwn(roles, name)
            ? 'This name belongs to Staff. Choose a different Worker name.'
            : ''
      if (error) {
        setError(error)
        focusInvalid()
        return
      }
    }
    const cfg = copy(d.cfg)
    if (remove) delete cfg[d.key][d.original]
    else if (d.key === 'workers' && d.existing && name !== d.original)
      refactorWorker(cfg, d.original, name, d.value, pinned.length > 0)
    else cfg[d.key] = { ...cfg[d.key], [name]: d.value }
    save(cfg, model.close, d.revision, showFields)
  }
  return { d, update, bind, keyField, commit, showFields, pinned }
}

function assignments(cfg, name) {
  return [
    ...Object.entries(cfg.pipelines)
      .filter(([, p]) => Object.values(p.states).some((s) => s.worker === name))
      .map(([k]) => 'Pipeline ' + k),
    ...Object.entries(cfg.schedules)
      .filter(([, j]) => j.agent === name)
      .map(([k, j]) => 'Schedule ' + k + (j.enabled ? '' : ' (off)')),
    ...cfg.repositories.filter((r) => Object.hasOwn(r.identities, name)).map((r) => 'Identity on ' + r.name),
  ]
}
function usedBy(d) {
  if (!d.existing) return []
  if (d.key === 'workers') return assignments(d.cfg, d.original)
  return []
}
function References({ draft }) {
  const uses = usedBy(draft)
  return uses.length ? (
    <div className="gl-advice">
      <b>In use · {uses.join(' · ')}</b>
      <p>
        Before deleting this Worker, change its assignments in Pipelines, Schedules or Settings → Project.
      </p>
    </div>
  ) : null
}
function EditActions({ model, commit, allowDelete = true }) {
  const { ask } = useApp()
  const { draft: d, dismiss } = model
  const warning = {
    workers:
      'First remove this Worker from pipelines, schedules and repository identities. In-progress cards still reference the Worker and may need a restart. Its saved memory remains in project Git.',
    schedules: 'Stop future scheduled turns. This leaves any current run and its history in place.',
  }[d.key]
  return (
    <>
      {d.existing && allowDelete && (
        <Button
          tone="dangerText"
          disabled={!!usedBy(d).length}
          onClick={() => ask('Delete ' + d.name, warning, () => commit(true))}
        >
          Delete
        </Button>
      )}
      <span className="gl-spacer" />
      <Button onClick={dismiss}>Cancel</Button>
      <Button tone="primary" onClick={() => commit(false)}>
        Save changes
      </Button>
    </>
  )
}

function AgentForm({ model }) {
  const { act } = useApp()
  const { d, bind, commit, keyField, update, showFields, pinned } = useEditMap(model)
  const isStaff = d.key === 'staff'
  const renaming = d.name.trim() !== d.original
  const save = d.installation
    ? () =>
        act(
          'settings',
          {
            settings: { ...d.settings, staff: { ...d.settings.staff, [d.name]: d.value } },
            expected: d.settings,
          },
          model.close,
          showFields,
        )
    : commit
  return (
    <Sheet
      name={d.existing ? label(d.name) : 'Add Worker'}
      close={model.dismiss}
      footer={<EditActions model={model} commit={save} allowDelete={!isStaff && !pinned.length} />}
    >
      <div className={d.installation ? 'gl-callout' : 'gl-stack'}>
        {d.installation ? 'Shared across every project. ' : ''}
        {description[isStaff ? d.name : d.value.role]}
      </div>
      <References draft={d} />
      <div className="gl-form">
        {!isStaff && keyField}
        {!!pinned.length && (
          <div className="gl-advice" role="status">
            <strong>
              {pinned.length} open {pinned.length === 1 ? 'card uses' : 'cards use'} {d.original}.
            </strong>{' '}
            {renaming ? (
              <>
                New assignments will use {d.name.trim() || 'the new name'}. Galère will keep {d.original} and
                its App assignments for open cards. You can remove this Worker after those cards close.
              </>
            ) : (
              <>
                Keep the role while these cards are open. Rename the Worker to give future assignments a
                different role.
              </>
            )}
          </div>
        )}
        {!isStaff && (
          <Input
            label="Role"
            note="Sets the base instructions. Each pipeline step defines the assignment and possible results."
            {...bind('role')}
            disabled={!!pinned.length && !renaming}
            options={['Developer', 'Reviewer', 'Merger', 'Architect', 'Custom']}
          />
        )}
        {isStaff ? (
          <Input
            label="Hermes provider"
            note="Use a provider configured for this profile."
            {...bind('provider')}
            placeholder="Profile default"
          />
        ) : (
          <Input
            label="Harness"
            note={
              <>
                The <Doc topic="workers">program that runs this Worker</Doc> on the gateway.
              </>
            }
            options={['codex']}
            {...bind('harness')}
          />
        )}
        <Input
          label="Model"
          note={
            <>
              Use a <Doc topic="model">model ID</Doc> or leave blank for the default.
            </>
          }
          placeholder={isStaff ? 'Profile default' : 'Codex default'}
          {...bind('model')}
        />
        <Input
          label="Reasoning"
          note="Choose an effort level supported by this model. More effort can cost more."
          options={['none', 'minimal', 'low', 'medium', 'high', 'xhigh']}
          {...bind('effort')}
        />
        {!isStaff && (
          <Input
            label="App identity"
            note="Use a specific bot across repositories. A repository’s per-agent assignment takes precedence."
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
        note="Added to the base instructions for this role. Keep secrets out of prompts."
        maxLength={32000}
      />
      <p>
        {d.installation
          ? 'Saved in this installation’s settings. Existing turns keep their configuration.'
          : 'Saved to project Git. The next turn uses these settings. Add new Workers to a pipeline or schedule to assign work.'}
      </p>
    </Sheet>
  )
}
function Memory({ name, close }) {
  const { project } = useApp()
  const text = useQuery('memory', { project: project.id, worker: name })
  return text === undefined ? (
    <Sheet name={name + ' memory'} close={close}>
      <p role="status">Loading notes…</p>
    </Sheet>
  ) : (
    <MemoryEdit name={name} close={close} text={text} />
  )
}
function MemoryEdit({ text, name, close }) {
  const { act } = useApp()
  const [base] = useState(text)
  const [value, set] = useState(text)
  const dismiss = useDismiss(base !== value, close)
  const size = new TextEncoder().encode(value).length
  return (
    <Sheet
      name={name + ' memory'}
      close={dismiss}
      footer={
        <>
          <Button onClick={dismiss}>Cancel</Button>
          <Button
            tone="primary"
            disabled={base === value || size > 256000}
            onClick={() => act('memory', { worker: name, text: value, expected: base }, close)}
          >
            Save to Git
          </Button>
        </>
      }
    >
      <p>
        <Doc topic="memory">Worker memory</Doc> follows {name} across tasks in this project. Saving replaces
        its current notes in project Git and any synced backup. Keep secrets out of memory.
      </p>
      <Input
        label="Project notes"
        rows={18}
        value={value}
        onChange={set}
        note="Only the last 12,000 characters go into task and scheduled prompts. The file can hold up to 256 KB."
        error={size > 256000 ? 'Shorten these notes to 256 KB or less.' : undefined}
      />
    </Sheet>
  )
}

export function Team() {
  const { state, project, act, fail } = useApp()
  const model = useConfig()
  const { cfg, edit, draft } = model
  const [memory, view] = useState()
  const fresh = { harness: 'codex', role: 'Custom', model: '', effort: 'high', prompt: '', app: null }
  const agents = (group, staff, global = false) =>
    Object.entries(group).map(([name, value]) => {
      const assigned = staff ? [] : assignments(cfg, name)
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
            <p>{description[staff ? name : value.role]}</p>
            <p>
              {staff ? profile?.name || 'Profile not created' : value.role + ' · codex'} ·{' '}
              {value.model || 'Default model'} · {value.effort}
            </p>
            {!staff && <small>{assigned.join(' · ') || 'Unassigned · add to a pipeline or schedule'}</small>}
            {!!value.prompt && (
              <div>
                <small>Custom instructions</small>
              </div>
            )}
          </div>
          {!staff && (
            <Button tone="small" aria-label={'Memory · ' + label(name)} onClick={() => view(name)}>
              Memory
            </Button>
          )}
          {staff &&
            (profile ? (
              <Button
                tone="small"
                aria-label={'Chat with ' + label(name)}
                onClick={async () => {
                  try {
                    await host.newChat(profile.name)
                  } catch {
                    fail(
                      new Error(
                        'Could not open chat. Select the Hermes profile ' +
                          profile.name +
                          ' in Chats and try again.',
                      ),
                    )
                  }
                }}
              >
                Chat
              </Button>
            ) : (
              <Button
                tone="small"
                aria-label={'Create profile · ' + label(name)}
                onClick={() => act('profile', { role: name })}
              >
                Create profile
              </Button>
            ))}
          <Button
            tone="small"
            icon="edit"
            aria-label={'Edit ' + label(name)}
            onClick={() => edit(staff ? 'staff' : 'workers', name, value, global)}
          >
            Edit
          </Button>
        </div>
      )
    })
  return (
    <>
      <Heading
        name="Team"
        note={
          <>
            <Doc topic="workers">Workers</Doc> use Codex to do project work. <Doc topic="staff">Staff</Doc>{' '}
            are Hermes profiles that manage the workflow.
          </>
        }
      >
        <Button tone="primary" icon="plus" onClick={() => edit('workers', '', fresh)}>
          Add Worker
        </Button>
      </Heading>
      <Panel
        name="Workers"
        sub={
          <>
            A Worker keeps one <Doc topic="workspace">workspace</Doc> per card.{' '}
            <Doc topic="memory">Memory</Doc> carries project notes across runs. Changes take effect next turn.
          </>
        }
      >
        {agents(cfg.workers, false)}
      </Panel>
      <Panel
        name="Project Staff"
        sub={
          <>
            Starting automation creates these Hermes profiles. Create one now to chat before starting. Check
            each profile’s <Doc topic="profiles">model access</Doc> in Hermes.
          </>
        }
      >
        {agents(cfg.staff, true)}
      </Panel>
      <Panel
        name="Installation Staff"
        sub="Updates to these profiles affect every project. Choose when the Technician runs in Settings → Installation."
      >
        {agents(state.settings.staff, true, true)}
      </Panel>
      {draft && <AgentForm model={model} />}
      {memory && <Memory name={memory} close={() => view()} />}
    </>
  )
}

function Routes({ model }) {
  const { cfg, save } = model
  const normal = Object.keys(cfg.pipelines).filter((name) => inputOf(cfg.pipelines[name]) === 'task')
  const objectives = Object.keys(cfg.pipelines).filter((name) => inputOf(cfg.pipelines[name]) === 'objective')
  const { project, focusInvalid } = useApp()
  const [draft, set] = useState()
  const [errors, mark] = useState({})
  const savedRules = Object.entries(cfg.routes)
  const { routes, fallback, umbrella } = draft || {
    routes: savedRules,
    fallback: cfg.default_pipeline,
    umbrella: cfg.umbrella_pipeline,
  }
  const dirty =
    JSON.stringify(routes) !== JSON.stringify(savedRules) ||
    fallback !== cfg.default_pipeline ||
    umbrella !== cfg.umbrella_pipeline
  const stale = draft && draft.revision !== project.revision
  useDirty(dirty)
  const update = (next, choice = fallback, plan = umbrella) => {
    mark({})
    set({ routes: next, fallback: choice, umbrella: plan, revision: draft?.revision || project.revision })
  }
  const edit = (index, column, value) => {
    const entries = copy(routes)
    entries[index][column] = value
    update(entries)
  }
  const reset = () => {
    set()
    mark({})
  }
  const submit = () => {
    const seen = new Set()
    const issues = {}
    const entries = routes.map(([tag, v], i) => {
      const clean = tag.trim()
      if (!validLabel(clean)) issues[i] = 'Use a label of 1–50 characters without a comma.'
      else if (clean.toLowerCase() === 'umbrella') issues[i] = 'The umbrella label has its own rule above.'
      else if (seen.has(clean.toLowerCase()))
        issues[i] = 'This label already has a rule. Remove one or choose a different label.'
      seen.add(clean.toLowerCase())
      return [clean, v]
    })
    if (Object.keys(issues).length) {
      mark(issues)
      focusInvalid()
      return
    }
    save(
      {
        ...cfg,
        routes: Object.fromEntries(entries),
        default_pipeline: fallback,
        umbrella_pipeline: umbrella,
      },
      reset,
      draft.revision,
    )
  }
  return (
    <Panel
      name="Issue routing"
      sub={
        <>
          The <Doc topic="intake">intake label</Doc> <b>{cfg.label}</b> brings issues into this project. The
          additional <Doc topic="planning">umbrella label</Doc> takes precedence. For other issues the first
          matching <Doc topic="routing">routing rule</Doc> below chooses the pipeline.
        </>
      }
    >
      <div className="gl-pad">
        {stale && (
          <Problem>
            Project settings changed while you were editing. Keep a copy of your rules, then reload them to
            see the latest pipelines.
          </Problem>
        )}
        <Input
          label="Umbrella pipeline"
          note={cfg.label + ' + umbrella · Checked before all other labels.'}
          options={objectives}
          value={umbrella}
          onChange={(v) => update(routes, fallback, v)}
        />
        {routes.map(([tag, v], i) => (
          <div key={i} className="gl-row gl-filters">
            <Input
              label={'Issue label ' + (i + 1)}
              value={tag}
              placeholder="performance"
              error={errors[i]}
              onChange={(v) => edit(i, 0, v)}
            />
            <Input label={'Pipeline ' + (i + 1)} options={normal} value={v} onChange={(x) => edit(i, 1, x)} />
            {routes.length > 1 && (
              <Button
                aria-label={'Move up · rule ' + (i + 1)}
                disabled={!i}
                onClick={() => {
                  const next = [...routes]
                  next.splice(i - 1, 0, ...next.splice(i, 1))
                  update(next)
                }}
              >
                Move up
              </Button>
            )}
            <Button
              aria-label={'Remove rule ' + (i + 1)}
              tone="ghost"
              onClick={() => update(routes.filter((_, k) => k !== i))}
            >
              Remove
            </Button>
          </div>
        ))}
        <Input
          label="Default pipeline"
          note="Used when no rule matches. It’s also the initial choice for manually created cards."
          options={normal}
          value={fallback}
          onChange={(x) => update(routes, x)}
        />
        <div className="gl-row">
          <Button icon="plus" onClick={() => update([...routes, ['', fallback]])}>
            Add rule
          </Button>
          {(dirty || stale) && <Button onClick={reset}>{stale ? 'Reload rules' : 'Discard edits'}</Button>}
          <Button tone="primary" disabled={!dirty || stale} onClick={submit}>
            Save routing
          </Button>
        </div>
      </div>
    </Panel>
  )
}
export function Pipelines() {
  const model = useConfig()
  return (
    <>
      <PipelineList model={model} validName={validName} nameHelp={nameHelp} />
      <Routes model={model} />
    </>
  )
}

export function Cron({ value, onChange, error }) {
  const { read } = useApp()
  const [preview, set] = useState()
  useEffect(() => {
    let active = true
    const update = setTimeout(async () => {
      try {
        const dates = await read('schedule_preview', { cron: value })
        if (active) set({ value, dates })
      } catch (e) {
        if (active) set({ value, error: e.message })
      }
    }, 280)
    return () => {
      active = false
      clearTimeout(update)
    }
  }, [value])
  const result = preview?.value === value ? preview : null
  return (
    <div className="gl-stack">
      <Input
        label="Cron in UTC"
        value={value}
        onChange={onChange}
        error={error || result?.error}
        note={
          <>
            <Doc topic="cron">Cron expressions</Doc> use five fields in order — minute, hour, day of month,
            month, day of week. Use * for every value. The schedule stays in UTC when local clocks change.
          </>
        }
      />
      <div className="gl-row">
        {[
          ['Every 10 minutes', '*/10 * * * *'],
          ['Hourly', '0 * * * *'],
          ['Weekdays at 08:00 UTC', '0 8 * * 1-5'],
        ].map(([label, cron]) => (
          <Button key={cron} tone="small" onClick={() => onChange(cron)}>
            {label}
          </Button>
        ))}
      </div>
      <div role="status">
        {result?.dates ? (
          <div className="gl-advice gl-stack">
            <b>Next three times if enabled · {Intl.DateTimeFormat().resolvedOptions().timeZone}</b>
            {result.dates.map((at) => (
              <span key={at}>{format(at, true)}</span>
            ))}
          </div>
        ) : result?.error ? null : (
          'Checking times…'
        )}
      </div>
    </div>
  )
}

function JobEdit({ model }) {
  const { d, bind, commit, keyField, update } = useEditMap(model)
  return (
    <Sheet
      name={d.existing ? 'Edit schedule' : 'New schedule'}
      close={model.dismiss}
      footer={<EditActions model={model} commit={commit} />}
    >
      {keyField}
      <Input
        label="Agent"
        note={
          description[d.value.agent === 'GitHubManager' ? d.value.agent : d.cfg.workers[d.value.agent]?.role]
        }
        {...bind('agent')}
        onChange={(agent) =>
          update({ agent, assignment: d.cfg.workers[agent]?.role === 'Architect' ? 'plan' : 'routine' })
        }
        options={[
          ['GitHubManager', 'GitHub Manager'],
          ...Object.keys(d.cfg.workers).filter((k) => d.cfg.workers[k].role !== 'Merger'),
        ]}
      />
      {d.value.agent !== 'GitHubManager' && (
        <Input
          label="Scheduled assignment"
          value={
            d.value.assignment || (d.cfg.workers[d.value.agent]?.role === 'Architect' ? 'plan' : 'routine')
          }
          onChange={(assignment) => update({ assignment })}
          options={[
            ['routine', 'Run the scheduled prompt'],
            ['plan', 'Review project plans and priorities'],
          ]}
          note="A project review compares all objectives and checks for integration problems. Card assessments run separately."
        />
      )}
      <Cron {...bind('cron')} />
      <Input
        label="Scheduled prompt"
        note="Extra instructions for this job only. Each run starts a new session. Keep secrets out of prompts."
        rows={4}
        maxLength={32000}
        {...bind('prompt')}
      />
      <Check checked={d.value.enabled} onChange={(v) => update({ enabled: v })}>
        Run automatically on this schedule
      </Check>
      {(d.value.assignment
        ? d.value.assignment === 'plan'
        : d.cfg.workers[d.value.agent]?.role === 'Architect') && (
        <Panel
          name="Extra planning triggers"
          sub="These use the same job, limits and skip-if-running rule. Each umbrella still progresses through its own pipeline when this job is off."
        >
          <div className="gl-pad">
            <Check
              checked={d.value.on_evidence ?? true}
              disabled={!d.value.enabled}
              onChange={(v) => update({ on_evidence: v })}
            >
              Revisit project priorities when new evidence arrives during active work
            </Check>
            <Check
              checked={d.value.on_idle ?? true}
              disabled={!d.value.enabled}
              onChange={(v) => update({ on_idle: v })}
            >
              Review the plan sooner when new evidence leaves the queue idle
            </Check>
            <p>
              Each change triggers at most one pass. <Doc topic="planning">How project planning works</Doc>
            </p>
          </div>
        </Panel>
      )}
      <p>Saving updates project Git. Run now can start a single turn even if automatic runs are off.</p>
    </Sheet>
  )
}
export function Schedules() {
  const { state, project, act, ask, go, live } = useApp()
  const model = useConfig()
  const { cfg, draft, edit } = model
  const reason = state.hermes_paused
    ? 'Hermes is paused. Resume it before running jobs.'
    : project.paused
      ? 'Start the project in Overview to run jobs.'
      : !state.cron.enabled
        ? 'Enable the scheduler in Settings → Installation to run jobs.'
        : ''
  return (
    <>
      <Heading
        name="Schedules"
        note={
          <>
            Times are shown in your local time zone. The <Doc topic="scheduler">scheduler</Doc> skips missed
            or overlapping runs without creating a backlog.
          </>
        }
      >
        <Button
          tone="primary"
          icon="plus"
          onClick={() =>
            edit('schedules', '', {
              agent:
                Object.values(cfg.schedules).find((j) => j.assignment === 'plan')?.agent ||
                Object.keys(cfg.workers).find((name) => cfg.workers[name].role === 'Architect') ||
                'GitHubManager',
              assignment: 'routine',
              enabled: true,
              cron: '0 8 * * *',
              prompt: '',
            })
          }
        >
          New schedule
        </Button>
      </Heading>
      {(reason || !live) && (
        <div className="gl-row gl-advice">
          {reason || 'The gateway hasn’t checked in recently. Automatic runs may be delayed.'}
          {project.paused && !state.hermes_paused ? (
            <Button onClick={() => go('Overview')}>Open Overview</Button>
          ) : (
            <Button onClick={() => go('Settings', 'Installation')}>View installation</Button>
          )}
        </div>
      )}
      {!hasIntake(cfg) && !!Object.keys(cfg.schedules).length && (
        <div className="gl-advice">
          <IntakeOff />
        </div>
      )}
      <Panel
        name="Project jobs"
        sub="Run now requests one turn. It leaves the schedule unchanged, even for jobs marked Off."
      >
        {!Object.keys(cfg.schedules).length && (
          <Empty>No project jobs. Add a GitHub Manager schedule to scan for issues and approvals.</Empty>
        )}
        {Object.entries(cfg.schedules).map(([name, value]) => {
          const due = state.schedules.find((x) => x.job === name && x.project === project.id)
          const active = state.active.find((r) => r.project === project.id && r.job === name)
          const status = !value.enabled
            ? 'Off'
            : project.paused
              ? 'Paused'
              : !live
                ? 'Waiting for scheduler'
                : 'Enabled'
          return (
            <div key={name} className="gl-line">
              <div className="gl-grow">
                <h4>
                  {name} · {label(value.agent)}
                </h4>
                <p>{description[cfg.workers[value.agent]?.role || value.agent]}</p>
                {value.assignment === 'plan' && (
                  <p>
                    {value.enabled
                      ? 'New evidence ' +
                        (value.on_evidence ? 'on' : 'off') +
                        ' · Idle queue ' +
                        (value.on_idle ? 'on' : 'off') +
                        '. '
                      : 'Automatic planning triggers are off. '}
                    Each umbrella has its own assessment. <Doc topic="planning">Planning triggers</Doc>
                  </p>
                )}
                <p>
                  <code>{value.cron}</code> UTC
                  {status === 'Enabled' && due && ' · Next ' + format(due.due, true) + ' local time'}
                </p>
              </div>
              <Tag tone={status === 'Enabled' ? 'good' : 'dim'}>{status}</Tag>
              {active && (
                <RunLink run={active.id}>
                  {active.awaiting_collection ? 'Reply received · View log' : 'Running · View log'}
                </RunLink>
              )}
              <Button
                tone="small"
                aria-label={'Run now · ' + name}
                disabled={!!reason}
                icon="play"
                onClick={() =>
                  ask(
                    'Run ' + name,
                    'Start one turn of ' +
                      label(value.agent) +
                      ' on ' +
                      cfg.name +
                      ' now. This can consume model credits and publish external changes. If busy, this run is skipped.',
                    () => act('run', { job: name }),
                    'primary',
                  )
                }
              >
                Run now
              </Button>
              <Button
                tone="small"
                icon="edit"
                aria-label={'Edit schedule ' + name}
                onClick={() => edit('schedules', name, value)}
              >
                Edit
              </Button>
            </div>
          )
        })}
      </Panel>
      <Panel
        name="Recent runs and skips"
        sub="This project and installation jobs · latest 50 occurrences"
        action={<LogLink action="pulse">View scheduler log</LogLink>}
      >
        {state.occurrences.map((x) => (
          <div key={x.project + x.job + x.at} className="gl-line">
            <time>{format(x.at, true)}</time>
            <b className="gl-grow">
              {x.job}
              {!x.project && ' · Installation'}
            </b>
            <Tag value={x.outcome} />
            <small>{skipReason(x.reason)}</small>
            {x.run && <RunLink run={x.run} />}
          </div>
        ))}
        {!state.occurrences.length && <Empty>No runs yet. Scheduled and manual runs will appear here.</Empty>}
      </Panel>
      {draft && <JobEdit model={model} />}
    </>
  )
}
