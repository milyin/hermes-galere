import React, { useEffect, useRef, useState } from 'react'
import { Button, Input, Panel, Problem, title, useApp, useDirty } from './common'
import { publicationDuty } from './pipeline-draft.mjs'

const modes = {
  step: 'Ordinary Worker turn',
  conflict: 'Conflict review · compare corrected heads',
  fresh_review: 'Fresh review of an existing delivery',
  restart_review: 'Review after restart',
  retry: 'Retry after a rejected reply',
  recovery: 'Recover a delivery after provider rejection',
  rework: 'Rework after merge checks',
  approval_changed: 'Revisit a report after its evidence changes',
  reassess: 'Reassess an umbrella after its evidence changes',
  quiet_resume: 'Resume after a quiet host wait',
  dialogue: 'Worker dialogue',
  schedule: 'Scheduled Worker or planning',
  staff_schedule: 'Scheduled Staff',
  chat: 'Staff chat',
  mention: 'Staff Forum mention',
  repair: 'Automatic repair reassessment',
  proposal: 'YAML merge proposal',
  standalone: 'Standalone Ollama task',
}
const scopes = {
  draft: 'Editable project draft',
  saved: 'Saved project version',
  captured: 'Captured card instructions',
  installation: 'Installation resources',
}
const staffModes = ['chat', 'mention', 'repair', 'proposal', 'standalone']
const cardModes = ['step', 'conflict', 'fresh_review', 'restart_review', 'retry', 'recovery',
  'rework', 'approval_changed', 'reassess', 'quiet_resume', 'dialogue']
const managers = [['ProjectManager', 'Project Manager'], ['GitHubManager', 'GitHub Manager']]
const services = [['Technician', 'Technician'], ['RepairService', 'Repair Service']]
const detail = (value) => typeof value === 'string' ? value : JSON.stringify(value, null, 2)

function Sources({ result, open }) {
  const sources = Object.entries(result.sources || {})
  const groups = Object.groupBy(Object.entries(result.templates || {}), ([, source]) => source)
  return (
    <details className="gl-instruction-details">
      <summary>Instruction sources</summary>
      <ul className="gl-instruction-sources">
        {sources.map(([group, names]) => (
          <li key={group}>
            <b>{group}</b>
            <div className="gl-row">
              {names.map((name) => open ? (
                <Button key={name} tone="small" onClick={() => open(group, name)}>{name}</Button>
              ) : <code key={name}>{name}</code>)}
            </div>
          </li>
        ))}
        {Object.entries(groups).map(([group, names]) => (
          <li key={group}>
            <b>{{ project: 'Workflow → Team → Conditional prompts', installation: 'Settings → Services → Installation instructions', 'packaged fallback': 'Packaged fallback' }[group]}</b>
            <div className="gl-row">
              {names.map(([name]) => open && group !== 'packaged fallback' ? (
                <Button key={name} tone="small" onClick={() => open(group, name)}>{name}</Button>
              ) : <code key={name}>{name}</code>)}
            </div>
          </li>
        ))}
      </ul>
    </details>
  )
}

