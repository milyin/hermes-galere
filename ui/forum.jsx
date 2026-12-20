import React, { useEffect, useRef, useState } from 'react'
import {
  Button,
  Doc,
  Empty,
  Heading,
  Icon,
  Input,
  Link,
  Panel,
  RunLink,
  Tag,
  format,
  id,
  label,
  paint,
  projectName,
  useApp,
  useDirty,
  useQuery,
} from './common'

const staffNames = ['GitHubManager', 'ProjectManager', 'Technician', 'RepairService']
const byName = (name) => (name === 'Operator' ? 'You' : label(name))
const handles =
  /(?<![\p{L}\p{N}_@/])@(GitHubManager|ProjectManager|Technician|RepairService|Operator)(?![\p{L}\p{N}_-])/giu
const tips = {
  GitHubManager: 'Issues, approvals and card status',
  ProjectManager: 'Project configuration and workflows',
  Technician: 'Stalled work and failed runs',
  RepairService: 'Galère faults and local patches',
}

function Person({ name }) {
  return (
    <span className="gl-worker">
      <i style={{ background: paint(name) }} />
      {byName(name)}
    </span>
  )
}

export function Topics({ rows, compact = false, choose }) {
  const { state, project, go, open, select, guard } = useApp()
  return rows.map((r) => (
    <div key={r.id} className={'gl-topic-row' + (compact ? ' compact' : '')}>
      <div className="gl-stack">
        <div className="gl-row">
          {r.unread ? <Tag tone="teal">Unread</Tag> : null}
          {r.closed != null && <Tag>Closed</Tag>}
          <button
            type="button"
            className="gl-topic-title"
            onClick={() => (choose ? choose(r.id) : go('Forum', { topic: r.id }))}
          >
            {r.title}
          </button>
        </div>
        <div className="gl-row gl-topic-meta">
          <span>{projectName(state, r.project)}</span>
          {compact ? (
            <span>
              {byName(r.author)} · {format(r.at, true)}
            </span>
          ) : (
            <span>{r.participants.map(byName).join(', ')}</span>
          )}
        </div>
      </div>
      {compact ? (
        <div className="gl-row">
          {r.has_card && state.projects.some((p) => p.id === r.project) && (
            <Button
              tone="small"
              onClick={() =>
                guard(() => {
                  if (project?.id !== r.project) select(r.project)
                  open('card', { card: r.card })
                })
              }
            >
              Card {id(r.card)}
            </Button>
          )}
          <Button tone="small" onClick={() => go('Forum', { topic: r.id })}>
            Open topic
          </Button>
        </div>
      ) : (
        <div className="gl-topic-when">
          <span>
            <Icon name="Forum" size={14} />
            {r.posts} {r.posts === 1 ? 'post' : 'posts'}
          </span>
          <small>
            {byName(r.author)} · {format(r.at, true)}
          </small>
        </div>
      )}
    </div>
  ))
}

