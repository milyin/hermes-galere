import React, { useState } from 'react'
import { Button, Check, Doc, Input, useApp } from './common'

function describe(settings) {
  if (!settings) return 'Settings unavailable'
  return [
    settings.provider || 'Unknown provider',
    settings.model || 'Unknown model',
    settings.effort || 'Unspecified reasoning',
  ].join(' · ')
}

function defaults(data, profile) {
  return profile ? data?.profiles[profile.name] : data?.main
}

export function StaffSelection({ data, profile, value }) {
  const current = defaults(data, profile)
  const next = {
    provider: value.provider || current?.provider,
    model: value.model || current?.model,
    effort: value.effort,
  }
  return (
    <>
      <p>{profile?.name || 'Profile not created'}</p>
      <p>{profile ? 'Galère turns' : 'On creation'} · {describe(next)}</p>
      {profile && data && describe(current) !== describe(next) && (
        <small>Hermes chat · {describe(current)}</small>
      )}
    </>
  )
}

function choices(fallback, names, selected, includeCurrent = true) {
  return [
    ['', 'Keep · ' + (fallback || 'Unknown')],
    ...new Set([selected, includeCurrent && fallback, ...names].filter(Boolean)),
  ]
}

export function StaffModels({ data, profile, bind, update }) {
  const { retryRead } = useApp()
  const [manual, setManual] = useState(false)
  const provider = bind('provider')
  const model = bind('model')
  const current = defaults(data, profile)
  const main = data?.main
  const catalog = { ...data?.catalog, ...current?.custom }
  const picked = provider.value || current?.provider
  const models = Object.hasOwn(catalog, picked) ? catalog[picked] : []
  const suggest = !!Object.keys(catalog).length
  return (
    <>
      <div className="gl-span gl-advice gl-stack">
        <b>{profile?.name || 'Profile not created'}</b>
        {profile && <div>Hermes chat · {data ? describe(current) : 'Reading settings…'}</div>}
        <div>Main profile · {data ? describe(main) : 'Reading settings…'}</div>
        <div className="gl-row">
          {main?.provider && main.model && (
            <Button
              tone="small"
              onClick={() => update({ provider: main.provider, model: main.model })}
            >
              Copy main provider and model
            </Button>
          )}
          <Button tone="small" icon="refresh" onClick={retryRead}>
            Refresh profiles
          </Button>
        </div>
      </div>
      <div className="gl-span gl-stack">
        <small>
          {profile
            ? 'Keep uses this profile’s current value. Saving overrides also updates Hermes chat.'
            : 'New profiles start with the main provider and model unless you override them.'}{' '}
          {suggest
            ? 'Hermes suggestions do not verify account access.'
            : 'Enter IDs from Hermes. Suggestions are unavailable.'}
        </small>
        {suggest && (
          <Check checked={manual} onChange={setManual}>
            Enter IDs manually
          </Check>
        )}
      </div>
      <Input
        label="Hermes provider"
        {...provider}
        placeholder={current?.provider || 'Keep current provider'}
        options={
          !manual && suggest
            ? choices(current?.provider, Object.keys(catalog).sort(), provider.value)
            : undefined
        }
        onChange={(value) => update({ provider: value, ...(!manual && suggest && { model: '' }) })}
      />
      <Input
        label="Model"
        {...model}
        placeholder={current?.model || 'Keep current model'}
        options={
          !manual && models.length
            ? choices(current?.model, models, model.value, picked === current?.provider)
            : undefined
        }
      />
      {picked && picked !== current?.provider && !model.value && (
        <small className="gl-span" role="status">
          Choose a model for {picked} or check that it supports the current model.
        </small>
      )}
      <small className="gl-span">
        {profile && data && Object.hasOwn(data.profiles, profile.name) ? (
          <>
            For <Doc topic="profiles">sign-in, API keys or endpoints</Doc>, run this on the gateway and
            refresh profiles.
            <br />
            <code>hermes -p {profile.name} model</code>
          </>
        ) : profile ? (
          data ? 'Check this profile’s registration before running model setup.' : 'Checking profile…'
        ) : (
          <>Choose Create profile first to get the terminal command for sign-in and endpoint setup.</>
        )}
      </small>
    </>
  )
}
