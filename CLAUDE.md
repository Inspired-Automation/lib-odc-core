# CLAUDE.md

## Purpose
Shared ODC (Online Data Collection) infrastructure library. Provides job claiming,
file allocation/save, job-status updates, Microsoft Graph mail/OTP helpers,
browser-automation pacing helpers, and a generalised human-assisted-login
mechanism (`human_in_loop.py`, 0.8.1; re-architected onto Control Room's own
"assist" feature in 0.8.12) used by every ODC supplier bot project
(`automation-odc-wave`, `automation-odc-british-gas`, `automation-odc-energia`,
and future suppliers). This is a library, not a Control Room bot - it has no
entry point of its own.

## Tech Stack
- Python 3.14
- `pyodbc` - MSSQL access (trusted connections, parameterised queries)
- `msal`, `requests` - Microsoft Graph token acquisition and API calls
- `paramiko` - SFTP upload (`sftp_upload.py`, 0.10.0)
- Built and distributed as a wheel via GitHub Releases (same pattern as
  `lib-core`/`automation_core`), not published to PyPI.

## Databases
- No fixed DSN - every function takes `dsn` and `tables` explicitly; the
  calling project owns `config.yaml` and passes these in. In practice all
  current callers use `DSN=Jupiter` against `Titan_INSE_DEV`/`Titan_INSE`
  tables: `ODC_jobs`, `ODC_job_details`, `ODC_scrape_data`,
  `ODC_scrape_accounts`, `ODC_suppliers`, `ODC_multi_credentials`,
  `ODC_credentials`, plus `jupiter.aa_dev.web_scrape_data` /
  `jupiter.aa.web_scrape_data` (an older parallel pipeline consulted only
  for `client_name == "inspired plc"` duplicate checks), and the stored
  procedure `spODC_job_details_UpdateStatus`.
  `ODC_jobs` no longer carries any human-assisted-login signal columns:
  `human_wait_status`, `human_wait_deadline`, `rdp_host`, and
  `rdp_sessionID` (added across 0.8.0/0.8.1/0.8.9) were dropped entirely
  via `ALTER TABLE ... DROP COLUMN` on both `Titan_INSE_DEV` and the live
  `Titan_INSE` (2026-09-14, confirmed via `INFORMATION_SCHEMA.COLUMNS`
  immediately after) - the same day 0.8.12 stopped writing to them.
  inse-toolkit no longer reads any of these columns, having switched fully
  to polling Control Room's own job record (fed by the new
  `assist.request`/`assist.release` file protocol - see
  `human_in_loop.py`'s module docstring and the 0.8.12 Change Log entry).
  `jobstodo.set_human_wait()`/`set_human_wait_complete()`/
  `clear_human_wait()`, which used to own these writes, were already
  removed from the code in 0.8.12 - see automation-odc-energia's
  `docs/lib-odc-core-requirements.md` item 2 (the explicit ask to drop
  these writes rather than leave them as harmless-but-dead). Before
  dropping, `Titan_INSE_DEV` had exactly one row (job 145 - the same
  `BoxFIsh`/`Energia` test job referenced throughout this file's earlier
  history) with stale non-NULL values in all four columns, stuck at
  `PENDING_HUMAN` from earlier live testing and never cleared; the live
  `Titan_INSE` had zero non-NULL rows across all four. Nothing of value
  was lost either way.
  **0.8.8**: this mechanism reverted from RDP back to VNC (see the Change
  Log entry) - only `rdp_host` was still written after that (it carried a
  VNC host, a deliberate naming drift kept to avoid a DDL change).
  `rdp_username`/`rdp_password` were dropped from `ODC_jobs` entirely via
  `ALTER TABLE ... DROP COLUMN` on both `Titan_INSE_DEV` and the live
  `Titan_INSE` (2026-09-10, confirmed via `INFORMATION_SCHEMA.COLUMNS`
  immediately after).
  **0.8.9** added a `rdp_sessionID` column (`INT`) to hold the run node's
  own Windows session id, for the same now-superseded VNC-provisioning
  design - also now dropped, per above.
- `ODC_suppliers` (pre-existing, not owned by this library) carries
  `human_in_loop` (nullable `tinyint`) - a **per-supplier**, not per-job,
  flag for "does this supplier's login require a human". Confirmed on both
  `Titan_INSE_DEV` and the live `Titan_INSE` 2026-09-09: only the `Energia`
  row has it set to `1`; every other supplier row is `NULL`.
  `jobstodo.get_job_details()` (0.8.1)
  left-joins this table on `ODC_jobs.supplier_id` and returns
  `human_in_loop` on every row - see spec §4.3 and the new `human_in_loop`
  module below.
- `ODC_jobs.human_in_loop` (`TINYINT NULL`, migration `sql/11` in
  `automation-odc-accounts-and-jobs-refresh`) is the **per-job** flag,
  copied from `ODC_services.human_in_loop` by `spODC_CreateJobsAndDetails`.
  Since 0.13.3 `jobstodo.get_job_details()` and `grab_all.get_job()` return
  `COALESCE(j.human_in_loop, s.human_in_loop) AS human_in_loop`: the job's
  flag wins, the supplier's is the fallback. On both `Titan_INSE_DEV` and
  live `Titan_INSE` (confirmed via `INFORMATION_SCHEMA.COLUMNS` 2026-10-15,
  along with `ODC_services.human_in_loop`/`grab_all` and the updated proc on
  both). On live no `ODC_services` row has it set yet, so every live job is
  NULL and falls back to `ODC_suppliers`.
- **Grab-all (released in 0.9.0; schema on DEV and live)**: `ODC_jobs.grab_all`
  (`TINYINT NOT NULL DEFAULT 0`; `BIT` on DEV until migration 004 on
  2026-10-01) and `ODC_jobs.grab_all_start_date` (`DATE NULL`), plus the
  new `ODC_grab_all_data` table (17 columns, no `job_details_id`/
  `account_type`/`zip_address`, has `status`), read and written only by
  `grab_all.py`. The DDL lives in
  `automation-odc-sse-airtricity/migrations/001-005` (the first consumer),
  since this library owns no migrations: 001-004 for `Titan_INSE_DEV`, 005
  for the live `Titan_INSE` (applied 2026-10-01, the schema confirmed
  identical to DEV straight after).
- `grab_all.notify_requester()` (0.13.8) reads two inse-toolkit tables,
  read-only: `Titan_INSE.dbo.TOOLKIT_PORTAL_SCRAPE_ASSIST_RUN` and
  `TOOLKIT_USER`. They are owned by inse-toolkit, and live on `Titan_INSE`
  even for DEV runs.
- `login_failure` (0.14.0) called two inse-toolkit stored procedures; since 0.14.1 it calls
  none (the Control Room reports to the toolkit). Historical note:
  `spODC_ReportLoginFailure` and `spODC_ReportLoginSuccess`, named by the
  optional tables keys `report_login_failure` / `report_login_success`.
  They are owned by inse-toolkit and exist on `Titan_INSE_DEV` only so far.
  Unlike every other module, `login_failure` reads the tables dict and DSN
  from the whole `config` (`config["tables"]["live"]` when `config["env"]`
  is prod or live, else `["dev"]`; `config["database"]["dsn"]`), because
  bots call `handle_login_failure(errors, config, ...)` with `config` only;
  `tables=` / `dsn=` keywords override. A missing or blank key means no
  database call and never raises.
- `sugar_client.py` (added 0.7.0) is the one module that talks to a second,
  unrelated database: SugarCRM itself (`DSN=Sugar Corp`, MySQL), read-only,
  looking up `accounts.NAME` by id. Not Titan, not Jupiter - a caller must
  supply this DSN separately via `config["sugar"]["dsn"]`.

## External Integrations
- Microsoft Graph (`graph_client.py`): `send_mail()` and `read_otp_code()`.
  Both require the caller to supply `config["graph"]` with `client_id`,
  `client_secret`, `tenant_id`, and (for `send_mail`) `sender_address`.
  Credentials are never hardcoded here - each calling project supplies them
  via its own `config.yaml`.
- FTPS/SFTP (`sftp_upload.py`): per-client upload of filed documents.
  Protocol (`ftps` default since 0.13.0, or `sftp`), host, port,
  username, password, remote_dir, host_key/known_hosts_file/
  accept_any_host_key (SFTP only),
  clients and timeout_s come from the caller's `config["sftp"]`;
  credentials only ever from `config.yaml` / the Control Room Runtime
  config panel, never logged. The client's server
  (`ftp.daisystg.systems-link.com` for dev/staging) speaks explicit FTPS
  on port 21; its certificate verifies against the Windows CA store, and
  implicit FTPS (990) is closed.

## Configuration
- This package reads no config file itself. See README.md "Expected config
  shape" for the `database`/`tables`/`graph`/`delays`/`file_allocation` keys
  every calling project must provide.

## Migrations
- None. This library issues no DDL and owns no `migrations/` folder. The
  `ODC_*` tables, `jupiter.aa*.web_scrape_data`, and the stored procedure
  `spODC_job_details_UpdateStatus` are owned by the Titan database; schema
  changes to them are made and tracked outside this repo.

| File | DEV applied | PROD applied |
|------|-------------|--------------|
| n/a  | n/a         | n/a          |

## Key Business Logic
- Job claiming: `jobstodo.get_job_details()` stamps `ODC_jobs.process_id`
  before reading `ODC_job_details`, so two concurrent runs of the same job
  do not double-process it.
- Multi-credential jobs: a job row with `username == password == "multi_credential"`
  is handled by iterating `ODC_multi_credentials`/`ODC_credentials` against a
  shared account pool instead of single fixed credentials.
- `file_save_as.save()` marks a record `VOID` when the downloaded file is
  under 1 KB (treated as a failed/empty download).
- `duplicate_check.is_duplicate()` must be called before downloading a
  document, not after - callers skip the download entirely when it returns
  True. `client_name == "inspired plc"` and (0.11.0) `"ignite"` accounts take a different query path
  (checks `scrape_accounts`/`web_scrape_data` too) than every other client.
- File allocation for `client_name == "inspired plc"` (added 0.7.0; Ignite
  too since 0.11.0, which always falls back to `customer_name` - it has no
  `sug_internal_id`) names the
  company folder from the SugarCRM account name resolved via
  `sug_internal_id` (fetched by `jobstodo.get_job_details()`'s join to
  `ODC_scrape_accounts`), not from the free-text `ODC_job_details.customer_name`.
  `file_allocation.allocate()` falls back to `customer_name` if
  `sug_internal_id` is missing, `config["sugar"]["dsn"]` is not supplied, or
  the SugarCRM lookup misses - so an unconfigured caller keeps the old
  behaviour rather than erroring.
- Status vocabulary shared across all suppliers: `DOWNLOADED`,
  `PARTIALLY DOWNLOADED`, `NOT REQUIRED`, `NOT FOUND`, `ERROR`, `FAILED`,
  `IN PROGRESS`, `FOUND`, `REQUIRES RETRY`, `MISSING PARENT`. `NOT FOUND` is
  a business fact: the portal answered and the account or document is
  absent. A timeout is `ERROR`. Suppliers must not collapse the two.
  `REQUIRES RETRY`/`MISSING PARENT` (added 0.6.0, for EDF Energy's
  parent/child account grouping) are not re-fetched automatically - see
  Known Gotchas.
