import React, { useEffect, useState } from 'react'
import { host } from '@hermes/plugin-sdk'
import {
  Button,
  Check,
  Doc,
  Empty,
  HarnessGuide,
  Heading,
  Help,
  Icon,
  Input,
  IntakeOff,
  hasIntake,
  harnessNames,
  LogLink,
  RunLink,
  Panel,
  Problem,
  Sheet,
  EditSheet,
  Tag,
  copy,
  format,
  label,
  paint,
  roles,
  useApp,
  useQuery,
  useDismiss,
} from './common'
import { StaffModels, StaffSelection } from './staff-models'
import { refactorWorker } from './pipelines'
import { validName, nameHelp } from './pipeline-draft.mjs'
export { validName }

const description = {
  GitHubManager: 'Checks issues, comments and approvals. Creates cards and keeps them aligned with GitHub.',
  ProjectManager: 'Helps with team settings, prompts and pipelines on request. Has no scheduled turn.',
  Technician: 'Checks system health, recovers stalled work and calls the Repair Service when needed.',
  RepairService: 'Investigates failures and records local fixes for this installation.',
  Developer: 'Publishes a change for review or sends a report to the Architect.',
  Reviewer: 'Checks a delivery or challenges the Architect’s assessment of the whole goal.',
  Architect: 'Orders objectives, discusses reports with you and updates the project plan.',
  Custom: 'Define the work in this Worker’s prompt and assign it to an operation or schedule.',
}

function useConfig(workflow) {
  const { project, state, read, perform } = useApp()
  const cfg = workflow?.cfg || project?.config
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
      cfg,
      revision: workflow?.revision || project?.revision,
      settings: state.settings,
    })
  const close = () => setDraft()
  const changed =
    !!draft &&
    (draft.original !== draft.name || JSON.stringify(draft.initial) !== JSON.stringify(draft.value))
  const dismiss = useDismiss(changed, close)
  const save = (value, done, revision, onError) =>
    perform(async () => {
      if (project.revision !== revision)
        throw new Error(
          'Project settings changed while you were editing. Reopen this form and review the current version.',
        )
      const normalized = await read('template', { config: value })
      workflow.apply(normalized)
      done()
    }, onError)
  return { cfg, draft, edit, save, close, setDraft, dismiss }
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
              Object.values(p.states).some((s) => row.snapshot.steps[s.step]?.worker === d.original),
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
            ? 'Renaming updates operations, schedules and App assignments. Started cards and memory keep the previous name.'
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
      refactorWorker(cfg, d.original, name, d.value)
    else cfg[d.key] = { ...cfg[d.key], [name]: d.value }
    save(cfg, model.close, d.revision, showFields)
  }
  return { d, update, bind, keyField, commit, showFields, pinned }
}

function assignments(cfg, name) {
  return [
    ...Object.entries(cfg.steps)
      .filter(([, s]) => s.worker === name)
      .map(([k]) => 'Operation ' + k),
    ...Object.entries(cfg.schedules)
      .filter(([, j]) => j.agent === name)
      .map(([k, j]) => 'Schedule ' + k + (j.enabled ? '' : ' (off)')),
    ...cfg.resources.filter((r) => Object.hasOwn(r.identities, name)).map((r) => 'Identity on ' + r.name),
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
        Before deleting this Worker, change its assignments in Operations, Schedules or project Settings → General.
      </p>
    </div>
  ) : null
}
function EditActions({ model, commit, allowDelete = true, invalid = false }) {
  const { ask } = useApp()
  const { draft: d, dismiss } = model
  const warning = {
    workers:
      'Started cards keep this Worker’s settings. Future cards and schedules will no longer use this name. Its saved memory remains in project Git.',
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
      <Button tone="primary" disabled={invalid} onClick={() => commit(false)}>
        {d.installation ? 'Save changes' : 'Apply to draft'}
      </Button>
    </>
  )
}