function Inbox({ params, change, choose, create, pages, page }) {
  const { state, project } = useApp()
  const before = pages.at(-1)
  const data = useQuery(
    'forum.list',
    { ...params, before, limit: 30 },
    before ? 0 : 5000,
    params.query ? 200 : 0,
  )
  const patch = (changes) => {
    page([])
    change({ ...params, ...changes })
  }
  const link = params.card ? 'Card ' + id(params.card) : params.repair ? 'Repair ' + id(params.repair) : ''
  const audience = params.unread ? 'unread' : params.mine ? 'mine' : 'all'
  const filtered =
    link || params.project !== undefined || params.query || params.status !== 'open' || audience !== 'all'
  return (
    <>
      <Heading
        name="Forum"
        note={
          <>
            Ask Staff a question or follow a handoff. Conversations stay in this installation.{' '}
            <Doc topic="forum">How mentions work</Doc>
          </>
        }
      >
        <Button
          tone="primary"
          icon="plus"
          onClick={() =>
            create({ project: params.project ?? project?.id ?? '', card: params.card, repair: params.repair })
          }
        >
          New topic
        </Button>
      </Heading>
      <div className="gl-forum-filters">
        <Input
          label="Search topics"
          type="search"
          maxLength={200}
          placeholder="Title or message"
          value={params.query}
          onChange={(v) => patch({ query: v })}
        />
        <Input
          label="Participants"
          value={audience}
          onChange={(v) =>
            patch({
              unread: v === 'unread',
              mine: v === 'mine',
              status: v === 'unread' ? 'all' : params.status,
            })
          }
          options={[
            ['all', 'Everyone'],
            ['mine', 'My topics'],
            ['unread', 'Unread for me'],
          ]}
        />
        <Input
          label="Project"
          value={params.project ?? '*'}
          onChange={(v) => patch({ project: v === '*' ? undefined : v, card: undefined, repair: undefined })}
          options={[
            ['*', 'All projects and installation'],
            ['', 'Installation only'],
            ...state.projects.map((p) => [p.id, projectName(state, p.id)]),
          ]}
        />
      </div>
      <div className="gl-row">
        <div role="group" aria-label="Topic status" className="gl-switch">
          {['open', 'closed', 'all'].map((k) => (
            <button key={k} aria-pressed={params.status === k} onClick={() => patch({ status: k })}>
              {k === 'all' ? 'All topics' : k === 'open' ? 'Open' : 'Closed'}
            </button>
          ))}
        </div>
        {link && <Tag>{link}</Tag>}
        {filtered && (
          <Button
            tone="ghost small"
            onClick={() => {
              page([])
              change({ status: 'open' })
            }}
          >
            Clear filters
          </Button>
        )}
        <span className="gl-spacer" />
        {before && (
          <Button tone="small" onClick={() => page([])}>
            Latest topics
          </Button>
        )}
      </div>
      <Panel>
        {!data ? (
          <Empty>Loading topics…</Empty>
        ) : data.rows.length ? (
          <Topics rows={data.rows} choose={choose} />
        ) : (
          <Empty>
            {filtered || before ? (
              'No topics match these filters.'
            ) : (
              <>No open topics. Choose New topic to ask Staff about a card, a run or your installation.</>
            )}
          </Empty>
        )}
      </Panel>
      {(data?.before || before) && (
        <div className="gl-row">
          {before && <Button onClick={() => page(pages.slice(0, -1))}>Newer topics</Button>}
          <span className="gl-spacer" />
          {data?.before && <Button onClick={() => page([...pages, data.before])}>Older topics</Button>}
        </div>
      )}
    </>
  )
}

function delayReason(state, project, member) {
  const local = member.endsWith('Manager')
  const owner = local ? project : ''
  if (!state.profiles.some((p) => p.managed && p.role === member && p.project === owner))
    return 'Create this profile in ' + (local ? 'Workflow → Team.' : 'Service → Installation.')
  if (state.hermes_paused) return 'Hermes is paused.'
  if (!state.cron.enabled) return 'Enable scheduling in Service → Installation.'
  if (local && state.projects.find((p) => p.id === project)?.paused)
    return 'Start automation for this project.'
  if (state.active.some((r) => r.worker === member && r.project === owner))
    return 'Waiting for the current turn to finish.'
  return ''
}

function CardPicker({ cards, card, locked, choose }) {
  return (
    <Input
      label="Link a card (optional)"
      value={card}
      disabled={locked || !cards}
      onChange={choose}
      options={[
        ['', cards ? 'No linked card' : 'Loading cards…'],
        ...(cards || []).map((c) => [c.id, id(c.id) + ' · ' + c.title]),
        ...(card && !cards?.some((c) => c.id === card) ? [[card, id(card)]] : []),
      ]}
    />
  )
}

function OtherProjectCards({ scope, ...props }) {
  // The installation-wide inbox can start a discussion about a different
  // project without switching the operator's active board.
  const data = useQuery('overview', { project: scope, compact: true })
  return <CardPicker {...props} cards={data?.cards.filter((c) => c.project === scope)} />
}

