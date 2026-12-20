import React, { useEffect, useLayoutEffect, useRef, useState } from 'react'
import { Button, Check, Doc, Help, LogLink, Problem, RunLink, Tag, id, useApp } from './common'
import { conflict } from './document-draft'

function Diff({ text }) {
  if (!text) return <p>No differences.</p>
  return (
    <pre tabIndex={0} className="gl-diff">
      {text.split('\n').map((line, i) => (
        <span
          key={i}
          className={
            line.startsWith('+')
              ? 'gl-plus'
              : line.startsWith('-')
                ? 'gl-minus'
                : line.startsWith('@@')
                  ? 'gl-context'
                  : ''
          }
        >
          {line + '\n'}
        </span>
      ))}
    </pre>
  )
}

function TextEditor({ text, onChange, editor, input }) {
  const gutter = useRef()
  const [line, point] = useState(1)
  const [wrap, setWrap] = useState(false)
  const [copied, report] = useState('')
  useEffect(() => report(''), [text])
  useLayoutEffect(() => {
    if (!wrap) gutter.current.scrollTop = input.current.scrollTop
    point(text.slice(0, input.current.selectionStart).split('\n').length)
  }, [text, wrap])
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(text)
      report('Copied ' + editor.file + '.yaml')
    } catch {
      input.current?.select()
      report('Text selected. Press Ctrl+C or ⌘C to copy.')
    }
  }
  const { pending } = useApp()
  const lines = text.split('\n')
  return (
    <>
      <div className="gl-row gl-yaml-tools">
        <select aria-label="Go to section" value="" onChange={(e) => jump(input, Number(e.target.value))}>
          <option value="" disabled>
            Go to section…
          </option>
          {lines.map((value, i) => {
            const key = value.match(/^([\w-]+):(?:\s|$)/)?.[1]
            return key && key !== 'version' ? (
              <option key={i} value={i + 1}>
                {key}
              </option>
            ) : null
          })}
        </select>
        <Check checked={wrap} onChange={setWrap}>
          Wrap long lines
        </Check>
        <span className="gl-spacer" />
        {copied && <small role="status">{copied}</small>}
        <Button tone="small" onClick={copy}>
          Copy YAML
        </Button>
      </div>
      <div className="gl-yaml-code">
        <pre ref={gutter} aria-hidden="true" hidden={wrap}>
          {lines.map((_, i) => i + 1).join('\n')}
        </pre>
        <textarea
          ref={input}
          wrap={wrap ? 'soft' : 'off'}
          autoCorrect="off"
          autoCapitalize="off"
          spellCheck={false}
          readOnly={pending || editor.saving}
          aria-label={editor.file + '.yaml'}
          aria-invalid={!!editor.error || editor.conflictFound}
          onScroll={(e) => {
            gutter.current.scrollTop = e.currentTarget.scrollTop
          }}
          onSelect={(e) => point(text.slice(0, e.currentTarget.selectionStart).split('\n').length)}
          value={text}
          onChange={(e) => onChange(e.target.value)}
        />
      </div>
      <div className="gl-row">
        <small>
          Line {line} of {lines.length} · YAML 1.2 · Use spaces for indentation
        </small>
        <span className="gl-spacer" />
        <small>
          Secrets stay in Hermes. <Doc topic="config">Configuration reference</Doc>
        </small>
      </div>
    </>
  )
}

const blocks = /^<<<<<<< Project\r?\n(.*?)^=======\r?\n(.*?)^>>>>>>> Installed Galère(?:\r?\n|$)/gms
function jump(input, line, amount = 1) {
  const area = input.current
  if (!area) return
  const lines = area.value.split('\n')
  const start = lines.slice(0, line - 1).join('\n').length + (line > 1 ? 1 : 0)
  area.focus({ preventScroll: true })
  area.setSelectionRange(start, start + lines.slice(line - 1, line + amount - 1).join('\n').length)
  const height = parseFloat(getComputedStyle(area).lineHeight)
  if (area.wrap === 'off') area.scrollTop = (line - 3) * height
  else {
    // Restore the line's visual position when earlier prompts wrap.
    const measure = document.createElement('div')
    const style = getComputedStyle(area)
    Object.assign(measure.style, {
      position: 'absolute',
      visibility: 'hidden',
      left: '0',
      top: '0',
      boxSizing: 'border-box',
      whiteSpace: 'pre-wrap',
      overflowWrap: 'anywhere',
      font: style.font,
      lineHeight: style.lineHeight,
      width: area.clientWidth + 'px',
      padding: style.padding,
      tabSize: style.tabSize,
    })
    measure.textContent = area.value.slice(0, start) + 'X'
    area.parentElement.append(measure)
    area.scrollTop =
      measure.offsetHeight - 4 * height - parseFloat(style.paddingTop) - parseFloat(style.paddingBottom)
    measure.remove()
  }
  area.scrollLeft = 0
  area.scrollIntoView({ block: 'nearest' })
}

