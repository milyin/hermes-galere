import React, { useState } from 'react'
import { Button, Check, Doc, Icon, Input, Problem, useApp } from './common'
import { stepTitle } from './pipelines'
import { useDesigner, NewResult, ResultFields, Requirements, TestReply } from './pipeline-fields'
import {
  bySignal,
  chosen,
  display,
  fresh,
  incoming,
  inputOf,
  insert,
  nameError,
  remove,
  replaceKind,
  requirements,
  routeName,
  sequenceOf,
  workers,
} from './pipeline-draft.mjs'

const closed = (n) =>
  ['prerequisites', 'verify_delivery', 'verify_objective', 'close'].includes(n.operation) ||
  n.assignment === 'merge'
const keyOf = (d, node, k) => (node.worker ? display(d.signals[k]) : k)
const at = (id) => '[data-node="' + id + '"] '
const routeAt = (id, k) => at(id) + '[data-route="' + k + '"] '
const required = (n, k) =>
  k === 'blocked' ||
  (k === 'stale' && ['apply', 'merge'].includes(n.assignment)) ||
  (k === 'decline' && n.assignment === 'verify_goal')

function useStep(id) {
  const all = useDesigner()
  const { pipe, p, view, show, action } = all
  const node = p.states[id]
  const set = (fields) => action((next) => Object.assign(next.pipelines[pipe].states[id], fields))
  const change = (fn) => action((next) => fn(next.pipelines[pipe].states[id]))
  const editing = view.step === id ? view.editor : ''
  const done = () => show({}, at(id) + '.gl-step-trigger')
  return { ...all, node, set, change, editing, done }
}

function Insert({ id, result }) {
  const { cfg, p, pipe, action, d } = useDesigner()
  const choices = workers(cfg, 'task')
  const agent = choices.find((k) => cfg.workers[k].role === 'Custom') || choices[0]
  const disabled = Object.keys(p.states).length >= 64 || !agent
  const step = id && p.states[id]
  const add = () => {
    const key = fresh(p.states, 'step')
    action(
      (next) => insert(next.pipelines[pipe], agent, key, id, result),
      { step: key, editor: 'step' },
      at(key) + '.gl-step-fields input',
      true,
    )
  }
  const label = step
    ? 'Insert step after ' + display(step) + ' · ' + keyOf(d, step, result)
    : 'Insert first step before ' + display(p.states[p.entry])
  return (
    <Button
      icon="plus"
      tone="ghost small gl-insert"
      disabled={disabled}
      title={!agent ? 'Add a Worker in Team' : disabled ? 'A pipeline supports up to 64 steps' : label}
      aria-label={label}
      onClick={add}
    >
      {step ? 'Step' : 'First step'}
    </Button>
  )
}

function RemoveStep({ id }) {
  const { p, pipe, action, node, d, show } = useStep(id)
  const routes = incoming(p, id)
  const redirects = routes.map(
    ({ step, result }) => display(p.states[step]) + ' · ' + keyOf(d, p.states[step], result),
  )
  if (p.entry === id) redirects.unshift('Entry step')
  const options = Object.entries(p.states)
    .filter(([k]) => k !== id)
    .map(([k, n]) => [k, display(n)])
  const choices = Array.from(
    new Set(
      Object.values(node.on)
        .map((r) => r.to)
        .filter((k) => k && k !== id),
    ),
  )
  const [target, select] = useState(choices.length === 1 ? choices[0] : '')
  return (
    <div className="gl-inline gl-stack">
      <h4>Remove {display(node)}</h4>
      {redirects.length > 0 ? (
        <Input
          label="Send incoming routes to"
          options={[['', 'Choose a replacement'], ...options]}
          value={target}
          onChange={select}
          note={'This changes ' + redirects.join(', ') + '. Other branches stay in place.'}
        />
      ) : (
        <p>This step has no incoming routes.</p>
      )}
      <div className="gl-row">
        <Button tone="small" onClick={() => show({ step: id, editor: 'step' }, at(id) + '.gl-step-trigger')}>
          Keep step
        </Button>
        <Button
          tone="small dangerText"
          disabled={!!redirects.length && !target}
          onClick={() =>
            action(
              (next) => remove(next.pipelines[pipe], id, target),
              {},
              at(target || p.entry) + '.gl-step-trigger',
            )
          }
        >
          Remove from pipeline
        </Button>
      </div>
    </div>
  )
}