// No slots in role defaults. Escaped opening braces are literal in the resulting goal.
const defaultGoal = (cfg, catalog, role) =>
  cfg?.prompt_templates?.['role_' + role.toLowerCase()]?.replaceAll('\\{{', '{{') ?? catalog.role_prompts[role]

function AgentForm({ model, data, profile }) {
  const { act, read, state } = useApp()
  const { d, bind, commit, keyField, update, showFields, pinned } = useEditMap(model)
  const isStaff = d.key === 'staff'
  const [editingGoal, editGoal] = useState(false)
  const [preferences, remember] = useState({})
  const [catalog, setCatalog] = useState()
  const [manual, setManual] = useState(false)
  const [checkError, setCheckError] = useState()
  const { harness, model: chosen, effort } = d.value
  const persistent = useQuery(
    isStaff && 'staff_reasoning',
    {
      project: d.installation ? '' : state.project?.id,
      role: d.name,
      provider: d.value.provider,
      model: chosen,
    },
    0,
    150,
  )
  const copilot = harness === 'copilot'
  const ollama = harness === 'ollama'
  const cli = harnessNames[harness]
  const lookingUp = !isStaff && !catalog
  useEffect(() => {
    if (!lookingUp) return
    let active = true
    read('worker_models', { harness }).then(
      (saved) => {
        if (active) setCatalog(saved ? { ...saved, cached: true } : {})
      },
      (e) => {
        if (active) setCatalog({ error: e.message })
      },
    )
    return () => {
      active = false
    }
  }, [harness, lookingUp])
  const list = catalog?.models ? catalog : null
  const access = manual ? null : list
  const efforts = (value) => {
    const name = value || access?.model
    return access && Object.hasOwn(access.models, name) ? access.models[name] : undefined
  }
  const available = efforts(chosen)
  // Only an explicit live check can reject a choice in the picker.
  const unlisted = access && !!chosen && !available
  const unsupported = unlisted && !access.cached
  const levels = available
    ? available.length
      ? available
      : ['none']
    : [
        'none',
        'minimal',
        'low',
        'medium',
        'high',
        'xhigh',
        ...(isStaff ? ['max', 'ultra'] : copilot ? ['max'] : []),
        ...(persistent ? ['persistent'] : []),
      ]
  const checkingEffort = isStaff && effort === 'persistent' && persistent === undefined
  const unlistedEffort = !ollama && !levels.includes(effort)
  const invalidEffort = unlistedEffort && !checkingEffort && !access?.cached
  const effortStatus = checkingEffort ? 'checking…' : invalidEffort ? 'unsupported' : 'not listed'
  const switchCli = (next) => {
    setManual(false)
    setCatalog()
    setCheckError()
    remember({ ...preferences, [harness]: { model: chosen, effort } })
    update({
      harness: next,
      ollama_shell: false,
      ...(preferences[next] || { model: '', effort: next === 'ollama' ? 'none' : 'high' }),
    })
  }
  const checkCatalog = () => {
    setCheckError()
    setCatalog({ ...catalog, loading: true })
    act('check_tools', { harness }, setCatalog, (e) => {
      setCheckError(e.message)
      setCatalog()
      return true
    })
  }
  const chooseModel = (value) => {
    const supported = efforts(value)
    const patch = { model: value }
    if (supported && !supported.includes(effort))
      patch.effort = supported.includes('high') ? 'high' : supported[0] || 'none'
    update(patch)
  }
  const roleDefault = !isStaff && defaultGoal(d.cfg, state.catalog, d.value.role)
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
      footer={
        <EditActions
          model={model}
          commit={save}
          allowDelete={!isStaff}
          invalid={lookingUp || unsupported || invalidEffort || checkingEffort}
        />
      }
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
            These cards keep their original role, CLI, model and prompts. Waiting cards use the new settings
            at first dispatch.
            {renaming && ' After a rename the original Worker uses the repository’s default GitHub App.'}
          </div>
        )}
        {!isStaff && (
          <Input
            label="Role"
            note="Sets the default goal and scheduled duties. Each operation defines the actions and possible replies for a card."
            {...bind('role')}
            onChange={(role) => {
              editGoal(false)
              update({
                role,
                ...(!d.value.prompt.trim() || d.value.prompt === roleDefault ? { prompt: '' } : {}),
              })
            }}
            options={['Developer', 'Reviewer', 'Architect', 'Custom']}
          />
        )}
        {isStaff ? (
          <StaffModels data={data} profile={profile} bind={bind} update={update} />
        ) : (
          <Input
            label="Harness"
            note={
              <>
                Choose how <Doc topic="workers">this Worker</Doc> runs. Each harness has its own models.
              </>
            }
            options={Object.entries(harnessNames)}
            {...bind('harness')}
            onChange={switchCli}
          />
        )}
        {!isStaff && (
          <div className="gl-stack gl-span">
            <div className="gl-row">
              <Button tone="small" onClick={checkCatalog} disabled={lookingUp || catalog?.loading}>
                {lookingUp || catalog?.loading
                  ? 'Checking ' + cli + '…'
                  : list
                    ? 'Check models again'
                    : 'Load ' + cli + ' models'}
              </Button>
              {list && (
                <Button tone="small" onClick={() => setManual(!manual)}>
                  {manual ? 'Choose from list' : 'Enter model ID'}
                </Button>
              )}
              <HarnessGuide harness={harness}>{cli} setup</HarnessGuide>
              {(checkError || (list && !catalog.cached)) && <LogLink action="check_tools" />}
            </div>
            {(checkError || catalog?.error) && <Problem>{checkError || catalog.error}</Problem>}
            {!lookingUp && (
              <small role="status">
                {catalog.cached && 'Saved list · '}
                {list
                  ? Object.keys(list.models).length + ' models available. Default · ' + list.model
                  : ollama
                    ? 'List models already installed on the gateway. This sends no prompt.'
                    : 'Check sign-in and list the models available on the gateway. This sends no prompt.'}
              </small>
            )}
          </div>
        )}
        {!isStaff && (
          <Input
            label="Model"
            disabled={lookingUp}
            note={
              ollama ? (
                <>Use an installed tag such as qwen2.5-coder:7b. Inference stays on this computer.</>
              ) : (
                <>Use a <Doc topic="model">model ID</Doc> or leave blank for the default.</>
              )
            }
            placeholder={harnessNames[harness] + ' default'}
            {...bind('model')}
            options={
              access
                ? [
                    ['', 'Default · ' + access.model],
                    ...(unlisted ? [[chosen, chosen + ' (not listed)']] : []),
                    ...Object.keys(access.models),
                  ]
                : undefined
            }
            onChange={chooseModel}
            error={
              unsupported
                ? 'This model is unavailable on the gateway. Choose another model.'
                : bind('model').error
            }
          />
        )}
        {ollama ? (
          <div className="gl-stack">
            <Check checked={!!d.value.ollama_shell} onChange={(v) => update({ ollama_shell: v })}>
              Allow shell commands
            </Check>
            <small>
              {d.value.ollama_shell
                ? 'This Worker can change files and publish to GitHub without asking. Use trusted repositories only.'
                : 'Read-only. This Worker can summarize supplied text and recent commits. Publishing requires shell access.'}
            </small>
          </div>
        ) : (
          <Input
            label="Reasoning"
            disabled={lookingUp}
            note={
              available?.length === 0
                ? 'This model manages its own reasoning. Galère sends no effort setting.'
                : isStaff
                  ? 'Galère requests this effort on every turn. Providers may limit the available levels.'
                  : 'Choose an effort level supported by this model. More effort can cost more.'
            }
            options={
              unlistedEffort ? [[effort, effort + ' (' + effortStatus + ')'], ...levels] : levels
            }
            {...bind('effort')}
            error={invalidEffort ? 'Choose a supported reasoning level.' : bind('effort').error}
          />
        )}
      </div>
      {isStaff ? (
        <Input
          label="Prompt override"
          rows={10}
          {...bind('prompt')}
          note="Added to the base instructions for this role. Keep secrets out of prompts."
          maxLength={32000}
        />
      ) : (
        <>
          <Input
            label="Role prompt"
            rows={5}
            {...bind('prompt')}
            value={editingGoal || d.value.prompt.trim() ? d.value.prompt : roleDefault}
            onChange={(prompt) => {
              editGoal(true)
              update({ prompt })
            }}
            note={
              <>
                Describe this Worker’s overall goals. Each operation and scheduled run uses this prompt. Set
                specific actions and outcomes in <Doc topic="steps">Workflow → Operations</Doc>. Keep secrets
                out of prompts.
              </>
            }
            maxLength={32000}
          />
          <div className="gl-row">
            <Button
              tone="small"
              disabled={!editingGoal && !d.value.prompt.trim()}
              onClick={() => {
                editGoal(false)
                update({ prompt: '' })
              }}
            >
              Use default role prompt
            </Button>
            <small>
              {d.value.prompt.trim()
                ? 'Saved with this Worker'
                : editingGoal
                  ? 'An empty prompt restores the default on save.'
                  : 'Using the project default'}
            </small>
          </div>
        </>
      )}
      <p>
        {d.installation
          ? 'Saved in this installation’s settings. Existing turns keep their configuration.'
          : 'Apply to draft, then save the workflow. Future turns use the new settings.'}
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
  const size = new TextEncoder().encode(value).length
  return (
    <EditSheet
      name={name + ' memory'}
      action="Save to Git"
      dirty={base !== value}
      disabled={base === value || size > 256000}
      close={close}
      save={() => act('memory', { worker: name, text: value, expected: base }, close)}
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
    </EditSheet>
  )
}

