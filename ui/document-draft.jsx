import React, { useEffect, useMemo, useRef, useState } from 'react'
import { Button, Problem, useApp, useDirty } from './common'

const same = (a, b) => JSON.stringify(a) === JSON.stringify(b)
export const conflict = /^(?:<{7,}|={7,}|>{7,}|\|{7,})(?:[ \t].*)?\r?$/m

// Share a single history across the forms, graph and exact YAML. A visual
// change patches the last parsed text on the server so comments survive.
export function useDocument({ file, view, show, start, prepare, failure, afterSave, compatible, clear }) {
  const { project, read, perform, write, ask, announce, pending } = useApp()
  const [history, remember] = useState()
  const [error, warn] = useState('')
  const [task, working] = useState('')
  const [log, diagnostic] = useState()
  const focus = useRef(0)
  const base = useMemo(() => start(project.config), [project.revision])
  const empty = { form: base }
  const saving = history?.submitted === project.revision
  const accepted = !!history?.submitted && !saving
  const changed = history && history.revision !== project.revision
  const initial = { revision: project.revision, base, entry: empty, past: [], future: [] }
  if (accepted && history.entry.raw) {
    initial.entry = { form: base, raw: true, yaml: { ...history.entry.yaml, form: base } }
  }
  const canRefresh = changed && !accepted && !history.entry.yaml && compatible?.(history.base, base, history)
  const refreshed = canRefresh
    ? {
        ...history,
        base,
        revision: project.revision,
        entry: { ...history.entry, form: { ...history.entry.form, cfg: project.config } },
        past: history.past.map((v) => ({
          ...v,
          entry: { ...v.entry, form: { ...v.entry.form, cfg: project.config } },
        })),
        future: history.future.map((v) => ({
          ...v,
          entry: { ...v.entry, form: { ...v.entry.form, cfg: project.config } },
        })),
      }
    : null
  const current = accepted || !history ? initial : refreshed || history
  const { entry, revision, past, future } = current
  const { form, yaml, raw } = entry
  const merged = yaml?.merged
  const dirty = (!raw && !same(form, current.base)) || !!merged || !!(yaml && !same(yaml.files, yaml.saved))
  const stale = project.revision !== revision && !saving
  const conflictFound = !!raw && conflict.test(yaml.files[file])
  useDirty(dirty && !saving)
  useEffect(() => {
    if (accepted) remember(raw ? initial : undefined)
    else if (canRefresh) remember(refreshed)
    else if (stale && !dirty && !raw) remember()
  }, [accepted, canRefresh, stale, dirty, raw])

  const resetError = () => {
    warn('')
    diagnostic()
    clear?.()
  }
  const problem = (e) => {
    if (!raw && failure?.(e)) return true
    if (e.log && !e.fields && !raw) return false
    diagnostic(e.log)
    warn(e.message)
    return true
  }
  const cursor = { entry, view }
  const push = (next, group = true) => {
    if (saving || pending) return
    const active = document.activeElement
    const editing = group && active?.matches('input[type=text],input[type=number],textarea') ? active : null
    const joined = editing && editing === current.editing && current.focus === focus.current
    remember({
      ...current,
      entry: next,
      editing,
      focus: focus.current,
      past: joined ? past : [...past.slice(-39), cursor],
      future: [],
    })
    resetError()
  }
  const travel = (redo) => {
    const dest = (redo ? future : past).at(-1)
    if (!dest || saving || pending) return
    remember({
      ...current,
      entry: dest.entry,
      editing: null,
      past: redo ? [...past, cursor] : past.slice(0, -1),
      future: redo ? future.slice(0, -1) : [...future, cursor],
    })
    resetError()
    show(dest.view)
  }
  const command = (op, data = {}) => read('documents', { project: project.id, revision, op, ...data })
  const request = (label, fn) =>
    perform(async () => {
      working(label)
      diagnostic()
      warn('')
      try {
        await fn()
      } finally {
        working('')
      }
    }, problem)
  const format = async (source, value) => {
    if (source.form === form || (!source.form && same(form, current.base))) return source.files
    const res = await command('format', { files: source.files, config: value.config })
    return res.files
  }
  const changeView = (next, toYaml = false) => {
    if (pending || saving) return
    if (!raw && !toYaml) {
      show(next)
      return
    }
    if (toYaml && !raw) {
      const value = prepare(form)
      if (!value) return
      request('Opening ' + file + '.yaml…', async () => {
        const source = yaml || (await command('open'))
        const files = await format(source, value)
        const doc = {
          ...source,
          files,
          saved: source.saved || source.files,
          form,
          renames: combineRenames(source.renames, value.rename_pipelines),
        }
        remember({ ...current, entry: { form, yaml: doc, raw: true }, editing: null })
        show(next)
      })
    } else if (raw && !toYaml) {
      request('Checking both files…', async () => {
        const { config } = await command('validate', { files: yaml.files })
        const form = start(config)
        remember({ ...current, entry: { form, yaml: { ...yaml, form } }, editing: null })
        resetError()
        show(next)
      })
    }
  }
  const discard = () => {
    remember()
    resetError()
    show(null)
  }
  const reset = () =>
    dirty
      ? ask(
          'Discard changes',
          'Reload from project Git and discard unsaved changes in all tabs of this editor? Imported keys and saved memory stay in Hermes.',
          discard,
        )
      : discard()
  const save = () => {
    if (!dirty || saving || stale || conflictFound) return
    const value = raw ? {} : prepare(form)
    if (!value) return
    request('Saving changes…', async () => {
      const payload = {
        project: project.id,
        revision,
        rename_pipelines: combineRenames(yaml?.renames, value.rename_pipelines),
      }
      if (yaml) {
        payload.files = raw ? yaml.files : await format(yaml, value)
        if (merged) payload.merged = { [file]: merged }
      } else payload.config = value.config
      const next = await write('configure', payload)
      if (raw) {
        const source = {
          ...yaml,
          saved: payload.files,
          form: base,
          renames: undefined,
          merged: null,
          before: null,
          templates: {
            ...yaml.templates,
            [file]: {
              ...yaml.templates[file],
              base: merged || yaml.templates[file].base,
            },
          },
        }
        // Retain the selected YAML tab when the new revision arrives.
        remember({
          ...current,
          entry: { ...entry, form: base, yaml: source },
          past: [],
          future: [],
          submitted: next === revision ? undefined : revision,
        })
      } else remember(next === revision ? undefined : { ...current, submitted: revision })
      afterSave?.()
      announce({ text: 'Saved to project Git', log: { action: 'configure' } })
    })
  }
  const shortcut = (e) => {
    if (
      !e.defaultPrevented &&
      !e.isComposing &&
      (e.metaKey || e.ctrlKey) &&
      !e.altKey &&
      !e.target.matches('input,textarea,[contenteditable=true]') &&
      ['y', 'z'].includes(e.key.toLowerCase())
    ) {
      e.preventDefault()
      travel(e.shiftKey || e.key.toLowerCase() === 'y')
    }
  }
  const bind = {
    onKeyDown: shortcut,
    onFocusCapture: (e) => {
      focus.current++
      if (e.target.matches(':focus-visible') && !e.target.closest('.gl-save-bar'))
        e.target.scrollIntoView({ block: 'nearest', inline: 'nearest' })
    },
  }
  const change = (doc, group) => push({ ...entry, yaml: doc }, group)
  const update = (form, group) => push({ ...entry, form }, group)
  return {
    file,
    form,
    yaml,
    raw,
    revision,
    dirty,
    stale,
    saving,
    error,
    task,
    bind,
    changeView,
    command,
    log,
    change,
    update,
    save,
    reset,
    travel,
    past,
    future,
    conflictFound,
    warn,
  }
}