function StepFields({ id }) {
  const { cfg, d, p, pipe, node, set, action, catalog, show, done, warn } = useStep(id)
  const kind = node.worker ? 'worker' : node.operation ? 'operation' : 'wait'
  const compatible = (group) =>
    Object.entries(catalog[group]).filter(([a]) => !catalog.kinds[a] || catalog.kinds[a] === inputOf(p))
  const actions = compatible('assignments')
  const options = (group) => compatible(group).map(([a]) => [a, catalog.checks[a].title])
  const contract = catalog.checks[node.operation || node.wait]
  const change = (type, assignment) => {
    const next = replaceKind(node, type, assignment, catalog, cfg)
    if (!next) {
      warn({ pipe, step: id, message: 'Add a compatible Worker in Team before assigning this step.' })
      return
    }
    action((x) => {
      x.pipelines[pipe].states[id] = next
    })
  }
  const from = incoming(p, id).map(
    ({ step, result }) => display(p.states[step]) + ' · ' + keyOf(d, p.states[step], result),
  )
  const invalid = nameError(p.states, id, 'step')
  return (
    <div className="gl-inline gl-stack gl-step-fields">
      <div className="gl-form">
        <Input
          label="Step name"
          value={node.name}
          maxLength={48}
          error={invalid}
          onChange={(name) => set({ name })}
        />
        <Input
          label="Step type"
          options={[
            ['worker', 'Worker assignment'],
            ['wait', 'Wait for a decision'],
            ['operation', 'Built-in operation'],
          ]}
          value={kind}
          onChange={(type) =>
            change(type, type === 'worker' ? 'task' : options(type === 'wait' ? 'waits' : 'operations')[0][0])
          }
        />
        {node.worker ? (
          <>
            <Input
              label="Assignment"
              value={node.assignment || 'task'}
              options={actions}
              onChange={(a) => change('worker', a)}
            />
            <Input
              label="Worker"
              options={workers(cfg, node.assignment)}
              value={node.worker}
              onChange={(worker) => set({ worker })}
            />
          </>
        ) : (
          <Input
            label={node.wait ? 'Decision' : 'Operation'}
            options={options(node.wait ? 'waits' : 'operations')}
            value={node.wait || node.operation}
            onChange={(v) => change(kind, v)}
          />
        )}
      </div>
      {!!from.length && <p>Reached from {from.join(', ')}</p>}
      {node.worker ? (
        <Input
          label="Step instructions"
          value={node.prompt}
          rows={2}
          maxLength={32000}
          onChange={(prompt) => set({ prompt })}
          note="These instructions apply here. Change the shared prompt and model in Team."
        />
      ) : (
        <p>
          <b>{contract.actor}</b> · {contract.inputs}
        </p>
      )}
      <div className="gl-form">
        <Check checked={node.stackable} onChange={(stackable) => set({ stackable })}>
          Allow dependent cards to stack on work at this step
        </Check>
        <Check
          checked={!!node.requires_closed || closed(node)}
          disabled={closed(node)}
          onChange={(requires_closed) => set({ requires_closed })}
        >
          Wait for all prerequisites to close before proceeding
        </Check>
      </div>
      <div className="gl-row">
        <Button
          tone="small dangerText"
          disabled={Object.keys(p.states).length === 1}
          onClick={() =>
            show({ step: id, editor: 'remove' }, at(id) + '.gl-inline :is(select, button:enabled)')
          }
        >
          Remove step
        </Button>
        <small className="gl-grow">
          Changing the step type replaces its results. <Doc topic="priority">Dependencies and stacking</Doc>
        </small>
        <Button tone="small" disabled={!!invalid} onClick={done}>
          Done
        </Button>
      </div>
    </div>
  )
}

