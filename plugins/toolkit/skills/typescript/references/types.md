# Types, tsconfig, design in TypeScript

For structure and patterns load the `toolkit:design` skill first. This file shows how that looks in TypeScript.

## Where the types lie

- `strict` still trusts `arr[i]`, `record[key]` and regex groups. Without `noUncheckedIndexedAccess` check them
  yourself, or use `Map.get` for dynamic keys.
- By default `x?: T` accepts an explicit `undefined`, and `{ ...defaults, ...{ x: undefined } }` overwrites the
  default. Leave the key out: `...(x !== undefined && { x })`.
- Misspelled or extra keys are reported only in a literal written directly at the target. A variable in between, a
  callback such as `map(() => ({...}))` and `{...} as T` hide them. Annotate the variable or the return type, or use
  `satisfies T`.
- Write `x is T` only if `false` also means "not a T". With an extra condition, such as a range, return a plain
  `boolean`: the compiler removes T in the other branch.
- From 5.5 `filter(x => x !== null && x !== undefined)` narrows by itself. `filter(Boolean)` narrows nothing and also
  drops `0` and `""`. An explicit `: boolean` or a second `return` switches the inference off.
- Declare callbacks as properties, `handle: (e: E) => void`. With method syntax a handler for a narrower type is
  accepted and crashes when called.
- A check on a property survives a function call that changes it. Copy it to a `const` first.
- `Omit` on a union keeps only the common keys. Distribute it: `T extends unknown ? Omit<T, K> : never`.
- `readonly` is shallow, and a mutable object can be assigned to it. Copy what must not change.
- `private` exists only at compile time: `JSON.stringify` and loggers show the field. `#field` is hidden.
- With `skipLibCheck` a type that a dependency cannot resolve becomes `any` silently, and your own `.d.ts` files are
  not checked. After changing one, run once with `--skipLibCheck false`.

## Design

- Model states as a union with a discriminant, `{ status: 'paid', paidAt: Date } | { status: 'open' }`, not as one
  object with optional fields.
- Two types with the same shape are interchangeable. Brand ids that must not be swapped, and create the branded value
  in one function that validates. An empty class or interface accepts almost anything.
- Prefer a union of strings or an `as const` object to `enum`. Do not export a `const enum` from a package.
- A module with functions is enough for stateless logic. Use a class when there is state to guard, or when the
  framework wants one. Pass dependencies as arguments. No interface for one implementation, except at a boundary such
  as payments: a test can pass any object with the same shape.
- Return expected failures as a union that the caller must narrow, or throw your own error class. Do not mix both in
  one layer.
- `instanceof` is false for errors from another copy of a package or another realm. Test a `code` or `kind`.
- `structuredClone`, `postMessage` and caches lose the prototype and custom error fields. Send plain data.
- A subclass that only narrows an inherited field writes `declare field: T`. Otherwise the field is reset to
  `undefined` after the parent constructor.
- Two modules that import each other pass the type check and can crash at load. Move the shared part to a third one.
  Import from the file itself inside a package, not through its own `index.ts`.

## `tsconfig.json`

- Not part of `strict`: `noUncheckedIndexedAccess`, `exactOptionalPropertyTypes`, `noImplicitOverride`,
  `noFallthroughCasesInSwitch`. Turn them on in a new project. In an existing one propose it as a separate change.
- Tests, scripts and config files outside `include` are not checked. `tsc --listFilesOnly -p <config>` shows what is.
  An excluded file is still checked when included code imports it.
- Since 6.0 `types` is empty by default: write `"types": ["node"]` and add the test globals you use. Set `rootDir`, or
  the output moves to `dist/src` and `tsc` fails.
- For code that Node runs after `tsc` use `module: nodenext`. `moduleResolution: bundler` accepts imports without an
  extension, and Node then fails. `paths` are not rewritten either: use `imports` with `#name/...` in `package.json`.
- Set `target` and `lib` to what the oldest supported runtime has. `nodenext` implies `esnext`, so calls that the
  runtime lacks compile.

## TypeScript 6 and 7

- **`npm i -D typescript` gives 7, which has no classic compiler API.** Tools that import it, such as
  typescript-eslint 8.77 or vue-tsc, need 6.0. Check each tool. Either stay on `typescript@6.0`, or install
  `typescript` as `npm:@typescript/typescript6` for the tools and `@typescript/native` as `npm:typescript@^7`.
- Removed in 7, deprecated in 6: `baseUrl`, `moduleResolution: node`, `node10` and `classic`, `target: es5`,
  `outFile`, `downlevelIteration`, `esModuleInterop: false`. Without `baseUrl` write `paths` targets as `./src/...`.
- `tsc file.ts` next to a `tsconfig.json` is an error since 6.0, and ignored the config before. Fix hooks that pass
  file names.
- Side-effect imports of files without types, such as `import './x.css'`, are errors since 6.0. Declare
  `declare module '*.css' {}` in a `.d.ts` file, unless the bundler's types already do.
- In JavaScript checked by 7 write JSDoc in TypeScript syntax: no `function(string): void`, `@enum`, `@class` or
  `@overload` on arrow functions.
- `tsc -b` writes output despite errors since 5.6. Judge it by the exit code.