const promptLabels = {
  common: 'All Workers',
  github: 'Workers · GitHub publications',
  planning: 'Workers · Scheduled planning',
  plan_format: 'Workers · Plan format',
  GitHubManager: 'Staff · GitHub Manager',
  ProjectManager: 'Staff · Project Manager',
  forum: 'Staff · Forum',
}

function BasePrompts({ workflow, initial }) {
  const [key, select] = useState(initial || 'common')
  const prompts = workflow.cfg.base_prompts
  return (
    <Panel
      name="Project base prompts"
      sub="Shared by role across this project. Save to apply to future starts, schedules and Staff conversations. Started cards keep their captured prompts."
    >
      <div className="gl-pad gl-stack" data-prompt-source="base">
        <Input
          label="Instructions for"
          options={Object.keys(prompts).map((name) => [
            name,
            promptLabels[name] || name + ' · Scheduled work and dialogue',
          ])}
          value={key}
          onChange={select}
        />
        <Input
          label="Base prompt"
          note="Edit individual goals and extra Staff instructions on the agent above. Operations define card assignments. Keep secrets out of prompts."
          rows={10}
          maxLength={32000}
          value={prompts[key]}
          onChange={(text) => workflow.setPrompt('base_prompts', key, text)}
          error={!prompts[key].trim() ? 'Write instructions before saving.' : undefined}
        />
      </div>
    </Panel>
  )
}

