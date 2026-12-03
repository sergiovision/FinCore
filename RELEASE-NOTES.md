# Release notes

## Unreleased — security refresh (2026-12-03)

- Dependabot: 74 open alerts, all in `FinCore/ClientApp/package-lock.json`. `npm audit`: 45 (2 critical, 19 high) →
  23 (**0 critical**, 10 high; counted with devDependencies). What remains needs a major upgrade of Angular / CoreUI / DevExtreme / webpack-dev-server
  (see `SECURITY-NOTES.md`).
- New in-major `overrides`: `tar` ^8.1.0, `serialize-javascript` ^7.1.4, `uuid@8` ^11.1.1 (sockjs), `websocket-driver`
  ^0.8.3, `webpack` ~5.111.1 (5.112+ moved internals that build-angular 14 requires), `terser` ^5.51.4, `@babel/core` ^7.29.6, `@babel/runtime` ^7.29.17, `ajv@8` ^8.20.0,
  `node-forge` ^1.4.4, `follow-redirects` ^1.16.3, `body-parser` ^1.20.9, `http-proxy-middleware@2` ^2.0.12,
  `postcss-selector-parser@6` ^6.1.5, `cross-spawn@7` ^7.1.2, `ws@8` ^8.23.1; plus `npm audit fix` (engine.io,
  socket.io-adapter). Supersedes Dependabot PR #15 (node-forge 1.4.3). PR #12 (`@angular/common` 14 → 20) is a major
  framework upgrade and is not merged.
- Libraries (no major bumps): bootstrap 5.3.9, core-js 3.51.0, jquery 3.8.0, sass 1.108.2, tslib 2.9.1, karma 6.4.4.
- Node: `engines` / `.nvmrc` 18 → 24 (the patched `tar`, `serialize-javascript` and `sass` need Node >= 22; Docker
  already builds on `node:24-alpine`).
- .NET (patch/minor only): Microsoft.AspNetCore.* / Microsoft.Extensions.Configuration / Microsoft.Data.Sqlite 10.0.15,
  log4net 3.6.0, Quartz 3.22.12, NHibernate 5.7.1, NHibernate.Extensions.Sqlite 10.0.6, Microsoft.NET.Test.Sdk 17.14.2,
  xunit.runner.visualstudio 3.1.5. `dotnet list package --vulnerable --include-transitive` → no vulnerable packages.

## 0.9.21 (2026-10-31)

- Security: `fast-uri` 3.1.8 → 3.1.9 in the client lockfile (GHSA-w74x-v6f9-j3xg, GHSA-wjr9-j795-jxcr,
  GHSA-xhq7-xmqj-769h, GHSA-333x-w4r6-6crp). Replaces Dependabot PR #13, whose regenerated lockfile dropped the
  `chokidar` / `readdirp` entries and broke `npm ci`.