function AddResult({ id }) {
  const { d, pipe, node, action, done } = useStep(id)
  const available = Object.keys(d.signals).filter((k) => !Object.hasOwn(node.on, k))
  const [pick, select] = useState()
  const key = available.includes(pick) ? pick : available[0]
  const add = () =>
    action(
      (x) => {
        x.pipelines[pipe].states[id].on[key] = {}
      },
      { editor: 'result', step: id, result: key },
      routeAt(id, key) + 'select',
    )
  return (
    <div className="gl-inline gl-stack">
      <div className="gl-row gl-filters">
        {key && (
          <>
            <Input
              label="Available result"
              options={available.map((k) => [k, display(d.signals[k])])}
              value={key}
              onChange={select}
            />
            <Button tone="small" onClick={add}>
              Add result
            </Button>
          </>
        )}
        <NewResult step={id} />
        <Button tone="ghost small" onClick={done}>
          Cancel
        </Button>
      </div>
      <p>{key ? d.signals[key].description : 'Every defined result is already available here.'}</p>
    </div>
  )
}

function ResultOptions({ id, k }) {
  const { d, node, cfg, pipe, catalog, editing, action, show, change } = useStep(id)
  const name = display(d.signals[k])
  const route = node.on[k]
  const fields = requirements({ ...node, on: { [k]: { ...route, require: [] } } }, k, d.signals, catalog)
  const defining = editing === 'define'
  const incomplete =
    !Object.hasOwn(cfg.signals, k) && !d.signals[k].description.trim() && bySignal(d, k).length === 1
  const drop = () =>
    action(
      (x) => {
        delete x.pipelines[pipe].states[id].on[k]
        if (incomplete) delete x.signals[k]
      },
      {},
      at(id) + '.gl-add-result',
    )
  return (
    <div className="gl-inline gl-stack gl-result-options">
      <div className="gl-row">
        <h4>
          <code>{name}</code>
        </h4>
        <p className="gl-grow">{d.signals[k].description}</p>
        {!required(node, k) && (
          <Button
            tone="small dangerText"
            aria-label={'Remove result ' + name + ' from ' + display(node)}
            onClick={drop}
          >
            Remove result
          </Button>
        )}
      </div>
      {incomplete && <p>Removing this result also discards its unfinished definition.</p>}
      {defining && <ResultFields local id={k} />}
      <Requirements
        label={'Extra fields for ' + name}
        value={route.require}
        note={
          fields.length
            ? 'Already required · ' + fields.join(', ')
            : 'Optional at this step · reason or links.name'
        }
        update={(require) =>
          change((n) => {
            n.on[k].require = require
          })
        }
      />
      <div className="gl-row">
        <Button
          tone="small"
          aria-expanded={defining}
          onClick={() =>
            show(
              { editor: defining ? 'result' : 'define', step: id, result: k },
              defining ? routeAt(id, k) + 'button' : '.gl-defined [type=text]:enabled, .gl-defined textarea',
            )
          }
        >
          {defining ? 'Hide shared definition' : 'Change shared definition'}
        </Button>
        <small className="gl-grow">
          {required(node, k) ? 'This step requires this result. ' : ''}
          <Doc topic="results">Results and destinations</Doc>
        </small>
        <Button tone="small" onClick={() => show({}, routeAt(id, k) + 'button')}>
          Done
        </Button>
      </div>
    </div>
  )
}

