// Hermes checks dashboard/ for a revised HTTP API. Mark changes to the
// sibling Python package and browser bundle in the dashboard manifest too.
import { createHash } from 'node:crypto'
import { readFileSync, readdirSync, writeFileSync } from 'node:fs'
import { dirname, join, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'
import { build } from 'esbuild'

const ui = dirname(fileURLToPath(import.meta.url))
const root = resolve(ui, '..')
const { outputFiles } = await build({
  absWorkingDir: ui,
  entryPoints: ['main.jsx'],
  bundle: true,
  platform: 'browser',
  target: 'es2022',
  format: 'esm',
  external: ['react', '@hermes/plugin-sdk'],
  loader: { '.css': 'text' },
  write: false,
})
const source = outputFiles[0].text
const digest = createHash('sha256').update(source)
const runtime = readdirSync(join(root, 'galere'), { recursive: true })
  .filter((name) => /\.(py|md|yaml)$/.test(name))
  .sort()
for (const name of ['plugin.yaml', '__init__.py', 'dashboard/plugin_api.py', ...runtime.map((f) => 'galere/' + f)]) {
  digest.update('\0' + name + '\0').update(readFileSync(join(root, name)))
}
const id = digest.digest('hex').slice(0, 16)
const version = readFileSync(join(root, 'plugin.yaml'), 'utf8').match(/^version: ([\d.]+)$/m)[1]
const bundle = `const GALERE_BUILD = "${id}";\n` + source
const manifest = { name: 'galere', api: 'plugin_api.py', version, build: id }
for (const [file, contents] of [
  ['desktop/plugin.js', bundle],
  ['dashboard/manifest.json', JSON.stringify(manifest, null, 2) + '\n'],
]) {
  const path = join(root, file)
  if (!process.argv.includes('--check')) writeFileSync(path, contents)
  else if (readFileSync(path, 'utf8') !== contents) {
    console.error(`Stale ${file}. Run npm run build --prefix ui and commit both generated files.`)
    process.exitCode = 1
  }
}
