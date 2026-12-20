import React, { useEffect, useState } from 'react'
import { Button, Doc, Input, Problem, Tag, useApp, copy } from './common'
import { useDesigner } from './pipeline-fields'
import {
  definitionOf,
  display,
  entries,
  fresh,
  setChoice,
  connects,
  materialize,
  legacyChecks,
  inputOf,
  nameError,
  nameHelp,
  references,
  slot,
  countSlots,
  stepError,
  requirements,
  resolve,
} from './pipeline-draft.mjs'

const builtin = (catalog, kind) => (kind === 'wait' ? catalog.waits : catalog.operations)
const ref = (kind, id) => kind + '.' + id
const labelOf = (d, catalog, kind, id) => (kind === 'step' ? display(d.steps[id]) : catalog.checks[id].title)
const first = (d) => Object.keys(d.steps)[0]

// Keep the selection independent from the text in the name field.
function useLibrary() {
  const { d, view, cfg, action, catalog } = useDesigner()
  const requested = view.kind || 'step'
  const valid = Object.hasOwn(requested === 'step' ? d.steps : builtin(catalog, requested), view.id)
  const kind = valid ? requested : first(d) ? 'step' : 'wait'
  const id = valid ? view.id : first(d) || Object.keys(catalog.waits)[0]
  const create = (source) => {
    const original = source && d.steps[source]
    const key = fresh(d.steps, original ? display(original).slice(0, 39) + 'Copy' : 'operation', cfg.steps)
    const worker =
      Object.keys(cfg.workers).find((n) => cfg.workers[n].role === 'Custom') ||
      Object.keys(cfg.workers).find((n) => cfg.workers[n].role !== 'Merger') ||
      Object.keys(cfg.workers)[0]
    const s = original
      ? copy(original)
      : {
          worker,
          prompt: slot,
          choices: {
            ready: { name: 'ready', prompt: 'The work is complete. Include the relevant evidence.' },
            blocked: {
              name: 'blocked',
              prompt: 'An obstacle prevents completion. Explain what you need.',
              require: ['reason'],
            },
          },
        }
    action(
      (x) => {
        x.steps[key] = { ...s, name: key }
      },
      { page: 'steps', kind: 'step', id: key, copyOf: original ? display(original) : undefined },
      '.gl-definition input',
      true,
    )
  }
  return { kind, id, create, full: Object.keys(d.steps).length >= 4096 }
}

export function NewStep() {
  const { create, full } = useLibrary()
  return (
    <Button icon="plus" onClick={() => create()} disabled={full}>
      New operation
    </Button>
  )
}

function Index({ kind, id }) {
  const { d, show, catalog } = useDesigner()
  const [query, filter] = useState('')
  const options = [
    ['Worker operations', 'step', Object.keys(d.steps)],
    ['Operator decisions', 'wait', Object.keys(catalog.waits)],
    ['Built-in operations', 'operation', catalog.builtins],
    ['Earlier workflow', 'operation', legacyChecks(catalog, d)],
  ]
  const jump = (group, key) => show({ page: 'steps', kind: group, id: key }, '.gl-definition')
  const match = (group, k) =>
    [k, labelOf(d, catalog, group, k), group === 'step' ? d.steps[k].worker : catalog.checks[k].actor]
      .join(' ')
      .toLowerCase()
      .includes(query.trim().toLowerCase())
  const filtered = options
    .map(([label, group, keys]) => [label, group, keys.filter((k) => match(group, k))])
    .filter(([, , keys]) => keys.length)
  return (
    <div className="gl-index gl-panel">
      <Input
        label="Find an operation"
        placeholder="Name or Worker"
        type="search"
        value={query}
        onChange={filter}
      />
      <div className="gl-index-list" role="group" aria-label="All operations">
        {!filtered.length && <p>No matching operations.</p>}
        {filtered.map(([label, group, keys]) => (
          <div key={label}>
            <h3>{label}</h3>
            {keys.map((k) => (
              <Button
                key={k}
                tone="ghost"
                aria-pressed={kind === group && k === id}
                aria-label={
                  'Operation ' +
                  labelOf(d, catalog, group, k) +
                  (group === 'step' ? ' ' + d.steps[k].worker : '')
                }
                onClick={() => jump(group, k)}
              >
                <b>{labelOf(d, catalog, group, k)}</b>{' '}
                {group === 'step' && <small>{d.steps[k].worker}</small>}
              </Button>
            ))}
          </div>
        ))}
      </div>
    </div>
  )
}