function Route({ id, k, sequence }) {
  const { d, pipe, p, node, catalog, change, editing, view, show, problem, open } = useStep(id)
  const { pending } = useApp()
  const route = node.on[k]
  const key = keyOf(d, node, k)
  const label = display(node)
  const selected = view.result === k && (editing === 'result' || editing === 'define')
  const fields = requirements(node, k, d.signals, catalog)
  const value = routeName(route)
  const loop = route.to && sequence.indexOf(route.to) <= sequence.indexOf(id)
  const fixed = node.operation && (k === 'pending' || k === 'closed')
  const invalid = problem?.pipe === pipe && problem.step === id && problem.result === k
  const transferrable = Object.entries(d.pipelines).filter(
    ([, target]) =>
      inputOf(target) === inputOf(p) ||
      (node.worker &&
        inputOf(p) === 'task' &&
        inputOf(target) === 'report' &&
        fields.includes('links.report') &&
        !fields.some((x) => /^links\.delivery(?:-\d+)?(?: on GitHub)?$/.test(x))),
  )
  const incompatible = route.pipeline && transferrable.every(([id]) => id !== route.pipeline)
  const redirect = (option) =>
    change((n) => {
      n.on[k] = { ...chosen(option), ...(route.require?.length ? { require: route.require } : {}) }
    })
  return (
    <>
      <div
        className={
          'gl-wire' +
          (selected ? ' selected' : '') +
          (route.pipeline ? ' transfer' : '') +
          (!value ? ' missing' : '')
        }
        data-route={k}
      >
        <div className="gl-return">
          {node.worker ? (
            <Button
              tone="ghost small"
              aria-expanded={selected}
              title={d.signals[k].description}
              aria-label={'Result ' + key + ' on ' + label}
              onClick={() =>
                show(
                  selected ? {} : { step: id, editor: 'result', result: k },
                  selected ? undefined : at(id) + '.gl-result-options input',
                )
              }
            >
              <code>{key}</code> <Icon name="right" size={12} />
            </Button>
          ) : (
            <code>{key}</code>
          )}
        </div>
        <div className="gl-path" aria-hidden="true">
          {loop ? '↩' : '→'}
        </div>
        <div className="gl-go">
          {fixed ? (
            <span>{k === 'pending' ? 'Wait for a change' : 'Complete card'}</span>
          ) : (
            <select
              aria-label={'Destination for ' + key + ' on ' + label}
              value={value}
              disabled={pending}
              aria-invalid={invalid || undefined}
              title={
                route.to
                  ? 'Continue to ' + stepTitle(p.states[route.to], catalog)
                  : route.wait
                    ? 'Wait for resolution, then retry ' + label
                    : 'Choose a step or transfer this card'
              }
              onChange={(event) => redirect(event.target.value)}
            >
              <option value="" disabled>
                Choose destination
              </option>
              <optgroup label="Steps">
                {sequence.map((step) => (
                  <option key={step} value={'to.' + step}>
                    {display(p.states[step])}
                    {step === id ? ' (repeat)' : ''}
                  </option>
                ))}
              </optgroup>
              <optgroup label="Transfer this card">
                {transferrable.map(([name, target]) => (
                  <option key={name} value={'pipeline.' + name}>
                    Pipeline {display(target)}
                  </option>
                ))}
                {incompatible && (
                  <option disabled value={value}>
                    Pipeline {display(d.pipelines[route.pipeline])} · check inputs
                  </option>
                )}
              </optgroup>
              {node.worker && <option value="wait.resolution">Wait for resolution</option>}
            </select>
          )}
        </div>
        <div className="gl-wire-action">
          {(route.to || !value) && <Insert id={id} result={k} />}
          {route.pipeline && (
            <Button
              tone="small ghost"
              icon="arrow"
              title={'Open pipeline ' + display(d.pipelines[route.pipeline])}
              aria-label={'Open pipeline ' + display(d.pipelines[route.pipeline]) + ' from ' + label}
              onClick={() => open({ pipe: route.pipeline })}
            >
              Open
            </Button>
          )}
        </div>
        <small>
          {[
            ...(route.wait === 'resolution' ? ['Retry ' + label] : []),
            ...(fields.length ? ['Needs ' + fields.join(', ')] : []),
          ].join(' · ')}
        </small>
      </div>
      {invalid && (
        <div className="gl-design-error" tabIndex={-1}>
          <Problem>{problem.message}</Problem>
        </div>
      )}
      {selected && <ResultOptions id={id} k={k} />}
    </>
  )
}

