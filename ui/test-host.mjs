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
      const store = new Map()
      const root = createRoot(document.querySelector('#mount'))
      const ctx = {
        storage: {
          get: (name, fallback) => store.get(name) ?? fallback,
          set: (name, value) => store.set(name, value),
        },
        rest: (route, opts) => window.galereCall(route, opts.body),
        registerMany: entries => {
          window.textSelectionCommand = entries.find(e => e.id === 'text-selection').data
          const page = entries.find(e => e.id === 'page')
          root.render(page.render(ctx))
        }
      }
      window.reloadPlugin = () => plugin.register(ctx)
      window.reloadPlugin()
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
          contents: `
            export const host = {
              state: {
                profile: { get: () => window.chat?.profile || 'default' },
                focusedSessionOwner: { get: () => window.chat },
                connectionId: { get: () => 'local' },
              },
              profileRoutes: async () => window.routes,
              requestProfile: (target, method, params, timeoutMs) =>
                window.profileCall(target, method, params, timeoutMs),
              newChat: name => window.lastChat = name,
              request: (method, params) => {
                if (method !== 'plugin.galere.webapp') throw new Error('Unexpected gateway method')
                return window.galereCall('/rpc/' + params.route, params.body)
              }
            }
            export const ROUTES_AREA = 'routes', SIDEBAR_NAV_AREA = 'nav', PALETTE_AREA = 'palette'
            export const ToggleRow = () => null
          `,
        }))
      },
    },
  ],
  nodePaths: [fileURLToPath(new URL('./node_modules', import.meta.url))],
})
process.stdout.write(outputFiles[0].contents)
