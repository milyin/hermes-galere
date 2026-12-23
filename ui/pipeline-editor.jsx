import React, { useEffect, useLayoutEffect, useRef, useState } from 'react'
import { Button, Doc, Heading, Icon, Input, Panel, Problem, copy, useApp, Tabs } from './common'
import { useDocument, SaveBar } from './document-draft'
import { YamlEditor } from './yaml-editor'
import { Team, Schedules } from './configuration'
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
const tabs = ['Team', 'Operations', 'Pipelines', 'Schedules', 'workflow.yaml']
const pages = {
  Team: 'team',
  Operations: 'steps',
  Pipelines: 'pipeline',
  Schedules: 'schedules',
  'workflow.yaml': 'yaml',
}
function identities(cfg) {
  return JSON.stringify([
    cfg.repositories,
    cfg.backup,
    Object.entries(cfg.workers)
      .filter(([, v]) => v.app)
      .map(([k, v]) => [k, v.app]),
  ])
}
function UpdateNotice({ editor, open }) {
  const [updates, set] = useState()
  useEffect(() => {
    let current = true
    set()
    editor.command('updates').then(
      (result) => current && set(result),
      () => current && set({ error: true }),
    )
    return () => {
      current = false
    }
  }, [editor.revision])
  if (!updates || editor.yaml?.merged || editor.stale) return null
  if (updates.error) return <Problem>Could not check for workflow updates. Open workflow.yaml to compare.</Problem>
  const describe = (keys) => keys.map((key) => key.replaceAll('_', ' ').replaceAll('.', ' → ')).join(', ')
  return (
    <div className="gl-advice gl-stack">
      <strong>Galère has a new workflow template</strong>
      {!!updates.changed.length && <span>Changed in Galère · {describe(updates.changed)}</span>}
      {!!updates.edited.length && <span>Also edited in this project · {describe(updates.edited)}</span>}
      <span>
        Merge applies updates to your draft. Review local edits or ask Repair Service about conflicts.
        Only Save changes activates the update.
      </span>
      {!editor.raw && <div><Button onClick={open}>Review workflow update</Button></div>}
    </div>
  )
}

