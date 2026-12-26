import React, { useCallback, useEffect, useId, useRef, useState } from 'react'
import { Button, Doc, Link, LogLink, Panel, Problem, Tag, harnessNames, useApp } from './common'

// A check may finish after another check or a key replacement. Only the newest
// response can open the form. Ordinary five-second overview polls never run probes.
export function usePrerequisites(call) {
  const request = useRef(0)
  const [status, set] = useState({})
  const invalidate = useCallback(() => {
    ++request.current
    set({ stale: true })
  }, [])
  const check = useCallback(
    async (id) => {
      const n = ++request.current
      set({ checking: true })
      try {
        const report = await call('action', 'check_prerequisites', id ? { app_id: Number(id) } : {})
        if (n !== request.current) return
        if (
          !Array.isArray(report?.apps) ||
          !Array.isArray(report.starter_workers) ||
          !report.starter_workers.length ||
          typeof report.ready !== 'boolean' ||
          typeof report.can_restore !== 'boolean' ||
          ['git', 'gh', ...Object.keys(harnessNames), 'github'].some((key) => {
            const row = report.checks?.[key]
            return typeof row?.available !== 'boolean' || typeof row.configured !== 'boolean'
          })
        )
          throw new Error('Some check results are missing. Run hermes galere-check on the gateway machine.')
        set({ report })
        return report
      } catch (e) {
        if (n === request.current) set({ failure: e.message })
        throw e
      }
    },
    [call],
  )
  const retry = useCallback(() => {
    check().catch(() => {})
  }, [check])
  return { ...status, check, retry, invalidate }
}

const levels = { required: 'Required', at_least_one: 'At least one', optional: 'Optional' }
const tools = {
  git: ['Git', 'https://git-scm.com/downloads', 'Can save project settings in Git.'],
  gh: ['GitHub CLI (gh)', 'https://cli.github.com/', 'Can use App credentials. No personal login needed.'],
  codex: [
    'Codex CLI',
    'https://developers.openai.com/codex/cli/',
    <>
      Runs with the Hermes account’s <Doc topic="codex">full access</Doc>.
    </>,
    <Doc topic="codex">Sign-in help</Doc>,
  ],
  copilot: [
    'Copilot CLI',
    'https://docs.github.com/en/copilot/how-tos/copilot-cli/set-up-copilot-cli/install-copilot-cli',
    <>
      Uses the Hermes account’s <Doc topic="copilot">Copilot sign-in</Doc> and full access.
    </>,
    <Doc topic="copilot">Sign-in help</Doc>,
  ],
  ollama: [
    'Ollama',
    'https://curl.se/download.html',
    <>
      Runs a <Doc topic="ollama">local model</Doc> on the gateway. Shell access starts off.
    </>,
    <Doc topic="ollama">Local setup</Doc>,
    'curl',
  ],
}

function Row({ name, item, requirement, available, missing, children, ready, action }) {
  const level = requirement === 'optional' ? requirement : item?.requirement || requirement
  return (
    <tr>
      <th scope="row">{name}</th>
      <td data-label="Requirement">
        {level === 'coding' || (item?.group === 'coding' && level !== 'optional')
          ? 'Codex, Copilot or Ollama'
          : levels[level]}
      </td>
      <td data-label="Availability">
        {item ? (
          <Tag tone={item.available ? 'good' : level === 'optional' ? 'dim' : 'amber'}>
            {item.available ? available : missing}
          </Tag>
        ) : (
          '—'
        )}
      </td>
      <td data-label="Configuration">
        <div className="gl-check-result">
          <div className="gl-grow">
            {item ? (
              <>
                {item.configured ? (
                  <strong className="gl-ready">Ready</strong>
                ) : (
                  level !== 'optional' && <strong>Action needed</strong>
                )}
                {item.configured ? ready : children}
              </>
            ) : (
              '—'
            )}
          </div>
          {action}
        </div>
      </td>
    </tr>
  )
}