function Composer({ thread, context = {}, back, show }) {
  const { state, project, act, pending, guard } = useApp()
  const [chosen, setScope] = useState(context.project ?? (thread ? '' : (project?.id ?? '')))
  const scope = thread?.project || chosen
  const [subject, setSubject] = useState('')
  const [body, setBody] = useState('')
  const [card, setCard] = useState(context.card || '')
  const [picked, pick] = useState()
  const [error, setError] = useState('')
  const [sent, setSent] = useState(0)
  const closed = thread?.closed != null
  const editing = !!(body.trim() || subject.trim() || picked?.length)
  useDirty(editing)
  const choices = staffNames.filter((name) => scope || !name.endsWith('Manager'))
  const mentioned = [...body.matchAll(handles)]
    .map((m) => staffNames.find((n) => n.toLowerCase() === m[1].toLowerCase()))
    .filter(Boolean)
  const last = thread?.posts.at(-1)
  const others = thread?.participants.filter((n) => staffNames.includes(n)) || []
  const suggested =
    (choices.includes(context.to) && context.to) ||
    (context.repair
      ? 'RepairService'
      : last?.mentions.includes('Operator') && staffNames.includes(last.author)
        ? last.author
        : others.length === 1
          ? others[0]
          : null)
  // A new post during composition must never change who receives the reply.
  const [draftTarget, freezeTarget] = useState()
  const target = draftTarget === undefined ? suggested : draftTarget
  const selected = picked ?? (!mentioned.length && target ? [target] : [])
  const notify = [...new Set([...selected, ...mentioned])]
  const warning = notify.find((n) => !choices.includes(n))
  const invite = thread && notify.filter((n) => !thread.participants.includes(n))
  const delayed = notify.map((n) => [n, delayReason(state, scope, n)]).filter(([, message]) => message)
  const attach = state.repairs.find((r) => r.id === context.repair)
  const submit = () => {
    if (!body.trim() || (!thread && !subject.trim()))
      return setError('Write a message' + (thread ? '' : ' and a topic title') + '.')
    if (!thread && !notify.length)
      return setError('Choose a recipient or type their @mention in your message.')
    if (warning) return setError('Select a project to mention its managers.')
    const data = { body, mentions: selected, project: scope }
    if (thread) {
      data.topic = thread.id
      if (!thread.project && scope && notify.some((n) => n.endsWith('Manager'))) data.invite_project = scope
    } else {
      data.title = subject
      if (card) data.card = card
      if (context.repair) data.repair = context.repair
      if (context.run) data.run = context.run
    }
    act(thread ? 'forum.reply' : 'forum.create', data, (topic) => {
      setBody('')
      freezeTarget(undefined)
      setSubject('')
      pick(undefined)
      setError('')
      if (!thread) show(topic)
      else setSent((s) => s + 1)
    })
  }
  if (closed && !editing) return null
  return (
    <Panel
      name={thread ? 'Reply' : 'New topic'}
      sub={
        thread
          ? 'Everyone in this topic can read your reply.'
          : 'Select a project for its managers, or Installation for shared Staff only.'
      }
    >
      <div className="gl-pad gl-forum-form" onChange={() => setError('')}>
        {thread && !thread.project && !!state.projects.length && (
          <Input
            label="Invite a project manager (optional)"
            value={scope}
            options={[
              ['', 'Installation Staff only'],
              ...state.projects.map((p) => [p.id, projectName(state, p.id)]),
            ]}
            note={
              scope
                ? 'Mention a manager to link this discussion to the selected project. The project is then fixed.'
                : undefined
            }
            onChange={(v) => {
              setScope(v)
              pick(picked?.filter((n) => v || !n.endsWith('Manager')))
            }}
          />
        )}
        {!thread && (
          <>
            <div className="gl-forum-scope">
              <Input
                label="Project"
                disabled={!!(context.card || context.repair || context.run)}
                value={scope}
                options={[
                  ['', 'Installation'],
                  ...state.projects.map((p) => [p.id, projectName(state, p.id)]),
                ]}
                onChange={(v) => {
                  setScope(v)
                  setCard('')
                  pick(picked?.filter((n) => v || !n.endsWith('Manager')))
                }}
              />
              {scope &&
                !context.repair &&
                !context.run &&
                (scope === project?.id ? (
                  <CardPicker card={card} locked={!!context.card} choose={setCard} cards={state.cards} />
                ) : (
                  <OtherProjectCards scope={scope} card={card} locked={!!context.card} choose={setCard} />
                ))}
            </div>
            {context.repair && <strong>Repair · {attach?.title || id(context.repair)}</strong>}
            {context.run && <strong>Run · {id(context.run)}</strong>}
            <Input
              label="Topic title"
              maxLength={180}
              value={subject}
              onChange={setSubject}
              placeholder="What needs attention?"
            />
          </>
        )}
        <fieldset className="gl-forum-members">
          <legend>{thread ? 'Notify Staff' : 'Address to'}</legend>
          <div className="gl-recipient-grid">
            {choices.map((n) => {
              const active = notify.includes(n)
              return (
                <button
                  type="button"
                  aria-pressed={active}
                  key={n}
                  disabled={pending || mentioned.includes(n)}
                  onClick={() => {
                    pick(active ? selected.filter((s) => s !== n) : [...selected, n])
                    setError('')
                  }}
                >
                  <span>
                    <Person name={n} />
                    {active && <Icon name="check" />}
                  </span>
                  <small>{mentioned.includes(n) ? 'Mentioned in your message' : tips[n]}</small>
                </button>
              )
            })}
          </div>
        </fieldset>
        <Input
          label={thread ? 'Your reply' : 'Message'}
          rows={thread ? 4 : 6}
          maxLength={8000}
          value={body}
          onChange={(v) => {
            if (!body) freezeTarget(suggested)
            setBody(v)
          }}
          disabled={closed}
          placeholder={thread ? 'Write a reply…' : 'Describe the problem and the help you need…'}
          note={
            <>
              Select names above or type an @mention such as <code>@Technician</code>. Keep secrets out of
              Forum.
            </>
          }
        />
        {invite?.length > 0 && (
          <p className="gl-forum-hint">
            You’ll share the full conversation with {invite.map(label).join(', ')}.
          </p>
        )}
        {warning && <ProblemText>Select a project to mention its managers.</ProblemText>}
        {!closed && !warning && delayed.length > 0 && (
          <div className="gl-forum-hint">
            <strong>You can post now. Delivery will wait.</strong>
            {delayed.map(([name, reason]) => (
              <p key={name}>
                {label(name)} · {reason}
              </p>
            ))}
          </div>
        )}
        {!closed && !warning && notify.length > 0 && (
          <small>
            Mentions request a Staff turn and can incur model charges. Replies stay local. Approve deliveries
            on GitHub.
          </small>
        )}
        {thread && !notify.length && !closed && (
          <small>This reply won’t start a Staff turn. Select a name to request an answer.</small>
        )}
        {error && <ProblemText>{error}</ProblemText>}
        {closed ? (
          <ProblemText>This topic closed while you were writing. Copy your draft before leaving.</ProblemText>
        ) : (
          <div className="gl-row">
            <Button tone="primary" disabled={!!warning} onClick={submit}>
              {thread ? 'Send reply' : 'Create topic'}
            </Button>
            {!thread && <Button onClick={() => guard(back)}>Cancel</Button>}
            {thread && editing && (
              <Button
                onClick={() =>
                  guard(() => {
                    setBody('')
                    freezeTarget(undefined)
                    pick(undefined)
                    setError('')
                  })
                }
              >
                Discard reply
              </Button>
            )}
            {thread && sent > 0 && !editing && <small role="status">Reply sent.</small>}
          </div>
        )}
      </div>
    </Panel>
  )
}

