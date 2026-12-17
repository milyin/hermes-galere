import React, { useEffect, useRef, useState } from 'react'
import {
  Button,
  Check,
  Empty,
  Field,
  Heading,
  Icon,
  Input,
  Link,
  Pairs,
  Panel,
  Sheet,
  Tag,
  age,
  copy,
  format,
  id,
  label,
  paint,
  states,
  title,
  useApp,
  useQuery,
} from './common'

function EventList({ events }) {
  const { state, open } = useApp()
  return events.length ? (
    <div>
      {events.map((x) => {
        const row = state.cards.find((c) => c.id === x.card)
        return (
          <div key={x.seq} className="gl-event">
            <time title={format(x.at, true)}>{format(x.at)}</time>
            <span className="gl-dot" style={{ background: paint(x.details.worker || x.actor) }} />
            <div>
              <b>{title(x.kind)}</b> {x.details.worker && <span> · {label(x.details.worker)}</span>}
              <p>
                {x.actor}
                {x.details.job ? ' · ' + x.details.job : ''}
                {x.details.reason ? ' · ' + x.details.reason : ''}
                {x.details.result ? ' · ' + x.details.result : ''}
                {x.details.revision ? ' · ' + id(x.details.revision) : ''}
                {x.details.message ? ' · ' + x.details.message : ''}
              </p>
            </div>
            {row && (
              <button className="gl-text-btn gl-truncate" onClick={() => open('card', { card: row.id })}>
                {row.title}
              </button>
            )}
            {x.run && (
              <Button
                tone="ghost"
                title="View session"
                aria-label="View session"
                icon="arrow"
                onClick={() => open('session', { run: x.run, card: row?.id })}
              />
            )}
          </div>
        )
      })}
    </div>
  ) : (
    <Empty>No events in this view.</Empty>
  )
}
export function Activity() {
  const { project } = useApp()
  const [limit, more] = useState(80)
  const [filter, set] = useState('')
  const events = useQuery('activity', { project: project.id, limit }, 8000) || []
  return (
    <>
      <Heading name="Activity" note="Card transitions, dispatches and administrative changes">
        <input
          placeholder="Filter activity"
          aria-label="Filter activity"
          value={filter}
          onChange={(e) => set(e.target.value)}
        />
      </Heading>
      <Panel>
        <EventList
          events={events.filter((e) => JSON.stringify(e).toLowerCase().includes(filter.toLowerCase()))}
        />
      </Panel>
      {events.length >= limit && limit < 500 && (
        <Button onClick={() => more(limit + 80)}>Show earlier events</Button>
      )}
    </>
  )
}
function Runs({ runs }) {
  const { state, open } = useApp()
  return runs.map((r) => {
    const card = state.cards.find((c) => c.id === r.card)
    return (
      <div className="gl-line" key={r.id}>
        <div className="gl-worker">
          <i style={{ background: paint(r.worker) }} />
          {label(r.worker)}
        </div>
        <div className="gl-grow gl-truncate">
          {card?.title || r.job || id(r.card)}
          <p>
            {format(r.start)} · {age((r.finish || state.now) - r.start)} · {r.result || r.state}
          </p>
        </div>
        <Button tone="small" onClick={() => open('session', { run: r.id, card: card?.id, info: r })}>
          View
        </Button>
      </div>
    )
  })
}
export function Overview() {
  const { state, project, act, open, go, select } = useApp()
  const cards = state.cards
  const p = project.config
  const needsSetup =
    !state.cron.enabled ||
    !state.profiles.some((x) => x.project === project.id && x.role === 'GitHubManager' && x.managed)
  const active = state.active.filter((r) => !r.project || r.project === project.id)
  const metrics = [
    ['Open cards', cards.filter((c) => !c.closed && c.hold !== 'parked').length, 'Cards'],
    ['Worker slots', project.used + ' / ' + p.slots, 'Stats'],
    ['Awaiting approval', cards.filter((c) => c.state === 'approval').length, 'Cards'],
    ['Blocked or waiting', cards.filter((c) => c.blocked && !c.hold).length, 'Cards'],
  ]
  return (
    <>
      <Heading name={p.name} note={p.repositories.map((x) => x.name + ' · ' + x.branch).join('   /   ')}>
        {(project.paused || !needsSetup) && (
          <Tag tone={project.paused ? 'amber' : 'good'}>{project.paused ? 'Paused' : 'Active'}</Tag>
        )}
        {needsSetup ? (
          <Button tone="primary" icon="play" onClick={() => open('activation', { project: project.id })}>
            Start automation
          </Button>
        ) : (
          <Button
            icon={project.paused ? 'play' : 'pause'}
            onClick={() => act(project.paused ? 'resume' : 'pause')}
          >
            {project.paused ? 'Resume' : 'Pause'}
          </Button>
        )}
        <Button icon="plus" onClick={() => open('edit')}>
          New card
        </Button>
      </Heading>
      <div className="gl-metrics">
        {metrics.map(([k, v, page]) => (
          <button key={k} onClick={() => go(page)}>
            <span>{k}</span>
            <strong>{v}</strong>
          </button>
        ))}
      </div>
      <div className="gl-two">
        <Panel name="Needs your decision" sub="Across all projects">
          {state.notices.map((n) => {
            const other = state.projects.find((x) => x.id === n.project)
            return (
              <div className="gl-line" key={n.id}>
                <div className="gl-grow">
                  <span className="gl-eyebrow">
                    {other?.name || 'Installation'} · {n.kind}
                  </span>
                  <h4>{n.title}</h4>
                  <div className="gl-row">
                    {n.url && <Link url={n.url}>Open source</Link>}
                    {n.card && (
                      <button
                        className="gl-text-btn"
                        onClick={() => {
                          if (other && other.id !== project.id) select(other.id)
                          open('card', { card: n.card })
                        }}
                      >
                        View card
                      </button>
                    )}
                    {n.kind === 'repair' && (
                      <button className="gl-text-btn" onClick={() => go('Settings')}>
                        Repair notes
                      </button>
                    )}
                  </div>
                </div>
                {['repair', 'question'].includes(n.kind) && (
                  <Button tone="small" onClick={() => act('resolve', { id: n.id })}>
                    Resolve
                  </Button>
                )}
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
        <Panel
          name="In progress"
          action={
            <button className="gl-text-btn" onClick={() => go('Stats')}>
              Timeline →
            </button>
          }
        >
          <Runs runs={active} />
          {!active.length && (
            <Empty>{project.paused ? 'Start the project when your team is ready.' : 'No active runs.'}</Empty>
          )}
        </Panel>
      </div>
      <Panel
        name="Latest activity"
        action={
          <button className="gl-text-btn" onClick={() => go('Activity')}>
            View all →
          </button>
        }
      >
        <EventList events={state.events.slice(0, 6)} />
      </Panel>
    </>
  )
}

function Pipeline({ row }) {
  const { project } = useApp()
  const snap = row.snapshot || project.config.pipelines[row.pipeline]
  if (!snap) return <Tag value="invalid" />
  return (
    <div className="gl-progress" title={[...snap.steps, 'Approval', snap.delivery].join(' → ')}>
      {[...snap.steps, 'Approval', snap.delivery].map((step, i) => {
        const progress =
          row.step + (row.acceptance ? 1 : 0) + (['verify', 'closed'].includes(row.phase) ? 1 : 0)
        return (
          <i
            key={i}
            style={{ background: i <= progress ? paint(step) : undefined, opacity: i === progress ? 1 : 0.5 }}
          />
        )
      })}
      <small>
        {row.phase === 'work'
          ? snap.steps[row.step]
          : row.phase === 'delivery'
            ? snap.delivery
            : row.pipeline}
      </small>
    </div>
  )
}

export function Cards() {
  const { state, open } = useApp()
  const [query, search] = useState('')
  const [filter, choose] = useState('Current')
  const rows = state.cards
    .filter(
      (r) =>
        (filter === 'Current' ? !r.closed && r.hold !== 'parked' : filter === 'All' || r.state === filter) &&
        (r.title + ' ' + r.id + ' ' + Object.values(r.links).join(' '))
          .toLowerCase()
          .includes(query.toLowerCase()),
    )
    .sort((a, b) => b.effective - a.effective || a.created - b.created)
  return (
    <>
      <Heading name="Cards" note="Ordered by effective priority, including inherited urgency">
        <Button tone="primary" icon="plus" onClick={() => open('edit')}>
          New card
        </Button>
      </Heading>
      <div className="gl-row">
        <input
          className="gl-grow"
          type="search"
          aria-label="Search cards"
          placeholder="Search title, ID or link"
          value={query}
          onChange={(e) => search(e.target.value)}
        />
        <select aria-label="Filter state" value={filter} onChange={(e) => choose(e.target.value)}>
          {[
            ...new Set(['Current', 'All', ...state.cards.map((x) => x.state), 'parked', 'closed', filter]),
          ].map((k) => (
            <option key={k} value={k}>
              {states[k] || title(k)}
            </option>
          ))}
        </select>
      </div>
      <Panel>
        {rows.length ? (
          <div className="gl-scroll">
            <table>
              <thead>
                <tr>
                  <th>Card</th>
                  <th>Status</th>
                  <th>Pipeline</th>
                  <th>Priority</th>
                  <th>Updated</th>
                </tr>
              </thead>
              <tbody>
                {rows.map((row) => (
                  <tr key={row.id} onClick={() => open('card', { card: row.id })}>
                    <td>
                      <button className="gl-name">{row.title}</button>
                      <p>
                        {id(row.id)}
                        {row.dependencies.length
                          ? ' · ' +
                            row.dependencies.length +
                            (row.dependencies.length === 1 ? ' prerequisite' : ' prerequisites')
                          : ''}
                      </p>
                    </td>
                    <td>
                      <Tag value={row.state} />
                    </td>
                    <td>
                      <Pipeline row={row} />
                    </td>
                    <td>
                      {row.effective}
                      {row.effective !== row.priority && <small> (base {row.priority})</small>}
                    </td>
                    <td>
                      <small>{format(row.changed, true)}</small>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <Empty>No cards match this view.</Empty>
        )}
      </Panel>
    </>
  )
}

export function CardEditor({ row }) {
  const { project, close, act, state } = useApp()
  const [data, set] = useState(() =>
    row
      ? copy(row)
      : {
          title: '',
          priority: 0,
          links: { task: '' },
          pipeline: project.config.default_pipeline,
          dependencies: [],
        },
  )
  const [refs, edit] = useState(Object.entries(data.links))
  const bind = (k) => ({ value: data[k], onChange: (v) => set({ ...data, [k]: v }) })
  const save = () =>
    act(
      row ? 'card.edit' : 'card.create',
      {
        card: row?.id,
        title: data.title,
        priority: data.priority,
        links: Object.fromEntries(refs),
        pipeline: data.pipeline,
        dependencies: data.dependencies,
      },
      close,
    )
  return (
    <Sheet
      name={row ? 'Edit card' : 'New card'}
      close={close}
      footer={
        <>
          <Button onClick={close}>Cancel</Button>
          <Button tone="primary" onClick={save}>
            Save card
          </Button>
        </>
      }
    >
      <Input label="Title" {...bind('title')} />
      <div className="gl-form">
        <Input label="Priority" type="number" {...bind('priority')} />
        <Input label="Pipeline" options={Object.keys(project.config.pipelines)} {...bind('pipeline')} />
      </div>
      {row?.snapshot && <p>This execution retains its captured pipeline until Restart Card.</p>}
      <h3>Named links</h3>
      {refs.map(([name, url], i) => (
        <div className="gl-row" key={i}>
          {[name, url].map((v, j) => (
            <input
              key={j}
              className={j ? 'gl-grow' : 'gl-short'}
              aria-label={j ? 'Link' : 'Link name'}
              placeholder={j ? 'https://…' : 'Name'}
              value={v}
              disabled={!!row?.source && name === 'task'}
              onChange={(e) => {
                const c = copy(refs)
                c[i][j] = e.target.value
                edit(c)
              }}
            />
          ))}
          <Button
            tone="ghost"
            icon="close"
            aria-label="Remove link"
            disabled={!!row?.source && name === 'task'}
            onClick={() => edit(refs.filter((_, k) => i !== k))}
          />
        </div>
      ))}
      <div>
        <Button icon="plus" tone="small" onClick={() => edit([...refs, ['', '']])}>
          Link
        </Button>
      </div>
      <h3>Prerequisites</h3>
      {state.cards
        .filter((x) => x.id !== row?.id)
        .map((c) => (
          <Check
            key={c.id}
            checked={data.dependencies.includes(c.id)}
            onChange={(v) =>
              bind('dependencies').onChange(
                v ? [...data.dependencies, c.id] : data.dependencies.filter((x) => x !== c.id),
              )
            }
          >
            {c.title}
          </Check>
        ))}
    </Sheet>
  )
}

export function CardSheet({ card }) {
  const { state, open, close, act, ask } = useApp()
  const data = useQuery('detail', { card }, 3500)
  if (!data) return <Sheet name="Loading card" close={close} />
  const row = data.card
  const send = (action, extra = {}, done) =>
    act('card.' + action, { project: row.project, card, ...extra }, done)
  const confirm = (name, note, action) =>
    ask(name, note, () => send(action, {}, action === 'delete' ? close : undefined))
  const live = row.hold === 'controlled'
  const held = !!row.hold
  return (
    <Sheet
      name={'Card ' + id(card)}
      close={close}
      wide
      footer={
        <>
          <Button
            tone="dangerText"
            onClick={() =>
              confirm(
                'Delete card',
                'Clear the card, workspaces and sessions. Eligible sources may reappear as new cards.',
                'delete',
              )
            }
          >
            Delete
          </Button>
          <span className="gl-spacer" />
          {row.hold === 'parked' ? (
            <Button onClick={() => send('unpark')}>Unpark</Button>
          ) : (
            !row.closed && (
              <Button
                onClick={() =>
                  confirm(
                    'Park card',
                    'Stop this task and remove its working directories. Retain the card and harness history.',
                    'park',
                  )
                }
              >
                Park
              </Button>
            )
          )}
          <Button
            onClick={() =>
              confirm(
                'Restart Card',
                'Stop current work and start the latest pipeline in fresh sessions and directories. External work stays in place.',
                'restart',
              )
            }
          >
            Restart Card
          </Button>
          <Button tone="primary" icon="edit" onClick={() => open('edit', { row })}>
            Edit
          </Button>
        </>
      }
    >
      <div className="gl-row">
        <Tag value={row.state} />
        <span>
          Priority {row.priority} · effective {row.effective}
        </span>
      </div>
      <h2>{row.title}</h2>
      <Pipeline row={row} />
      {row.snapshot && (
        <p>
          {row.snapshot.steps.join(' → ')} → Operator → {row.snapshot.delivery} · execution {row.generation}
        </p>
      )}
      {row.reason && <div className="gl-callout">{row.reason}</div>}
      <Pairs items={Object.entries(row.links).map(([k, url]) => [k, <Link url={url} />])} />
      {row.dependencies.length > 0 && (
        <div>
          <h3>Prerequisites</h3>
          {row.dependencies.map((d) => (
            <button key={d} className="gl-text-btn" onClick={() => open('card', { card: d })}>
              {state.cards.find((c) => c.id === d)?.title || d} {row.waiting.includes(d) ? ' · waiting' : ''}
            </button>
          ))}
        </div>
      )}
      <div className="gl-row">
        {live ? (
          <Button disabled={!!row.run || data.queued.length > 0} onClick={() => send('release')}>
            Return to workflow
          </Button>
        ) : (
          !held &&
          !row.closed &&
          data.sessions.length > 0 && <Button onClick={() => send('take')}>Take control</Button>
        )}
        {!held && ['blocked', 'stalled', 'invalid'].includes(row.phase) && (
          <Button onClick={() => send('retry')}>Retry step</Button>
        )}
        {!held && !row.source && row.phase === 'approval' && (
          <>
            <Button onClick={() => send('accept', { delivery: false })}>Accept report</Button>
            <Button onClick={() => send('accept', { delivery: true })}>Authorize delivery</Button>
          </>
        )}
        {!held && !row.source && row.phase === 'verify' && (
          <Button onClick={() => send('close')}>Close card</Button>
        )}
        {!held && !row.run && !row.closed && row.snapshot && (
          <select
            aria-label="Return to step"
            value=""
            onChange={(e) => {
              const worker = e.target.value
              if (worker)
                ask('Return to ' + worker, 'This clears any previous delivery approval.', () =>
                  send('route', { worker }),
                )
            }}
          >
            <option value="">Return to step…</option>
            {row.snapshot.steps.map((x, i) => (
              <option key={i}>{x}</option>
            ))}
          </select>
        )}
      </div>
      {row.source && row.phase === 'approval' && (
        <p>
          Approve the current revision or confirm agreement in the linked discussion. The Manager will check
          your account.
        </p>
      )}
      <Panel name="Sessions and runs">
        {data.runs.length ? <Runs runs={data.runs} /> : <Empty>No Worker has started.</Empty>}
      </Panel>
      <Panel name="History">
        <EventList events={data.events} />
      </Panel>
    </Sheet>
  )
}

export function Session({ run, card, info }) {
  const { state, close, act, read } = useApp()
  const [lines, show] = useState([])
  const [text, set] = useState('')
  const [meta, update] = useState(info)
  const [active, follow] = useState(run)
  const [disconnected, offline] = useState(false)
  const detail = useQuery(card ? 'detail' : 'overview', card ? { card } : {}, card ? 2400 : 0)
  const row = detail?.card
  const base = detail?.runs?.find((x) => x.id === run) || info
  const latest = detail?.runs?.find((x) => x.session === base?.session)
  const [watch, setWatch] = useState(info?.purpose === 'dialogue' || !info?.finish)
  const held = row?.hold === 'controlled'
  const end = useRef()
  useEffect(() => {
    if (held && watch && latest && latest.id !== active) {
      follow(latest.id)
      update(latest)
    }
  }, [held, watch, latest?.id])
  useEffect(() => {
    let timer,
      alive = true,
      offset = 0
    const refresh = async () => {
      try {
        const data = await read('session', { run: active, offset })
        if (!alive) return
        offline(false)
        update((old) => ({ ...old, ...data.run }))
        const delta = data.offset - offset
        offset = data.offset
        if (data.items.length) show((old) => [...old, ...data.items].slice(-1500))
        if (!data.done || delta >= 128000) timer = setTimeout(refresh, delta >= 128000 ? 10 : 1200)
      } catch {
        if (alive) {
          offline(true)
          timer = setTimeout(refresh, 4000)
        }
      }
    }
    refresh()
    return () => {
      alive = false
      clearTimeout(timer)
    }
  }, [active])
  useEffect(() => {
    if (end.current) end.current.scrollTop = end.current.scrollHeight
  }, [lines])
  const session = detail?.sessions?.find((s) => s.id === base?.session)
  const message = () =>
    act('say', { card, project: row.project, session: session.id, text }, () => {
      set('')
      setWatch(true)
    })
  const cfg = meta?.config
  return (
    <Sheet name={label(meta?.worker || 'Session') + ' · ' + id(active)} close={close} wide>
      {meta && (
        <>
          <div className="gl-row">
            <Tag value={meta.state} />
            {meta.result && <b>{meta.result}</b>}
            {format(meta.start, true)}
            <small>{age((meta.finish || state.now) - meta.start)}</small>
          </div>
          {cfg && (
            <Pairs
              items={[
                ['Harness', cfg.harness],
                ['Model', (cfg.model || 'Profile default') + ' · ' + cfg.effort],
                ['Revision', cfg.version],
                ['Identity', Object.values(cfg.identity || {}).join(', ') || 'Hermes profile'],
                ['Session', session?.thread || meta.session],
                ['Tokens', meta.metrics?.tokens],
              ]}
            />
          )}
          {meta.message && <div className="gl-callout">{meta.message}</div>}
        </>
      )}
      <div className="gl-transcript" ref={end} aria-live="polite">
        {lines.length ? (
          lines.map((x, i) => (
            <div key={i}>
              <span>
                {format(x.at)} · {x.kind}
              </span>
              <pre>{x.text}</pre>
            </div>
          ))
        ) : (
          <span>Waiting for output or detail has expired.</span>
        )}
      </div>
      {disconnected && <p role="status">Reconnecting to the session…</p>}
      {session &&
        !row.closed &&
        row.hold !== 'parked' &&
        (held ? (
          <>
            <p>
              Automatic progression is frozen.{' '}
              {!state.cron.enabled
                ? 'Enable the scheduler to deliver messages.'
                : state.projects.find((p) => p.id === row.project)?.paused
                  ? 'Resume the project to deliver messages.'
                  : 'Messages run in this session after the active turn finishes and a slot is available.'}
            </p>
            {detail.queued.map((entry) => (
              <div className="gl-row" key={entry.id}>
                <small>
                  Queued for {label(detail.sessions.find((s) => s.id === entry.session)?.worker || 'Worker')}{' '}
                  · {format(entry.at)}
                </small>
                <Button
                  tone="small"
                  onClick={() => act('discard', { project: row.project, card, message: entry.id })}
                >
                  Discard message
                </Button>
              </div>
            ))}
            <Input rows={3} label="Message this Worker" value={text} onChange={set} />
            <div className="gl-row">
              <Button tone="primary" onClick={message} disabled={!text.trim()}>
                Send
              </Button>
              <Button
                disabled={!!row.run || !!detail.queued.length}
                onClick={() => act('card.release', { project: row.project, card })}
              >
                Return to workflow
              </Button>
              <small>{detail.queued.length ? detail.queued.length + ' queued' : ''}</small>
            </div>
          </>
        ) : (
          <div className="gl-row">
            <Button onClick={() => act('card.take', { project: row.project, card }, () => setWatch(true))}>
              Take control
            </Button>
            <small>Viewing does not pause the workflow.</small>
          </div>
        ))}
    </Sheet>
  )
}