function Step({ id, sequence }) {
  const { p, pipe, show, node, revision, editing, problem, catalog, prepare } = useStep(id)
  const fields = editing === 'step'
  const label = display(node)
  const activeError = problem?.pipe === pipe && problem.step === id
  const stepName = stepTitle(node, catalog)
  const expand = () =>
    show(fields ? {} : { step: id, editor: 'step' }, fields ? undefined : at(id) + '.gl-step-fields input')
  const test = () => {
    if (editing === 'test') show({})
    else if (prepare()) show({ step: id, editor: 'test' }, at(id) + '.gl-test')
  }
  return (
    <li
      data-node={id}
      className={
        (node.worker ? 'worker' : node.wait ? 'decision' : 'check') +
        (editing ? ' gl-open' : '') +
        (activeError ? ' gl-invalid-node' : '')
      }
    >
      <div className="gl-map-node">
        <Button
          tone="ghost gl-step-trigger"
          aria-label={stepName + ' ' + label + ' step'}
          aria-expanded={fields}
          onClick={expand}
        >
          <b>{stepName}</b> <code>{label}</code>
          <Icon name="right" size={14} />
        </Button>
        <small>
          {p.entry === id && <strong>Start · </strong>}
          {node.worker
            ? catalog.assignments[node.assignment || 'task']
            : node.wait
              ? 'Wait for a decision'
              : 'Automatic check'}
          {node.stackable && ' · Stacking allowed'}
          {(node.requires_closed || closed(node)) && ' · Needs closed prerequisites'}
        </small>
        {node.worker && (
          <div className="gl-step-actions">
            <Button
              tone="ghost small gl-add-result"
              icon="plus"
              aria-expanded={editing === 'add'}
              disabled={Object.keys(node.on).length >= 64}
              aria-label={'Add result to ' + label}
              onClick={() =>
                show(
                  editing === 'add' ? {} : { step: id, editor: 'add' },
                  editing === 'add' ? undefined : at(id) + '.gl-inline :is(select, button:enabled)',
                )
              }
            >
              Result
            </Button>
            <Button
              tone="ghost small gl-test-trigger"
              icon="play"
              aria-label={'Test reply for ' + label}
              aria-expanded={editing === 'test'}
              onClick={test}
            >
              Test reply
            </Button>
          </div>
        )}
      </div>
      <div className="gl-wires">
        {Object.keys(node.on).map((k) => (
          <Route key={k} id={id} k={k} sequence={sequence} />
        ))}
        {editing === 'add' && <AddResult id={id} />}
      </div>
      {activeError && !problem.result && !nameError(p.states, id, 'step') && (
        <div tabIndex={-1} className="gl-design-error">
          <Problem>{problem.message}</Problem>
        </div>
      )}
      {fields && <StepFields id={id} />}
      {editing === 'remove' && <RemoveStep id={id} />}
      {editing === 'test' && <TestReply key={revision} id={id} />}
    </li>
  )
}

export function StepList() {
  const { p } = useDesigner()
  const sequence = sequenceOf(p)
  return (
    <>
      <div className="gl-design-labels">
        <div>
          Step <Insert />
        </div>
        <div>
          <span>Result</span>
          <span>Destination</span>
          <span>Conditions</span>
        </div>
      </div>
      <ol className="gl-map gl-editable" aria-label={display(p) + ' steps'}>
        {sequence.map((id) => (
          <Step key={id} id={id} sequence={sequence} />
        ))}
      </ol>
    </>
  )
}
