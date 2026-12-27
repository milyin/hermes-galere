import React, { useState } from 'react'
import { projectOptions } from './lists'
import {
  Button,
  CardRef,
  Doc,
  Empty,
  Heading,
  Link,
  Panel,
  RunLink,
  age,
  format,
  projectName,
  useApp,
  useQuery,
} from './common'

function Revision({ sha }) {
  return <code title={sha}>{sha.slice(0, 8)}</code>
}

const shortTarget = (key) => key.replace(/^github\.com\//, '')

function Entry({ item, queue, now }) {
  const { open, state, live, status } = useApp()
  const { card, project, url, head, name, title, reasons, run, destinations } = item
  const activity = run?.metrics
  const other = activity?.url && activity.url !== url
  const after = item.after.map(({ name, destination }) =>
    destination === queue ? name : name + ' in ' + shortTarget(destination),
  )
  const together = destinations.filter(
    (d) => d !== queue && !item.after.some((entry) => entry.destination === d),
  )
  const landed = activity?.landings?.find((r) => r.url === url)
  return (
    <li className="gl-queue-item">
      <span className="gl-queue-position">{item.position}</span>
      <div>
        <button
          className="gl-text-btn"
          type="button"
          onClick={() => open('card', { card, project })}
          aria-label={'Open card ' + name + ' ' + title}
        >
          {title}
        </button>
        <div className="gl-row">
          <CardRef name={name} id={card} />
          <small>{projectName(state, project)}</small>
        </div>
      </div>
      <div>
        <Link url={url}>#{url.split('/').pop()}</Link>
        <div>
          <small>
            Approved <Revision sha={head} />
          </small>
        </div>
      </div>
      <div>
        {run && (
          <>
            {landed ? (
              <span>
                Merged at <Revision sha={landed.commit} />
              </span>
            ) : (
              <>
                <b>{activity.activity || run.state}</b>
                {other && (
                  <div>
                    <small>For {shortTarget(activity.destination)}</small>
                  </div>
                )}
                {!other && activity.base && (
                  <div>
                    <small>
                      Base <Revision sha={activity.base} />
                    </small>
                  </div>
                )}
              </>
            )}
            <div>
              <RunLink run={run.id} card={card} project={project} />
            </div>
          </>
        )}
        {reasons.map((text) => (
          <p key={text}>{text}</p>
        ))}
        {!run && !reasons.length && (
          <span>{!live ? status : after.length ? 'After ' + after.join(', ') : 'Awaiting dispatch'}</span>
        )}
        {!!together.length && (
          <small className="gl-other-targets">Also requires {together.map(shortTarget).join(', ')}</small>
        )}
      </div>
      <time title={format(item.since, true)} dateTime={new Date(item.since * 1000).toISOString()}>
        {age(now - item.since)}
      </time>
    </li>
  )
}

function Queue({ queue, now }) {
  const { act, ask, state, open } = useApp()
  const { id, name, branch, projects, items, recent, paused } = queue
  const verb = paused ? 'Resume' : 'Pause'
  const toggle = () => {
    const change = () => act('merge.pause', { destination: id, paused: !paused })
    if (projects.length === 1) change()
    else
      ask(
        verb + ' shared queue',
        'This affects ' + projects.map((p) => projectName(state, p)).join(', ') + '.',
        change,
        'primary',
      )
  }
  return (
    <Panel
      name={
        <>
          <Link url={'https://github.com/' + name}>{name}</Link> → <code>{branch}</code>
        </>
      }
      sub={[
        paused && 'Queue paused',
        items.length + (items.length === 1 ? ' pull request' : ' pull requests'),
        projects.length > 1 && 'Shared by ' + projects.map((p) => projectName(state, p)).join(', '),
      ]
        .filter(Boolean)
        .join(' · ')}
      action={
        <Button
          tone="small"
          icon={paused ? 'play' : 'pause'}
          aria-label={verb + ' queue for ' + name + ' ' + branch}
          onClick={toggle}
        >
          {verb} queue
        </Button>
      }
    >
      {items.length > 0 && (
        <>
          <div className="gl-queue-item gl-queue-head" aria-hidden="true">
            <span>#</span>
            <span>Card</span>
            <span>Pull request</span>
            <span>Current activity</span>
            <span>In queue</span>
          </div>
          <ol className="gl-queue-list" aria-label={name + ' into ' + branch}>
            {items.map((item) => (
              <Entry key={item.card + item.url} item={item} now={now} queue={id} />
            ))}
          </ol>
        </>
      )}
      {recent.map(({ details, run, card, at, name, project }) => (
        <div className="gl-line gl-queue-event" key={run + (details.url || '')}>
          <div>
            <button type="button" className="gl-text-btn" onClick={() => open('card', { card, project })}>
              {name}
            </button>{' '}
            {details.commit ? (
              <>
                <Link url={details.url}>#{details.url.split('/').pop()}</Link> merged at{' '}
                <Revision sha={details.commit} />
                {!!details.generators.length && ' · Regenerated ' + details.generators.join(', ')}
              </>
            ) : (
              <details>
                <summary>Returned to development</summary>
                <p>{details.reason}</p>
              </details>
            )}
            <small>{format(at, true)}</small>
          </div>
          <RunLink run={run} card={card} project={project} />
        </div>
      ))}
    </Panel>
  )
}

export function MergeQueues({ projectId }) {
  const { state, destination } = useApp()
  const [selected, select] = useState(destination?.project || '')
  const scope = projectId || (state.boards?.[selected] ? selected : '')
  const data = useQuery('merge.queues', {}, 5000)
  const groups = data?.queues.filter((q) => !scope || q.projects.includes(scope))
  return (
    <>
      <Heading
        name="Merge Queues"
        note="One queue per destination branch. Cards waiting for prerequisites join the numbered order when they can merge."
      >
        {!projectId && (
          <select aria-label="Project" value={scope} onChange={(e) => select(e.target.value)}>
            <option value="">All projects</option>
            {projectOptions(state).map(([id, name]) => (
              <option key={id} value={id}>
                {name}
              </option>
            ))}
          </select>
        )}
        <Doc topic="queues" standalone>
          Guide
        </Doc>
      </Heading>
      {!data && <p role="status">Loading queues…</p>}
      {groups?.length === 0 && <Empty>Connect a repository to see its destination queue.</Empty>}
      {groups?.map((q) => (
        <Queue key={q.id} queue={q} now={data.now} />
      ))}
    </>
  )
}