function Uses({ refs, kind }) {
  const { show } = useDesigner()
  return (
    <div className="gl-uses">
      {refs.length > 0 ? (
        <>
          <b>{kind === 'step' ? 'Edits affect' : 'Used in'}</b>
          {refs.map(({ pipe, step, label }) => (
            <Button
              tone="small"
              key={pipe + '.' + step}
              aria-label={'Open ' + label}
              onClick={() =>
                show({ pipe, step, editor: 'step' }, '[data-node="' + step + '"] .gl-step-trigger')
              }
            >
              {label}
            </Button>
          ))}
        </>
      ) : (
        <p>Unused. Select this operation in Pipelines to put it to work.</p>
      )}
    </div>
  )
}

const help = {
  approve: 'The operator approved the current evidence.',
  approve_local: 'The operator approved work that requires no integration.',
  revise: 'The operator requested changes.',
  stale: 'The evidence changed or the decision no longer applies.',
  verified: 'The required evidence passed.',
  invalid: 'The publication is missing or does not match the requirements.',
  incomplete: 'Work or evidence is still missing.',
  done: 'No required tasks remain open.',
  satisfied: 'Every prerequisite is closed.',
  pending: 'Wait here for a change and check again.',
  closed: 'Finish this card.',
}
const guard = {
  verify_delivery:
    'Galère rechecks the operator agreement and delivery revisions immediately before integration.',
  verify_plans: 'Galère rechecks the report, proposal and agreement before the Worker updates a plan.',
  close: 'Galère checks that the operator’s agreement still applies before closing.',
}
function Builtin({ id, kind, refs }) {
  const { catalog } = useDesigner()
  const { title, actor, inputs } = catalog.checks[id]
  const fields = [
    ...(catalog.inputs_required[id] || []),
    ...(catalog.external_inputs[id] || []).map((k) => k + ' on GitHub'),
  ]
  return (
    <>
      <div className="gl-panel-title">
        <h3>{title}</h3>
        <Tag>Built-in · read only</Tag>
      </div>
      <div className="gl-pad gl-stack">
        <Uses refs={refs} kind={kind} />
        <dl className="gl-step-spec">
          <dt>Identity</dt>
          <dd>{actor}</dd>
          <dt>Inputs</dt>
          <dd>
            {inputs} {fields.length > 0 && <code>{fields.join(', ')}</code>}
          </dd>
          <dt>When to use</dt>
          <dd>
            {id === 'verify_delivery'
              ? 'Use after a Merger that waits for closed prerequisites. Work without an integration can go directly from approval to this check.'
              : catalog.publication_checks.includes(id)
                ? 'Place immediately after the Worker who supplies the evidence.'
                : kind === 'wait'
                  ? 'Wait for a decision on the external task.'
                  : 'Galère runs this operation automatically.'}
            {catalog.kinds[id] && ' ' + catalog.inputs[catalog.kinds[id]] + '.'}
          </dd>
          {guard[id] && (
            <>
              <dt>Before writing</dt>
              <dd>{guard[id]}</dd>
            </>
          )}
        </dl>
        <h4>Outcomes</h4>
        <p>
          Set destinations in Pipelines.{' '}
          {builtin(catalog, kind)[id].includes('pending') ? 'A pending check always waits for a change.' : ''}{' '}
          {id === 'close' ? 'Closing completes the card.' : ''}
        </p>
        <dl className="gl-step-spec">
          {builtin(catalog, kind)[id].map((k) => (
            <React.Fragment key={k}>
              <dt>
                <code>{k}</code>
              </dt>
              <dd>{help[k]}</dd>
            </React.Fragment>
          ))}
        </dl>
      </div>
    </>
  )
}

