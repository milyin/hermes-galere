import React, { useEffect, useId, useLayoutEffect, useMemo, useRef, useState } from 'react'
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
  needsWorker,
  uses,
  validLimit,
} from './pipeline-draft.mjs'
import { Designer } from './pipeline-fields'
import { Library, NewStep } from './pipeline-library'
import { StepList } from './pipeline-steps'

// The whole page is a single Git edit. A handoff can refer to an unsaved copy
// and a new step may be used in several pipelines before it is committed.
export function Pipelines() {
  const {
    project,
    act,
    ask,
    state: { catalog, cards },
    destination,
    pipelineSelection,
    pending,
  } = useApp()
  const [history, remember] = useState()
  const [view, choose] = useState(() =>
    destination ? { pipe: destination } : pipelineSelection.current.get(project.id) || {},
  )
  const tabId = useId()
  const savedStep = useRef({ kind: view.kind, id: view.id })
  const focusSession = useRef(0)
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
  const library = page === 'steps'
  const tab = library ? 'steps' : 'pipelines'
  useDirty(dirty && !saving)
  useEffect(() => {
    if (!dirty && !saving && !accepted)
      pipelineSelection.current.set(project.id, { page, pipe, kind: view.kind, id: view.id })
  }, [dirty, saving, accepted, project.id, page, pipe, view.kind, view.id])
  useEffect(() => {
    if (accepted) choose({ page, pipe, ...history.library })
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
    else if (field.matches('.gl-definition')) field.scrollIntoView({ block: 'start', inline: 'nearest' })
    else field.scrollIntoView({ block: 'nearest', inline: 'nearest' })
    focus()
  }, [target, pending])
  const show = (next, selector, select = false) => {
    if (library) savedStep.current = { kind: view.kind, id: view.id }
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
    const editing = active?.matches('input[type=text],input[type=number],textarea') ? active : null
    const group = editing && editing === current?.editing && current.focusSession === focusSession.current
    remember({
      base,
      cfg,
      revision,
      d: draft,
      editing,
      focusSession: focusSession.current,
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
    show({ page, pipe, kind: view.kind, id: view.id }, library ? '.gl-definition' : '.gl-design-section')
  }
  const reject = (err) => {
    warn(err)
    const { message, ...path } = err
    if (err.pipe || err.page) {
      show(path, '[aria-invalid=true]')
    } else focus({ selector: '.gl-design-error' })
    return true
  }
  const failure = (e) => {
    const message = e.fields?.config || e.message
    if (!message) return false
    const issue = locate(d, message)
    // Keep connection and Git errors in the usual notice with its diagnostic log.
    if (!issue.step && !issue.id && !e.fields?.config) return false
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
        const last = library ? view : savedStep.current
        const saved = last?.kind === 'step' && Object.hasOwn(d.steps, last.id)
        savedStep.current = { kind: last?.kind, id: saved ? display(d.steps[last.id]) : last?.id }
        const selection = library ? savedStep.current : {}
        remember(
          next === revision
            ? undefined
            : { ...current, submitted: revision, selected: display(p), library: selection },
        )
        choose({
          page,
          pipe: next === revision ? display(p) : pipe,
          ...(next === revision ? selection : { id: view.id, kind: view.kind }),
        })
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
    reject,
    warn,
    open,
  }
  const switchTab = (target, move = false) => {
    if (target === tab) return
    show(target === 'steps' ? { ...savedStep.current, page: 'steps' } : { page: 'pipeline' })
    if (move) document.getElementById(tabId + target)?.focus()
  }
  const shortcut = (event) => {
    if (pending || saving || event.defaultPrevented || event.isComposing) return
    const key = event.key.toLowerCase()
    if (key === 'escape' && view.editor) {
      event.preventDefault()
      event.stopPropagation()
      const step = view.step ? '[data-node="' + view.step + '"] ' : ''
      const trigger = {
        insert: step ? step + '[data-route="' + view.result + '"] .gl-insert' : '.gl-design-labels button',
        result: step + '[data-route="' + view.result + '"] button',
        test: step + '.gl-test-trigger',
        name: '.gl-pipe-title button',
        delete: '.gl-pipe-head .gl-row button:last-child',
      }[view.editor]
      show({}, trigger || step + '.gl-step-trigger')
      return
    }
    if (!(event.metaKey || event.ctrlKey) || event.altKey || !['y', 'z'].includes(key)) return
    if (event.target.matches('input,textarea,[contenteditable=true]')) return
    event.preventDefault()
    travel(event.shiftKey || key === 'y')
  }
  const stored = Object.hasOwn(cfg.pipelines, pipe)
  const refs = uses(d, pipe)
  const openCount = stored ? cards.filter((r) => !r.closed && r.pipeline === pipe).length : 0
  const deleteHint = openCount
    ? 'Reassign open cards or rename the pipeline to keep them.'
    : refs.length
      ? 'Change incoming routes before deleting'
      : ''
  const nameIssue = nameError(d.pipelines, pipe, 'pipeline', cfg.pipelines)
  return (
    <Designer.Provider value={model}>
      <Heading
        name="Pipelines"
        note={
          <>
            {library
              ? 'Define a Worker’s task and the choices it can return. Inspect built-in checks and waits here.'
              : 'Choose existing steps and set where each outcome sends the card.'}{' '}
            {library ? (
              <Doc topic="steps">How to edit a step</Doc>
            ) : (
              <Doc topic="pipeline">Pipeline guide</Doc>
            )}
          </>
        }
      >
        {library ? (
          <NewStep />
        ) : (
          <Button icon="plus" onClick={() => create()} disabled={!canAdd}>
            New pipeline
          </Button>
        )}
      </Heading>
      <div
        className="gl-designer"
        onKeyDown={shortcut}
        onFocusCapture={(e) => {
          focusSession.current++
          if (e.target.matches(':focus-visible') && !e.target.closest('.gl-save-bar'))
            e.target.scrollIntoView({ block: 'nearest', inline: 'nearest' })
        }}
      >
        <div className="gl-subtabs" role="tablist" aria-label="Steps and pipelines">
          {['steps', 'pipelines'].map((key) => (
            <Button
              key={key}
              id={tabId + key}
              role="tab"
              tone="ghost"
              aria-selected={tab === key}
              aria-controls={tabId + 'panel'}
              tabIndex={key === tab ? 0 : -1}
              onClick={() => switchTab(key)}
              onKeyDown={(e) => {
                if (['ArrowLeft', 'ArrowRight', 'Home', 'End'].includes(e.key)) {
                  e.preventDefault()
                  switchTab(
                    e.key === 'Home'
                      ? 'steps'
                      : e.key === 'End'
                        ? 'pipelines'
                        : library
                          ? 'pipelines'
                          : 'steps',
                    true,
                  )
                }
              }}
            >
              {key === 'steps' ? 'Steps' : 'Pipelines'}
            </Button>
          ))}
        </div>
        <div role="tabpanel" id={tabId + 'panel'} aria-labelledby={tabId + tab} className="gl-stack">
          {!library && (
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

              <Button aria-pressed={page === 'routing'} onClick={() => open({ page: 'routing' })}>
                Issue routing &amp; limits
              </Button>
            </div>
          )}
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
              !problem.id &&
              problem.field !== 'limit' &&
              problem.editor !== 'name' && (
                <div className="gl-design-error" tabIndex={-1}>
                  <Problem>{problem.message}</Problem>
                </div>
              )}
            {library ? (
              <Library />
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
                    {!!openCount && (
                      <small>
                        {openCount} open {openCount === 1 ? 'card' : 'cards'} assigned.{' '}
                        {!refs.length && deleteHint}
                      </small>
                    )}
                  </div>
                  <div className="gl-row">
                    <Input
                      label="Entry step"
                      value={p.entry}
                      options={Object.entries(p.states)
                        .filter(([id, node]) => id === p.entry || !needsWorker(catalog, node))
                        .map(([id, node]) => [id, display(node)])}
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
                      disabled={!!deleteHint}
                      aria-label={'Delete pipeline ' + display(p)}
                      title={deleteHint || 'Delete this pipeline from the draft'}
                      onClick={() => show({ editor: 'delete' }, '.gl-delete button')}
                    >
                      Delete
                    </Button>
                  </div>
                </div>
                {view.editor === 'delete' && !deleteHint && (
                  <div className="gl-delete gl-line">
                    <p className="gl-grow">
                      Remove {display(p)} from this draft? Its reusable steps stay in Steps. Completed cards
                      keep their captured routes.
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
                      'Reload all steps, pipelines and routing rules from the project. This removes every unsaved change on this page.',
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
    <>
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
              <Input
                label={'Pipeline ' + (i + 1)}
                options={normal}
                value={v}
                onChange={(x) => edit(i, 1, x)}
              />
              {routes.length > 1 &&
                [-1, 1].map((delta) => (
                  <Button
                    key={delta}
                    aria-label={(delta < 0 ? 'Move up' : 'Move down') + ' · rule ' + (i + 1)}
                    disabled={!routes[i + delta]}
                    onClick={() => {
                      const next = [...routes]
                      next.splice(i + delta, 0, ...next.splice(i, 1))
                      update(next)
                    }}
                  >
                    {delta < 0 ? 'Move up' : 'Move down'}
                  </Button>
                ))}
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
      <Panel
        name="Loop protection"
        sub="The limit applies to every pipeline in this project. A handoff keeps the count."
      >
        <div className="gl-pad">
          <Input
            label="Maximum visits to the same Worker step"
            type="number"
            value={d.loop_limit}
            min={1}
            max={100}
            step={1}
            error={!validLimit(d.loop_limit) ? 'Enter a whole number from 1 to 100.' : null}
            onChange={(v) =>
              action((x) => {
                x.loop_limit = v
              })
            }
            note="Galère pauses the card before another visit to this position. A new operator decision or a wait for unfinished subtasks starts a fresh count."
          />
          <p>
            Inspect the route and replies on the card before retrying. Started cards keep the limit captured
            at the start. <Doc topic="loops">How to resume a paused loop</Doc>
          </p>
        </div>
      </Panel>
    </>
  )
}
