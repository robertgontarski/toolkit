# Versions, modules, dependencies

State of December 2026: Node 26 is the active LTS, 24 and 22 get maintenance, 20 and the odd versions are end-of-life.
TypeScript 7.1, npm 12 and pnpm 12 are current.

## What needs which Node

| From | Available |
| --- | --- |
| 20.19, 22.12 | `require()` of an ES module |
| 22 | Set methods, iterator helpers, `Array.fromAsync`, `Promise.withResolvers`, global `WebSocket`, `fs.glob` |
| 22.13 | `node:sqlite` without a flag |
| 22.18, 23.6 | running `.ts` files directly |
| 24 | `using`, `RegExp.escape`, `Error.isError`, `URLPattern` |
| 24.7 | `crypto.argon2` |
| 25 | `Uint8Array.fromBase64` and `toHex` |
| 26 | `Temporal`, `Map.prototype.getOrInsert`, `Iterator.concat` |

- Keep the major of `@types/node` at the oldest supported Node. That is not enough for APIs added in a minor version,
  such as `isTransaction` of `node:sqlite` (22.16): raise `engines` to that minor and run the tests on it.
- `target` in a bundler or in `tsc` transforms syntax only. A missing method still throws in old browsers.
- TypeScript compiles `using` for `es2022`; add `esnext.disposable` to `lib`.

## Running TypeScript in Node

- Node ignores `tsconfig.json`, checks no types, and only erases them. Enable `erasableSyntaxOnly`,
  `verbatimModuleSyntax`, `module: nodenext`, and `allowImportingTsExtensions` with `noEmit`, or
  `rewriteRelativeImportExtensions` if you also emit.
- No enums, namespaces with code, parameter properties or decorators. `erasableSyntaxOnly` does not report decorators.
  `--experimental-transform-types` is gone in Node 26.
- Import the real file name, `./b.ts`. `.tsx` files are not supported.
- Files under `node_modules` are not stripped, so a workspace package that exports `.ts` breaks once it is copied
  there. Publish JavaScript and `.d.ts`.

## ES modules and CommonJS

- `require()` of an ES module returns the namespace, so the default is in `.default`. It throws if the module, or
  anything it imports, uses top-level `await`. Avoid that in libraries.
- Named imports from CommonJS can pass the type check and fail in Node. Then import the default and destructure it.
- Changing a package from CommonJS to ES modules changes what `require` returns.
  `export { value as 'module.exports' }` keeps the old form.
- JSON: `import data from './x.json' with { type: 'json' }`, default export only. `assert` is gone since Node 22.

## Publishing a package

- If all consumers have Node 20.19 or 22.12, publish ES modules only. Two builds can both load, and then singletons
  and `instanceof` break.
- In `exports` put `types` first and `default` last. With both formats put `types` only inside `import` and `require`,
  each with its own declaration file.
- Test the packed package: `publint` and `attw --pack .`, with `--profile esm-only` for ES modules only.
- `"sideEffects": false` drops bare imports such as `import './register.js'`. List files that matter by being
  imported, CSS included.

## Values in the client bundle

- `VITE_*` and `NEXT_PUBLIC_*` values are public and fixed at **build** time. One image for several environments needs
  its client settings from the server at run time.
- They are strings: compare with `=== 'true'`.

## npm and pnpm

- In CI use `npm ci`, or `pnpm install --frozen-lockfile`. Run project tools with `npx --no -- <tool>`, or `npx` takes
  the flags of the tool itself: in CI `npx` downloads a missing or misspelled package without asking.
- **npm 12 and pnpm 11 do not run install scripts of dependencies.** npm only warns, and a native module fails later.
  Approve with `npm install-scripts approve <pkg>`, per version, and use `npm ci --strict-allow-scripts` in CI. In
  pnpm use `allowBuilds` in `pnpm-workspace.yaml`.
- npm 12 refuses dependencies from git and tarball URLs until `allow-git` or `allow-remote` is `root` in `.npmrc`.
- **pnpm 11 ignores the `pnpm` field of `package.json`**, security overrides included, with only a warning, and most
  of `.npmrc` silently. Move them to `pnpm-workspace.yaml`.
- npm reads `overrides` only from the root `package.json`.
- Delay for new versions: `min-release-age` in npm 11.10 counts days, `minimumReleaseAge` in pnpm counts minutes.
- `corepack` is not part of Node 25 and later. Install it or the package manager explicitly in images.
- `node --env-file` does not override variables that are already set.