function Preview({ id, refs }) {
  const { d, cfg, catalog } = useDesigner()
  const { read, project } = useApp()
  const [place, select] = useState()
  const [preview, set] = useState()
  const code = (r) => r.pipe + '/' + r.step
  const legacy = refs.some(({ pipe, step }) => {
    const p = d.pipelines[pipe]
    return Object.values(p.states[step].on).some((route) =>
      catalog.publication_checks.includes(p.states[route.to]?.operation),
    )
  })
  const at = place === '' || !legacy ? undefined : refs.find((r) => code(r) === place) || refs[0]
  const selected = at ? code(at) : ''
  const problem = stepError(d, cfg, id)
  const payload = problem
    ? null
    : at
      ? {
          config: materialize(d, cfg).config,
          pipeline: display(d.pipelines[at.pipe]),
          state: display(d.pipelines[at.pipe].states[at.step]),
        }
      : {
          project: project.id,
          definition: definitionOf(d.steps[id]),
          worker_config: cfg.workers[d.steps[id].worker],
        }
  const fingerprint = JSON.stringify([payload, cfg.workers[d.steps[id].worker]?.prompt])
  useEffect(() => {
    if (!payload) return
    let cancelled = false
    const handle = setTimeout(() => {
      read('preview', payload)
        .then((info) => {
          if (!cancelled) set({ fingerprint, prompt: info.prompt, goal: info.role_prompt })
        })
        .catch((e) => {
          if (!cancelled) set({ fingerprint, error: e.message })
        })
    }, 200)
    return () => {
      cancelled = true
      clearTimeout(handle)
    }
  }, [fingerprint])
  return (
    <section className="gl-preview gl-stack" aria-label="Prompt preview">
      {legacy && (
        <Input
          label="Preview for"
          options={[...refs.map((r) => [code(r), r.label]), ['', 'Operation alone']]}
          value={selected}
          onChange={select}
        />
      )}
      <p>
        {at
          ? 'Includes the checks saved with this earlier pipeline.'
          : 'All GitHub cards using this operation receive these instructions.'}{' '}
        Galère adds project instructions, card links and the reply format at run time.
      </p>
      {problem ? (
        <Problem>{problem.message}</Problem>
      ) : preview?.fingerprint !== fingerprint ? (
        <p role="status">Rendering the prompt…</p>
      ) : preview.error ? (
        <Problem>
          {preview.error}
          {at ? ' Choose Operation alone to preview without validating the pipeline.' : ''}
        </Problem>
      ) : (
        <pre tabIndex={0}>{'Role prompt\n' + preview.goal + '\n\nOperation prompt\n' + preview.prompt}</pre>
      )}
    </section>
  )
}