export function InstructionPreview({
  draft, draftRevision, stale, operation, captured, card, installation = false, open, refreshKey,
}) {
  const { project, read, state } = useApp()
  const [pickedScope, chooseScope] = useState()
  const [modeChoice, chooseMode] = useState()
  const [location, locate] = useState()
  const [schedule, chooseSchedule] = useState()
  const [staffRole, chooseRole] = useState()
  const [backend, chooseBackend] = useState('http')
  const [selectedCorrection, chooseCorrection] = useState()
  const [response, set] = useState()
  const scope = installation ? 'installation' : captured ? 'captured' : pickedScope || 'draft'
  const cfg = installation ? state.settings : captured || (scope === 'draft' ? draft : project.config)
  const nodes = Object.entries(cfg?.pipelines || {}).flatMap(([pipeline, pipe]) =>
    Object.entries(pipe.states).flatMap(([position, placement]) =>
      placement.step && cfg.steps[placement.step]
        ? [{ pipeline, position, placement, node: cfg.steps[placement.step] }]
        : [],
    ),
  )
  const pathKey = (entry) => entry.pipeline + ' / ' + entry.position
  const path = nodes.find((entry) => pathKey(entry) === location) ||
    nodes.find((entry) => captured && entry.pipeline === captured.active && entry.position === captured.state) ||
    nodes.find((entry) => entry.pipeline === cfg?.default_pipeline) || nodes[0]
  const standaloneOperation = operation && cfg?.steps[operation]
  const node = standaloneOperation || path?.node
  const duty = new Set(Object.values(node?.choices || {}).map((choice) => publicationDuty(choice.publish)))
  const quiet = Object.entries(node?.choices || {}).some(([key, choice]) =>
    !choice.publish && choice.require?.length === 1 && choice.require[0] === 'reason' &&
    (standaloneOperation || path?.placement.on[key]?.wait === 'resolution'),
  )
  const workerModes = node ? cardModes.filter((key) => {
    if (['conflict', 'fresh_review', 'restart_review'].includes(key)) return duty.has('review') && !card?.local
    if (['recovery', 'rework'].includes(key)) return duty.has('delivery') && !card?.local
    if (key === 'approval_changed') return duty.has('proposal') || duty.has('plan')
    if (key === 'reassess') return duty.has('assessment')
    return key !== 'quiet_resume' || quiet
  }) : []
  const jobs = installation ? { technician: cfg.technician } : cfg?.schedules || {}
  const workers = Object.entries(jobs).filter(([, job]) => cfg?.workers?.[job.agent]).map(([key]) => key)
  const staff = Object.keys(jobs).filter((key) => !workers.includes(key))
  const options = installation
    ? [...staffModes, 'staff_schedule']
    : captured || operation
      ? workerModes
      : [...workerModes, ...(workers.length ? ['schedule'] : []), ...(staff.length ? ['staff_schedule'] : []), 'chat', 'mention']
  const mode = options.includes(modeChoice) ? modeChoice : options[0]
  const isCard = cardModes.includes(mode)
  const isStaffJob = mode === 'staff_schedule'
  const isJob = mode === 'schedule' || isStaffJob
  const scheduleOptions = isStaffJob ? staff : workers
  const job = scheduleOptions.includes(schedule) ? schedule : scheduleOptions[0]
  const roleOptions = installation ? services : managers
  const role = ['repair', 'proposal'].includes(mode) ? 'RepairService' : staffRole || roleOptions[0][0]
  const localWorker = cfg?.workers?.[mode === 'schedule' ? jobs[job]?.agent : node?.worker]?.harness === 'ollama'
  const local = mode === 'standalone' || ((isCard || mode === 'schedule') && localWorker)
  const sample = mode && cfg && !(scope === 'draft' && stale)
    ? {
      scope, mode, ...(installation ? {} : { project: project.id }),
      ...(scope === 'draft' ? { config: cfg, revision: draftRevision } : {}),
      ...(captured ? { card: card.id, capture: captured.revision } : {}),
      ...(isCard ? (operation ? { operation } : { pipeline: path?.pipeline, position: path?.position }) : {}),
      ...(isJob ? { job } : { role }),
      ...(local ? { backend } : {}),
    }
    : null
  const sampleKey = sample && JSON.stringify([sample, project?.revision, captured?.version, refreshKey])
  const correction = selectedCorrection?.key === sampleKey ? selectedCorrection.code : 'status'
  const requested = sample && (mode === 'retry' ? { ...sample, correction } : sample)
  const fingerprint = requested && JSON.stringify([sampleKey, mode === 'retry' ? correction : null])
  useEffect(() => {
    if (!requested) return
    let cancelled = false
    const handle = setTimeout(() => {
      read('instructions', requested).then(
        (result) => { if (!cancelled) set({ fingerprint, sampleKey, result }) },
        (error) => { if (!cancelled) set({ fingerprint, error: error.message }) },
      )
    }, 200)
    return () => {
      cancelled = true
      clearTimeout(handle)
    }
  }, [fingerprint])
  const result = response?.fingerprint === fingerprint ? response.result : undefined
  const error = response?.fingerprint === fingerprint ? response.error : undefined
  const corrections = response?.sampleKey === sampleKey ? response.result?.corrections : undefined
  return (
    <section className="gl-preview gl-instruction-preview gl-stack" aria-label="Prompt preview">
      <div className="gl-instruction-fields">
        {!installation && !captured && (
          <Input label="Instruction version" value={scope} onChange={chooseScope}
            options={Object.entries(scopes).slice(0, 2)} />
        )}
        {installation || captured ? <p><b>{scopes[scope]}</b></p> : null}
        {nodes.length > 0 && !operation && !installation && (
          <Input label="Worker position" value={pathKey(path)} onChange={(value) => { locate(value); chooseMode('step') }}
            options={nodes.map((entry) => [pathKey(entry), pathKey(entry) + ' · ' + entry.node.worker])} />
        )}
        {options.length > 0 && (
          <Input label="Turn example" value={mode} onChange={(value) => { chooseMode(value); chooseCorrection() }}
            options={options.map((key) => [key, modes[key]])} />
        )}
        {isJob && <Input label="Schedule" value={job} onChange={chooseSchedule}
          options={scheduleOptions.map((key) => [key, key + ' · ' + title(jobs[key].agent)])} />}
        {['chat', 'mention'].includes(mode) && (
          <Input label="Staff role" value={role} onChange={chooseRole} options={roleOptions} />
        )}
        {local && <Input label="Ollama backend" value={backend} onChange={chooseBackend}
          options={mode === 'standalone' ? [['http', 'HTTP']] : [['http', 'HTTP'], ['cpu', 'CPU runner']]} />}
        {mode === 'retry' && corrections && (
          <Input label="Reply correction" value={correction}
            onChange={(code) => chooseCorrection({ key: sampleKey, code })}
            options={corrections.map((code) => [code, title(code)])} />
        )}
      </div>
      {operation && <p>This operation example assumes eligible choices wait for resolution. Choose a Worker position in Instructions to use its actual routes.</p>}
      <p>Examples use placeholders for live data. Opening a preview never starts a run.</p>
      {scope === 'draft' && stale ? <Problem>Project settings changed. Review the saved version or reload the draft.</Problem>
        : error ? <Problem>{error}</Problem>
        : !requested ? <p>Choose an available example in this version.</p>
        : !result ? <p role="status">Rendering instructions…</p>
        : (
          <>
            {result.revision && <p>{scopes[result.scope]} · {result.revision.slice(0, 12)}</p>}
            {result.runtime.length > 0 && (
              <details className="gl-instruction-details">
                <summary>Runtime inputs shown as examples</summary>
                <ul>{result.runtime.map((item) => <li key={item}>{item}</li>)}</ul>
              </details>
            )}
            <Sources result={result} open={open} />
            {result.notice && <p role="status">{result.notice}</p>}
            {result.messages.map((message, index) => (
              <div className="gl-stack" key={index}>
                <h4>{{ system: 'System message', user: 'User message', context: 'Hermes chat context' }[message.role]}</h4>
                <pre tabIndex={0} aria-label={title(message.role) + ' instructions'}>{message.content}</pre>
              </div>
            ))}
            {result.reply_schema && <details className="gl-instruction-details">
              <summary>Structured reply requirements</summary>
              <pre tabIndex={0}>{detail(result.reply_schema)}</pre>
            </details>}
            {!!result.tools?.length && <details className="gl-instruction-details">
              <summary>Tool definitions</summary>
              <pre tabIndex={0}>{detail(result.tools)}</pre>
            </details>}
            {result.help && <details className="gl-instruction-details">
              <summary>Tool help and first read</summary>
              <pre tabIndex={0}>{detail({ first_read: result.first_read, actions: result.help })}</pre>
            </details>}
            {result.restrictions && <details className="gl-instruction-details">
              <summary>Tool restriction</summary>
              <pre tabIndex={0}>{result.restrictions}</pre>
            </details>}
            {result.followup && <details className="gl-instruction-details">
              <summary>{result.followup_when}</summary>
              {result.final_system && <><h4>Replacement system message</h4>
                <pre tabIndex={0}>{result.final_system.content}</pre></>}
              <h4>Follow-up user message</h4>
              <pre tabIndex={0}>{result.followup.content}</pre>
              {result.followup_schema && <pre tabIndex={0} aria-label="Follow-up reply requirements">{detail(result.followup_schema)}</pre>}
            </details>}
          </>
        )}
    </section>
  )
}

