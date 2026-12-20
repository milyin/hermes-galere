import React, { createContext, useContext, useRef, useEffect, useState } from 'react'
import { Button, Icon, Input, Panel, Doc, Problem, useApp, copy } from './common'
import { bySignal, display, fresh, nameError, nameHelp, materialize } from './pipeline-draft.mjs'

import { where } from './pipelines'

export const Designer = createContext(null)
export const useDesigner = () => useContext(Designer)

export function Requirements({ value = [], update, label = 'Required fields', note }) {
  return (
    <Input
      label={label}
      note={note || 'Use reason or named links such as links.report. Separate fields with commas.'}
      placeholder="For example, links.benchmark"
      value={value.join(',')}
      onChange={(v) => update(v ? v.split(',') : [])}
    />
  )
}

export function NewResult({ step }) {
  const { d, action, pipe } = useDesigner()
  const add = () => {
    const signal = fresh(d.signals, 'result')
    action(
      (next) => {
        next.signals[signal] = { description: '', name: signal }
        if (step) next.pipelines[pipe].states[step].on[signal] = {}
      },
      step ? { step, result: signal, editor: 'define' } : { page: 'results', signal },
      '.gl-defined input',
      true,
    )
  }
  return (
    <Button icon="plus" tone="small" disabled={Object.keys(d.signals).length >= 128} onClick={add}>
      New result
    </Button>
  )
}

export function ResultFields({ id, local = false }) {
  const { d, action, show, catalog, problem } = useDesigner()
  const value = d.signals[id]
  const builtIn = Object.hasOwn(catalog.signals, id)
  const minimum = builtIn ? catalog.signals[id].require || [] : []
  const refs = bySignal(d, id)
  const update = (parts) => action((next) => Object.assign(next.signals[id], parts))
  const server = problem?.signal === id ? problem.message : null
  const error = nameError(d.signals, id, 'result')
  return (
    <div className="gl-defined gl-stack">
      <div className="gl-form">
        <Input
          label="Result name"
          disabled={builtIn}
          value={value.name}
          error={error}
          onChange={(name) => update({ name })}
          maxLength={48}
          note={builtIn ? 'Built-in result. Its name is shared across the project.' : nameHelp}
        />
        <div className="gl-stack">
          {!!minimum.length && (
            <p>
              Always required · <code>{minimum.join(', ')}</code>
            </p>
          )}
          <Requirements
            label={minimum.length ? 'Additional required fields' : 'Required fields'}
            value={(value.require || []).filter((f) => !minimum.includes(f))}
            update={(list) => update({ require: [...minimum, ...list] })}
          />
        </div>
      </div>
      <Input
        label="When to return it"
        rows={2}
        value={value.description}
        maxLength={1000}
        error={!error && !value.description.trim() ? server : undefined}
        onChange={(description) => update({ description })}
        note="These instructions appear in the Worker’s prompt on every step that uses this result."
      />
      {!!server && !error && !!value.description.trim() && (
        <div className="gl-design-error" tabIndex={-1}>
          <Problem>{server}</Problem>
        </div>
      )}
      <div className="gl-row">
        <small className="gl-grow">
          {refs.length ? 'Used by ' + refs.join(', ') : 'Available to add to any Worker step.'}
        </small>
        {builtIn && (
          <Button
            tone="small"
            onClick={() =>
              action((next) => {
                next.signals[id] = { name: id, ...copy(catalog.signals[id]) }
              })
            }
          >
            Restore built-in definition
          </Button>
        )}
        {!builtIn && !local && (
          <Button
            tone="small dangerText"
            disabled={!!refs.length}
            title={refs.length ? 'Remove this result from its steps first' : 'Remove from the draft'}
            onClick={() =>
              action(
                (next) => {
                  delete next.signals[id]
                },
                { page: 'results' },
                '.gl-design-section',
              )
            }
          >
            Delete result
          </Button>
        )}
        {!local && (
          <Button tone="small" onClick={() => show({ page: 'results' }, '[data-signal="' + id + '"] button')}>
            Done
          </Button>
        )}
      </div>
    </div>
  )
}
export function Results() {
  const { d, view, show } = useDesigner()
  return (
    <Panel
      name="Results"
      action={<NewResult />}
      sub={
        <>
          Choose a <Doc topic="results">result</Doc> to change its meaning or required fields everywhere it’s
          used. Add it to a Worker step to give it a destination.
        </>
      }
    >
      {Object.entries(d.signals).map(([id, value]) => {
        const active = view.signal === id
        const refs = bySignal(d, id)
        return (
          <div key={id} className="gl-line gl-signal-definition" data-signal={id}>
            <Button
              tone="ghost"
              aria-expanded={active}
              aria-label={'Result ' + display(value)}
              onClick={() => show({ page: 'results', signal: active ? undefined : id })}
            >
              <Icon name="right" size={14} />
              <code>{display(value)}</code>
            </Button>
            <div className="gl-grow">
              <p>{value.description || 'Add instructions for this result.'}</p>
              <small>
                {value.require?.length ? 'Needs ' + value.require.join(', ') + ' · ' : ''}
                {refs.length} {refs.length === 1 ? 'step' : 'steps'}
              </small>
            </div>
            {active && <ResultFields id={id} />}
          </div>
        )
      })}
    </Panel>
  )
}

