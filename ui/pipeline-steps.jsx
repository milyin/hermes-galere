import React, { useState } from 'react'
import { Button, Check, Doc, Icon, Input, Problem, useApp } from './common'
import { stepTitle, where } from './pipelines'
import { useDesigner, TestReply } from './pipeline-fields'
import {
  choiceLabel,
  connects,
  chosen,
  display,
  entries,
  fixedRoute,
  fresh,
  incoming,
  inputOf,
  insert,
  integrates,
  nameError,
  needsWorker,
  legacyChecks,
  placement,
  remove,
  conditions,
  resolve,
  routeName,
  sequenceOf,
  stepError,
} from './pipeline-draft.mjs'

const closed = (n) => ['prerequisites', 'verify_delivery', 'verify_objective', 'close'].includes(n.operation)
const at = (id) => '[data-node="' + id + '"] '
const routeAt = (id, k) => at(id) + '[data-route="' + k + '"] '
const kindOf = (n) => (n.step ? 'step' : n.operation ? 'operation' : 'wait')
const codeOf = (n) => kindOf(n) + '.' + n[kindOf(n)]
function useStep(id) {
  const all = useDesigner()
  const { pipe, p, view, show, action, d } = all
  const node = p.states[id]
  const bound = resolve(p, node, d.steps)
  const set = (fields) => action((next) => Object.assign(next.pipelines[pipe].states[id], fields))
  const change = (fn) => action((next) => fn(next.pipelines[pipe].states[id]))
  const editing = view.step === id ? view.editor : ''
  const done = () => show({}, at(id) + '.gl-step-trigger')
  return { ...all, node, bound, set, change, editing, done }
}

function Insert({ id, result }) {
  const { p, show, view, d } = useDesigner()
  const disabled = Object.keys(p.states).length >= 64
  const step = id && p.states[id]
  const label = step
    ? 'Insert step after ' + display(step) + ' · ' + choiceLabel(d, step, result)
    : 'Insert first step before ' + display(p.states[p.entry])
  const open = view.editor === 'insert' && id === view.step && result === view.result
  return (
    <Button
      icon="plus"
      tone="ghost small gl-insert"
      disabled={disabled}
      title={disabled ? 'A pipeline supports up to 64 steps' : label}
      aria-label={label}
      aria-expanded={open}
      onClick={() =>
        show(open ? {} : { editor: 'insert', step: id, result }, open ? null : '.gl-inserting select')
      }
    >
      {step ? 'Step' : 'First step'}
    </Button>
  )
}