- All MSSQL access goes through `db.run(dsn, work)`, which retries the unit of
  work on the transient SQLSTATEs in `db.TRANSIENT_SQLSTATES` and lets every
  other error surface on the first attempt. Replaying is safe for the units in
  this package because a transient SQLSTATE means nothing was committed; check
  that before wrapping a partially-committed multi-statement unit.
- Human-assisted login (0.8.1, poll-trigger fix in 0.8.2, re-architected in
  0.8.12 onto Control Room's own "assist" feature): a supplier checks
  `human_in_loop` on any row `jobstodo.get_job_details()` returns
  (left-joined from `ODC_suppliers`, §4.3) and, if truthy, calls
  `human_in_loop.request_assist(job_id, reason, job_dir)` **before**
  `page.goto()` navigates anywhere, then (after navigation/cookie-banner
  handling, once `page` is on the login page) calls
  `human_in_loop.wait_for_human_login()`. The split exists so Control
  Room's node agent's own VNC/websockify provisioning - an unknown, possibly
  non-trivial delay - overlaps with the browser's navigation instead of
  happening strictly after it; see automation-odc-energia's
  `docs/lib-odc-core-requirements.md` item 1. `wait_for_human_login()` owns
  the on-page banner, the confirm button, and the poll loop, calling
  `human_in_loop.release_assist()` in its own `finally` on every exit - a
  supplier project only has to supply `is_logged_in(page)`, its own
  portal-specific "did the login succeed" check, and `job_dir`, its own
  per-run job directory (e.g. `ctx.job_file.parent` from
  `automation_core.setup()`). **`is_logged_in()` does not end the wait on
  its own** (fixed in 0.8.2 - see Change Log): only the injected confirm
  button does; `is_logged_in()` is logged at each heartbeat purely as a
  diagnostic. 0.8.12 removed the `ODC_jobs` DB signal and the
  VNC-server-launching machinery this mechanism used before - see the
  Databases section and the 0.8.12 Change Log entry. Generalised out of
  `automation-odc-energia`'s Phase 3, the only current `human_in_loop=1`
  supplier.

- Grab-all jobs (`grab_all.py`, 0.9.0): dedup is deliberately separate
  from `duplicate_check`. `grab_all.is_duplicate()` checks
  `ODC_grab_all_data` only, keyed on account/supplier/client/unique_file_ref
  (not job_id), and never `ODC_scrape_data`. So a bill already downloaded by
  an account-search job for the same account can be downloaded again by a
  grab-all job (the developer's decision, 2026-09-29). Saving is
  `grab_all.save()`, not `file_save_as.save()`: the grab-all table's
  insert columns differ (no `job_details_id`). An earlier draft that
  reused `file_save_as.save()` with a table override was dropped once the
  real DEV table was created, and `file_save_as` is unchanged.

## Known Gotchas
- **Drive letters are translated, not trusted (0.13.10).** Every function
  here that touches a file passes its path through
  `file_allocation_core.unc.to_unc()`. A share that moves, or a new drive
  letter, is changed in lib-file-allocation's `unc.DRIVE_MAP`, not here.
  Paths recorded in the database keep the drive letter the caller gave.
- **0.13.3 needs `ODC_jobs.human_in_loop` on the target database.** Both
  `get_job_details()` and `grab_all.get_job()` select it, so a bot pinned
  to 0.13.3 against a database without migration `sql/11` fails every job
  with "Invalid column name 'human_in_loop'". Both `Titan_INSE_DEV` and live
  `Titan_INSE` have it (confirmed 2026-10-15), so this only bites a new or
  restored database that has not had `sql/11`.
- `pdf_auto_copy`'s target folder must match the path that
  `spODC_job_details_UpdateStatus` queues into `ODC_job_details_pdfauto.filepath`:
  `{base}\LIVE\PDFAuto\{client}` on `Titan_INSE` and `{base}\DEV\PDFAuto\{client}`
  on DEV. The PDF Auto upload bot only ever opens the queued path. Up to 0.9.0
  the folder was `config["env"]` used verbatim, and every supplier bot sets
  `env = "prod"` in production. Copies therefore landed in `{base}\prod\PDFAuto`,
  and every upload failed with "cannot find the file specified" (80 rows,
  2026-10-01 to 10-05). Earlier rows had only worked because 741 files were
  bulk-copied from `prod` to `LIVE` by hand on 2026-10-01. Fixed in 0.10.0 by
  `_ENV_FOLDERS`. If the proc's paths ever change, change `_ENV_FOLDERS` with them.
- `file_save_as.save()`'s VOID update (`SET [status] = 'VOID'`) targets a
  column the live `ODC_scrape_data` does not have (confirmed via
  `INFORMATION_SCHEMA.COLUMNS` on `Titan_INSE`, recorded in
  automation-odc-energia's CLAUDE.md). Any sub-1 KB download on the normal
  path raises `Invalid column name 'status'` after the INSERT has already
  committed. `ODC_grab_all_data` has a `status` column, so the grab-all path
  is not affected. Not fixed here - see Outstanding TODOs.
- The original per-supplier framework hardcoded Graph `client_id`/`client_secret`/
  `tenant_id` directly in source (`graph_otp.py`, `mailer.py`). This package
  fixes that: credentials always come from the caller's `config["graph"]`.
- `db.run()` closes the connection it opened, so a `work()` callable that
  mutates data must `conn.commit()` itself. The modules here all do. This
  differs from the bare `with pyodbc.connect(...)` these modules used before
  0.5.0, which committed on exit and left the connection open.
- Tests for the DB modules patch `odc_core.db.pyodbc.connect`, not each module's
  own `pyodbc`: those modules no longer import it.
- `file_save_as.save()` still accepts a `folder_location` argument that it
  never reads (the target directory is derived from `target_path`). Left in
  place because removing it breaks every caller's signature; drop it at the
  next MAJOR version.
- `duplicate_check._CHECK_INSPIRED` binds the caller's `client_name` (0.11.0;
  it used to hardcode `'Inspired PLC'`). Casing no longer matters (the Titan
  collation is case-insensitive), but a different spelling in
  `ODC_scrape_accounts` still silently returns zero matches and the document
  is re-downloaded rather than skipped.
- The Inspired-process client set lives in `lib-file-allocation`
  (`file_allocation_core.routing.INSPIRED_PROCESS_CLIENTS`, 0.12.0), shared by
  `file_allocation` and `duplicate_check` (and every other POST RECEIVED
  filer). Add a client there, not here.
- `graph_client.read_otp_code()` calls `_acquire_token()` on every poll
  iteration, so a full 3600s wait at the default 10s interval requests ~360
  Graph tokens. Works, but acquire-once-and-refresh would be cheaper.
- From 0.12.0, on a production run (`config["env"] == "prod"`) an Inspired
  PLC filing with a `sug_internal_id` writes to
  `Titan_INSE.dbo.XDRIVE_CUSTOMER_MASTER`/`_AUDIT` (via
  `config["database"]["dsn"]`) and may **rename a customer folder** on the
  share when Sugar's name has changed. Dev runs never touch the table. The
  run-as account needs SELECT/INSERT/UPDATE on both tables. `sugar_id.txt` is
  no longer written.
- `jobstodo._SELECT_JOB_DETAILS`'s new join to `ODC_scrape_accounts` (0.7.0)
  is an INNER JOIN and applies to every client, not just Inspired PLC. A
  `job_details` row whose `scrape_accounts_id` has no matching
  `ODC_scrape_accounts` row is now silently excluded from the pending/searchable
  results for every supplier - confirmed acceptable because every current row
  is expected to have a match, but worth checking first if a future supplier's
  data does not guarantee that.
- **Breaking for every existing caller, not just human-wait/RDP suppliers**:
  `jobstodo._SELECT_JOB_DETAILS`'s new join to `ODC_suppliers` (0.8.1, for
  `human_in_loop`) needs `tables["suppliers"]`. Unlike the `scrape_accounts`
  join above, this one is a LEFT JOIN deliberately - a job row with no
  matching supplier row still comes back (with `human_in_loop` as `None`)
  rather than being silently dropped, so it does not repeat that gotcha. But
  every supplier project's `config.yaml` still needs a new `tables.suppliers:
  ODC_suppliers` key before upgrading, or `get_job_details()` raises
  `KeyError: 'suppliers'` immediately - see Outstanding TODOs.
- `REQUIRES RETRY` and `MISSING PARENT` are validated by `VALID_STATUSES` and
  written to the database, but nothing in the current estate resets a row in
  either status back to `pending`. `jobstodo.get_job_details()` only
  re-fetches `pending` rows for a single-credential job, so a supplier using
  these two statuses to mean "try again on a later run" needs its own
  reset mechanism (or to run as a multi-credential job, whose status filter
  does not exclude them); today no such mechanism exists.
- **Superseded by 0.8.8 (kept for history):** `jobstodo.set_human_wait()`
  (0.8.1) wrote `rdp_host`/`rdp_username`/`rdp_password` to `ODC_jobs` in
  plaintext - consistent with how portal credentials are already stored in
  `ODC_credentials`/`ODC_job_details`, but an RDS machine login is a
  higher-privilege credential than a single supplier portal login. As of
  0.8.5, `set_human_wait_complete()` left the three RDP columns untouched
  (an explicit choice - so a completed job's machine/login stayed visible
  for as long as `COMPLETE` persisted, for audit purposes or a toolkit
  re-confirming which session to close); only `clear_human_wait()` ever
  nulled them, on a failure/timeout exit. Since `COMPLETE` persisted
  indefinitely and nothing cleared it automatically, a successfully
  completed row's plaintext RDP password could sit in Titan indefinitely
  too, unless a caller separately called `clear_human_wait()` once it was
  done with the row. **0.8.8 resolved this by removing the problem rather
  than managing it**: this mechanism reverted from RDP to VNC, which needs
  no username/password to connect, so `rdp_username`/`rdp_password` were
  dropped from `ODC_jobs` entirely (on both `Titan_INSE_DEV` and the live
  `Titan_INSE`) rather than merely left unpopulated - there is no column
  left to leak a plaintext credential from.
- **Superseded by 0.8.8 (kept for history):** `human_in_loop.get_rdp_password()`
  (0.8.6) only *read* the run node's RDP password (env var or
  `%APPDATA%\Inspired\rdp-credentials.json`) - it had no way to create,
  verify, or discover one, and depended entirely on whatever provisioned
  the run node writing that value there first; if it didn't, this raised
  `ValueError` at the exact moment a job needed it (this is, in fact, the
  warning that led to discovering the mechanism should be VNC, not RDP, in
  the first place - see the 0.8.8 Change Log entry). Removed entirely in
  0.8.8, along with `get_current_windows_username()` - VNC needs neither a
  username nor a password, so both functions and the fragile
  provisioning-must-write-a-file-somewhere dependency they required are
  gone.
- Detecting that a human has actually finished a human-assisted login is
  deliberately outside `jobstodo`'s scope - `set_human_wait_complete()` only
  records that it happened, it never detects it itself. As of 0.8.1 this
  detection is the one thing `human_in_loop.wait_for_human_login()` still
  cannot generalise: the caller supplies `is_logged_in(page)`, a
  portal-specific check (e.g. `automation-odc-energia`'s
  `_post_login_reached()`, a post-login URL marker) - but per 0.8.2, this
  callable is diagnostic-only (logged at each heartbeat) and cannot end the
  wait on its own; only the injected confirm button can. 0.8.1 originally
  let either one trigger success, and live testing against
  `automation-odc-energia` immediately hit the exact failure mode this
  entry used to warn about: the "taking over" banner fired before the human
  had clicked anything, because a URL-based marker read true on an
  intermediate page mid-login. `is_logged_in` no longer needs to be
  airtight against false positives for this reason, but it must still be
  defensive against exceptions - one propagates out of
  `wait_for_human_login()` and ends the wait early (see that function's
  docstring).
- `human_in_loop`'s confirm-button signal (0.8.3) is a DOM attribute
  (`element.dataset.confirmed`), deliberately not a `window.*` global -
  `window.__odcHumanLoopConfirmed` was the original 0.8.1 design and broke
  under `automation-odc-energia`'s use of `patchright` (a stealth-patched
  Playwright fork it uses to avoid tripping this portal's reCAPTCHA bot
  detection). Stealth patches like this commonly route injected scripts
  through an isolated JS world specifically to hide automation fingerprints
  from the page: the DOM is shared across worlds, but `window.*` globals
  are not, so a flag set by the click handler in that isolated world was
  invisible to a separate `page.evaluate()` call reading it back - a
  genuine click never registered. If any future signal needs adding to this
  mechanism, keep it DOM-based (an attribute, a class, `textContent`) for
  the same reason - never add another `window.*` global here.
- **0.8.12**: `human_in_loop.release_assist()`'s crash-path teardown
  guarantee is exactly as strong as a Python `try`/`finally` can be, no
  stronger - it only covers this process exiting through its own call
  stack (a genuine failure, a timeout, or an exception propagating out of
  the poll loop). A hard kill (crash, `SIGKILL`, power loss) before that
  line runs writes nothing at all. Whether that gap is covered by Control
  Room's node agent independently detecting a dead bot process has not
  been confirmed - see automation-odc-energia's
  `docs/lib-odc-core-requirements.md` item 4 - and is not something
  lib-odc-core can close on its own regardless of the answer.
- **0.8.12**: the exact `assist.request`/`assist.release` file names, the
  `{"reason": ...}` JSON schema, and the temp-file-then-rename atomicity
  approach in `human_in_loop.request_assist()`/`release_assist()` are this
  library's best-effort implementation of a protocol described secondhand
  in automation-odc-energia's docs, not yet confirmed against Control
  Room's own API/node-agent docs (see that repo's
  `docs/lib-odc-core-requirements.md` item 6). If the real protocol turns
  out to differ (different filenames, a richer schema, no atomicity
  requirement at all), this needs a follow-up release before the
  Energia consumer can go live on 0.8.12 in production.
- **Superseded by 0.8.12 (kept for history):** every Known Gotchas entry
  above about `ODC_jobs.human_wait_status`/`rdp_host`/`rdp_sessionID` (the
  `is_logged_in()`-vs-confirm-button trigger ambiguity aside, which is
  still current) describes a DB-signal design this library no longer
  implements at all - inse-toolkit switched to polling Control Room's own
  job record instead. See the Databases section and the 0.8.12 Change Log
  entry.

## Change Log
- 2026-12-21: v0.15.0 - MINOR. `read_otp_code(for_address=)`: only a code sent for that login is
  accepted (address on From, Sender, To or Cc, or in the body). Several logins forward into one
  mailbox and a login with no codes of its own was submitting another login's. Optional, so every
  existing caller behaves as before until it passes the address.
- 2026-12-17: v0.14.5 - PATCH. `classify_portal_message()` maps "Please check your username and
  password" to `credentials rejected`; it was `other`, so the refused login reached neither
  inse-toolkit nor SystemsLink. Both halves are required, so "check your email for a code" does
  not match.
- 2026-11-25: v0.14.4 - PATCH. The SystemsLink email's "Action required" line points at the
  toolkit link (`_KIND_ACTION_TOOLKIT`, one wording per kind) instead of asking for the password
  to be supplied to us; the old wording (`_KIND_ACTION`) is used only when the link is turned
  off. Jane Hong's request after reading the 0.14.3 email.
- 2026-11-24: v0.14.3 - PATCH (additive). The SystemsLink login-failure email links to the
  login problem in inse-toolkit (`/tools/odc-collection-report/login-problems/job/<ODC job id>`,
  `?login=` on a multi-login job), where the five SystemsLink staff, named owners of the
  Affiliated Utilities, ESOS Energy, Boxfish and Horizon services, fix the login. The link is by
  job because the bot emails before the toolkit hears of the failure. New
  `login_failure_notification.toolkit_url` (default the live toolkit; "" / "none" turns it off).
  Decided by Jane Hong: SystemsLink's ticket stays the bot's email, now with the link.
- 2026-11-12: v0.14.2 - PATCH (the developer's choice of number; the change is additive). Detailed login-failure logging for Control Room triage:
  new kinds `portal unavailable`, `login form not found`, `landing page not reached`,
  `otp page not reached`, `otp rejected` (all category `other`; the toolkit's four categories
  are unchanged), `describe()`, `diagnose_page()` / `read_portal_messages()` (visible
  error/alert elements only, never the page body), and `handle_login_failure(page=,
  portal_message=, page_url=)`; `details` gains `kind_description`, `portal_message`,
  `page_url`. Every supplier bot wired to set the stage-specific kind and pass `page=`.
  Also new `process_failure.report_process_error()` (same detail + a screenshot for every
  non-login failure) and `login_failure.handle_credential_login_failure()` /
  `report_all_credentials_failed()` so multi-credential jobs report the same way in every
  bot. Also `process_failure.collect_errors(ctx)`: automation_core's `collect_errors`
  (v1.16.0 unchanged) skips the Control Room sidecar and the summary on `SystemExit`, so
  errors reported just before `sys.exit(1)` were lost; this wrapper lets the inner block
  end normally, then re-raises the same `SystemExit`. Every supplier bot imports it.
  364 tests pass; `diagnose_page()` checked against headless Chromium.
- 2026-11-11: v0.14.1 - PATCH. The Control Room's failure triage now hands login failures
  to inse-toolkit, so the bot stops doing it: `report_login_failure()` /
  `report_login_success()` (0.14.0) are no-ops and `handle_login_failure()` no longer calls
  them. Instead `handle_login_failure()` always `errors.add()`s a job-level failure (even when
  SystemsLink was emailed) with `details=failure_details(...)` - category, kind, odc_job_id,
  username, screenshot path and so on, never the password - and reports each owner-fixable
  failed login of a multi-credential job, naming it. New `LoginFailureKind.RECAPTCHA_NOT_COMPLETED`
  and `category_for()`. SystemsLink email unchanged (turn it off per bot at the toolkit
  switch-over). 330 tests pass (with lib-file-allocation's src on PYTHONPATH: the installed
  `file_allocation_core` on this machine lacks `unc`).
- 2026-11-10: v0.14.0 - MINOR, additive. Login failures are being diverted
  to inse-toolkit, which pauses job creation for the service and lets the
  service's named owners fix the login. New
  `login_failure.report_login_failure()` (returns `LoginFailureReport`:
  `failure_id`, `paused`, `has_owner`) and `report_login_success()`, calling
  `spODC_ReportLoginFailure` / `spODC_ReportLoginSuccess`, named by two new
  optional tables keys, `report_login_failure` and `report_login_success`.
  `handle_login_failure()` reports first (new keywords `process_id`,
  `multi_credential`, `tables`, `dsn`). When the service is paused and has
  an owner, the kind is a credential kind and the failure is not
  multi-credential, the toolkit owns it: no SystemsLink email, no
  `errors.add()`, returns False. Otherwise 0.13.12 behaviour, plus an extra
  `errors.add()` if the report call raised. A config without the keys makes
  no database call and behaves exactly as 0.13.12. The tables dict and DSN
  are read from `config["tables"][live|dev]` and `config["database"]["dsn"]`.
  DEV only so far: the procedures exist on `Titan_INSE_DEV` only, and no
  bot is updated yet (see Outstanding TODOs). Tests mock
  `odc_core.db.pyodbc.connect`; nothing was run against a database.
  Released 2026-11-11; every supplier bot re-pinned the same day.
  Also in 0.14.0 (2026-11-11): `LoginFailureKind.OTP_NOT_RECEIVED`, a
  credential kind for a portal OTP that never reached our mailbox (the
  login's registered email does not forward there). Requested so Pozitive
  Energy's "OTP not received" goes to the service's business owner, not
  the team. It was `OTHER` (our-side) before. The procedure must accept it
  too (accounts-and-jobs-refresh `sql/dev/15`), and inse-toolkit needs a
  label and owner action for it. A first OTP miss (recorded, not paused,
  service has an owner) is left to the toolkit too: a WARNING, no
  SystemsLink email, no team alert. 335 tests pass.
- 2026-11-06: v0.13.12 - PATCH. Login-failure notices to SystemsLink can carry
  the failed page's screenshot: `handle_login_failure(screenshot=...)`
  attaches it when the file exists (the email says so), via the new
  `graph_client.send_mail(attachments=...)` (Graph file attachments, 3 MB
  total, bad or oversized files skipped with a warning, the email still
  sent). `take_error_screenshot()` now returns the saved path. The
  password-change notice only informs SystemsLink that the password needs
  changing (business decision: informing is enough). Every supplier bot is
  re-pinned to 0.13.12 and wired to `password_change` the same day.
- 2026-11-06: v0.13.11 - PATCH (behaviour change, no breaking signature for
  `handle_login_failure()`). Login-failure notices go to SystemsLink
  (`support@systems-link.com`, configurable as
  `login_failure_notification.recipient`), who contact the client, instead of
  to the client's portal login address. Rules otherwise unchanged
  (credential kinds only, never Inspired PLC or Ignite, prod only, once per
  supplier+login per 24h, no team alert once notified), except that the
  login no longer has to be an email address. `reply_to` now defaults to
  none. The email names client, supplier, login, portal and ODC job, with a
  per-kind action. `build_client_email()` gains `client_name`/`job_id` and
  drops `reply_to`; no supplier bot calls it directly. Prompted by TGP
  Mygateway job 5448 (Control Room 21090) hitting a forced password change.
  Same release adds the `password_change` module: `detect_password_change()`
  / `wait_for_password_change()` give every supplier bot one check for a
  forced password-change page (URL route, old/new or new/confirm password
  form, or a "must change your password" message on a page that is not the
  one-password-field sign-in form; never a bare "Change Password" link, which
  logged-in navs have). TGP Mygateway's own URL-only check missed job 5448
  because the SPA routed after `networkidle`; the wait helper polls for that.
  Bots wire it into login() and stop retrying when it fires (retyping
  credentials on that page risks a lockout). Tests drive mock pages in
  headless Chromium and skip when Playwright/Chromium is absent.
- 2026-10-29: v0.13.10 - PATCH. Paths handed to the filing steps (the
  ported AA `FILE_ALLOCATION`/`FILE_SAVE_AS` subtasks) and to PDF Auto,
  SFTP staging and login-failure notices are translated from a mapped drive
  letter to its UNC share before the file system is touched, using
  `file_allocation_core.unc.to_unc()` (lib-file-allocation 0.1.3, which
  applies it in `destination_folder` too). The map is the office `net use`
  list: E, I, L, M, O, Q, R, S, T, U, V, W, X, Y. `allocate()` still
  returns the drive-letter form (`unc.from_unc`), so
  `ODC_scrape_data.client_file_path` is unchanged and pdf-auto's
  `O:\ODC_Clients` REPLACE keeps matching. 255 tests pass against the
  lib-file-allocation source tree. Released 2026-10-29, after
  lib-file-allocation v0.1.3; both wheel URLs install and the suite passes
  against the released 0.1.3. Supplier bots pick it up when re-pinned.
- 2026-10-20: v0.13.9 - PATCH. Re-running a failed grab-all job.
  `grab_all.claimed_by()` and `grab_all.release_claim()` (clears
  `process_id` only while the caller still holds it). Cycle heartbeat in
  `grab_all_progress`: `ODC_grab_all_cycle.process_id`/`heartbeat_at_utc`
  (automation-odc-electric-ireland migrations 004/005), stamped by
  `open_cycle(..., process_id=)`, `record()` and `heartbeat()`, read by
  `claim_heartbeat()` with the age from `SYSUTCDATETIME()`. A heartbeat write
  never raises; without the columns it warns once per cycle. The policy
  (release when a run stops early, take over after 30 minutes of no
  heartbeat, never take over a finished cycle) is the caller's: see
  automation-odc-electric-ireland `main._grab_all_claim_ok()`. 250 tests pass.
  Not released.
- 2026-10-20: v0.13.8 - PATCH (the developer's choice of number; the change
  is additive). New `grab_all_progress` module so a grab-all job resumes
  where the last run stopped. A cycle is one full pass over a login's
  companies and accounts, keyed on supplier + client + login, because a new
  `ODC_jobs` row is created daily for the same login. `open_cycle()` finds or
  starts it (UPDLOCK/HOLDLOCK, plus a filtered unique index allowing one open
  cycle per key), `Cycle.is_done()` skips `DONE`/`NO_ACCOUNTS`/
  `NOT_AUTHORISED` and retries `FAILED`, `record()` upserts each result, and
  `close_cycle()` ends the cycle when a run reaches the end of the list. New
  tables `ODC_grab_all_cycle` / `ODC_grab_all_progress`; this library still
  owns no DDL, so they are in automation-odc-electric-ireland
  `migrations/001`-`003`, the first consumer (as `ODC_grab_all_data` is in
  automation-odc-sse-airtricity). Why: Electric Ireland's session ends about
  65 minutes after login, and both Horizon runs (2026-10-19, 10-20) died in a
  198-account company after re-checking the same 13 companies.
  Also in 0.13.8: `grab_all.notify_requester()` emails the inse-toolkit
  user who started a grab-all run once it completes with no errors (the
  developer's choices: success only; scheduled runs email nobody; can be
  turned off with `grab_all_notification.enabled: false`). The user is
  `TOOLKIT_PORTAL_SCRAPE_ASSIST_RUN.control_room_job_id = process_id`
  joined to `TOOLKIT_USER.email` on `Titan_INSE`. Checked read-only on live
  2026-10-20 against the three latest toolkit-started grab-all runs: each
  resolved a user, the counts matched saved rows, and an unknown id returned
  nobody. Wired into Energia, Electric Ireland and SSE Airtricity (SSE has
  no toolkit-started runs yet, so it sends nothing today). 243 tests pass.
  Released 2026-10-20. The resume tables were on `Titan_INSE_DEV` but not
  live `Titan_INSE` at release (checked the same day); Electric Ireland runs
  without resume on live until migration 003 is applied.
- 2026-10-19: v0.13.7 - PATCH. New `login_failure` module so every supplier
  bot handles a failed login the same way: `handle_login_failure()` logs and
  either emails the client or raises the team alert through `errors.add()`
  with one wording (no team alert once the client is emailed, or was within
  the cooldown; both if the client email fails). It emails
  the client for credential problems only (rejected / locked / password
  change required), never for Inspired PLC or Ignite, only when the login
  username is an email address, only on prod runs (dev: `dev_recipient` or
  nothing), and at most once per supplier+login per 24h (marker files under
  `{pdf_auto.base_path}\{LIVE|DEV}\LOGIN_FAILURE_NOTICES`, the same UNC root
  as SFTP staging, so every runner sees them). From
  `noreply_automation@inspiredenergy.co.uk`, Reply-To
  `support@systems-link.com`, signed "Many Thanks". Suppliers classify with
  `classify_portal_message()` on portal-displayed text only: Playwright
  exception strings quote selectors (Castle's `_INVALID_CREDS` selector reads
  "password invalid"), so classifying them would email clients about our own
  timeouts. `graph_client.send_mail()` gains `reply_to`/`sender_address`
  keywords. All 18 supplier bots rewired and re-pinned the same day (Water
  Plus is still the empty template). Released 2026-10-19.
- 2026-10-16: v0.13.6 - PATCH. SFTP staging, the same pattern as
  `pdf_auto_copy`. New `sftp_upload.staging_dir()` (`{base}\{LIVE|DEV}\SFTP\{client}\{supplier}`,
  where `base` is `pdf_auto.base_path` or the I: drive's UNC path), `stage()`
  (copied via `.part`, size-checked), `staged_files()`, and
  `SftpSession.upload_staged()`, which uploads and deletes the copy. Also
  `upload(..., sidecar=True)`. Bots now upload a staged copy rather than the
  file in the client folder, and sweep the staging folder rather than querying
  the database. A runner whose `X:` is different storage could not see other
  runners' bills: SSE Airtricity's sweep reported "0 of 20" on 2026-10-16
  with 12 bills not uploaded. One folder per supplier, so concurrent bots for
  the same client never clash. `pending_files()` and sidecars are kept.
- 2026-10-16: v0.13.5 - PATCH. New `config["sftp"]["accept_any_host_key"]`
  (default false): true accepts any SFTP host key without pinning, logging
  the fingerprint at WARNING each connection. For bot runners whose network
  re-signs SSH to `ftp.daisyprod.systems-link.com` with a changing 2048-bit
  key (3 different keys seen on botrunner10 on 2026-10-16; the real server
  key is RSA 4096 `SHA256:aF9D1o4YWFBuAlkiSsPys1c4ZScBAo5roFhfSRL2HaY`).
  Opt-in per bot; turn it off once the runners reach the server directly.
- 2026-10-16: v0.13.4 - PATCH. Grab-all filenames drop the meter:
  `grab_all.allocate()` calls `file_allocation.allocate(..., include_meter=False)`
  (new keyword, default `True`), giving
  `{supplier}_{account}_{utility}_{invoice}_{yyyymmdd}` from the portal's
  account and invoice number. `meter_number` is optional and ignored there;
  blank utility still becomes `UNKNOWN`. Account search unchanged. 174 tests pass.
- 2026-10-15: v0.13.3 - PATCH. `human_in_loop` now comes from the job
  first: `get_job_details()` and `grab_all.get_job()` select
  `COALESCE(j.[human_in_loop], s.[human_in_loop]) AS [human_in_loop]`, so the
  per-service flag that `spODC_CreateJobsAndDetails` copies onto
  `ODC_jobs` takes effect, falling back to `ODC_suppliers` when the job's is
  NULL. Same column name, no caller change. Both SELECTs were run read-only
  against `Titan_INSE_DEV` the same day. Needs migration `sql/11` on the
  target DB, confirmed applied to both DEV and live `Titan_INSE` the same
  day. Not released.
- 2026-10-13: v0.13.2 - PATCH. New `config["sftp"]["atomic_rename"]`
  (default `true`, unchanged behaviour). `false` puts the file straight to
  its final name instead of `.part` then rename, on both FTPS and SFTP;
  the size check and same-size short-circuit still apply. Reason: the
  Horizon receiver on systems-link (`AWS_SFTP_1.2`, most likely AWS
  Transfer Family) processes a file when its upload finishes and ignores
  the rename, so it picks up `<name>.part`. Not yet confirmed with
  systems-link. The `sftp.staging_dir` alternative was not built: it only
  helps if their processing is limited to the destination folder.
- 2026-10-09: v0.13.1 - PATCH. Dependency bumped to `file-allocation-core`
  0.1.2: customer folders are renamed to the exact Sugar account name before
  filing. No API change.
- 2026-10-09: v0.13.0 - MINOR. `sftp_upload` now uploads over explicit
  FTPS by default (`config["sftp"]["protocol"]`, `ftps` or `sftp`), because
  FTPS is the protocol that works on both the client's dev/staging and live
  servers. Module, class (`SftpSession`, `SftpUploadError`) and config-block
  names are unchanged, so callers need no code change. But a `config.yaml`
  still saying `port: 22` must move to 21 (or drop `port`). The SFTP path is
  kept, behind `protocol: sftp`. Checked read-only against
  `ftp.daisystg.systems-link.com` the same day: login, `PROT P` listing,
  `SIZE` and `NOOP` all worked. A real upload (`STOR`/`RNFR`/`RNTO`) has not
  yet been run against it.
- 2026-10-09: v0.12.1 - PATCH. Dependency bumped to `file-allocation-core`
  0.1.1: the customer master's `folder_missing` column became `deleted`
  (x-drive migration 004), and deleted rows (e.g. `Abodus`, merged into
  `ABODUS LIMITED`) are never filed into or renamed. No API change.
- 2026-10-09: v0.12.0 - MINOR. Folder routing moved to the new shared
  `lib-file-allocation` (`file_allocation_core`, now a dependency), so every
  process filing into POST RECEIVED follows the same rules. `allocate()` keeps
  its signature and filenames. For Inspired PLC/Ignite: on a production run
  with a `sug_internal_id`, the customer folder comes from
  `Titan_INSE.dbo.XDRIVE_CUSTOMER_MASTER` (owned by
  automation-x-drive-post-report), renamed first when Sugar's name has changed,
  so a Sugar rename no longer creates a second folder; the Sugar name is made
  safe for Windows (`/` removed, other illegal characters `-`); `sugar_id.txt`
  is no longer written; the customer tree is built only when the destination
  is missing; and a blank customer name raises `ValueError` instead of filing
  loose in `client_location`. `_INSPIRED_PROCESS_CLIENTS` and
  `_normalise_utility` are gone (use `file_allocation_core.routing`).
  `duplicate_check` uses the shared client list.
- 2026-10-06: v0.11.0 - MINOR. Ignite follows the Inspired PLC process
  exactly (the developer's decision): `file_allocation` and
  `duplicate_check` both select the Inspired path via a shared
  `_INSPIRED_PROCESS_CLIENTS` set (`{"inspired plc", "ignite"}`), kept in step
  by hand in both modules. Ignite (live `ODC_jobs`, `X:\POST RECEIVED`, same
  root as Inspired PLC; 1,806 accounts across 7 customers) has no
  `sug_internal_id` on any `ODC_scrape_accounts` row, so its company folder
  always falls back to `customer_name` and `sugar_id.txt` is written empty.
  Ignite filenames lose the meter number, as Inspired PLC's do.
  `_CHECK_INSPIRED` now binds `client_name` instead of the hardcoded
  `'Inspired PLC'` literal; checked read-only on live `Titan_INSE` that it
  returns the same result for a recent Inspired PLC invoice (in either
  casing) and finds a recent Ignite one. No supplier bot needs a code change;
  each picks this up when re-pinned. The two Inspired PLC special cases
  outside this library (accounts-and-jobs-refresh's Nav step, mi-report's
  email footer) are not part of the download process and were left alone.
- 2026-10-05: v0.10.0 - MINOR. New `sftp_upload` module (see CHANGELOG)
  and the `paramiko` dependency. Purely additive: no existing signature
  changed. Enabled per client by `config["sftp"]["clients"]`, deliberately
  not by an `ODC_jobs` column (the developer expects SFTP to replace PDF
  Auto, so no schema is added for it). `ODC_scrape_data` has no `status`
  column, so `pending_files()` judges VOID by file size (< 1 KB) for both
  tables rather than querying status.
  - Also fixes PDF Auto copies landing in `{base}\prod\PDFAuto` instead of the
    `{base}\LIVE\PDFAuto` path the stored procedure queues (see Known Gotchas).
    `pdf_auto_copy.copy()` maps env through `_ENV_FOLDERS` and verifies each copy,
    raising the new `PdfAutoCopyError`. The 80 stranded files were copied from
    `prod` to `LIVE` by hand on 2026-10-05. Bots get the fix only once re-pinned
    to v0.10.0.
- 2026-10-01: v0.9.0 - MINOR release of the two entries below (the new
  `grab_all` module and the `pdf_auto_copy` UNC default). Purely additive:
  no existing signature changed. Cut once the grab-all schema existed on
  both `Titan_INSE_DEV` and the live `Titan_INSE` (migration 005 in
  automation-odc-sse-airtricity). Consumers still pin their own upgrade
  separately (see Outstanding TODOs).
- 2026-10-01: `pdf_auto_copy._DEFAULT_BASE` switched from
  `I:\BPI\...` to its UNC form
  (`\\inspiredenergysolutions.local\DFS\Public\!IES\BPI\...`, the I: drive's
  mapping per `net use`), so the PDF Auto copy works for accounts without
  I: mapped. `pdf_auto.base_path` in every `automation-odc-*` repo's
  `config.yaml`/`config.template.yaml` was updated the same day.
- 2026-09-29: added `grab_all.py` (`get_job`, `is_grab_all_job`,
  `claim_job`, `is_duplicate`, `allocate`, `save`) for
  automation-odc-sse-airtricity's new grab-all mode. Purely additive: no
  existing module changed. Consumed via the editable install until it was
  released in v0.9.0.
- 2026-09-14: v0.8.12 - re-architected the human-assisted-login mechanism
  onto Control Room's own native "assist" feature, per
  automation-odc-energia's `docs/lib-odc-core-requirements.md` (the
  distilled, implementation-facing half of
  `docs/energia-human-assisted-login-control-room-contract.md` in that same
  repo). Control Room now has a node agent, resident on each automation
  host, that already does everything the previous
  `ODC_jobs`-signal/tvnserver-launching design did - it just didn't yet
  trigger itself automatically, which is the actual ask this version
  implements.
  - **Split `wait_for_human_login()` in two** (requirements doc item 1 -
    "the actual blocker"): the old single call both signalled "need a
    human" and blocked polling for login completion, which made it
    impossible to trigger the signal early (before `page.goto()`) without
    also blocking on a not-yet-navigated page. Added
    `human_in_loop.request_assist(job_id, reason, job_dir)` - non-blocking,
    writes `assist.request` and returns immediately, safe to call before
    `page.goto()`. `wait_for_human_login()` itself is unchanged otherwise
    (banner, confirm button, poll loop) but no longer triggers assist - a
    caller now calls both, in that order, instead of one combined call.
  - **Stopped writing `ODC_jobs.human_wait_status`/`rdp_host`/
    `rdp_sessionID`** (requirements doc item 2): removed
    `jobstodo.set_human_wait()`, `set_human_wait_complete()`, and
    `clear_human_wait()` entirely, along with the `HUMAN_WAIT_PENDING`/
    `HUMAN_WAIT_COMPLETE` constants and their SQL. inse-toolkit confirmed
    it no longer reads any of these columns - it fully switched to polling
    Control Room's own job record (`assist_phase`/`assist_url`/
    `assist_reason`/`assist_expires_in_s` on the existing
    `GET /api/v1/jobs/{job_id}`, requirements doc item 3 - not a new
    endpoint, and not something lib-odc-core implements or calls, since
    Control Room's node agent owns writing those fields). The four
    now-unused `ODC_jobs` columns were dropped via
    `ALTER TABLE ... DROP COLUMN` on both `Titan_INSE_DEV` and the live
    `Titan_INSE` (2026-09-14, same day, confirmed via
    `INFORMATION_SCHEMA.COLUMNS` immediately after), the same pattern as
    the 0.8.8 `rdp_username`/`rdp_password` drop - see the Databases
    section for what was checked (one stale non-NULL row on DEV, job 145,
    nothing on live) before dropping.
  - **Removed the VNC-provisioning machinery this module used to own**:
    `get_current_hostname()`, `get_current_session_id()`,
    `start_vnc_server()`, `prepare_vnc_session()`, and the tvnserver
    path-resolution/registry helpers behind them (0.8.7-0.8.11) are all
    gone. Per the contract doc §6, VNC/websockify session provisioning is
    now entirely Control Room's node agent's own responsibility - this bot
    (and lib-odc-core) never needed to launch a VNC server itself once the
    node agent could do it in response to `assist.request`.
  - **Added `human_in_loop.release_assist(job_id, job_dir)`**, called from
    `wait_for_human_login()`'s own `finally` on every exit path (success,
    failure, timeout, or an exception from `is_logged_in()`/the poll
    loop) - the equivalent guarantee the old design got from a `finally`
    around `jobstodo.clear_human_wait()` (requirements doc item 4). Writes
    `assist.release` (empty file). Documented explicitly, not assumed:
    this guarantee only covers the process exiting through its own Python
    call stack - a hard kill before that line runs writes nothing, and
    closing that gap needs Control Room's node agent to independently
    detect a dead bot process, which is outside this library's own reach.
    See the new Known Gotchas entry.
  - **`job_dir` is caller-supplied, not resolved by lib-odc-core**: there
    is no existing convention in this codebase for a per-job directory
    (`file_allocation.py`'s target folder is not it), and the real
    directory is decided by Control Room's own agent at launch time, not
    by lib-odc-core or the DB. Per the developer directly: the bot already
    has this as `ctx.job_file.parent`, where
    `ctx = automation_core.setup(...)` resolved it from
    `--job-file`/`CR_JOB_FILE` - the same directory `lib-core` already
    writes a `cr_errors.json` sidecar into. `request_assist()`/
    `wait_for_human_login()` take it as an explicit parameter rather than
    lib-odc-core guessing a location, the same philosophy as `dsn`/
    `tables` being caller-supplied everywhere else in this package.
  - **Filename/schema/atomicity for `assist.request`/`assist.release` are
    best-effort, not confirmed** (requirements doc item 6): implemented
    with the defaults both `automation-odc-energia` docs already describe
    - literal `assist.request`/`assist.release` names, `{"reason": ...}`
    JSON, temp-file-then-rename for atomicity (`human_in_loop._atomic_write()`)
    - flagged clearly in code/here as unverified against Control Room's
    real API/node-agent docs, matching how this repo has shipped
    provisional designs before (e.g. the 0.8.0 DDL that was only confirmed
    applied two versions later). Items 3 and 5 from the requirements doc
    (exact `assist_phase`/`assist_url` semantics, the node agent's actual
    noVNC port) are Control Room/inse-toolkit's own fields to confirm, not
    something lib-odc-core writes or reads at all.
  - `automation-odc-energia` (the only current `human_in_loop=1` consumer)
    needs matching updates - `main.py`/`energia_supplier.py` calling
    `request_assist()` before the browser launches and the new
    `wait_for_human_login()` signature after - tracked as a separate,
    parallel change in that repo's own `CLAUDE.md`, not here.
- 2026-09-11: v0.8.11 - fixed `start_vnc_server()`'s port poll timing out
  (`"VNC port 5908 did not open within 10.0s..."`, live on
  `svc.UATBotrunner01` right after the v0.8.10 fix let tvnserver actually
  launch): TightVNC has no built-in notion of listening on
  `VNC_PORT_BASE + session_id` on its own. Confirmed empirically on a real
  dev machine with TightVNC installed - with no `RfbPort` value set,
  `-run` listened on the plain default (5900) every time, regardless of
  which Windows session launched it; setting `RfbPort` (`REG_DWORD`) under
  `HKCU\Software\TightVNC\Server` to 5908 *before* launching produced a
  listener on exactly 5908 - this is a genuine, documented TightVNC
  setting, not a guess (confirmed via a web search turning up a real
  `vnc.reg` example and the TightVNC WiX installer's own properties file,
  both showing `RfbPort`/`ExtraPorts` under that same key).
  - Added `human_in_loop._set_tvnserver_port(port)` - writes that registry
    value; best-effort, logged not raised on failure.
  - Added `human_in_loop._stop_existing_tvnserver()` - also confirmed live
    that a second `-run` while an instance is already active for this
    session does **not** pick up a freshly-written port; it's simply a
    no-op (the already-running instance keeps whatever port it started
    with). So a stale instance from an earlier attempt is stopped
    (`taskkill /F /IM tvnserver.exe` - can only ever affect processes this
    same account owns, Windows itself prevents reaching across
    accounts/sessions) before every fresh launch, not just the first one.
  - `start_vnc_server()` now calls both before `Popen()`. Verified
    end-to-end on a real dev machine with the *actual*, unmocked function
    (not just the unit tests): `start_vnc_server(8, timeout_s=8.0)`
    returned `True` and `netstat` confirmed a listener on `0.0.0.0:5908`.
- 2026-09-11: v0.8.10 - fixed `start_vnc_server()` raising `FileNotFoundError`
  on a real run node (`svc.UATBotrunner01`) with TightVNC genuinely
  installed: `subprocess.Popen(["tvnserver", "-run"])` only searches the
  current directory and `PATH`, not the Windows "App Paths" registry key
  an installer like TightVNC's actually registers itself under - so a bare
  `"tvnserver"` string never had a real chance of resolving on that node.
  Added `human_in_loop._resolve_tvnserver_path()`, tried in order: the new
  `ODC_TVNSERVER_PATH` env var (an explicit override, mirroring
  `ODC_RDP_PASSWORD`'s precedent for a machine-scoped value), the App Paths
  registry key itself, then TightVNC's two default install locations
  (`Program Files`/`Program Files (x86)`) - falling back to the original
  bare `"tvnserver"` (and its `FileNotFoundError`) only if none of those
  resolve to a real file. Confirmed live on a dev machine that the
  registry step alone is not reliable even on a genuine install - TightVNC
  was installed there too, but with no App Paths key at all, so the
  default-path fallback is doing real work, not covering a hypothetical.
  `start_vnc_server()` now calls this instead of hardcoding `"tvnserver"`.
- 2026-09-11: v0.8.9 - added Windows session id to the human-wait signal, so
  the toolkit can build a job's VNC join URL as `5900 + session_id` (a
  single `rdp_host` can run more than one session at once, and the toolkit
  had no way to tell which one this bot's browser was actually in).
  - `human_in_loop.get_current_session_id() -> int` - reads the run node's
    own session id via a single `ctypes` call to
    `kernel32.ProcessIdToSessionId()` (this process's own pid) - stdlib
    only, no new dependency (`pywin32`/`win32ts` would have been one).
    Verified live on a dev machine: matched `qwinsta`'s own reported
    session ID for the same shell.
  - `jobstodo.set_human_wait(job_id, timeout_s, rdp_host, session_id, tables,
    dsn)` - gained the new `session_id` parameter (breaking - inserted
    before `tables`, not trailing/defaulted, matching how `rdp_host` itself
    was added as a required argument rather than optional).
  - `human_in_loop.wait_for_human_login(page, is_logged_in, job_id,
    timeout_s, rdp_host, session_id, tables, dsn, config,
    started_message=...)` - matching signature change.
  - **Storage: a new `rdp_sessionID` column** (`INT`) on `ODC_jobs`, added
    via `ALTER TABLE dbo.ODC_jobs ADD rdp_sessionID INT NULL` on both
    `Titan_INSE_DEV` and the live `Titan_INSE`. First attempt (same day)
    tried repurposing the just-dropped `rdp_username` column under its old
    name - per the developer's initial suggestion - but that was corrected
    to a properly-named column instead once the confusing mismatch (an
    `INT` session id living in a column literally named `rdp_username`) was
    flagged: renamed via `sp_rename` to `rdp_sessionID` on both databases
    before anything was released, so no legacy caller needed to change.
    See spec §4.2 and Databases above.
  - `set_human_wait()` writes `session_id` to `rdp_sessionID` on every
    call; `clear_human_wait()` nulls it again on a failure/timeout exit,
    matching `rdp_host`'s own lifecycle exactly.
  - Added `human_in_loop.start_vnc_server(session_id, timeout_s=10.0)` - a
    fire-and-forget (`subprocess.Popen`, not `run` - `tvnserver -run` is
    long-lived, waiting for it to exit would hang) launch of the actual
    TightVNC server the `rdp_host`/`rdp_sessionID` signal points a poller's
    toolkit at, **then polls `127.0.0.1:5900 + session_id` every 0.5s until
    it accepts a connection or `timeout_s` elapses** - `-run` returns before
    tvnserver has necessarily finished starting, so this closes the gap
    between "process launched" and "port actually reachable" rather than
    assuming the two happen at the same instant. Returns `True`/`False` for
    whether the port was confirmed open. Any `human_in_loop=1` supplier
    should call this before launching its browser, not after - the join URL
    is useless if nothing is listening on that session's VNC port yet.
    Logs and swallows both a launch failure and a poll timeout rather than
    raising, matching this flow's existing tolerance for infra not being
    ready (the `ODC_jobs` signal writes are equally best-effort).
  - **Generalised the whole pre-browser-launch step into odc_core**, per
    the developer's explicit ask ("I want both to be a generic logic
    applied for all supplier so it is in the odc-core") - added
    `human_in_loop.prepare_vnc_session(human_in_loop_flag, timeout_s=10.0)
    -> tuple[str, int] | None`. Wraps the `human_in_loop` check plus the
    `get_current_hostname()`/`get_current_session_id()`/`start_vnc_server()`
    sequence in one call: pass it a job row's own `human_in_loop` value
    (e.g. `row["human_in_loop"]`) - falsy returns `None` immediately
    (nothing to prepare), truthy resolves `rdp_host`/`session_id` and starts
    (and confirms) the VNC server, returning `(rdp_host, session_id)` for
    the caller to hold onto and pass to `wait_for_human_login()` later. Any
    `human_in_loop=1` supplier project gets this identically now, instead of
    each one hand-rolling the same check-and-sequence itself - `main.py`'s
    own version of this (added the same day, before this generalisation)
    was the direct source. **Must be called before the browser launches** -
    that's why this can't simply be folded into `wait_for_human_login()`
    itself, which only runs once `page` already exists.
- 2026-09-10: v0.8.8 - reverted the human-assisted-login mechanism from RDP
  back to VNC (host-only), undoing the `rdp_username`/`rdp_password`
  additions from 0.8.1-0.8.7. Traced from a live warning
  (`human_in_loop.get_rdp_password()` raising `ValueError` on a run node
  with neither `ODC_RDP_PASSWORD` nor `%APPDATA%\Inspired\rdp-credentials.json`
  set) back to the actual infra: `automation-odc-energia`'s toolkit connects
  over VNC, which needs only a hostname - no username, no password. Several
  of that project's own artifacts never stopped saying so even after the
  0.8.1 RDP pivot (its `main.py`/`energia_supplier.py` module docstrings
  still said "noVNC", its config key stayed named `vnc:`, and
  `docs/energia-human-assisted-login-control-room-contract.md` was written
  entirely in VNC/noVNC terms and never mentioned the RDP fields at all) -
  the RDP username/password design was solving a problem this transport
  doesn't have.
  - `jobstodo.set_human_wait(job_id, timeout_s, rdp_host, tables, dsn)` -
    dropped the `rdp_username`/`rdp_password` parameters. Also now
    explicitly nulls both columns on every call (not just omits them), so
    no stale plaintext value from before this revert survives a job
    re-entering `PENDING_HUMAN`.
  - `human_in_loop.wait_for_human_login(page, is_logged_in, job_id,
    timeout_s, rdp_host, tables, dsn, config, started_message=...)` -
    matching signature change.
  - Removed `human_in_loop.get_current_windows_username()` (0.8.4) and
    `human_in_loop.get_rdp_password()` (0.8.6) entirely - VNC needs neither.
    Kept `get_current_hostname()` (0.8.7) unchanged; a hostname is exactly
    what a VNC session needs too.
  - **`rdp_username`/`rdp_password` dropped from `ODC_jobs` via DDL
    (2026-09-10, same day)**: unlike `rdp_host` (kept unchanged despite now
    carrying a VNC host rather than an RDP one - a rename would need its
    own separate DDL coordination for no functional benefit), these two
    columns had no reason to stick around once nothing was ever going to
    populate them again - `ALTER TABLE dbo.ODC_jobs DROP COLUMN
    rdp_username, rdp_password` was run directly against both
    `Titan_INSE_DEV` and the live `Titan_INSE`, confirmed via
    `INFORMATION_SCHEMA.COLUMNS` immediately after (one row on
    `Titan_INSE_DEV` had a non-NULL value from earlier RDP-era testing -
    live had none - both are gone now regardless). `rdp_host`'s own naming
    drift is still the same kind noted for `human_wait_status` being
    `VARCHAR(50)` instead of the spec's `NVARCHAR(30)` - see Databases
    above and spec §4.2's naming note.
  - **Resolves, rather than just manages, a standing security concern**:
    every Known Gotchas entry about a completed job's plaintext RDP
    password sitting in Titan indefinitely no longer applies - there is no
    column left to leak a password from. See the superseded entries below,
    kept for history.
  - `automation-odc-energia` (the only current `human_in_loop=1` consumer)
    needs matching updates before either side of this actually works
    end-to-end - tracked as a separate, parallel change in that repo's own
    `CLAUDE.md`.
- 2026-09-10: v0.8.7 - added `human_in_loop.get_current_hostname()`, a thin
  `socket.gethostname()` wrapper for the `rdp_host` argument, completing
  the set of three `rdp_*` helpers alongside `get_current_windows_username()`
  (0.8.4) and `get_rdp_password()` (0.8.6). Not a new capability -
  `automation-odc-energia`'s `main.py` had been calling
  `socket.gethostname()` inline for this since before the module existed -
  but it was an inconsistency worth fixing: that same file's own code
  comment already argues for centralising exactly this kind of call
  ("every human_in_loop=1 supplier sources it the same documented way"),
  yet `rdp_host` was the one of the three left inlined when the other two
  were added.
- 2026-09-10: v0.8.6 - `human_in_loop.get_current_windows_username()` now
  returns the account domain-qualified (`DOMAIN\username`), not just the
  bare username - confirmed directly against a live RDP connection panel
  screenshot expecting exactly that form
  (`INSPIREDENERGYS\svc.UATbotrunner01`) and against this session's own
  `$env:USERDOMAIN`/`$env:USERNAME`, which matched it. `getpass.getuser()`
  alone only reads `USERNAME` (no domain); now prepends `USERDOMAIN`, the
  Windows environment variable set alongside it for exactly this purpose
  (covers local, non-domain accounts too, since Windows sets `USERDOMAIN`
  to the local computer name for those). Falls back to the bare username
  if `USERDOMAIN` is unset.
  - Also added `human_in_loop.get_rdp_password()`. An agent
  searched the whole org's codebase for an existing secrets pattern before
  this was written - no vault of any kind (Key Vault, Secrets Manager,
  HashiCorp Vault, Windows Credential Manager, keyring) exists anywhere.
  The one precedent found for a secret scoped to a single machine (not the
  whole team, which is what the shared `team.yaml` is for) is
  `automation-odc-energia`'s `.claude/cr.py:settings()`, resolving the
  Control Room API key via an env var first, then a per-machine
  `%APPDATA%\Inspired\*.json` file. `get_rdp_password()` mirrors that
  pattern exactly: `ODC_RDP_PASSWORD` env var, then
  `%APPDATA%\Inspired\rdp-credentials.json`. Unlike
  `get_current_windows_username()` (0.8.4), there is no OS-level fallback
  possible here at all - Windows fundamentally does not expose a logged-in
  session's password to a process - so this is entirely dependent on
  whatever provisions the run node writing the password to one of these
  two places; see the new Known Gotchas entry.
- 2026-09-09: v0.8.5 - `jobstodo.set_human_wait_complete()` no longer nulls
  `rdp_host`/`rdp_username`/`rdp_password`; it now only writes
  `human_wait_status = 'COMPLETE'`, leaving those and `human_wait_deadline`
  exactly as `set_human_wait()` wrote them. With `COMPLETE` now persistent
  (0.8.4), nulling the RDP fields in the same update meant a completed row
  showed `COMPLETE` with the RDP details already gone - not what the
  poller/audit use case needs. Requested directly: only `human_wait_status`
  should change once the reCAPTCHA is resolved. **Security tradeoff, made
  explicitly**: a completed row's plaintext RDP password can now sit in
  Titan indefinitely, since neither this call nor anything else nulls it
  automatically anymore - only `clear_human_wait()` does, and it is not
  called automatically on a success path (per 0.8.4). A caller that wants
  the credential eventually removed needs to call `clear_human_wait()`
  itself once it's done with the row - see the updated Known Gotchas entry.
- 2026-09-09: v0.8.4 - `human_in_loop.wait_for_human_login()` no longer
  calls `jobstodo.clear_human_wait()` after a successful login.
  `human_wait_status = 'COMPLETE'` is now a persistent terminal state
  rather than a transient one - the previous unconditional `finally` block
  meant a successful wait's `COMPLETE` was cleared back to `NULL` moments
  later (after `TAKEOVER_PAUSE_S`, 5s), too small and racy a window for a
  poller's toolkit to reliably observe it and react. `clear_human_wait()`
  now runs only on a failure or timeout exit, where `COMPLETE` was never
  written at all - resets straight to `NULL` from `PENDING_HUMAN`, nothing
  worth keeping. `jobstodo.py`'s module-level `human_wait_status` lifecycle
  comment and the `set_human_wait_complete()`/`clear_human_wait()`
  docstrings now state this explicitly: do not call `clear_human_wait()`
  automatically right after `set_human_wait_complete()`. Requested directly
  from live testing of v0.8.3's fix.
  - Also added `human_in_loop.get_current_windows_username()`, a thin
    `getpass.getuser()` wrapper for building `rdp_username` from the
    account the bot's own process is actually signed in as, instead of a
    static per-supplier config value that can drift once RDS machines are
    assigned dynamically per run.
  - Also added `wait_for_human_login()`'s `started_message` parameter
    (trailing, defaulted to `DEFAULT_STARTED_MESSAGE` - existing positional
    call sites are unaffected), so a caller can override the "started"
    banner text for a portal-specific instruction (Energia wants "resolve
    the reCAPTCHA challenge") instead of this library's generic wording.
    Only the started banner is overridable - the "taking over"/"no
    response" banners stay fixed, since neither references anything
    portal-specific.
- 2026-09-09: v0.8.3 - fixed `human_in_loop`'s confirm-button signal to use
  a DOM attribute (`element.dataset.confirmed`) instead of a `window.*`
  global. Live testing against `automation-odc-energia` immediately after
  0.8.2 shipped: a human clicked "I'm logged in" (button text visibly
  updated to "Confirmed..."), but `confirm_button_clicked=False` kept
  showing in the heartbeat log indefinitely - the click was genuine but its
  signal never reached the poll loop. Root cause:
  `automation-odc-energia` drives the browser via `patchright`, a
  stealth-patched Playwright fork it uses specifically to avoid tripping
  this portal's reCAPTCHA bot detection - and such patches commonly route
  injected scripts through an isolated JS world to hide automation
  fingerprints. The DOM is shared across worlds (the button rendered and
  updated its own text fine); `window.*` globals are not, so a flag set
  there by the click handler was invisible to a separate `page.evaluate()`
  call reading it back. See the new Known Gotchas entry. `is_logged_in()`
  was unaffected by this bug (it reads `window.location.href`, which
  reflects real navigation state rather than a custom-set global) - that's
  why it kept reading `True` correctly while the button state stayed stuck.
- 2026-09-09: v0.8.2 - fixed `human_in_loop.wait_for_human_login()`'s poll
  loop treating `is_logged_in(page)` as an equal, independent trigger
  alongside the confirm button. v0.8.1 shipped with `if button_confirmed or
  is_logged_in(page): return True`; live testing against
  `automation-odc-energia` (job 145 on `Titan_INSE_DEV`) hit this within
  minutes of the release going out - the "Automation taking over" banner
  fired, and the bot began resuming control, before the human had clicked
  anything, because a URL-based post-login marker read `True` on an
  intermediate page mid-login. Only the button click ends the wait now;
  `is_logged_in()` is still called every tick and included in the heartbeat
  log, but purely as a diagnostic. `v0.8.1` was already tagged, pushed, and
  published as a GitHub Release with its wheel attached before this was
  found - per the Hard Rules in `RELEASING.md` ("never edit, move, or
  force-push a tag"), this is a new release, not an amendment to 0.8.1.
- 2026-09-09: v0.8.1 (cont.) - generalised `automation-odc-energia`'s Phase 3
  human-assisted-login mechanism into two new pieces, so any supplier can use
  it instead of only Energia:
  - New `human_in_loop` module: `wait_for_human_login(page, is_logged_in,
    job_id, timeout_s, rdp_host, rdp_username, rdp_password, tables, dsn,
    config) -> bool`. Owns the on-page banner, an injected "I'm logged in"
    confirm button (a plain JS flag read via `page.evaluate()`, not
    `page.expose_function()`), the poll loop, and the full
    `jobstodo.set_human_wait()`/`set_human_wait_complete()`/`clear_human_wait()`
    sequencing - a caller supplies only `is_logged_in(page)`, the one
    genuinely portal-specific piece. See spec §3.2a.
  - `jobstodo.get_job_details()` now left-joins the pre-existing
    `ODC_suppliers` table on `supplier_id` and returns its `human_in_loop`
    column (nullable `tinyint`) on every row, so a caller can decide whether
    to call `human_in_loop.wait_for_human_login()` without a separate query.
    **Breaking for every existing caller**, not only human-wait/RDP
    suppliers: `tables` now requires a `suppliers` key. See spec §4.3 and
    the new Known Gotchas entry - unlike the `scrape_accounts` join, this
    one is a LEFT JOIN, so a job with no matching supplier row still comes
    back rather than being silently excluded.
  - Confirmed while building this, by querying `INFORMATION_SCHEMA.COLUMNS`
    directly: the 0.8.0/0.8.1 `human_wait_*`/`rdp_*` DDL (§4.2) is already
    applied to **both** `Titan_INSE_DEV` and the live `Titan_INSE` - the
    "not yet confirmed applied" language throughout the spec/Outstanding
    TODOs predates this and is now stale, cleaned up below. One drift from
    what this repo's DDL specifies: `human_wait_status` was created as
    `VARCHAR(50)`, not `NVARCHAR(30)` - harmless for the short values
    written here. Also confirmed `ODC_scrape_accounts.sug_internal_id`
    (0.7.0) on both databases, resolving that separate Outstanding TODO too.
- 2026-09-09: v0.8.1 - three changes to the 0.8.0 human-wait signal, none
  released yet so all folded into one version:
  - `jobstodo.set_human_wait()` gains three new **required** parameters,
    `rdp_host`/`rdp_username`/`rdp_password` (inserted between `timeout_s`
    and `tables` - a breaking signature change from 0.8.0), written to three
    more nullable `ODC_jobs` columns of the same name. The human-assisted-login
    signal from 0.8.0 needed these to be usable at all: the login session it
    signals for is itself an RDP session onto a per-job RDS machine, and the
    polling toolkit had no way to learn which machine or login to use.
    Stored in plaintext, matching the existing `ODC_credentials`/
    `ODC_job_details` pattern - see the new Known Gotchas entry about that
    being a higher-privilege credential than a portal login.
  - `human_wait_status`'s vocabulary changes from a single `WAITING_FOR_HUMAN`
    sentinel to a three-state lifecycle: `NULL` -> `jobstodo.HUMAN_WAIT_PENDING`
    (`"PENDING_HUMAN"`, written by `set_human_wait()`) -> new function
    `jobstodo.set_human_wait_complete()`'s `jobstodo.HUMAN_WAIT_COMPLETE`
    (`"COMPLETE"`, which also nulls the three RDP columns - the cue for a
    poller's toolkit to disconnect the RDP session) -> `NULL` (`clear_human_wait()`,
    called on every exit path regardless of whether `set_human_wait_complete()`
    was reached). Detecting that the human actually finished logging in stays
    entirely outside this library - see the new Known Gotchas entry.
  - Drops `human_wait_started_at` (unused - nothing ever read it; only the
    deadline matters for the timeout decision) before any DDL request went
    out for it.
  - All folded into one combined, still-not-yet-applied `ALTER TABLE` with
    0.8.0's other two columns (see spec §4.2 and Outstanding TODOs), since
    nothing had shipped to a real database yet. No consumer needs a
    compatibility shim - v0.8.0's wheel was never cut - but
    `automation-odc-energia` Phase 3's call site and its own
    `docs/energia-human-assisted-login-control-room-contract.md` (which
    still documents the old `WAITING_FOR_HUMAN`-only, two-state design) need
    updating before it can take this version.
- 2026-09-07: v0.8.0 - added `jobstodo.set_human_wait()`/`clear_human_wait()`,
  a job-level "waiting for a human-assisted login" signal on three new
  nullable `ODC_jobs` columns (`human_wait_status`, `human_wait_started_at`,
  `human_wait_deadline`), requested as an additive Titan schema change - not
  yet confirmed applied to `Titan_INSE`/`Titan_INSE_DEV` (see Outstanding
  TODOs). Distinct from the `ODC_job_details.status` vocabulary: that's
  per-account and only meaningful once a supplier's `search()` starts, while
  this wait happens once per job, before any account is individually
  processed. First consumer: `automation-odc-energia` Phase 3 (noVNC
  human-assisted login for a reCAPTCHA-gated portal), whose own bot
  orchestrator ("the Control Room") is expected to poll these columns
  directly - not through this library - to know when to surface a session.
  See spec §4.2.
- 2026-08-21: v0.7.0 - fixed Inspired PLC file allocation to key the company
  folder on the SugarCRM account name (resolved from the new `sug_internal_id`,
  via `jobstodo`'s inner join to `ODC_scrape_accounts` and the new
  `sugar_client.get_company_name()`) instead of the free-text
  `ODC_job_details.customer_name`. `sugar_id.txt` is now seeded with the real
  id instead of being left empty. New config key: `sugar.dsn`. See the new
  Known Gotchas entry about the join being an unconditional INNER JOIN.
- 2026-08-07: v0.6.0 - added `REQUIRES RETRY` and `MISSING PARENT` to
  `updatejobdetails.VALID_STATUSES` for the EDF Energy port's parent/child
  account grouping. See the new Known Gotchas entry: neither status is
  automatically re-picked-up by `jobstodo.get_job_details()` today.
- 2026-08-04: v0.5.0 - added the `db` module and routed `jobstodo`,
  `duplicate_check`, `updatejobdetails` and `file_save_as` through it, so a
  momentary DBNETLIB drop no longer costs whatever account was in flight. On
  2026-08-02 a Pozitive Energy run lost accounts to `('08001', ... SQL Server
  does not exist or access denied ... ConnectionOpen (Connect()))` inside
  `duplicate_check.is_duplicate()` and to `('HYT00', ... Login timeout expired)`
  inside `updatejobdetails.update()`, with no retry anywhere in the stack. Only
  the SQLSTATEs in `db.TRANSIENT_SQLSTATES` retry; a syntax error or constraint
  violation still surfaces immediately. Also fixed `__init__.__version__`, which
  had been left at `0.4.0` while `pyproject.toml` said `0.4.1`.
- 2026-07-29: Package created, porting `shared_resources/` from the legacy
  `supplier_web_scrape` Automation Anywhere framework into an installable,
  config-driven library for use by Control Room ODC supplier projects.
- 2026-07-29: v0.2.0 - added `duplicate_check.py` (fuller "already
  downloaded" check, with an `inspired plc` branch) and
  `validate_username.py`, ported from `shared_resources/`. Wave's
  `file_save_as.is_already_downloaded()` (a narrower duplicate of this) was
  removed in favour of `duplicate_check.is_duplicate()`.
- 2026-07-30: v0.3.0 - restructured to match `lib-core`'s conventions:
  migrated to `src/odc_core` layout, added `__version__`, added a full
  `pytest` suite under `tests/` (mocking pyodbc/requests/msal/Playwright),
  added `CHANGELOG.md` and `RELEASING.md`.
- 2026-07-30: v0.4.0 - code-level parity pass against
  `.cursor/team-instructions.mdc`: added `from __future__ import annotations`
  to every module, replaced two silent `except Exception: pass` blocks in
  `browser_helpers`, and completed the type hints. Fixed two defects found in
  the ported code - `file_save_as` double-escaped apostrophes into the
  database, and `graph_client._parse_otp_from_body()` returned raw body text
  as if it were an OTP when no digit group matched. Added
  `lib-odc-core-spec.md` and this `## Migrations` section.
- 2026-07-30: repo pushed to `github.com/Inspired-Automation/lib-odc-core`
  (note: the org name is hyphenated, same as `Inspired-Automation/lib-core`;
  the un-hyphenated `InspiredAutomation` form used briefly in earlier docs
  does not exist and made the documented `pip install` URLs 404).

## Outstanding TODOs
- v0.14.0 released 2026-11-11 and pinned in every supplier bot. Only
  automation-odc-pozitive-energy is wired up so far. Every other bot needs the
  two tables keys in its `config.yaml` and `config.template.yaml`
  (`report_login_failure`, `report_login_success`; the `dev` block only for
  now, because the procedures are not on live `Titan_INSE`) and a
  `login_failure.report_login_success(config, job_id=..., process_id=...)`
  call right after a successful login (single-credential jobs). Until a bot
  calls it, the toolkit infers a passed test from the test job's results.
  Bots can also pass `process_id=` to `handle_login_failure()`. Not yet
  checked against the real procedures: the OUTPUT-parameter batch through
  the legacy "SQL Server" ODBC driver, and that the bot runners' accounts
  can execute both procedures.
- v0.13.8 released 2026-10-20. Apply automation-odc-electric-ireland
  migration 003 to live `Titan_INSE` before adding the `grab_all_cycle`/
  `grab_all_progress` keys to a live runner's `config.yaml`. Confirm the bot runners' service accounts can SELECT
  `Titan_INSE.dbo.TOOLKIT_PORTAL_SCRAPE_ASSIST_RUN` and `TOOLKIT_USER`
  (only checked with a developer account). Without it the completion email
  logs "could not send the completion email" and nobody is told.
- v0.13.7 released 2026-10-19. Mail.Send as
  `noreply_automation@inspiredenergy.co.uk` confirmed the same day (test
  sends accepted by Graph). Still to confirm: the bot runners can write to
  `ODC\LIVE\LOGIN_FAILURE_NOTICES`. If they cannot read it, the client is
  not emailed and the team gets "login-failure email to the client failed";
  if they can read but not write it, the client is re-emailed every run.
- Release v0.13.3 (done 2026-10-15). `sql/11` is already on both DEV and
  live `Titan_INSE` (confirmed 2026-10-15), so live bots can pin it once
  released.
- Release v0.13.2 (done 2026-10-13), then pin it in automation-odc-sse-airtricity and
  automation-odc-electric-ireland and set `sftp.atomic_rename: false` in
  their `config.template.yaml` (and each machine's local `config.yaml`),
  unless systems-link would rather keep `.part` and change their trigger.
  Also check systems-link for duplicate `.part` files left by earlier runs:
  if their process moved a `.part` before our size check or rename, that
  upload logged as failed, got no sidecar, and was re-sent by the next sweep.
- Requeue the 80 `ODC_job_details_pdfauto` rows left `Upload Failed` by the
  `prod`/`LIVE` folder mismatch (ids 3180, 3950-4028). Their files were copied
  to the queued `LIVE\PDFAuto` paths on 2026-10-05. The rows need the
  pending-upload status Node-RED watches for (`Pending` or `Upload Pending` per
  `spODC_job_details_pdfauto_UpdateStatus`; not yet confirmed).
  `{base}\prod\PDFAuto` still holds 1,223 historical copies and can be cleared
  once those uploads are confirmed.
- **Done (2026-10-01)**: `v0.9.0` is pinned in all 17 supplier bots (every
  `automation-odc-*` repo except `mi-report`, `accounts-and-jobs-refresh`
  and `pdf-auto`, which were left on their own pins). Before committing,
  every repo's `src/` was compiled and its `odc_core` references were
  checked against the installed 0.9.0 wheel: none use the removed 0.8.x
  human-wait/VNC APIs. energia and sse-airtricity committed their grab-all
  work in the same commit.
- Fix `file_save_as.save()`'s VOID update against `ODC_scrape_data`, which
  has no `status` column (see Known Gotchas). Either add the column
  (Titan-owned DDL) or drop the update for that table.
- Cut a `v0.8.12` release with the built wheel attached, following
  `RELEASING.md`. `automation-odc-energia` (the only current
  `human_in_loop=1` consumer) needs to pin `v0.8.12` and update
  `main.py`/`energia_supplier.py` to call
  `human_in_loop.request_assist(job_id, reason, job_dir)` before the
  browser launches (in place of the old `prepare_vnc_session()` call) and
  to pass `job_dir` (`ctx.job_file.parent`) to the new
  `wait_for_human_login()` signature - tracked in that repo's own
  CLAUDE.md, not here.
- Confirm the items in automation-odc-energia's
  `docs/lib-odc-core-requirements.md` that only Control Room/inse-toolkit's
  owners can verify, not lib-odc-core: item 3's exact `assist_phase`
  string vocabulary/casing and whether `assist_url` is unconditionally
  usable as an `<iframe src>` with no extra credential on every host; item
  4's crash-path teardown guarantee (does the node agent detect a dead bot
  process independently, or is `release_assist()`'s `try`/`finally` the
  only guarantee that exists); item 5's actual noVNC port; and item 6's
  exact `assist.request`/`assist.release` file protocol (this release
  shipped with the requirements doc's own best-effort defaults - see the
  0.8.12 Change Log entry and the two new Known Gotchas entries). None of
  these block `v0.8.12`'s own release, but production reliance on the
  assist flow should not proceed until they're confirmed.
- **Resolved (2026-09-14)**: the four now-unused `ODC_jobs` columns
  (`human_wait_status`/`human_wait_deadline`/`rdp_host`/`rdp_sessionID`)
  were dropped via `ALTER TABLE ... DROP COLUMN` on both `Titan_INSE_DEV`
  and the live `Titan_INSE`, confirmed via `INFORMATION_SCHEMA.COLUMNS`
  immediately after - see the Databases section and the 0.8.12 Change Log
  entry.
- Cut a `v0.8.9` release with the built wheel attached, following
  `RELEASING.md`. `automation-odc-energia` (the only current
  `human_in_loop=1` consumer) needs to pin `v0.8.9` and update its own
  `main.py`/`energia_supplier.py` call sites to pass `session_id` (via the
  new `human_in_loop.get_current_session_id()`) before the VNC join URL the
  toolkit builds actually has a session to target - tracked in that repo's
  own CLAUDE.md, not here.
- Confirm the root cause behind `human_wait_status` reading `NULL` for job
  145 (`Titan_INSE_DEV`, client `BoxFIsh`, supplier `Energia`) during live
  testing of v0.8.1 - `process_id` was set (987654) but every
  `human_wait_*`/`rdp_*` column was `NULL`. Inferred, not yet confirmed
  against `automation-odc-energia`'s actual run logs: `main.py` still calls
  the pre-0.8.1 4-arg `jobstodo.set_human_wait(job_id, timeout_s, tables,
  dsn)`, which raises `TypeError` against the installed 0.8.1 (7-arg)
  signature - caught, logged, and swallowed by `main.py`'s existing broad
  `except Exception`, so the signal silently never gets written. If
  confirmed, resolved the same way as the migration item below.
- ~~Migrate `automation-odc-energia` Phase 3 to the new `human_in_loop`
  module~~ - **done**: confirmed during 0.8.3 troubleshooting that both
  `main.py` (calls the new `set_human_wait()` signature via
  `supplier.wait_for_human_login()`) and `energia_supplier.py` (its
  `wait_for_human_login()` now delegates to
  `odc_core.human_in_loop.wait_for_human_login()`, passing
  `_post_login_reached` as `is_logged_in`) have already been updated, and
  `config.template.yaml` already has `tables.suppliers` for both `dev` and
  `live`. This also means the earlier "job 145 blank `human_wait_status`"
  hypothesis (old 4-arg `set_human_wait()` signature) predates this
  migration and needs retesting against v0.8.3, not assumed still valid.
- **Templates resolved (2026-10-01)**: every supplier bot's committed
  `config/config.template.yaml` now has `tables.suppliers` for `dev` and
  `live`. In 13 repos it had sat uncommitted since the 0.8.1 rollout and was
  checked in with the v0.9.0 pin. Still open: each machine's local,
  git-ignored `config/config.yaml` needs the key added by hand, or
  `jobstodo.get_job_details()` raises `KeyError: 'suppliers'`.
- **Resolved by v0.8.8** (was: retroactively confirm the plaintext storage
  of `rdp_username`/`rdp_password` on `ODC_jobs` is acceptable to whoever
  owns Titan security/compliance) - moot now that both columns were dropped
  from `ODC_jobs` entirely (2026-09-10, on both `Titan_INSE_DEV` and the
  live `Titan_INSE`); nothing left to confirm. `rdp_host` alone remains and
  is just a hostname, not a credential.
- **Resolved by v0.8.8**: `rdp_username`/`rdp_password` were dropped from
  `ODC_jobs` via `ALTER TABLE ... DROP COLUMN`, run directly against both
  `Titan_INSE_DEV` and the live `Titan_INSE` and confirmed via
  `INFORMATION_SCHEMA.COLUMNS` immediately after - see the Change Log entry.
  `rdp_host` itself was not renamed (no functional benefit, would need its
  own separate DDL coordination) - see spec §4.2's naming note if that's
  ever revisited.
- Cut a `v0.8.8` release with the built wheel attached, following
  `RELEASING.md`. `automation-odc-energia` (the only current
  `human_in_loop=1` consumer) needs to pin `v0.8.8` and update its own
  `main.py`/`energia_supplier.py` call sites before either side of the
  RDP-to-VNC revert actually works end-to-end - tracked in that repo's own
  CLAUDE.md, not here.
- Cut a `v0.8.3` release with the built wheel attached, following
  `RELEASING.md` - supersedes both `v0.8.1` (premature-takeover bug) and
  `v0.8.2` (window-global confirm-button bug under patchright's isolated
  worlds), neither of which can be edited or deleted per the Hard Rules, so
  anyone who already pulled either needs to move to `v0.8.3` directly.
- Re-verify job 145 (or a fresh test run) against v0.8.3 end-to-end, now
  that `automation-odc-energia` is fully migrated: confirm
  `human_wait_status` actually reaches `PENDING_HUMAN` when the wait
  starts, and that a genuine button click now ends the wait (the DOM-attribute
  fix) instead of hanging until timeout.
- `automation-odc-energia`'s own
  `docs/energia-human-assisted-login-control-room-contract.md` still
  documents the pre-0.8.1 two-state (`WAITING_FOR_HUMAN`/`NULL`) lifecycle
  and the old `set_human_wait(job_id, timeout_s, tables, dsn)` signature -
  needs a rewrite to match the current `PENDING_HUMAN`/`COMPLETE` lifecycle
  and 0.8.8's signature. Its noVNC/VNC framing, on the other hand, no
  longer needs correcting - v0.8.8 reverted the mechanism back to VNC, so
  that part of the doc turned out to already be right; it was the RDP-era
  code that had drifted from it, not the other way around.
- Cut a `v0.7.0` release with the built wheel attached, following
  `RELEASING.md`. Any supplier project whose jobs can carry
  `client_name == "inspired plc"` rows (at least `automation-odc-wave` and
  `automation-odc-british-gas` call `file_allocation.allocate()` today) needs
  to pin `v0.7.0` and add a `sugar:` block to its own `config.yaml`, and pass
  the new `sug_internal_id` value (now returned by `jobstodo.get_job_details()`)
  through to `allocate()`, before the SugarCRM-based folder naming actually
  takes effect for them - until then they keep the old `customer_name`
  fallback behaviour.
- Cut a `v0.6.0` release with the built wheel attached, following
  `RELEASING.md`. Only `automation-odc-edf-energy` needs to pin `v0.6.0`
  (it is the only consumer of the two new statuses so far); every other
  supplier stays on `v0.5.0`.
- Verify `spODC_job_details_UpdateStatus` (Titan-owned, outside this repo)
  does not itself reject `REQUIRES RETRY`/`MISSING PARENT` as unrecognised
  status text before the EDF Energy bot relies on it in production.
- Decide whether `REQUIRES RETRY`/`MISSING PARENT` need an actual retry
  mechanism (a scheduled reset back to `pending`, or running affected jobs
  as multi-credential) now that a real consumer (EDF Energy) exists, per
  the Known Gotchas entry above.
- Remove the unused `folder_location` parameter from `file_save_as.save()`
  at the next MAJOR version.