export function TestReply({ id }) {
  const { p, show, d, cfg, failure: showError } = useDesigner()
  const step = display(p.states[id])
  const pipeline = display(p)
  const [payload] = useState(() => ({ config: materialize(d, cfg).config, pipeline, state: step }))
  const alive = useRef(false)
  const { read } = useApp()
  const [test, set] = useState()
  const [error, warn] = useState('')
  const [busy, working] = useState(false)

  const make = (meta, signal) => {
    const body = { request: 'preview', status: signal, links: { ...meta.links } }
    for (const field of meta.contract[signal].require) {
      if (field === 'reason') body.reason = 'Example explanation'
      else if (field.startsWith('links.')) {
        const name = field.slice(6)
        body.links[name] ??= 'work:' + name
      }
    }
    return { meta, signal, body: JSON.stringify(body, null, 2) }
  }
  const sample = async () => {
    working(true)
    warn('')
    try {
      const data = await read('preview', payload)
      if (alive.current) set(make(data, Object.keys(data.contract)[0]))
    } catch (e) {
      if (alive.current && !showError(e)) warn(e.message)
    } finally {
      if (alive.current) working(false)
    }
  }
  const validate = async () => {
    working(true)
    warn('')
    try {
      const result = await read('preview', { ...payload, reply: test.body })
      if (!alive.current) return
      if (result.error) warn(result.error)
      set({ ...test, destination: result.destination })
    } catch (e) {
      if (alive.current && !showError(e)) warn(e.message)
    } finally {
      if (alive.current) working(false)
    }
  }
  useEffect(() => {
    alive.current = true
    if (payload.config) sample()
    return () => {
      alive.current = false
    }
  }, [])
  return (
    <section tabIndex={-1} className="gl-test gl-stack">
      <div className="gl-row">
        <h4>Test {step}</h4>
        <Button icon="play" disabled={busy} onClick={sample}>
          {test ? 'Reset sample' : 'Test reply'}
        </Button>
        <small>
          Try the unsaved rules. No Worker or GitHub request runs. <Doc topic="preview">What this tests</Doc>
        </small>
        <span className="gl-spacer" />
        <Button tone="small" onClick={() => show({}, '[data-node=' + id + '] .gl-test-trigger')}>
          Close test
        </Button>
      </div>
      {busy && <p role="status">Checking the draft…</p>}
      {test && (
        <>
          <Input
            label="Sample result"
            disabled={busy}
            options={Object.keys(test.meta.contract)}
            value={test.signal}
            onChange={(signal) => {
              warn('')
              set(make(test.meta, signal))
            }}
          />
          <Input
            label="Sample JSON reply"
            disabled={busy}
            value={test.body}
            rows={8}
            spellCheck={false}
            onChange={(body) => {
              warn('')
              set({ ...test, body, destination: null })
            }}
            note="Use preview as the request ID. Keep the sample task link. Try removing a required field."
          />
          <div className="gl-row">
            <Button tone="primary" onClick={validate} disabled={busy}>
              Check reply
            </Button>
            {test.destination && !error && (
              <span role="status">
                <b>Valid reply</b> → {where(test.destination, step)}
              </span>
            )}
          </div>
          <details>
            <summary>JSON Schema for this step</summary>
            <pre>{JSON.stringify(test.meta.schema, null, 2)}</pre>
          </details>
        </>
      )}
      {error && <Problem>{error}</Problem>}
    </section>
  )
}
