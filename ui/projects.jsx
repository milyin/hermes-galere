import React, { useLayoutEffect, useRef, useState } from 'react'
import {
  Button, DeliveryChecks, Empty, Icon, Heading, Input, Link, ListDialog, Panel, Sheet, Tag, projectName, useApp, useFocusFallback,
} from './common'
import { FilterFields, ListTable, projectOptions } from './lists'
import { matchesSearch } from './search.mjs'
import { metrics } from './card-board.mjs'

export function Metric({ metric, project, cards, compact }) {
  const { state, go } = useApp()
  const { label, match, shortcut, slots, parts } = metric
  const limit = state.settings.global_slots
  const rows = cards.filter(match)
  const owner = compact && projectName(state, project.id)
  const detail = (title, count) => compact ? title + ' ' + count + ' · ' + owner : undefined
  const showCards = (key) => go('Cards', { project: project.id, key })
  const usage = slots && project.used + ' / ' + (project.slots ?? project.config.slots)
  return (
    <div className="gl-metric">
      <button className="gl-metric-count" aria-label={compact ? label + ' · ' + owner + ' · ' + rows.length : undefined}
        onClick={() => shortcut ? showCards(shortcut) : go('Merge Queues', { project: project.id })}>
        {!compact && <span>{label}</span>}
        <strong>{rows.length}</strong>
      </button>
      {slots && (
        <>
          <button className="gl-text-btn" aria-label={detail('Stats · Worker slots', usage)}
            onClick={() => go('Stats', { project: project.id, running: true })}>
            <span>Stats · Worker slots <span className="gl-slot-usage">{usage}</span></span>
          </button>
          {!compact && limit > 0 && <span>Global · {state.global_used} / {limit}</span>}
        </>
      )}
      {parts?.map((part) => {
        const count = rows.filter(part.match).length
        if (!count && !metric.showEmpty) return null
        return (
          <button key={part.shortcut} className="gl-text-btn" aria-label={detail(part.label, count)}
            onClick={() => showCards(part.shortcut)}>
            {part.label} {count}
          </button>
        )
      })}
    </div>
  )
}

export function Resources({ items }) {
  return items.map(({ name, branch }, index) => (
    <React.Fragment key={name}>
      {index > 0 && ' / '}
      <Link url={'https://github.com/' + name}>{name}</Link> · {branch}
    </React.Fragment>
  ))
}

export function Automation({ project }) {
  const { act, open, live } = useApp()
  const button = useRef()
  useLayoutEffect(() => {
    // The pause notice can push the still-focused button below the viewport.
    if (button.current.matches(':focus-visible')) button.current.scrollIntoView({ block: 'nearest' })
  }, [project.paused])
  return (
    <>
      <Tag tone={project.paused || !live ? 'amber' : 'good'}>
        {project.paused ? 'Paused' : live ? 'Active' : 'Waiting for scheduler'}
      </Tag>
      {project.paused ? (
        <Button ref={button} tone="primary" icon="play" onClick={() => open('activation', { project: project.id })}>
          Start automation
        </Button>
      ) : (
        <Button
          ref={button}
          icon="pause"
          onClick={() => act('pause', { project: project.id })}
          title="Stop new work on this project and let active turns finish"
        >
          Pause project
        </Button>
      )}
    </>
  )
}

export function ChooseProject() {
  const { state, open, close } = useApp()
  const [project, select] = useState('')
  return (
    <Sheet
      name="New card"
      close={close}
      footer={
        <>
          <Button onClick={close}>Cancel</Button>
          <Button tone="primary" disabled={!project} onClick={() => {
            close()
            open('edit', { project })
          }}>Continue</Button>
        </>
      }
    >
      <Input label="Project" options={[[ '', 'Choose a project' ], ...projectOptions(state)]}
        value={project} onChange={select} />
    </Sheet>
  )
}