function Choices({ id, refs }) {
  const { d, cfg, action, catalog, problem, show } = useDesigner()
  const choices = d.steps[id].choices
  const assign = (key, parts) => action((x) => Object.assign(x.steps[id].choices[key], parts))
  const presets = entries(cfg.choice_presets || {})
  const [preset, pick] = useState('')
  const limit = entries(choices).length >= 64
  const add = () => {
    const choice = fresh(choices, preset || 'choice')
    action(
      (x) => {
        setChoice(x, id, choice, {
          name: choice,
          ...(preset ? copy(cfg.choice_presets[preset]) : { prompt: '' }),
        })
      },
      { page: 'steps', kind: 'step', id },
      '[data-choice="' + choice + '"] input',
      true,
    )
  }
  return (
    <div className="gl-stack gl-choices">
      <div className="gl-row">
        <h4>Choices</h4>
        <span className="gl-spacer" />
        {presets.length > 0 && (
          <Input
            label="Start from"
            disabled={limit}
            value={preset}
            onChange={pick}
            options={[['', 'Blank choice'], ...presets.map(([k]) => [k, k])]}
          />
        )}
        <Button tone="small gl-add-choice" icon="plus" disabled={limit} onClick={add}>
          Add choice
        </Button>
      </div>
      <p>
        Explain when to return each choice. Select a publication if the Worker must publish on GitHub. Galère
        checks authorship and adds the required links to the reply format. For extra required fields, enter a
        comma-separated list such as <code>reason, links.benchmark</code>.{' '}
        <Doc topic="results">Choice guide</Doc>
      </p>
      {!!refs.length && (
        <p>
          Renaming keeps each destination. Removing a choice removes its routes from all uses above. New
          choices need a destination in each pipeline. Clone the operation to change just one use.
        </p>
      )}
      {limit && <small>This operation has the maximum of 64 choices.</small>}
      {entries(choices).map(([k, choice]) => {
        const output = catalog.publications[choice.publish]
        const fields = output ? [...output.require, ...output.external.map((f) => f + ' on GitHub')] : []
        const context = refs.flatMap(({ label, pipe, step }) => {
          const p = d.pipelines[pipe]
          if (choice.publish) return []
          const fields = requirements(resolve(p, p.states[step], d.steps), k, null, catalog).filter(
            (f) => !choice.require?.includes(f),
          )
          return fields.length ? [label + ' also needs ' + fields.join(', ')] : []
        })
        const missing = refs.filter(({ pipe, step }) => {
          const p = d.pipelines[pipe]
          const node = p.states[step]
          return !connects(d, p, node, k, node.on[k])
        })
        const issue = problem?.id === id && problem.choice === k ? problem : null
        const label = display(choice)
        return (
          <div key={k} data-choice={k} className="gl-choice gl-stack">
            <div className="gl-row">
              <Input
                label="Choice name"
                value={choice.name}
                maxLength={48}
                error={nameError(choices, k, 'choice')}
                onChange={(name) => assign(k, { name })}
              />
              <Input
                label="GitHub publication"
                value={choice.publish || ''}
                options={[
                  ['', 'None'],
                  ...entries(catalog.publications)
                    .filter(
                      ([key, spec]) =>
                        key === choice.publish ||
                        refs.every(({ pipe }) => inputOf(d.pipelines[pipe]) === spec.input),
                    )
                    .map(([key, spec]) => [key, spec.title]),
                ]}
                onChange={(v) =>
                  action((x) => {
                    const target = x.steps[id].choices[k]
                    if (v) target.publish = v
                    else delete target.publish
                  })
                }
              />
              <Input
                label="Required fields"
                value={choice.require?.join(',') || ''}
                error={issue?.field === 'require' ? issue.message : null}
                placeholder="Optional extras"
                onChange={(v) => assign(k, { require: v ? v.split(',') : [] })}
              />
              <Button
                tone="small dangerText"
                disabled={entries(choices).length === 1}
                aria-label={'Remove choice ' + label}
                onClick={() =>
                  action(
                    (x) => {
                      setChoice(x, id, k, null)
                    },
                    { page: 'steps', kind: 'step', id },
                    '.gl-choices .gl-add-choice',
                  )
                }
              >
                Remove
              </Button>
            </div>
            {output && (
              <small>
                {output.description}{' '}
                {!!fields.length && (
                  <>
                    Galère requires <code>{fields.join(', ')}</code> for this choice.
                  </>
                )}
              </small>
            )}
            {context.length > 0 && <small>{context.join(' · ')}</small>}
            {!!missing.length && (
              <div className="gl-uses" role="status">
                <b>Choose a destination</b>
                {missing.map(({ pipe, step, label: where }) => (
                  <Button
                    key={pipe + '.' + step}
                    tone="small"
                    aria-label={'Route ' + label + ' in ' + where}
                    onClick={() =>
                      show(
                        { pipe, step, result: k, editor: 'step' },
                        '[data-node="' + step + '"] [data-route="' + k + '"] select',
                      )
                    }
                  >
                    {where}
                  </Button>
                ))}
              </div>
            )}
            <Input
              label={'Prompt for ' + label}
              value={choice.prompt}
              rows={Math.min(8, Math.max(2, Math.ceil(choice.prompt.length / 87)))}
              maxLength={4096}
              error={issue?.field === 'prompt' ? issue.message : null}
              placeholder="Describe the outcome and the evidence to include."
              onChange={(prompt) => assign(k, { prompt })}
            />
          </div>
        )
      })}
    </div>
  )
}