- README: link to the new FinCore at [capitaltools.app/fincore](https://capitaltools.app/fincore), new
  "What this project demonstrates" section, note on why Angular 14 is pinned.
- `*.user` IDE files are no longer tracked.

## Code review fixes and Docker refresh (2026-10-16)

Fixes from a full code review, a reworked login page and a smaller Docker image. No database schema changes.

### Security
- API endpoints no longer allow anonymous access by default: `[AllowAnonymous]` was removed from the Person, Crypto and MT
  controllers and from `GetLogContent` / `GenerateDeployScripts`. Only `Person/Register`, `Auth/token` and the three
  MetaTrader signal actions stay anonymous.
- Removed the `Access-Control-Allow-Origin: *` header that overrode the CORS policy.
- Passwords are stored as PBKDF2-SHA256 hashes and compared in constant time. Existing plain-text passwords still work
  and are converted to a hash on the next successful login.
- Deleted the unused global keyboard hook (`ChartEventsHook.cs`).

### Backend
- Cluster signals reach advisers again (`GetAdvisersByMetaSymbolId` always returned an empty list), and each adviser
  gets its own copy of the signal.
- `TerminalMonitoringJob` no longer starts a terminal that is already running (inverted check).
- `ListenSignal` arguments are passed in the right order; `SIGNAL_CHECK_TRADEALLOWED` null check uses `||`.
- Risk settings fall back to their defaults (0.02 / 0.007 / 0.3) when not set, and parse independently of the system locale.
- Fixed two log messages that printed `{0}` / `%d` instead of the value.
- KuCoin is optional: with empty API keys it is skipped with one info log line instead of an error every few seconds,
  and crypto `GetTodayStat` no longer throws `NullReferenceException`.
- Login no longer fails for a user without a country.

### Frontend
- New login page (branding panel, target server and build shown, "Remember me", inline errors, return to the requested page).
- The JWT interceptor now sends the token (it checked a misspelled `acess_token`) and is registered once.
- Expired tokens are treated as logged out by `AuthGuard` and the login page.
- The dashboard no longer reloads itself in a loop; the Sync button runs `TerminalsSyncJob` and refreshes the grid.
- `TablesModule` is only lazy-loaded (behind `AuthGuard`); `app-properties` moved to a new `PropertiesModule`.
- Fixed timer leaks on the dashboard and crypto pages; clearer errors when the server can't be reached.
- New users no longer get the default password `password`.

### Docker
- Runtime image is `aspnet:10.0` instead of the full SDK, without mc/htop/nano/wget, and runs as the non-root `app`
  user: 432 MB instead of 1.11 GB. Port 2022 is exposed.
- Client build stage uses `node:24-alpine` (npm 11 matches the committed `package-lock.json`).
- The seed DB is copied into the image and kept in the named volume `fincore-db`, so containers no longer modify the
  tracked `DB/fincore_empty.sqlite`. Removed the unused port 80 mapping and the obsolete compose `version` key.
- Published as `dockersergio/fincore:latest` (linux/arm64).

## 0.9.20 — maintenance refresh (2026-10)

Library updates, security fixes and cleanup. No database schema or data changes.

### Platform
- Backend retargeted from .NET 8 to **.NET 10** (`net10.0`); SDK pinned in `global.json`; Dockerfile uses `sdk:10.0`.
- Frontend stays on Angular 14, now with **Node 18** pinned (`.nvmrc`, `engines`); Docker client stage uses `node:18-alpine` and `npm ci`.

### Backend
- **AutoMapper removed** (unpatched high-severity alert); replaced by hand-written `BusinessLogic/EntityMapper.cs`.
- New `UnitTests` xUnit project: 33 tests covering every entity mapping.
- Updated: NHibernate 5.7.0, FluentNHibernate 3.5.0, log4net 3.5.0, Microsoft.* 10.0.13, Autofac 8.4.0, Quartz 3.22.6,
  MySql.Data 8.4.0, HtmlAgilityPack 1.13.1, Newtonsoft.Json 13.0.4, SQLitePCLRaw 2.1.14, NHibernate.Extensions.Sqlite 10.0.5.
- Pinned patched transitive packages: System.Drawing.Common 4.7.3, BouncyCastle.Cryptography 2.7.0.
- Deleted dead `BusinessLogic/packages.config` (.NET Framework leftover).
- Fixed: account-state list failed to map (`AccountId` now taken from the account).
- Removed FTX exchange settings (FTX shut down in 2022).

### Frontend
- Angular 14.3.0, CLI 14.2.13, CoreUI Angular 2.14.1, DevExtreme 23.2.15, TypeScript 4.8.4, RxJS 7.8.2, zone.js 0.11.8,
  Bootstrap 5.3.8, angular-calendar 0.30.1 and other same-major bumps.
- Removed unused packages: protractor/e2e, wallaby, mocha, node-gyp, tslint, rxjs-compat, popper, acorn, ts-helpers,
  mutationobserver-shim, caniuse-lite, fsevents; removed non-runnable generated spec files.
- Lint migrated from TSLint to **ESLint + angular-eslint 14**; all lint errors fixed (incl. a duplicated `case` in Capital).
- Production and Docker builds take the server host from `window.location` instead of hard-coded `127.0.0.1`.
- `package-lock.json` is now committed for reproducible `npm ci`.

### Security
- `npm audit`: 137 → 74 issues, **0 critical** (dead packages removed + targeted `overrides`).
- `dotnet list package --vulnerable`: no vulnerable packages.
- Remaining Angular 14 alerts documented with dismiss reasons in [SECURITY-NOTES.md](SECURITY-NOTES.md).

### Tooling and docs
- New `scripts/` folder: `build.sh`, `restore.sh`, `test.sh`, `run.sh`, `docker.sh` (+ existing `build.bat`, `restore.bat`).
- GitHub Actions CI (`.github/workflows/build.yml`): client lint/build/audit, server build and tests.
- Rider/VS launch profiles fixed to run from the repo `bin/` folder (no more Windows-only `C:\dev\...` path).
- `.gitignore` / `.dockerignore` cover `bin/`, `obj/`, `.angular/`, `dist/`, `node_modules/`.
- README updated: requirements, versions table, Docker quick start, scripts, local debugging.