// Show the effects of replacement before changing any route. The same
// chooser is used to add a first step and to insert one on a single edge.
function Choose({ id, result, replace = false }) {
  const { cfg, catalog, d, p, pipe, show, action, reject } = useDesigner()
  const old = replace ? p.states[id] : undefined
  const [picked, pick] = useState()
  const [continuation, select] = useState()
  const previous = replace ? null : id ? p.states[id].on[result] : { to: p.entry }
  const value = picked ?? (old ? codeOf(old) : '')
  const [kind, key] = value.split('.')
  const worker = kind === 'step'
  const name = worker ? display(d.steps[key]) : key
  const step = key && placement(old?.name || fresh(p.states, name), kind, key, d, catalog, old)
  const current = old && codeOf(old) === value
  const problem = worker && !current && stepError(d, cfg, key)
  const selected = id && p.states[id]
  const mayCheck = replace
    ? p.entry !== id && incoming(p, id).every((item) => p.states[item.step].step)
    : !!selected?.step
  const beforeCheck = needsWorker(catalog, p.states[previous?.to])
  const visible = new Set([...catalog.builtins, ...legacyChecks(catalog, d)])
  const builtins = (kind, list) =>
    Object.keys(list)
      .filter(
        (op) =>
          !beforeCheck &&
          (kind === 'wait' || visible.has(op)) &&
          (!catalog.kinds[op] || catalog.kinds[op] === inputOf(p)) &&
          (mayCheck || !catalog.publication_checks.includes(op) || op === old?.operation),
      )
      .map((op) => [kind + '.' + op, catalog.checks[op].title])
  const options = [
    ...(old ? [] : [['', 'Choose a step']]),
    ...entries(d.steps).map(([id, s]) => ['step.' + id, display(s) + ' · ' + s.worker]),
    ...builtins('wait', catalog.waits),
    ...builtins('operation', catalog.operations),
  ]
  const outcomes = step
    ? entries(step.on)
        .filter(([k]) => !fixedRoute(kind, k))
        .map(([k]) => [k, choiceLabel(d, step, k)])
    : []
  const onward = continuation ?? outcomes.find(([k]) => !routeName(step.on[k]))?.[0] ?? outcomes[0]?.[0]
  const dropped =
    old && step
      ? Object.keys(old.on)
          .map((k) => choiceLabel(d, old, k))
          .filter((label) => !Object.keys(step.on).some((k) => choiceLabel(d, step, k) === label))
      : []
  const commit = () => {
    if (!step || current || problem) return
    const target = old ? id : step.name
    if (worker && cfg.workers[d.steps[key].worker].role === 'Merger') step.requires_closed = true
    action(
      (next) => {
        const pipeline = next.pipelines[pipe]
        if (old) pipeline.states[id] = step
        else insert(pipeline, step, routeName(previous) ? onward : null, id, result)
      },
      { editor: 'step', step: target },
      at(target) + '.gl-step-fields input',
      !old,
    )
    pick()
  }
  return (
    <div className={old ? 'gl-stack' : 'gl-inline gl-inserting gl-stack'}>
      {!old && (
        <h4>
          {selected
            ? 'Insert after ' + display(selected) + ' · ' + choiceLabel(d, selected, result)
            : 'Insert before ' + display(p.states[p.entry])}
        </h4>
      )}
      <div className="gl-form">
        <Input
          label="Choose operation"
          value={value}
          options={options}
          onChange={(v) => {
            pick(v)
            select()
          }}
        />
        {step && previous && routeName(previous) && outcomes.length > 1 && (
          <Input
            label={
              'Continue to ' +
              (previous.to ? display(p.states[previous.to]) : display(d.pipelines[previous.pipeline])) +
              ' on'
            }
            value={onward}
            options={outcomes}
            onChange={select}
          />
        )}
      </div>
      {beforeCheck && <small>The next check needs a reply, so only a Worker operation can go here.</small>}
      {problem && (
        <div className="gl-row">
          <Problem>{problem.message}</Problem>
          <Button tone="small" onClick={() => reject({ ...problem, page: 'steps', kind: 'step', id: key })}>
            Fix in Operations
          </Button>
        </div>
      )}
      {step && !current && !problem && (
        <>
          <p>
            {worker ? 'Worker · ' + d.steps[key].worker : catalog.checks[key].inputs} Outcomes ·{' '}
            {Object.keys(step.on)
              .map((k) => choiceLabel(d, step, k))
              .join(', ')}
          </p>
          {old && (
            <p>
              Matching outcomes keep their destinations.{' '}
              {dropped.length ? 'Remove these routes · ' + dropped.join(', ') : ''}
            </p>
          )}
          <p>Choose the missing destinations on the diagram before saving.</p>
        </>
      )}
      {(!old || !current) && (
        <div className="gl-row">
          <Button tone="small primary" disabled={!step || !!problem} onClick={commit}>
            {old ? 'Replace step' : 'Insert step'}
          </Button>
          <Button
            tone="small ghost"
            onClick={() =>
              old ? pick() : show({}, id ? routeAt(id, result) + '.gl-insert' : '.gl-design-labels button')
            }
          >
            Cancel
          </Button>
        </div>
      )}
    </div>
  )
}