function ProblemText({ children }) {
  return (
    <p role="alert" className="gl-invalid">
      {children}
    </p>
  )
}

function MessageText({ text }) {
  const links = /(https?:\/\/[^\s<>"']+)/gi
  return (
    <div className="gl-post-body">
      {text.split(links).map((part, i) => {
        if (i % 2 !== 1) return part
        const href = part.replace(/[.,;:!?)\]]+$/, '')
        try {
          const url = new URL(href)
          if (url.username || url.password) return part
          return (
            <React.Fragment key={i}>
              <Link url={href}>{href}</Link>
              {part.slice(href.length)}
            </React.Fragment>
          )
        } catch {
          return part
        }
      })}
    </div>
  )
}

function Post({ post, scope, latest }) {
  const { state } = useApp()
  return (
    <li className="gl-forum-post" ref={latest}>
      <div className="gl-row">
        <Person name={post.author} />
        {post.closing ? <Tag>Closed topic</Tag> : null}
        <time dateTime={new Date(post.at * 1000).toISOString()}>{format(post.at, true)}</time>
      </div>
      {post.body && <MessageText text={post.body} />}
      {post.mentions.length > 0 && (
        <div className="gl-row gl-forum-delivery">
          {post.mentions.map((name) => {
            const turn = post.deliveries.find((d) => d.member === name)
            const waiting = turn?.state === 'queued'
            return (
              <span key={name}>
                <span>@{name}</span>
                {turn && (
                  <>
                    {' '}
                    · <span className={turn.state === 'failed' ? 'gl-invalid' : ''}>{turn.state}</span>
                  </>
                )}
                {waiting && (
                  <small>{delayReason(state, scope, name) || 'Waiting for an available turn.'}</small>
                )}
                {turn?.run && <RunLink run={turn.run}>View run log</RunLink>}
              </span>
            )
          })}
        </div>
      )}
    </li>
  )
}