export function InstallationInstructions({ destination }) {
  const { read, write, ask, pending, perform } = useApp()
  const [kind, chooseKind] = useState(destination === 'ollama' ? 'standalone' : 'staff')
  const [key, chooseKey] = useState(destination || 'RepairService')
  const [view, setView] = useState()
  const [draft, change] = useState()
  const [error, fail] = useState()
  const [refresh, reload] = useState(0)
  const editor = useRef()
  const version = view?.kind === kind ? view.value : undefined
  const names = Object.keys(version?.entries || {}).sort()
  const name = names.includes(key) ? key : names[0]
  const entry = version?.entries[name]
  const dirty = draft != null && draft !== entry?.text
  useDirty(dirty)
  useEffect(() => {
    let current = true
    read('installation_instructions', { kind }).then(
      (value) => { if (current) { setView({ kind, value }); fail() } },
      (err) => { if (current) fail(err.message) },
    )
    return () => { current = false }
  }, [kind, refresh])
  const select = (next, key) => {
    const apply = () => { chooseKind(next); chooseKey(key); change(); fail() }
    if (dirty) ask('Discard this instruction edit?', 'The draft has not been saved.', apply)
    else apply()
  }
  const save = (text) => perform(async () => {
    try {
      const value = await write('installation_instructions', { kind, name, revision: version.revision, text })
      setView({ kind, value })
      change()
      fail()
    } catch (err) {
      fail(err.message)
    }
  })
  const refreshEditor = () => {
    const apply = () => { change(); reload((n) => n + 1) }
    if (dirty) ask('Discard this instruction edit?', 'Reloading replaces the draft with the current wording.', apply)
    else apply()
  }
  const openSource = (group, name) => {
    if (group === 'installation') select(name === 'ollama' ? 'standalone' : 'staff', name)
    editor.current?.scrollIntoView({ block: 'nearest' })
    editor.current?.focus({ preventScroll: true })
  }
  return (
    <>
      <Panel name="Installation instructions" sub="These overrides apply across projects. Reserved turns keep their captured wording. Reload a Staff profile to update its registered tool descriptions.">
        <div className="gl-pad gl-stack" ref={editor} tabIndex={-1}>
          <div className="gl-instruction-fields">
            <Input label="Instruction resource" value={kind} onChange={(value) => select(value)}
              options={ [['staff', 'Staff and shared tools'], ['standalone', 'Standalone Ollama']] } />
            {!!names.length && <Input label="Installation template" value={name} onChange={(value) => select(kind, value)}
              options={names.map((key) => [key, key])} />}
          </div>
          {error && <Problem>{error}</Problem>}
          {entry && (
            <>
              <Input label="Installation prompt" value={draft ?? entry.text} onChange={change}
                rows={7} maxLength={32000} disabled={pending}
                note={version.file + ' · ' + (entry.overridden ? 'Local override' : 'Packaged default') +
                  (version.slots[name].length ? ' · Keep ' + version.slots[name].map((s) => '{{' + s + '}}').join(', ') : '')} />
              <div className="gl-row">
                <Button tone="primary" disabled={!dirty || !draft?.trim() || pending} onClick={() => save(draft)}>Save instruction</Button>
                {entry.overridden && <Button disabled={dirty || pending} onClick={() => save(null)}>Restore packaged default</Button>}
                {dirty && <Button onClick={() => change()}>Discard edit</Button>}
                <Button disabled={pending} onClick={refreshEditor}>Reload instructions</Button>
              </div>
            </>
          )}
          {!entry && error && <Button onClick={refreshEditor}>Reload instructions</Button>}
        </div>
      </Panel>
      <Panel name="Preview installation turns">
        <div className="gl-pad">
          <InstructionPreview installation open={openSource} refreshKey={version?.revision || kind} />
        </div>
      </Panel>
    </>
  )
}
