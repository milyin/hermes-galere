// Bundle the actual desktop contribution for the offline browser walk-through.
// The production build still receives React and the SDK exclusively from Hermes.
import { build } from 'esbuild'
import { dirname } from 'node:path'
import { fileURLToPath } from 'node:url'

const { outputFiles } = await build({
  absWorkingDir: dirname(fileURLToPath(import.meta.url)),
  stdin: {
    contents: `
      import {createRoot} from 'react-dom/client'
      import plugin from '../desktop/plugin.js'
      const ctx = {
        rest: (route, opts) => window.galereCall(route, opts.body),
        registerMany: entries => {
          const page = entries.find(e => e.id === 'page')
          createRoot(document.querySelector('#mount')).render(page.render(ctx))
        }
      }
      plugin.register(ctx)
    `,
    resolveDir: dirname(fileURLToPath(import.meta.url)),
  },
  bundle: true,
  write: false,
  plugins: [
    {
      name: 'fixture',
      setup(build) {
        build.onResolve({ filter: /^@hermes\/plugin-sdk$/ }, () => ({ path: 'sdk', namespace: 'test' }))
        build.onLoad({ filter: /.*/, namespace: 'test' }, () => ({
          contents:
            "export const host={newChat:name=>window.lastChat=name}, ROUTES_AREA='routes', SIDEBAR_NAV_AREA='nav'",
        }))
      },
    },
  ],
  nodePaths: [fileURLToPath(new URL('./node_modules', import.meta.url))],
})
process.stdout.write(outputFiles[0].contents)