function Conversation({ topic }) {
  const { state, project, guard, open, go, act, ask, read, write, refresh, select, drafts, fail, retryRead } =
    useApp()
  const t = useQuery('forum.read', { topic }, 3500)
  const [older, setOlder] = useState([])
  const [closedHere, setClosedHere] = useState(false)
  const [loading, setLoading] = useState(false)
  const last = useRef()
  const marked = useRef(0)
  const latest = t?.latest
  const mine = t?.participants.includes('Operator')
  const seen = t?.seen
  const unread = mine && seen < latest
  // Polls and background tabs must not mark unseen replies as read.
  useEffect(() => {
    if (!unread || !last.current || marked.current >= latest) return
    let disposed = false
    const node = last.current
    const mark = async () => {
      if (disposed || document.hidden || marked.current >= latest) return
      const rect = node.getBoundingClientRect()
      if (rect.top > window.innerHeight || rect.bottom < 0) return
      marked.current = latest
      try {
        await write('forum.seen', { topic, through: latest })
        if (!disposed) refresh()
      } catch (e) {
        marked.current = 0
        if (!disposed) fail(e, retryRead)
      }
    }
    const observer = new IntersectionObserver(([entry]) => {
      if (entry.isIntersecting) mark()
    })
    observer.observe(node)
    document.addEventListener('visibilitychange', mark)
    return () => {
      disposed = true
      observer.disconnect()
      document.removeEventListener('visibilitychange', mark)
    }
  }, [topic, unread, latest])
  if (!t) return <p role="status">Opening Forum topic…</p>
  const ended = t.closed != null
  const posts = [...new Map([...older, ...t.posts].map((p) => [p.seq, p])).values()]
  const earlier = posts[0]?.seq && posts[0].seq !== 1 && (older.length ? older[0].more : t.before)
  const loadEarlier = async () => {
    setLoading(true)
    try {
      const data = await read('forum.read', { topic, before: earlier })
      if (data.posts.length) data.posts[0].more = data.before
      setOlder([...data.posts, ...posts])
    } catch (e) {
      fail(e, retryRead)
    } finally {
      setLoading(false)
    }
  }
  const jump = () => last.current?.scrollIntoView({ block: 'start' })
  const close = () =>
    ask(
      'Close topic',
      'This ends the discussion and cancels queued mentions. Running turns can finish. Cards, approvals and installed code stay unchanged.' +
        (drafts.current.size ? ' Your unsent reply will be discarded.' : ''),
      () => act('forum.close', { topic, through: t.latest }, () => setClosedHere(true)),
      'primary',
    )
  return (
    <>
      <Heading
        name={t.title}
        note={
          <>
            {projectName(state, t.project)} · Opened {format(t.created, true)}
          </>
        }
      >
        <Tag tone={ended ? '' : 'good'}>{ended ? 'Closed' : 'Open'}</Tag>
        {!ended && mine && <Button onClick={close}>Close topic</Button>}
        {posts.length > 3 && (
          <Button tone="small" onClick={jump}>
            Latest post
          </Button>
        )}
      </Heading>
      <Panel>
        <div className="gl-pad gl-forum-info">
          <div className="gl-row">
            <strong>Participants</strong>
            {t.participants.map((n) => (
              <Person key={n} name={n} />
            ))}
          </div>
          {(t.card || t.url || t.run || t.repair) && (
            <div className="gl-row">
              {t.linked_card ? (
                <Button
                  tone="small"
                  onClick={() => {
                    const show = () => {
                      if (project?.id !== t.project) select(t.project)
                      open('card', { card: t.card })
                    }
                    if (project?.id !== t.project) guard(show)
                    else show()
                  }}
                >
                  Card {id(t.card)} · {t.linked_card.title}
                </Button>
              ) : (
                t.card && <small>Former card {id(t.card)}</small>
              )}
              {t.url && <Link url={t.url}>Open source</Link>}
              {t.run && <RunLink run={t.run}>Original run log</RunLink>}
              {t.repair && (
                <Button tone="small" onClick={() => go('Service', { repair: t.repair })}>
                  View repair record
                </Button>
              )}
            </div>
          )}
        </div>
        {earlier && (
          <div className="gl-line">
            <Button tone="small" disabled={loading} onClick={loadEarlier}>
              Load earlier posts
            </Button>
          </div>
        )}
        <ol aria-label="Conversation" className="gl-forum-posts">
          {posts.map((post) => (
            <Post
              key={post.seq}
              scope={t.project}
              post={post}
              latest={post.seq === latest ? last : undefined}
            />
          ))}
        </ol>
      </Panel>
      {mine
        ? !closedHere && <Composer thread={t} />
        : !ended && (
            <div className="gl-row">
              <Button onClick={() => act('forum.join', { topic })}>Join topic</Button>
              <small>You can follow Staff discussions here. Join to reply or close the topic.</small>
            </div>
          )}
      {ended && <p>Closed {format(t.closed, true)}. This conversation is read-only.</p>}
    </>
  )
}

