import React, { useEffect, useState } from 'react'
import { Button, Doc, Empty, Help, LogLink, Panel, Problem, Tag, projectName, useApp } from './common'

export function Updates() {
  const { state, defaultProfile, perform, write, ask, go } = useApp()
  const [offer, show] = useState()
  const local = state.local_patch?.build === state.build ? state.local_patch : null
  const upstream = local?.base || (state.release?.build === state.build && state.release.revision)
  const active = local?.repairs.length || 0
  const check = () =>
    perform(async () => {
      show()
      show(await write('check_update'))
    })
  const install = () => {
    const { current, latest } = offer
    ask(
      'Update Galère',
      'Hermes will install revision ' + latest.slice(0, 12) +
        ' for this installation. Active turns can finish. Repair Service will check local fixes against the new release. Save edits in other tabs before continuing.',
      () =>
        perform(async () => {
          show()
          const result = await write('update_plugin', { current, latest })
          show({ status: 'installed', current: result.revision })
        }),
      'primary',
    )
  }
  return (
    <>
      <Panel name="Galère updates" sub="Applies to this Hermes installation and all managed profiles.">
        <div className="gl-pad gl-stack">
          <div className="gl-row">
            <strong>Galère {state.version}</strong>
            <span>
              Build <code>{state.build}</code>
            </span>
            {upstream && (
              <span>
                Upstream <code>{upstream.slice(0, 12)}</code>
              </span>
            )}
            <span className="gl-spacer" />
            {defaultProfile && <Button onClick={check}>Check for updates</Button>}
          </div>
          {!defaultProfile && <p>Open Galère in the default Hermes profile to check for and install updates.</p>}
          {offer && (
            <div className="gl-row" role="status">
              {offer.status === 'pinned' ? (
                <span>Revision pinned. Review the pin in Hermes before changing versions.</span>
              ) : (
                offer.current !== upstream && <span>
                  Installed revision <code>{offer.current.slice(0, 12)}</code>
                </span>
              )}
              {offer.status === 'current' && <Tag tone="good">Up to date</Tag>}
              {offer.status === 'installed' && <strong>Update installed. Reload the tab to verify.</strong>}
              {offer.status === 'available' && (
                <>
                  <span>
                    Available revision <code>{offer.latest.slice(0, 12)}</code>
                  </span>
                  <Button tone="primary" onClick={install}>
                    Update Galère
                  </Button>
                </>
              )}
            </div>
          )}
          <div className="gl-row">
            <LogLink action="update_plugin">View installations</LogLink>
            <LogLink action="check_update">View update checks</LogLink>
          </div>
          <div className="gl-row">
            <strong>Local repairs</strong>
            <Tag tone={active ? 'blue' : 'dim'}>{active} active</Tag>
            {!!state.pending_reviews && <Tag tone="amber">{state.pending_reviews} awaiting review</Tag>}
            <span className="gl-spacer" />
            <Button tone="small" onClick={() => go('Settings', 'Repairs')}>Open repair notebook</Button>
          </div>
          <p>
            Update Galère runs <code>hermes plugins update galere</code>. Running turns
            can finish. Repair Service checks the new release, closes fixes already included and retests the
            rest. It installs verified corrections and postpones uncertain fixes until the problem returns.
          </p>
          {!!state.pending_reviews && (!state.cron.enabled || state.hermes_paused) && (
            <p>Repair reviews resume automatically when scheduling resumes.</p>
          )}
          <Help title="Verify a Galère update">
            <p>
              This tab loaded Galère {state.version}, build <code>{state.build}</code>. Compare it with the
              build reported by <code>hermes galere-check</code> on the gateway machine.{' '}
              <Doc topic="update">How to verify an update</Doc>
            </p>
            <p>
              The scheduler reloads Galère in idle Staff profiles after an update. Let active turns finish. If
              scheduling is off, run <code>hermes galere-check --refresh-staff</code>.{' '}
              <LogLink action="refresh_staff">View profile reloads</LogLink>
            </p>
            <p>
              If the check reports an older HTTP API, the WebApp can still use the gateway. For scripts that
              call the API directly, run <code>hermes galere-check --refresh-http</code>.{' '}
              <LogLink action="refresh_http">View API reloads</LogLink>
            </p>
          </Help>
        </div>
      </Panel>
      <Panel
        name="Project templates"
        sub="Compare each project with the templates installed on this machine. Merge changes into a draft and review them before choosing Save changes."
      >
        {!state.projects.length && <Empty>No projects connected.</Empty>}
        {state.projects.map((project) => (
          <ProjectTemplates key={project.id} project={project} />
        ))}
      </Panel>
    </>
  )
}

function ProjectTemplates({ project }) {
  const { read, go, state, revision } = useApp()
  const [status, set] = useState()
  const name = projectName(state, project.id)
  useEffect(() => {
    let live = true
    set()
    read('documents', { op: 'status', project: project.id, revision: project.revision }).then(
      (value) => live && set(value),
      () => live && set({ error: true }),
    )
    return () => {
      live = false
    }
  }, [project.id, project.revision, revision])
  return (
    <div className="gl-pad gl-stack gl-rule">
      <div className="gl-row">
        <strong className="gl-grow">{name}</strong>
        {!status && <span>Comparing…</span>}
        {status?.error && <Problem>Comparison failed. Check project Git and refresh.</Problem>}
        {['workflow', 'project'].map((file) => (
          <Button
            key={file}
            tone="small"
            aria-label={'Open ' + file + '.yaml for ' + name}
            onClick={() => go(file === 'workflow' ? 'Workflow' : 'Project', file + '.yaml', project.id)}
          >
            {file}.yaml
          </Button>
        ))}
      </div>
      {status?.pending && (
        <>
          <div className="gl-row">
            {status.pending.length ? (
              status.pending.map((file) => (
                <Tag key={file} tone="amber">Review {file}.yaml</Tag>
              ))
            ) : (
              <Tag tone="good">Template bases current</Tag>
            )}
            {!status.different.length && <span>Prompts and definitions match</span>}
          </div>
          {!!status.different.length && (
            <Help title={'Prompts and definitions that differ · ' + status.different.length}>
              {status.different.map((key) => (
                <span key={key}>{key.replaceAll('_', ' ').replaceAll('.', ' → ')}</span>
              ))}
            </Help>
          )}
        </>
      )}
    </div>
  )
}