export function YamlEditor({ editor }) {
  const { project, perform, write, read, ask, state, pending } = useApp()
  const { file, yaml, revision, change, error, warn, conflictFound, command, stale } = editor
  const { files, templates, before, merged } = yaml
  const text = files[file]
  const input = useRef()
  const [comparing, compare] = useState()
  const [status, tell] = useState('')
  const [busy, wait] = useState('')
  const [help, request] = useState()
  const label = file + '.yaml'
  const meta = templates[file]
  const unresolved = Array.from(text.matchAll(blocks))
  const line = error.match(/Line (\d+)/)?.[1]
  useEffect(() => {
    compare()
    tell('')
    request((h) => (h?.source === text ? h : undefined))
  }, [text])
  useEffect(() => {
    if (!help?.run || help.proposal || help.error) return
    let cancelled = false,
      timer
    const poll = async () => {
      try {
        const answer = await read('merge_proposal', { project: project.id, run: help.run, text })
        if (cancelled) return
        if (answer.status === 'running') timer = setTimeout(poll, 2300)
        else request({ ...help, proposal: answer })
      } catch (e) {
        if (!cancelled) request({ ...help, error: e.message })
      }
    }
    poll()
    return () => {
      cancelled = true
      clearTimeout(timer)
    }
  }, [help?.run, text])
  const replace = (body, group = false, other = {}) => {
    if (help) request()
    compare()
    tell('')
    change({ ...yaml, files: { ...files, [file]: body }, ...other }, group)
  }
  const work = (message, fn) =>
    perform(
      async () => {
        wait(message)
        tell('')
        warn('')
        try {
          await fn()
        } finally {
          wait('')
        }
      },
      (e) => {
        if (e.log) return false
        warn(e.message)
        return true
      },
    )
  const merge = () =>
    work('Merging with the installed template…', async () => {
      const result = await command('merge', { file, files })
      if (result.text === text && meta.base === result.template) {
        tell('This draft already includes the installed template.')
        return
      }
      replace(result.text, false, {
        before: { ours: text, conflicted: result.text },
        merged: result.template,
      })
    })
  const helpMerge = () =>
    ask(
      'Ask Repair Service',
      'Send the previous template, your draft, the installed template and the conflict blocks to the Repair Service model for a proposal? This can incur model charges. Only you can save the result.',
      () =>
        work('Starting Repair Service…', async () => {
          const run = await write('request_merge', {
            project: project.id,
            revision,
            file,
            template: merged,
            ours: before.ours,
            text,
          })
          request({ source: text, run })
        }),
      'primary',
    )
  return (
    <div className="gl-yaml gl-stack">
      <div className="gl-heading">
        <div>
          <h2>{label}</h2>
          <p>
            {file === 'workflow'
              ? 'Team, Operations, Pipelines and Schedules edit this file.'
              : 'General, GitHub access and Backup edit this file.'}{' '}
            Switching tabs validates the draft. Save changes commits it to project Git.
          </p>
        </div>
        <div className="gl-row">
          <Button
            onClick={() =>
              work('Checking both files…', async () => {
                await command('validate', { files })
                tell('Both files are valid. No changes were saved.')
              })
            }
          >
            Validate
          </Button>
          <Button
            disabled={stale}
            onClick={() =>
              comparing
                ? compare()
                : work('Comparing files…', async () => compare(await command('compare', { file, files })))
            }
          >
            {comparing ? 'Close comparison' : 'Compare'}
          </Button>
          <Button disabled={stale || conflictFound || !!merged} icon="Workflow" onClick={merge}>
            Merge
          </Button>
        </div>
      </div>
      <div className="gl-row">
        <small>Project Git · {id(revision)}</small>
        <small>Base · {id(meta.base)}</small>
        <small>
          Installed template · Galère {state.version} · {id(meta.installed)}
        </small>
        {merged ? (
          <Tag tone="amber">Merge in draft</Tag>
        ) : meta.base === meta.installed ? (
          <Tag tone="dim">Current template</Tag>
        ) : (
          <Tag tone="blue">Template update available</Tag>
        )}
        {merged && (
          <Button tone="small" onClick={() => replace(before.ours, false, { before: null, merged: null })}>
            Undo merge
          </Button>
        )}
      </div>
      <Help title="What does Merge do?">
        <p>
          Git compares your draft and the installed template with the last template you accepted. Review the
          result and save to accept it as your new base. The running project keeps its saved settings until
          then. Your Git backup syncs separately. <Doc topic="merge">How to resolve conflicts</Doc>
        </p>
      </Help>
      {(busy || status) && <p role="status">{busy || status}</p>}
      {comparing && (
        <div className="gl-panel gl-pad">
          <h3>Draft changes since the last save</h3>
          <Diff text={comparing.changes} />
          <h3>Changes in the installed template</h3>
          <Diff text={comparing.template} />
          <Help title="Compare draft with installed template">
            <Diff text={comparing.local} />
          </Help>
        </div>
      )}
      {error && (
        <Problem>
          {error} {editor.log && <LogLink {...editor.log} />}{' '}
          {line && (
            <Button tone="small" onClick={() => jump(input, Number(line))}>
              Go to line {line}
            </Button>
          )}
        </Problem>
      )}
      {conflictFound && (
        <div className="gl-callout gl-stack">
          <div className="gl-row">
            <strong>Resolve every conflict before saving</strong>
            <span className="gl-spacer" />
            {before?.conflicted === text && (
              <Button disabled={stale || !!(help?.run && !help.error)} onClick={helpMerge}>
                Ask Repair Service
              </Button>
            )}
          </div>
          <p>
            Choose either version for each block or edit the YAML below. Remove all conflict markers, then
            validate the result.
          </p>
          {help && (
            <div className="gl-stack">
              <div className="gl-row">
                <span role="status">
                  {help.error ||
                    (help.proposal
                      ? 'Proposal ready for review'
                      : 'Waiting for Repair Service and the next scheduler check…')}
                </span>
                <RunLink run={help.run} />
              </div>
              {help.proposal && (
                <>
                  <p>{help.proposal.reason}</p>
                  <Help title="Review proposed YAML">
                    <pre className="gl-diff" tabIndex={0}>
                      {help.proposal.text}
                    </pre>
                  </Help>
                  <div className="gl-row">
                    <Button onClick={() => replace(help.proposal.text)}>Use proposal in draft</Button>
                    <Button onClick={() => request()}>Dismiss proposal</Button>
                  </div>
                </>
              )}
            </div>
          )}
          {unresolved.map((part, i) => {
            const at = text.slice(0, part.index).split('\n').length
            return (
              <div key={i} className="gl-conflict">
                <Button
                  tone="small ghost"
                  onClick={() => jump(input, at, part[0].trimEnd().split('\n').length)}
                >
                  Conflict {i + 1} · line {at}
                </Button>
                <div className="gl-conflict-sides">
                  {[1, 2].map((n) => (
                    <div key={n}>
                      <strong>{n === 1 ? 'Your project' : 'Installed template'}</strong>
                      <pre tabIndex={0}>{part[n] || '(deleted)'}</pre>
                      <Button
                        tone="small"
                        onClick={() =>
                          replace(
                            text.slice(0, part.index) + part[n] + text.slice(part.index + part[0].length),
                          )
                        }
                      >
                        {n === 1 ? 'Accept ours' : 'Accept theirs'}
                      </Button>
                    </div>
                  ))}
                </div>
              </div>
            )
          })}
        </div>
      )}
      {merged && !conflict.test(text) && (
        <p role="status">Review the merged draft. Save changes accepts the new template base.</p>
      )}
      <TextEditor {...{ text, editor, input }} onChange={(body) => replace(body, true)} />
    </div>
  )
}