export function Forum() {
  const { destination, guard, project, state } = useApp()
  const [mode, change] = useState(destination || {})
  const [params, filter] = useState(() => {
    const { card, repair, mine } = destination || {}
    const which = card ? state.cards.find((c) => c.id === card) : state.repairs.find((r) => r.id === repair)
    return {
      status: card || repair || state.forum.closed_unread ? 'all' : 'open',
      mine,
      card,
      repair,
      project: which?.project,
    }
  })
  const [pages, page] = useState([])
  const top = useRef()
  const show = (topic) => change({ topic })
  const back = () => change({})
  const creating = mode.create
  const topic = mode.topic
  useEffect(() => {
    top.current?.closest('.gl-frame')?.scrollTo(0, 0)
  }, [topic, creating, pages])
  return (
    <div className="gl-forum" ref={top}>
      {creating || topic ? (
        <>
          <div className="gl-row">
            <button type="button" className="gl-text-btn" onClick={() => guard(back)}>
              ← Forum topics
            </button>
            <span className="gl-spacer" />
            <Doc topic="forum">Forum guide</Doc>
          </div>
          {creating ? (
            <Composer context={mode} back={back} show={show} />
          ) : (
            <Conversation key={topic} topic={topic} />
          )}
        </>
      ) : (
        <Inbox
          params={params}
          change={filter}
          choose={show}
          pages={pages}
          page={page}
          create={(context) => change({ create: true, project: project?.id, ...context })}
        />
      )}
    </div>
  )
}
