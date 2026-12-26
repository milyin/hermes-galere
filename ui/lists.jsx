import React from 'react'
import { Button, Input, ListDialog, projectName } from './common'

export const projectOptions = (state) => state.projects.map(({ id }) => [id, projectName(state, id)])

// Field descriptions are shared by local filters and server-side queries.
// Callers own the data, including any transformations and saved preferences.
export function FilterFields({ fields, values, change }) {
  return fields.map(({ key, patch, ...field }) => (
    <Input
      key={key}
      {...field}
      value={values[key] ?? ''}
      onChange={(value) => change({ ...values, ...(patch ? patch(value) : { [key]: value }) })}
    />
  ))
}

export function SearchFilter({ label, placeholder, value, change, summary }) {
  return (
    <ListDialog active={value} summary={summary} clear={() => change('')}>
      <Input type="search" label={label} placeholder={placeholder} value={value} onChange={change} />
    </ListDialog>
  )
}

export function ListPages({ noun, pages, move, next }) {
  return (
    <div className="gl-row gl-list-pages">
      {!!pages.length && <Button onClick={() => move(pages.slice(0, -1))}>Newer {noun}</Button>}
      {next && <span className="gl-spacer" />}
      {next && <Button onClick={() => move([...pages, next])}>Earlier {noun}</Button>}
    </div>
  )
}

// One scroll region and header definition for both plain and expandable rows.
// Row actions are also real buttons so keyboard users can activate them.
export function ListTable({ name, region = name, columns, rows, rowKey, activate, after, rowStyle, ...table }) {
  return (
    <div className="gl-scroll" tabIndex={0} role="region" aria-label={region}>
      <table aria-label={name} {...table}>
        <thead>
          <tr>{columns.map(({ key, label }) => <th key={key ?? label} scope="col">{label}</th>)}</tr>
        </thead>
        <tbody>
          {rows.map((row, i) => (
            <React.Fragment key={rowKey(row, i)}>
              <tr
                style={rowStyle?.(row)}
                onClick={activate && ((e) => {
                  if (!e.target.closest('button, a, input, select, summary')) activate(row)
                })}
              >
                {columns.map(({ key, label, render, narrow }) => (
                  <td key={key ?? label}>
                    {narrow && <small className="gl-narrow-only">{label} </small>}
                    {render(row, i)}
                  </td>
                ))}
              </tr>
              {after?.(row)}
            </React.Fragment>
          ))}
        </tbody>
      </table>
    </div>
  )
}