export function Projects() {
  const { state, go, open } = useApp()
  const [filters, change] = useState({})
  const filterButton = useRef()
  const onListFocus = useFocusFallback(filterButton)
  const rows = state.projects.filter((p) =>
    (!filters.status || filters.status === (p.paused ? 'paused' : 'enabled')) &&
    matchesSearch(filters.query || '', p.name, ...state.boards[p.id].resources.flatMap((r) => [r.name, r.branch]))
  )
  const visit = (p) => go('Overview', '', p.id)
  const columns = [
    {
      label: 'Project',
      render: (p) => (
        <>
          <button className="gl-name" onClick={() => visit(p)}>{projectName(state, p.id)}</button>
          <p><Resources items={state.boards[p.id].resources} /></p>
        </>
      ),
    },
    ...metrics.map((metric) => ({
      label: metric.label,
      narrow: true,
      render: (p) => <Metric metric={metric} project={p} cards={state.boards[p.id].cards} compact />,
    })),
    { label: 'Automation', render: (p) => <div className="gl-row"><Automation project={p} /></div> },
  ]
  const limit = state.settings.global_slots
  return (
    <>
      <Heading name="Projects" note={limit > 0 && 'Global Worker slots · ' + state.global_used + ' / ' + limit}>
        <ListDialog
          buttonRef={filterButton}
          active={Object.values(filters).some(Boolean)}
          summary={rows.length + ' of ' + state.projects.length + ' projects'}
          clear={() => change({})}
        >
          <FilterFields values={filters} change={change} fields={[
            { key: 'query', label: 'Search projects', type: 'search', placeholder: 'Name, repository or branch' },
            { key: 'status', label: 'Automation', options: [
              ['', 'All projects'], ['enabled', 'Not paused'], ['paused', 'Paused'],
            ] },
          ]} />
        </ListDialog>
        <Button onClick={() => open('wizard', { restore: true })}>Restore backup</Button>
        <Button tone="primary" icon="plus" onClick={() => open('wizard')}>Add project</Button>
      </Heading>
      <Panel>
        {rows.length ? (
          <ListTable
            className="gl-card-table gl-projects"
            name="Projects"
            onFocus={onListFocus}
            rows={rows}
            rowKey={(p) => p.id}
            columns={columns}
            activate={visit}
          />
        ) : <Empty>No projects match these filters.</Empty>}
      </Panel>
      {state.notices.length > 0 && <Decisions onFocus={onListFocus} />}
    </>
  )
}

export function Decisions({ scoped = false, onFocus }) {
  const { state, project, select, open, go } = useApp()
  return (
    <Panel name="Needs your decision" sub="Across all projects" onFocus={onFocus}>
      {state.notices.map((n) => {
        const other = state.projects.find((x) => x.id === n.project)
        return (
          <div className="gl-line" key={n.id}>
            <div className="gl-grow">
              <span className="gl-eyebrow">
                {projectName(state, n.project)} · {n.kind}{n.card_name && ' · ' + n.card_name}
                {n.decision_read != null && (n.decision_read ? ' · Read' : ' · Unread')}
              </span>
              <h4>{n.title}</h4>
              <DeliveryChecks results={n.ci} compact />
              {n.kind === 'proposal' && (
                <p>Reply on the issue to approve the plan, ask a question or suggest changes.</p>
              )}
              {n.kind === 'GitHub permissions' && (
                <p>Update the App’s permissions and accept them on its installation in GitHub. Then run Verify access.</p>
              )}
              <div className="gl-row">
                {n.kind === 'GitHub permissions' && (
                  <button className="gl-text-btn" onClick={() => go('Project', 'GitHub access', n.project)}>
                    Open GitHub access
                  </button>
                )}
                {n.url && (
                  <Link url={n.url}>
                    {n.kind === 'proposal'
                      ? 'Read proposal and reply'
                      : n.kind === 'approval'
                        ? 'Review result'
                        : 'Open source'}
                  </Link>
                )}
                {n.card && (
                  <button
                    className="gl-text-btn"
                    onClick={() => {
                      if (scoped && other && other.id !== project.id) select(other.id)
                      open('card', { card: n.card })
                    }}
                  >
                    View card
                  </button>
                )}
              </div>
            </div>
          </div>
        )
      })}
      {!state.notices.length && (
        <Empty>
          <Icon name="check" size={22} />
          No decisions pending.
        </Empty>
      )}
    </Panel>
  )
}
