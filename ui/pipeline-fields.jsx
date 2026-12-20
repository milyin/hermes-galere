import React, { createContext, useContext, useRef, useEffect, useState } from 'react'
import { Button, Input, Doc, Problem, useApp } from './common'
import { display, materialize } from './pipeline-draft.mjs'

import { where } from './pipelines'

export const Designer = createContext(null)
export const useDesigner = () => useContext(Designer)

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
            label="Sample choice"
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
            <summary>Rendered operation prompt</summary>
            <pre tabIndex={0}>{test.meta.prompt}</pre>
          </details>
          <details>
            <summary>JSON Schema for this step</summary>
            <pre tabIndex={0}>{JSON.stringify(test.meta.schema, null, 2)}</pre>
          </details>
        </>
      )}
      {error && <Problem>{error}</Problem>}
    </section>
  )
}