export function Prerequisites({ inWizard = false, restore = false }) {
  const { setup, open, defaultProfile } = useApp()
  const { report, checking, failure, retry, stale } = setup
  const statusId = useId()
  useEffect(() => {
    if (!inWizard) retry()
  }, [inWizard, retry])
  const checks = report?.checks
  const backup = report?.apps.find((a) => a.backup)
  const app = restore ? backup : report?.apps.find((a) => a.slug && !a.error)
  const github =
    restore && checks
      ? {
          ...checks.github,
          configured: !!backup,
          error: report.apps.find((a) => a.backup_error)?.backup_error || checks.github.error,
        }
      : checks?.github
  const message = failure
    ? 'Couldn’t finish the checks. Try again.'
    : stale
      ? 'Key saved. Choose Check App in the dialog or Check again here.'
      : !report
        ? 'Checking prerequisites…'
        : report.ready
          ? 'Ready to connect. Your project starts paused.'
          : report.can_restore
            ? 'You can restore a backup. Project access is still missing.'
            : 'Finish the required setup to continue.'
  return (
    <Panel
      name="Prerequisites"
      sub={
        <>
          Checks run on the <Doc topic="gateway">computer running Hermes</Doc>. Set up at least one
          Worker harness. You can mix them in a project. <Doc topic="tools">What’s checked</Doc>
        </>
      }
      action={
        <Button icon="refresh" disabled={checking} onClick={retry}>
          {checking ? 'Checking…' : 'Check again'}
        </Button>
      }
    >
      <div className="gl-checklist">
        <table aria-label="Prerequisites" aria-busy={!!checking}>
          <thead>
            <tr>
              {['Item', 'Requirement', 'Availability', 'Configuration'].map((head) => (
                <th key={head} scope="col">
                  {head}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {Object.entries(tools).map(([key, [title, url, detail, help, client]]) => {
              const item = checks?.[key]
              const coding = Object.hasOwn(harnessNames, key)
              const optional =
                coding && !item?.configured && Object.keys(harnessNames).some((k) => checks?.[k]?.configured)
              return (
                <Row
                  key={key}
                  name={title}
                  item={item}
                  requirement={coding ? (optional ? 'optional' : 'coding') : 'required'}
                  available={client ? `${client} installed` : 'Installed'}
                  missing={client ? `${client} missing` : 'Missing'}
                  ready={detail}
                >
                  {item?.available ? (
                    <>
                      {item.error} {help || <Doc topic="tools">Troubleshoot</Doc>}
                    </>
                  ) : (
                    <>
                      <Link inline url={url}>
                        Install {client || title}
                      </Link>{' '}
                      for the account running Hermes, then check again.
                    </>
                  )}
                </Row>
              )
            })}
            <Row
              name={<Doc topic="app">GitHub App</Doc>}
              item={github}
              requirement="at_least_one"
              available="Key saved"
              missing="No key"
              ready={
                <>
                  {app?.slug}[bot]{' '}
                  {restore ? 'can read and write backups.' : 'can work on selected repositories.'}
                </>
              }
              action={
                <Button
                  tone={app ? 'small' : 'primary'}
                  onClick={() => open('appSetup', { restore, allowBackup: !inWizard })}
                >
                  {app ? 'Add or check App' : 'Set up GitHub App'}
                </Button>
              }
            >
              {!restore && backup && <>Backup access only. </>}
              {github?.error ||
                (restore
                  ? 'Give Galère access to the repository that stores your configuration backup.'
                  : 'Give Galère a bot identity to open pull requests. You approve them from your own account.')}
            </Row>
          </tbody>
        </table>
      </div>
      {failure && (
        <div className="gl-pad">
          <Problem>{failure}</Problem>
        </div>
      )}
      {!defaultProfile && (
        <div className="gl-line">
          <p>To import a new App key, switch to the default Hermes profile.</p>
        </div>
      )}
      <div className="gl-line">
        <span role="status" id={statusId}>
          {message}
        </span>
        <LogLink action="check_prerequisites" />
        {!inWizard && (
          <div className="gl-row">
            <Button
              disabled={!report?.ready}
              aria-describedby={statusId}
              tone="primary"
              icon="plus"
              onClick={() => open('wizard', { checked: true })}
            >
              Connect a project
            </Button>
            <Button
              disabled={!report?.can_restore}
              aria-describedby={statusId}
              onClick={() => open('wizard', { checked: true, restore: true })}
            >
              Restore backup
            </Button>
          </div>
        )}
      </div>
    </Panel>
  )
}

export function Welcome() {
  return (
    <div className="gl-welcome">
      <div>
        <span className="gl-eyebrow">Get started</span>
        <h1>Connect your first repository</h1>
        <p>
          Choose which GitHub issues to hand to coding agents. Galère tracks development and review, then
          waits for your approval before merging. <Doc topic="setup">Setup guide</Doc>
        </p>
      </div>
      <Prerequisites />
    </div>
  )
}

const requiredChecks = ['app', 'permissions', 'branch', 'operator']
const outcomes = {
  ready: ['Ready', 'good'],
  missing: ['Missing', 'red'],
  unknown: ['Unverified', 'amber'],
  blocked: ['Not checked', 'dim'],
}

export function projectReady(groups, cfg) {
  return (
    Array.isArray(groups) &&
    !!groups.length &&
    groups.every(
      (item) =>
        item?.ready === true &&
        requiredChecks.every((key) => item.checks?.[key]?.status === 'ready') &&
        Object.values(item.checks).every((check) => check.status === 'ready'),
    ) &&
    cfg.repositories.every((repo) =>
      groups.some(
        (item) =>
          item.repository === repo.name &&
          item.checks.label?.status === 'ready' &&
          item.checks.umbrella?.status === 'ready',
      ),
    )
  )
}

function CheckHelp({ name, result, cfg, repository }) {
  const ok = result.status === 'ready'
  const url = 'https://github.com/' + repository.name
  if (result.status === 'blocked') return <>Fix the App connection, then check again.</>
  return (
    <>
      {result.message && <>{result.message} </>}
      {name === 'app' && (
        <>
          {ok ? 'Installed on this repository.' : 'Check the key, App ID and installation.'}{' '}
          <Doc topic="grant">Repository access</Doc>
        </>
      )}
      {name === 'permissions' && (
        <>
          {ok
            ? 'All assigned roles have the required access.'
            : 'Accept any pending permission changes on GitHub.'}{' '}
          <Doc topic="existing">Check App permissions</Doc>
        </>
      )}
      {name === 'branch' && (
        <>
          {ok && (
            <>
              <code>{repository.branch}</code>{' '}
            </>
          )}
          <Link inline url={url + '/branches'}>
            View branches
          </Link>
        </>
      )}
      {name === 'operator' && (
        <>
          {ok && <>@{cfg.operator} can approve work. </>}
          <Doc topic="operator">Choose the operator</Doc>
        </>
      )}
      {name === 'label' && (
        <>
          {ok ? (
            <>
              <code>{cfg.label}</code> exists.{' '}
            </>
          ) : (
            result.status === 'unknown' && (
              <>
                Check access to Issues and verify <code>{cfg.label}</code> again.{' '}
              </>
            )
          )}
          <Link inline url={url + '/labels'}>
            {ok ? 'View labels' : 'Find or create the label'}
          </Link>{' '}
          <Doc topic="intake">Intake rules</Doc>
        </>
      )}
      {name === 'umbrella' && (
        <>
          {ok && (
            <>
              <code>umbrella</code> exists.{' '}
            </>
          )}
          Add both labels to an issue to track a project goal.{' '}
          <Link inline url={url + '/labels'}>
            {ok ? 'View umbrella label' : 'Create umbrella label'}
          </Link>{' '}
          <Doc topic="planning">How planning works</Doc>
        </>
      )}
    </>
  )
}

const checkNames = {
  app: 'GitHub App',
  permissions: 'Permissions',
  branch: 'Target branch',
  operator: 'Operator account',
  label: 'Intake label',
  umbrella: 'Umbrella label',
}

export function ProjectChecks({ groups, cfg, busy, retry, action = 'verify' }) {
  const ready = projectReady(groups, cfg)
  return (
    <div className="gl-stack gl-project-checks">
      <div className="gl-row">
        <h4 className="gl-grow">Project prerequisites</h4>
        {action !== 'startup' && <LogLink action={action} />}
      </div>
      <div className="gl-row">
        <span className="gl-grow" role="status">
          {busy
            ? 'Checking assigned Apps, permissions, branches, operator and both labels…'
            : ready
              ? 'Access verified'
              : 'Fix the required items and check again to continue.'}
        </span>
        {retry && (
          <Button tone="small" icon="refresh" disabled={busy} onClick={retry}>
            Check again
          </Button>
        )}
      </div>
      {!busy &&
        groups?.map((group, i) => {
          const repository = cfg.repositories.find((x) => x.name === group.repository)
          if (!repository || !group.checks) return null
          const caption = group.identity + ' · ' + group.repository
          return (
            <section className="gl-check-group" key={i}>
              <strong>{caption}</strong>
              <div className="gl-checklist">
                <table aria-label={'Project prerequisites · ' + caption}>
                  <thead>
                    <tr>
                      {['Required item', 'Status', 'Details and help'].map((name) => (
                        <th key={name} scope="col">
                          {name}
                        </th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {Object.entries(group.checks).map(([name, result]) => {
                      const [status, tone] = outcomes[result.status] || outcomes.unknown
                      return (
                        <tr key={name}>
                          <th scope="row">{checkNames[name]}</th>
                          <td>
                            <Tag tone={tone}>{status}</Tag>
                          </td>
                          <td>
                            <CheckHelp {...{ name, result, cfg, repository }} />
                          </td>
                        </tr>
                      )
                    })}
                  </tbody>
                </table>
              </div>
            </section>
          )
        })}
    </div>
  )
}