function PromptTemplates({ workflow, initial }) {
  const { state } = useApp()
  const templates = workflow.cfg.prompt_templates
  const [selected, select] = useState(initial || 'quiet_host')
  if (!templates)
    return (
      <Panel
        name="Conditional prompts"
        sub="This workflow predates conditional prompts. Review the installed template in workflow.yaml to add them."
      />
    )
  const names = Object.keys(templates)
  const key = names.includes(selected) ? selected : names[0]
  const slots = state.catalog.prompt_slots[key].map((slot) => '{{' + slot + '}}')
  return (
    <Panel
      name="Conditional prompts"
      sub="Edit instructions for this project’s Workers and managers. Started cards and reserved turns keep their saved text."
    >
      <div className="gl-pad gl-stack" data-prompt-source="project">
        <Input
          label="Template"
          options={names.map((name) => [
            name,
            name === 'quiet_host' ? 'Quiet host · Wait for resolution' : name.replaceAll('_', ' '),
          ])}
          value={key}
          onChange={select}
        />
        <Input
          label="Conditional prompt"
          note={slots.length ? 'Keep each slot exactly once · ' + slots.join(', ') : 'This template takes no slots.'}
          rows={key === 'conflict_review' ? 10 : 6}
          maxLength={state.catalog.prompt_limits[key] ?? 32000}
          value={templates[key]}
          onChange={(text) => workflow.setPrompt('prompt_templates', key, text)}
          error={!templates[key].trim() ? 'Write instructions before saving.' : undefined}
        />
        {key.startsWith('new_') && (
          <small>New operation copies this draft text. Existing operations keep their own prompts.</small>
        )}
        {key.startsWith('role_') && key !== 'role_prompt' && (
          <small>Workers with a blank role prompt use this goal. Explicit Worker prompts take precedence.</small>
        )}
        {key === 'conflict_review' && (
          <small>
            Only an eligible conflict review receives this instruction. Galère checks the signed review
            and the operator’s approval independently.
          </small>
        )}
        {key === 'quiet_host' && (
          <small>
            Preview the draft in Operations. The example shows CPU limits for an optional automatic retry.
            Only a choice that requires a reason alone, publishes nothing and waits for resolution can use it.
          </small>
        )}
      </div>
    </Panel>
  )
}