function WorkerStep({ id, kind, refs, create, full }) {
  const { d, cfg, view, action, problem } = useDesigner()
  const [preview, toggle] = useState(false)
  const s = d.steps[id]
  const lock = refs.length > 0
  const set = (props) => action((x) => Object.assign(x.steps[id], props))
  const slots = countSlots(s.prompt)
  const issue = problem?.id === id ? problem : null
  const remove = () =>
    action(
      (x) => {
        delete x.steps[id]
      },
      { page: 'steps' },
      '.gl-definition',
    )
  const name = display(s)
  return (
    <>
      <div className="gl-panel-title">
        <div>
          <h3>{name}</h3>
          <p>{view.copyOf ? 'Copy of ' + view.copyOf + ' · ' : ''}Worker operation</p>
        </div>
        <div className="gl-row">
          <Button
            tone="small"
            onClick={() => create(id)}
            disabled={full}
            aria-label={'Clone operation ' + name}
          >
            Clone
          </Button>
          <Button
            tone="small dangerText"
            disabled={lock}
            title={lock ? 'Remove this operation from all pipelines first' : 'Remove from the draft'}
            aria-label={'Delete operation ' + name}
            onClick={remove}
          >
            Delete
          </Button>
        </div>
      </div>
      <div className="gl-pad gl-stack">
        <Uses refs={refs} kind={kind} />
        {issue && !issue.field && (
          <div className="gl-design-error" tabIndex={-1}>
            <Problem>{issue.message}</Problem>
          </div>
        )}
        <div className="gl-form">
          <Input
            label="Operation name"
            maxLength={48}
            value={s.name}
            error={nameError(d.steps, id, 'step', cfg.steps)}
            note={nameHelp}
            onChange={(name) => set({ name })}
          />
          <Input
            label="Worker"
            options={Object.keys(cfg.workers)}
            value={s.worker}
            onChange={(worker) => set({ worker })}
            note="Edit this Worker’s role prompt and model in Team. Preview prompt shows the role and operation together."
          />
        </div>
        <Input
          label="Operation prompt"
          value={s.prompt}
          rows={Math.min(15, Math.max(5, Math.ceil(s.prompt.length / 87)))}
          note={
            <>
              Describe the task. Place <code>{slot}</code> once where the choices should appear.
            </>
          }
          maxLength={65536}
          error={
            slots !== 1
              ? 'Include ' + slot + ' exactly once.'
              : issue?.field === 'prompt' && !issue.choice
                ? issue.message
                : null
          }
          onChange={(prompt) => set({ prompt })}
        />
        <div className="gl-row">
          <Button tone="small" aria-expanded={preview} onClick={() => toggle(!preview)}>
            {preview ? 'Hide preview' : 'Preview prompt'}
          </Button>
          {!slots && (
            <Button tone="small" onClick={() => set({ prompt: s.prompt.trimEnd() + '\n\n' + slot })}>
              Insert choices
            </Button>
          )}
        </div>
        {preview && <Preview id={id} refs={refs} />}
        <Choices id={id} refs={refs} />
      </div>
    </>
  )
}

export function Library() {
  const { d } = useDesigner()
  const selected = useLibrary()
  const { kind, id } = selected
  const refs = references(d, kind, id)
  return (
    <div className="gl-library">
      <Index kind={kind} id={id} />
      <section
        className="gl-definition gl-panel"
        tabIndex={-1}
        key={ref(kind, id)}
        aria-label={kind === 'step' ? 'Worker operation' : 'Built-in operation'}
      >
        {kind === 'step' ? (
          <WorkerStep {...selected} refs={refs} />
        ) : (
          <Builtin id={id} kind={kind} refs={refs} />
        )}
      </section>
    </div>
  )
}