export function Workflow() {
  const {
    project,
    state: { catalog, cards },
    destination,
    pipelineSelection,
    pending,
  } = useApp()
  const [view, choose] = useState(() => {
    const last = pipelineSelection.current.get(project.id)
    if (destination?.pipeline) return { pipe: destination.pipeline }
    if (destination !== 'workflow.yaml' && Object.hasOwn(pages, destination)) return { page: pages[destination] }
    return last || { page: 'team' }
  })
  const savedStep = useRef({ kind: view.kind, id: view.id })
  const [problem, warn] = useState()
  const section = useRef()
  const [target, focus] = useState()
  const page = view.page || 'pipeline'
  const library = page === 'steps'
  const tab = Object.keys(pages).find((key) => pages[key] === page) || 'Pipelines'
  const editor = useDocument({
    file: 'workflow',
    view: view.editor === 'test' ? { pipe: view.pipe } : view,
    show: (next) =>
      choose(
        next || { page: page === 'yaml' ? 'team' : page, pipe: view.pipe, kind: view.kind, id: view.id },
      ),
    start: (cfg) => ({ cfg, d: draftFor(cfg) }),
    prepare: () => prepare(),
    failure: (e) => failure(e),
    clear: () => warn(),
    compatible: (before, after, history) =>
      [history, ...history.past, ...history.future].every(
        (x) => x.entry.form.cfg === before.cfg && !x.entry.yaml,
      ) && compatibleRevision(before.d, after.d, before.cfg, after.cfg),
    afterSave: () => {
      warn()
      if (page === 'yaml') return
      const last = library ? view : savedStep.current
      savedStep.current = {
        kind: last.kind,
        id: last.kind === 'step' && d.steps[last.id] ? display(d.steps[last.id]) : last.id,
      }
      choose({ page, pipe: display(p), ...(library ? savedStep.current : {}) })
    },
  })
  const {
    form: { cfg, d },
    revision,
    dirty,
    saving,
  } = editor
  const pipe = view.pipe && Object.hasOwn(d.pipelines, view.pipe) ? view.pipe : d.default_pipeline
  const p = d.pipelines[pipe]
  useEffect(() => {
    if (!dirty && !saving && page !== 'yaml')
      pipelineSelection.current.set(project.id, { page, pipe, kind: view.kind, id: view.id })
  }, [dirty, saving, project.id, page, pipe, view.kind, view.id])
  useLayoutEffect(() => {
    if (!target || pending) return
    const here = section.current
    if (!here) return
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
  const action = (mutate, next, selector, select) => {
    if (pending || saving) return
    const draft = copy(d)
    mutate(draft)
    editor.update({ cfg, d: draft })
    if (next) show(next, selector, select)
    else if (view.editor === 'test') show({})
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
  const workflow = {
    dirty,
    revision,
    cfg: tab === 'Team' || tab === 'Schedules' ? materialize(d, cfg).config : cfg,
    setPrompt: (key, text) =>
      editor.update({ d, cfg: { ...cfg, base_prompts: { ...cfg.base_prompts, [key]: text } } }),
    apply: (next) => {
      const { workers, staff, schedules, repositories, backup } = next
      const draft = copy(d)
      for (const op of Object.values(draft.steps)) op.worker = next.steps[display(op)].worker
      editor.update({ cfg: { ...cfg, workers, staff, schedules, repositories, backup }, d: draft }, false)
    },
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
  const switchTab = (key) => {
    if (library) savedStep.current = { kind: view.kind, id: view.id }
    const next = { pipe, page: pages[key], ...(key === 'Operations' ? savedStep.current : {}) }
    if (!editor.raw && (key === 'Team' || key === 'Schedules') && !prepare()) return
    editor.changeView(next, key === 'workflow.yaml')
  }
  useEffect(() => {
    if (destination === 'workflow.yaml') switchTab(destination)
  }, [])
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
    editor.bind.onKeyDown(event)
  }
  const stored = Object.hasOwn(cfg.pipelines, pipe)
  const refs = uses(d, pipe)
  const assigned = stored ? cards.filter((r) => !r.closed && r.pipeline === pipe) : []
  const openCount = assigned.length
  const deleteHint = assigned.some((r) => !r.snapshot && r.selection?.manual)
    ? 'Reassign waiting cards that explicitly use this pipeline, or rename it.'
    : refs.length
      ? 'Change incoming routes before deleting'
      : ''
  const nameIssue = nameError(d.pipelines, pipe, 'pipeline', cfg.pipelines)
  return (
    <Designer.Provider value={model}>
      <div className="gl-designer" {...editor.bind} onKeyDown={shortcut}>
        <UpdateNotice editor={editor} open={() => switchTab('workflow.yaml')} />
        <Tabs label="Workflow" items={tabs} selected={tab} choose={switchTab}>
          {editor.raw ? (
            <YamlEditor editor={editor} />
          ) : page === 'team' ? (
            <Team workflow={workflow} />
          ) : page === 'schedules' ? (
            <Schedules workflow={workflow} />
          ) : (
            <>
              <Heading
                name={library ? 'Operations' : 'Pipelines'}
                note={
                  <>
                    {library
                      ? 'Define a Worker’s task and the choices it can return. Inspect built-in checks and waits here.'
                      : 'Choose an operation for each position and set where its outcomes send the card.'}{' '}
                    {library ? (
                      <Doc topic="steps">How to edit an operation</Doc>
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
                          Remove {display(p)} from this draft? Its operations stay available in Operations.
                          Cards that already started keep their routes and Worker settings.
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
                Waiting cards use the latest saved workflow when they start. Started cards keep their{' '}
                <Doc topic="snapshot">captured workflow</Doc>.
              </p>
            </>
          )}
        </Tabs>
        <SaveBar editor={editor} alsoProject={identities(cfg) !== identities(project.config)} />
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