function RemoveStep({ id }) {
  const { p, pipe, action, node, d, show, catalog } = useStep(id)
  const routes = incoming(p, id)
  const redirects = routes.map(
    ({ step, result }) => display(p.states[step]) + ' · ' + choiceLabel(d, p.states[step], result),
  )
  if (p.entry === id) redirects.unshift('Entry step')
  const mayCheck = p.entry !== id && routes.every(({ step }) => p.states[step].step)
  const allowed = (k) => k !== id && (mayCheck || !needsWorker(catalog, p.states[k]))
  const options = Object.entries(p.states)
    .filter(([k]) => allowed(k))
    .map(([k, n]) => [k, display(n)])
  const choices = Array.from(
    new Set(
      Object.values(node.on)
        .map((r) => r.to)
        .filter((k) => k && allowed(k)),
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
        <p>This position has no incoming routes.</p>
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
  const { p, node, set, show, done, d, catalog } = useStep(id)
  const from = incoming(p, id).map(
    ({ step, result }) => display(p.states[step]) + ' · ' + choiceLabel(d, p.states[step], result),
  )
  const invalid = nameError(p.states, id, 'position')
  const contract = catalog.checks[node.operation || node.wait]
  const fixed = closed(node) || integrates(p, node, d.steps)
  return (
    <div className="gl-inline gl-stack gl-step-fields">
      <div className="gl-form">
        <Input
          label="Position name"
          value={node.name}
          maxLength={48}
          error={invalid}
          onChange={(name) => set({ name })}
          note="A local name for this step in the diagram."
        />
        <Choose id={id} replace />
      </div>
      {from.length > 0 && <p>Reached from {from.join(', ')}</p>}
      {contract && (
        <p>
          <b>{contract.actor}</b> · {contract.inputs}
        </p>
      )}
      <div className="gl-form">
        <Check checked={node.stackable} onChange={(stackable) => set({ stackable })}>
          Allow dependent cards to stack on work at this step
        </Check>
        <Check
          checked={!!node.requires_closed || fixed}
          disabled={fixed}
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
            show({ step: id, editor: 'remove' }, at(id) + '.gl-inline :is(select,button:enabled)')
          }
        >
          Remove step
        </Button>
        <small className="gl-grow">
          Removing a position keeps its definition in Operations.{' '}
          <Doc topic="priority">Dependencies and stacking</Doc>
        </small>
        <Button tone="small" disabled={!!invalid} onClick={done}>
          Done
        </Button>
      </div>
    </div>
  )
}
function Route({ id, k, sequence }) {
  const { d, pipe, p, node, bound, catalog, change, editing, view, show, problem, open } = useStep(id)
  const { pending } = useApp()
  const route = node.on[k]
  const key = choiceLabel(d, node, k)
  const label = display(node)
  const selected = view.result === k && editing === 'result'
  const hint = conditions(bound, k, null, catalog)
  const value = routeName(route)
  const loop = route.to && sequence.indexOf(route.to) <= sequence.indexOf(id)
  const fixed = node.operation && (k === 'pending' || k === 'closed')
  const invalid = problem?.pipe === pipe && problem.step === id && problem.result === k
  const publication = bound?.choices?.[k]?.publish
  const allowed = (r) => connects(d, p, node, k, r)
  const destinations = sequence.filter(
    (to) => allowed({ to }) && (node.step || to === route.to || !needsWorker(catalog, p.states[to])),
  )
  const transferrable = Object.entries(d.pipelines).filter(([pipeline]) => allowed({ pipeline }))
  const incompatible = value && !allowed(route)
  const redirect = (option) =>
    change((n) => {
      n.on[k] = chosen(option)
    })
  return (
    <>
      <div
        className={
          'gl-wire' +
          (selected ? ' selected' : '') +
          (route.pipeline ? ' transfer' : '') +
          (!value || incompatible ? ' missing' : '')
        }
        data-route={k}
      >
        <div className="gl-return">
          {node.step ? (
            <Button
              tone="ghost small"
              aria-expanded={selected}
              title={bound.choices[k].prompt}
              aria-label={'Result ' + key + ' on ' + label}
              onClick={() =>
                show(
                  selected ? {} : { step: id, editor: 'result', result: k },
                  selected ? undefined : routeAt(id, k) + 'button',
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
              value={incompatible ? '' : value}
              disabled={pending}
              aria-invalid={invalid || undefined}
              title={
                incompatible
                  ? 'Choose a destination for this publication'
                  : route.to
                    ? 'Continue to ' + stepTitle(resolve(p, p.states[route.to], d.steps), catalog)
                    : route.wait
                      ? 'Wait for resolution, then retry ' + label
                      : 'Choose a step or transfer this card'
              }
              onChange={(event) => redirect(event.target.value)}
            >
              <option value="" disabled>
                Choose destination
              </option>
              {!!destinations.length && (
                <optgroup label="Steps">
                  {destinations.map((step) => (
                    <option key={step} value={'to.' + step}>
                      {display(p.states[step])}
                      {step === id ? ' (repeat)' : ''}
                    </option>
                  ))}
                </optgroup>
              )}
              {!!transferrable.length && (
                <optgroup label="Transfer this card">
                  {transferrable.map(([name, target]) => (
                    <option key={name} value={'pipeline.' + name}>
                      Pipeline {display(target)}
                    </option>
                  ))}
                </optgroup>
              )}
              {node.step && !publication && <option value="wait.resolution">Wait for resolution</option>}
            </select>
          )}
        </div>
        <div className="gl-wire-action">
          {!fixed && !route.wait && !['report', 'plan', 'integration'].includes(publication) && (
            <Insert id={id} result={k} />
          )}
          {route.pipeline && !incompatible && (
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
            ...(route.wait === 'resolution' && !incompatible ? ['Retry ' + label] : []),
            ...(hint ? [hint] : []),
          ].join(' · ')}
        </small>
      </div>
      {invalid && (
        <div className="gl-design-error" tabIndex={-1}>
          <Problem>{problem.message}</Problem>
        </div>
      )}
      {selected && (
        <div className="gl-inline gl-stack">
          <p className="gl-map-copy">{bound.choices[k].prompt}</p>
          <div className="gl-row">
            <Button
              tone="small"
              onClick={() =>
                show({ page: 'steps', kind: 'step', id: node.step }, '[data-choice="' + k + '"] textarea')
              }
            >
              Open choice in Operations
            </Button>
          </div>
        </div>
      )}
      {editing === 'insert' && view.result === k && <Choose key={k} id={id} result={k} />}
    </>
  )
}

function Step({ id, sequence }) {
  const { d, p, pipe, show, node, bound, revision, editing, problem, catalog, prepare } = useStep(id)
  const fields = editing === 'step'
  const label = display(node)
  const activeError = problem?.pipe === pipe && problem.step === id
  const stepName = stepTitle(bound, catalog)
  const kind = kindOf(node)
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
        (node.step ? 'worker' : node.wait ? 'decision' : 'check') +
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
          {node.step
            ? 'Operation · ' + display(d.steps[node.step])
            : node.wait
              ? 'Wait for a decision'
              : 'Automatic check'}
          {node.stackable && ' · Stacking allowed'}
          {(node.requires_closed || closed(node) || integrates(p, node, d.steps)) &&
            ' · Needs closed prerequisites'}
        </small>
        <div className="gl-step-actions">
          <Button
            tone="ghost small"
            aria-label={(node.step ? 'Open operation for ' : 'Inputs & outcomes for ') + label}
            onClick={() => show({ page: 'steps', kind, id: node[kind] }, '.gl-definition')}
          >
            {node.step ? 'Open operation' : 'Inputs & outcomes'}
          </Button>
          {node.step && (
            <Button
              tone="ghost small gl-test-trigger"
              icon="play"
              aria-label={'Test reply for ' + label}
              aria-expanded={editing === 'test'}
              onClick={test}
            >
              Test reply
            </Button>
          )}
        </div>
      </div>
      <div className="gl-wires">
        {Object.keys(node.on).map((k) => (
          <Route key={k} id={id} k={k} sequence={sequence} />
        ))}
      </div>
      {activeError && !problem.result && !nameError(p.states, id, 'step') && (
        <div tabIndex={-1} className="gl-design-error">
          <Problem>{problem.message}</Problem>
        </div>
      )}
      {fields && <StepFields key={codeOf(node)} id={id} />}
      {editing === 'remove' && <RemoveStep id={id} />}
      {editing === 'test' && <TestReply key={revision} id={id} />}
    </li>
  )
}

export function StepList() {
  const { p, view } = useDesigner()
  const sequence = sequenceOf(p)
  return (
    <>
      <div className="gl-design-labels">
        <div>
          Step <Insert />
        </div>
        <div>
          <span>Outcome</span>
          <span>Destination</span>
          <span>Conditions</span>
        </div>
      </div>
      {view.editor === 'insert' && !view.step && <Choose />}
      <ol className="gl-map gl-editable" aria-label={display(p) + ' steps'}>
        {sequence.map((id) => (
          <Step key={id} id={id} sequence={sequence} />
        ))}
      </ol>
    </>
  )
}
