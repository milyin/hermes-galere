import React, { useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react'
import { Button, Doc, Heading, Icon, Input, Panel, Problem, copy, useApp, useDirty } from './common'
import { validLabel } from './setup'
import {
  compatibleRevision,
  display,
  draftFor,
  duplicate,
  firstError,
  fresh,
  inputOf,
  locate,
  materialize,
  nameError,
  nameHelp,
  uses,
} from './pipeline-draft.mjs'
import { Designer, Results } from './pipeline-fields'
import { StepList } from './pipeline-steps'

// The whole page is a single Git edit. A handoff can refer to an unsaved copy
// and a new result may be used on multiple steps before either is committed.
export function Pipelines() {
  const {
    project,
    act,
    ask,
    state: { catalog },
    pending,
  } = useApp()
  const [history, remember] = useState()
  const [view, choose] = useState({})
  const [problem, warn] = useState()
  const section = useRef()
  const [target, focus] = useState()
  const initial = useMemo(() => draftFor(project.config), [project.config])
  const saving = history?.submitted === project.revision
  const accepted = history?.submitted && !saving
  const obsolete =
    history &&
    !saving &&
    history.revision !== project.revision &&
    JSON.stringify(history.d) === JSON.stringify(history.base)
  const refresh =
    history &&
    !accepted &&
    !obsolete &&
    !saving &&
    history.revision !== project.revision &&
    compatibleRevision(history.base, initial, history.cfg, project.config)
  const current =
    accepted || obsolete
      ? null
      : refresh
        ? { ...history, cfg: project.config, revision: project.revision, base: initial }
        : history
  const {
    base = initial,
    cfg = project.config,
    revision = project.revision,
    d = initial,
    past = [],
    future = [],
  } = current || {}
  const dirty = !!current && JSON.stringify(d) !== JSON.stringify(base)
  const stale = dirty && project.revision !== revision && !saving
  const selected = accepted ? history.selected : view.pipe
  const pipe = selected && Object.hasOwn(d.pipelines, selected) ? selected : d.default_pipeline
  const p = d.pipelines[pipe]
  const page = view.page || 'pipeline'
  useDirty(dirty && !saving)
  useEffect(() => {
    if (accepted) choose({ page, pipe })
    if (accepted || obsolete) remember()
  }, [accepted, obsolete, page, pipe])
  useLayoutEffect(() => {
    if (!target || pending) return
    const here = section.current
    const field =
      here.querySelector(target.selector) ||
      here.querySelector('[aria-invalid=true]') ||
      here.querySelector('.gl-design-error') ||
      here
    field.closest('details')?.setAttribute('open', '')
    field.focus({ preventScroll: true })
    if (target.select && field instanceof HTMLInputElement) field.select()
    if (field === here)
      here.parentElement.querySelector('.gl-design-tabs')?.scrollIntoView({ block: 'nearest' })
    else field.scrollIntoView({ block: 'nearest', inline: 'nearest' })
    focus()
  }, [target, pending])
  const show = (next, selector, select = false) => {
    choose({ pipe, ...next })
    if (selector) focus({ selector, select })
  }
  // A test is a temporary view of one exact draft. Never resurrect its
  // request or sample when undoing or redoing an edit.
  const origin = view.editor === 'test' ? { pipe } : { ...view, pipe }
  const action = (mutate, next, selector, select) => {
    if (pending || saving) return
    const draft = copy(d)
    mutate(draft)
    const active = document.activeElement
    const editing = active?.matches('input[type=text],textarea') ? active : null
    const group = editing && editing === current?.editing
    remember({
      base,
      cfg,
      revision,
      d: draft,
      editing,
      past: group ? past : [...past.slice(-39), { d, view: origin }],
      future: [],
    })
    warn()
    if (next) show(next, selector, select)
    else if (view.editor === 'test') show({})
  }
  const travel = (redo) => {
    const dest = (redo ? future : past).at(-1)
    if (!dest || saving) return
    const now = { d, view: origin }
    remember({
      base,
      cfg,
      revision,
      d: dest.d,
      past: redo ? [...past, now] : past.slice(0, -1),
      future: redo ? future.slice(0, -1) : [...future, now],
    })
    warn()
    choose(dest.view)
  }
  const reset = () => {
    remember()
    warn()
    show({ pipe: project.config.default_pipeline }, '.gl-design-section')
  }
  const reject = (err) => {
    warn(err)
    const { message, ...path } = err
    // Keep an invalid new result beside the branch that introduced it.
    if (path.page === 'results' && path.signal && view.editor === 'define' && view.result === path.signal) {
      focus({ selector: '.gl-defined [aria-invalid=true]' })
    } else if (err.pipe || err.page) {
      show(path, '[aria-invalid=true]')
    } else focus({ selector: '.gl-design-error' })
    return true
  }
  const failure = (e) => {
    const message = e.fields?.config || e.message
    if (!message) return false
    const issue = locate(d, message)
    // Keep connection and Git errors in the usual notice with its diagnostic log.
    if (!issue.step && !issue.signal && !e.fields?.config) return false
    return reject(issue)
  }
  const prepare = () => {
    const error = firstError(d, cfg, validLabel)
    if (error) {
      reject(error)
      return
    }
    return materialize(d, cfg)
  }
  const save = () => {
    if (!dirty || stale || saving) return
    const value = prepare()
    if (!value) return
    act(
      'configure',
      { ...value, revision },
      (next) => {
        warn()
        // Retain the just-saved diagram until the overview poll returns with
        // the new revision. Never flash the old graph after a successful save.
        remember(next === revision ? undefined : { ...current, submitted: revision, selected: display(p) })
        choose({ page, pipe: next === revision ? display(p) : pipe })
      },
      failure,
    )
  }
  const open = (dest) => show(dest, '.gl-design-section')
  const create = (from) => {
    const id = fresh(
      d.pipelines,
      from ? display(d.pipelines[from]).slice(0, 39) + 'Copy' : 'pipeline',
      cfg.pipelines,
    )
    const src = from || d.default_pipeline
    action(
      (next) => duplicate(next, src, id),
      { pipe: id, editor: 'name', copyOf: display(d.pipelines[src]) },
      '.gl-rename input',
      true,
    )
  }
  const canAdd = Object.keys(d.pipelines).length < 64
  const model = {
    d,
    cfg,
    revision,
    catalog,
    pipe,
    p,
    view,
    show,
    action,
    problem,
    prepare,
    failure,
    warn,
    open,
  }
  const stored = Object.hasOwn(cfg.pipelines, pipe)
  const refs = uses(d, pipe)
  const nameIssue = nameError(d.pipelines, pipe, 'pipeline', cfg.pipelines)
  return (
    <Designer.Provider value={model}>
      <Heading
        name="Pipelines"
        note={
          <>
            Select a step or result to change or remove it. Choose a destination or use <b>+ Step</b> to
            insert a step. <Doc topic="pipeline">Pipeline guide</Doc>
          </>
        }
      >
        <Button icon="plus" onClick={() => create()} disabled={!canAdd}>
          New pipeline
        </Button>
      </Heading>
      <div
        className="gl-designer"
        onFocusCapture={(e) => {
          if (e.target.matches(':focus-visible') && !e.target.closest('.gl-save-bar'))
            e.target.scrollIntoView({ block: 'nearest', inline: 'nearest' })
        }}
      >
        <div className="gl-design-tabs" role="group" aria-label="Pipelines and rules">
          {Object.entries(d.pipelines).map(([k, row]) => (
            <Button
              key={k}
              aria-pressed={page === 'pipeline' && pipe === k}
              onClick={() => open({ pipe: k })}
            >
              {display(row)}
            </Button>
          ))}
          <span className="gl-spacer" />
          <Button aria-pressed={page === 'results'} onClick={() => open({ page: 'results' })}>
            Results
          </Button>
          <Button aria-pressed={page === 'routing'} onClick={() => open({ page: 'routing' })}>
            Issue routing
          </Button>
        </div>
        <div className="gl-design-section" tabIndex={-1} ref={section}>
          {stale && (
            <Problem>
              Project settings changed while you were editing. Copy changes you want to keep, then choose
              Reload to see the saved version.
            </Problem>
          )}
          {problem &&
            !problem.step &&
            problem.rule == null &&
            !problem.signal &&
            problem.editor !== 'name' && (
              <div className="gl-design-error" tabIndex={-1}>
                <Problem>{problem.message}</Problem>
              </div>
            )}
          {page === 'results' ? (
            <Results />
          ) : page === 'routing' ? (
            <Routing {...model} />
          ) : (
            <section className="gl-panel gl-pipeline" aria-label={'Pipeline ' + display(p)}>
              <div className="gl-pipe-head">
                <div className="gl-pipe-title">
                  {view.editor === 'name' ? (
                    <div className="gl-rename">
                      <Input
                        label="Pipeline name"
                        value={p.name}
                        error={nameIssue}
                        maxLength={48}
                        onChange={(v) =>
                          action((x) => {
                            x.pipelines[pipe].name = v
                          })
                        }
                        onKeyDown={(e) => {
                          if (e.key === 'Enter' && !nameIssue) show({}, '.gl-pipe-title button')
                        }}
                      />
                      <Button
                        tone="small"
                        disabled={!!nameIssue}
                        onClick={() => show({}, '.gl-pipe-title button')}
                      >
                        Done
                      </Button>
                    </div>
                  ) : (
                    <h3>
                      <Button
                        tone="ghost"
                        aria-label={'Rename pipeline ' + display(p)}
                        onClick={() => show({ editor: 'name' }, '.gl-rename input', true)}
                      >
                        {display(p)} <Icon name="edit" size={14} />
                      </Button>
                    </h3>
                  )}
                  <p>
                    {catalog.inputs[inputOf(p)]} · {refs.join(' · ') || 'No incoming rule yet'}
                  </p>
                </div>
                <div className="gl-row">
                  <Input
                    label="Entry step"
                    value={p.entry}
                    options={Object.entries(p.states).map(([id, node]) => [id, display(node)])}
                    onChange={(id) =>
                      action((x) => {
                        x.pipelines[pipe].entry = id
                      })
                    }
                  />
                  <Button
                    tone="small"
                    disabled={!canAdd}
                    aria-label={'Copy pipeline ' + display(p)}
                    onClick={() => create(pipe)}
                  >
                    Copy
                  </Button>
                  <Button
                    tone="small dangerText"
                    disabled={!!refs.length}
                    aria-label={'Delete pipeline ' + display(p)}
                    title={
                      refs.length
                        ? 'Change incoming routes before deleting'
                        : 'Delete this pipeline from the draft'
                    }
                    onClick={() => show({ editor: 'delete' }, '.gl-delete button')}
                  >
                    Delete
                  </Button>
                </div>
              </div>
              {view.editor === 'delete' && (
                <div className="gl-delete gl-line">
                  <p className="gl-grow">
                    Remove {display(p)} from this draft? Started cards keep their captured steps. Choose
                    another pipeline before restarting affected cards.
                  </p>
                  <Button tone="small" onClick={() => show({})}>
                    Keep pipeline
                  </Button>
                  <Button
                    tone="small dangerText"
                    onClick={() =>
                      action(
                        (x) => {
                          delete x.pipelines[pipe]
                        },
                        { pipe: d.default_pipeline },
                        '.gl-design-section',
                      )
                    }
                  >
                    Remove pipeline
                  </Button>
                </div>
              )}
              {view.editor === 'name' && (
                <p className="gl-name-note">
                  {stored
                    ? 'Intake, handoffs and future restarts follow a new name. Started cards keep their captured steps.'
                    : 'Copy of ' +
                      (view.copyOf || 'an existing pipeline') +
                      '. Set a handoff or an issue rule to start cards here.'}{' '}
                  {nameHelp}
                </p>
              )}
              <StepList />
            </section>
          )}
        </div>
        <p>
          Save changes to project Git when you’re ready. Started cards keep their{' '}
          <Doc topic="snapshot">captured steps</Doc>.
        </p>
        {(dirty || past.length > 0 || future.length > 0) && (
          <div className="gl-save-bar">
            <span role="status">
              {saving
                ? 'Loading saved changes…'
                : stale
                  ? 'Settings have changed'
                  : dirty
                    ? 'Unsaved changes'
                    : 'No changes'}
            </span>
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
            <Button
              tone="small ghost"
              disabled={saving}
              onClick={() =>
                dirty
                  ? ask(
                      'Discard changes',
                      'Reload all pipelines, results and routing rules from the project. This removes every unsaved change on this page.',
                      reset,
                    )
                  : reset()
              }
            >
              {stale ? 'Reload' : 'Discard'}
            </Button>
            <Button tone="primary" icon="check" disabled={!dirty || stale || saving} onClick={save}>
              Save changes
            </Button>
          </div>
        )}
      </div>
    </Designer.Provider>
  )
}

function Routing({ d, cfg, action, problem }) {
  const options = (kind) =>
    Object.entries(d.pipelines)
      .filter(([, p]) => inputOf(p) === kind)
      .map(([id, p]) => [id, display(p)])
  const normal = options('task'),
    objectives = options('objective')
  const { rules: routes, default_pipeline: fallback, umbrella_pipeline: umbrella } = d
  const update = (rules, choice = fallback, plan = umbrella) =>
    action((x) => {
      x.rules = rules
      x.default_pipeline = choice
      x.umbrella_pipeline = plan
    })
  const edit = (index, column, value) =>
    action((x) => {
      x.rules[index][column] = value
    })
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
              error={problem?.rule === i ? problem.message : null}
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
        </div>
      </div>
    </Panel>
  )
}