function combineRenames(previous = {}, current = {}) {
  const out = { ...current }
  for (const [a, b] of Object.entries(previous)) {
    if (Object.hasOwn(current, b)) delete out[b]
    const dest = Object.hasOwn(current, b) ? current[b] : b
    if (a !== dest) out[a] = dest
  }
  return Object.keys(out).length ? out : undefined
}

export function SaveBar({ editor, disabled = false, alsoProject = false }) {
  const { dirty, stale, saving, conflictFound, past, future, save, reset, travel, task, error, raw } = editor
  return (
    <>
      {stale && (
        <Problem>
          Project settings changed while you were editing. Copy changes you want to keep, then choose Reload
          to see the saved version.
        </Problem>
      )}
      {error && !raw && <Problem>{error}</Problem>}
      {task && <span role="status">{task}</span>}
      {(dirty || stale || saving || past.length > 0 || future.length > 0) && (
        <div className="gl-save-bar">
          <span role="status">
            {saving
              ? 'Loading saved changes…'
              : stale
                ? 'Settings have changed'
                : conflictFound
                  ? 'Resolve conflicts'
                  : dirty
                    ? 'Unsaved changes'
                    : 'No changes'}
          </span>
          {dirty && <small>{alsoProject ? 'workflow.yaml + project.yaml' : editor.file + '.yaml'}</small>}
          <Button
            tone="small"
            icon="undo"
            aria-label="Undo"
            title="Undo"
            disabled={!past.length || saving}
            onClick={() => travel(false)}
          >
            Undo
          </Button>
          <Button
            tone="small"
            icon="redo"
            aria-label="Redo"
            title="Redo"
            disabled={!future.length || saving}
            onClick={() => travel(true)}
          >
            Redo
          </Button>
          <span className="gl-spacer" />
          <Button tone="small ghost" disabled={saving} onClick={reset}>
            {stale ? 'Reload' : 'Discard'}
          </Button>
          <Button
            tone="primary"
            icon="check"
            disabled={!dirty || stale || saving || disabled || conflictFound}
            onClick={save}
          >
            Save changes
          </Button>
        </div>
      )}
    </>
  )
}