function FocusInstruction({ instruction }) {
  const marker = React.useRef()
  React.useEffect(() => {
    const root = marker.current.closest('.gl-designer')
    const field = instruction.group === 'project'
      ? root.querySelector('[data-prompt-source="project"] textarea')
      : root.querySelector('[data-prompt-source="base"] textarea')
    field?.scrollIntoView({ block: 'center' })
    field?.focus({ preventScroll: true })
  }, [instruction])
  return <span hidden ref={marker} />
}

export function Team({ workflow, installation = false, instruction }) {
  const { state, project, act, fail, go } = useApp()
  const model = useConfig(workflow)
  const { cfg, edit, draft } = model
  const [memory, view] = useState()
  const scope = installation ? '' : project.id
  React.useEffect(() => {
    const group = { Workers: 'workers', 'Project Staff': 'staff' }[instruction?.group]
    const key = instruction?.key
    if (group && Object.hasOwn(cfg[group], key)) edit(group, key, cfg[group][key])
  }, [instruction])
  const data = useQuery('staff_models', { project: scope })
  const profileFor = (role) =>
    state.profiles.find((p) => p.role === role && p.project === scope && p.managed)
  const form = draft && <AgentForm model={model} data={data} profile={profileFor(draft.name)} />
  const tools = new Set(Object.values(cfg?.workers || {}).map((w) => w.harness))
  const preferred =
    tools.size === 1 ? [...tools][0] : Object.keys(harnessNames).find((key) => state.prerequisites?.[key])
  const fresh = {
    harness: preferred || 'codex',
    role: 'Custom',
    model: '',
    effort: preferred === 'ollama' ? 'none' : 'high',
    prompt: '',
    app: null,
  }
  const agents = (group, staff, global = false) =>
    Object.entries(group).map(([name, value]) => {
      const assigned = staff ? [] : assignments(cfg, name)
      const profile = staff && profileFor(name)
      return (
        <div key={name} className="gl-line">
          <div className="gl-grow">
            <div className="gl-worker">
              <i style={{ background: paint(name) }} />
              {label(name)}
            </div>
            <p>{description[staff ? name : value.role]}</p>
            {staff ? (
              <StaffSelection data={data} profile={profile} value={value} />
            ) : (
              <p>
                {value.role} · {harnessNames[value.harness]} · {value.model || 'Default model'} · {value.effort}
              </p>
            )}
            {!staff && (
              <small>{assigned.join(' · ') || 'Unassigned · add to an operation or schedule'}</small>
            )}
            {!!value.prompt.trim() && (staff || value.prompt !== defaultGoal(cfg, state.catalog, value.role)) && (
              <div>
                <small>Custom instructions</small>
              </div>
            )}
          </div>
          {!staff && Object.hasOwn(project.config.workers, name) && (
            <Button tone="small" aria-label={'Memory · ' + label(name)} onClick={() => view(name)}>
              Memory
            </Button>
          )}
          {staff && profile && (
            <Button
              tone="small"
              icon="Forum"
              aria-label={'New topic for ' + label(name)}
              onClick={() => go('Forum', { create: true, to: name, project: global ? '' : project.id })}
            >
              New topic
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
  if (installation)
    return (
      <>
        <Panel
          name="Installation Staff"
          sub="These managed profiles serve all projects. The Technician checks machine health. Repair Service also helps with template conflicts."
        >
          {agents(state.settings.staff, true, true)}
        </Panel>
        {form}
      </>
    )
  return (
    <>
      <Heading
        name="Team"
        note={
          <>
            <Doc topic="workers">Workers</Doc> can use Codex, Copilot or a local Ollama model.{' '}
            <Doc topic="staff">Staff</Doc> are Hermes profiles that manage the workflow.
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
            Each Worker has separate checkouts in the <Doc topic="scratch">card scratch directory</Doc>.{' '}
            <Doc topic="memory">Memory</Doc> changes take effect next turn. Worker settings apply to new
            starts and scheduled runs.
          </>
        }
      >
        {agents(cfg.workers, false)}
      </Panel>
      <Panel
        name="Project Staff"
        sub={
          <>
            Starting automation creates these Hermes profiles. Use <Doc topic="forum">Forum</Doc> for shared
            questions or Chat for a direct conversation. Check each profile’s{' '}
            <Doc topic="profiles">model access</Doc> in Hermes.
          </>
        }
      >
        {agents(cfg.staff, true)}
      </Panel>
      <BasePrompts workflow={workflow} initial={instruction?.group === 'Project base prompts' &&
        Object.hasOwn(cfg.base_prompts, instruction.key) ? instruction.key : undefined} />
      <PromptTemplates workflow={workflow} initial={instruction?.group === 'project' ? instruction.key : undefined} />
      {['project', 'Project base prompts'].includes(instruction?.group) && <FocusInstruction instruction={instruction} />}

      {form}
      {memory && <Memory name={memory} close={() => view()} />}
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
          ...Object.keys(d.cfg.workers),
        ]}
      />
      {d.value.agent !== 'GitHubManager' && (
        <Input
          label="Scheduled assignment"
          value={d.value.assignment}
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
      {d.value.assignment === 'plan' && (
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
      <p>
        Apply to draft, then save the workflow. Run now uses the saved schedule, even if automatic runs are
        off.
      </p>
    </Sheet>
  )
}
export function Schedules({ workflow, instruction }) {
  const { state, project, act, ask, go, live } = useApp()
  const model = useConfig(workflow)
  const { cfg, draft, edit } = model
  React.useEffect(() => {
    if (instruction?.key && Object.hasOwn(cfg.schedules, instruction.key))
      edit('schedules', instruction.key, cfg.schedules[instruction.key])
  }, [instruction])
  const reason = workflow.dirty
    ? 'Save or discard workflow changes before running a schedule.'
    : state.hermes_paused
      ? 'Hermes is paused. Resume it before running jobs.'
      : project.paused
        ? 'Start the project in Overview to run jobs.'
        : !state.cron.enabled
          ? 'Enable the scheduler in Settings → System to run jobs.'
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
          {workflow.dirty ? null : project.paused && !state.hermes_paused ? (
            <Button onClick={() => go('Overview')}>Open Overview</Button>
          ) : (
            <Button onClick={() => go('Settings', 'System')}>View system settings</Button>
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
                tone="small ghost"
                aria-label={'Run history · ' + name}
                onClick={() => go('Stats', { tab: 'Runs and skips', project: project.id, job: name })}
              >
                History
              </Button>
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
      <div className="gl-row">
        <Button tone="ghost" onClick={() => go('Stats', { tab: 'Runs and skips', project: project.id })}>
          View all runs and skips
        </Button>
      </div>
      {draft && <JobEdit model={model} />}
    </>
  )
}
