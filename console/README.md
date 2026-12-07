# Crucible Console

The Console is a React/TypeScript/Vite client of the frozen Crucible service API. It uses
`HashRouter`, so a packaged server serves routes such as `/#/models` without a Python SPA
fallback. The browser does not read study files, result files, YAML, secrets, or private seeds.

## Development

From `console/`, install the pinned lockfile and start the development server:

```sh
TMPDIR=/home/mrehman/.tmp npm ci
CRUCIBLE_API=http://127.0.0.1:7864 npm run dev
```

Vite listens on `127.0.0.1:5174`. `CRUCIBLE_API` only changes the development proxy target;
production requests are same-origin. The literal service command is `crucible ui --port 7864`.
The service remains loopback-only by default; remote binding requires the service's explicit
remote option and displays a warning in the Console.

## Client and checks

```sh
npm run gen:api
npm run check:api
npm run lint
npm test -- --run
npm run check:names
npm run build:package
```

`schema.gen.ts` is generated with the pinned `openapi-typescript` dependency from
`../crucible/api/openapi.json`; `check:api` fails if it drifts. `build:package` copies the
production output to `../crucible/console_dist/` for the Python package.

## Browser checks

The Playwright fixture supplies API responses through route interception and starts Vite on
5174. CI also starts the no-GPU mock OpenAI backend on port 8094 (`crucible mock-server
--port 8094`) before running the browser checks.

```sh
npm run e2e:journey
npm run e2e:a11y
npm run e2e:screens
npm run compare:design
```

The journey covers the first-run setup and study/analysis navigation. The axe project checks
every route in `tests/e2e/fixtures.ts` for serious and critical violations. `screens` captures
the deterministic reference harness with fixed data and disabled motion. `compare-design` uses
`pixelmatch` with `SCREENSHOT_TOLERANCE` (default `0.01`, fraction of differing pixels), rejects
dimension mismatches, and fails when a checked-in baseline has no capture. This checkout does
not contain `design/frames/`; the script reports that upstream input and exits successfully
without claiming a comparison was performed. When the approved frames are present, all PNGs
are compared, including the 42 route/state frames and seven reference frames.

## State and route coverage

The shared primitives implement ST01 empty, ST02 first run, ST03 loading, ST04 retained-data
error, ST05 host offline/error/unknown, ST06 service offline, ST07 wrong model, ST08 context
overflow, ST09 private seed masking, ST10 operator wait, ST11 interrupted, ST12 resumed, ST13
model validation, ST14 study validation, ST15 cancel confirmation, and ST16 route/state
inventory. Feature pages add unavailable chart, missing comparison, no-S6, engine drift, report
fact-check, and check-failure states. Data-driven adapters intentionally return missing values
as explicit UI degradation when the broad frozen OpenAPI schemas do not provide a field.

The route inventory is in `src/app/App.tsx`; the browser action matrix is in
`tests/e2e/`. The frozen contract gaps documented in the WP5 plan remain escalated rather than
being filled with client-invented values.

## Packaging smoke

After `npm run build:package`, run `crucible ui --port 7864` from the repository root and open
`http://127.0.0.1:7864/`. The server must serve `crucible/console_dist/index.html` without
Node. Keep `TMPDIR=/home/mrehman/.tmp` for all local commands.
