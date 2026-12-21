# `lib-odc-core` - ODC Shared Infrastructure Library Specification

The canonical functional and technical specification for `lib-odc-core`. When the
public API, the config schema, or a database contract changes, this document is
updated in the same commit (see `RELEASING.md`). `README.md` and `CLAUDE.md`
summarise this document; where they disagree, this document is correct.

---

## 1. Repo and Package Identity

| Item | Value |
|------|-------|
| Repository | `https://github.com/Inspired-Automation/lib-odc-core` |
| Distribution name | `odc-core` |
| Import name | `odc_core` |
| Layout | src-layout (`src/odc_core/`) |
| Python | 3.14 or later |
| Runtime deps | `pyodbc>=5.3`, `msal>=1.31`, `requests>=2.32` |
| Distribution | Wheel attached to a GitHub Release. Not published to PyPI. |

Consuming supplier projects pin an exact release in their own `requirements.txt`:

```
odc-core @ https://github.com/Inspired-Automation/lib-odc-core/releases/download/vX.Y.Z/odc_core-X.Y.Z-py3-none-any.whl
```

This library declares dependency *floors* rather than exact pins so it does not
fight the supplier project's own resolution. Exact pinning is the consumer's job.

---

## 2. Configuration Architecture

This package reads no configuration file of its own. Every function receives
`config`, `tables`, and/or `dsn` explicitly; the calling supplier project owns
config loading. There is no `automation_core.setup()` equivalent here and no
module-level config state.

### 2.1 Expected config shape

```yaml
database:
  dsn: Jupiter

tables:
  dev:
    jobs: ODC_jobs
    job_details: ODC_job_details
    scrape_data: ODC_scrape_data
    scrape_accounts: ODC_scrape_accounts
    suppliers: ODC_suppliers
    web_scrape_data: jupiter.aa_dev.web_scrape_data
    multi_credential: ODC_multi_credentials
    credential: ODC_credentials
    db_name: Titan_INSE_DEV
    # 0.14.0, optional: the inse-toolkit login-failure procedures (§3.7a).
    # Missing or blank = not configured, no database call. DEV only so far.
    report_login_failure: Titan_INSE_DEV.dbo.spODC_ReportLoginFailure
    report_login_success: Titan_INSE_DEV.dbo.spODC_ReportLoginSuccess
  live:
    # same keys, pointing at Titan_INSE and jupiter.aa.web_scrape_data
    # (not report_login_failure / report_login_success yet: the procedures
    # are not on Titan_INSE)

graph:
  client_id:
  client_secret:
  tenant_id:
  sender_address:

sugar:
  dsn: Sugar Corp

delays:
  keystroke_min_ms: 50
  keystroke_max_ms: 150
  action_min_s: 1.0
  action_max_s: 3.0

file_allocation:
  doc_types: [LETTER, INVOICE, LEGAL, DEBT, PAYREM]
  statuses:  [ARCHIVE, HOLDING, NEW]
  utilities: [ELEC, WATER, GAS, OTHER]

sftp:                       # 0.10.0, sftp_upload callers only
  protocol: ftps            # 0.13.0: ftps (default) or sftp
  host:
  port: 21                  # blank = 21 for ftps, 22 for sftp
  username:                 # config.yaml / Runtime config only
  password:                 # config.yaml / Runtime config only
  remote_dir: ""
  atomic_rename: true       # 0.13.2: false = no .part + rename
  host_key:                 # sftp only; optional; blank = trust on first use
  known_hosts_file: config/sftp_known_hosts   # sftp only
  accept_any_host_key: false  # 0.13.5, sftp only: true = no host key check
  clients: []
  timeout_s: 60

pdf_auto:
  base_path: \\inspiredenergysolutions.local\DFS\Public\!IES\BPI\Automation Team\Automated Processes\ODC

env: dev
```

### 2.2 Which keys each module needs

| Module | Requires |
|--------|----------|
| `jobstodo`, `file_save_as`, `duplicate_check`, `updatejobdetails` | `tables`, `dsn` (passed directly, not the whole config) |
| `db` | `dsn` only (passed directly) |
| `file_allocation` | `config["file_allocation"]`; for Inspired PLC also `config["sugar"]["dsn"]` and a `sug_internal_id` argument |
| `sugar_client` | `dsn` only (passed directly) |
| `graph_client` | `config["graph"]` |
| `browser_helpers` | `config["delays"]`, plus `_logs_dir`/`_process_id`/`_supplier_name` for screenshots |
| `human_in_loop` | no `tables`/`dsn` (0.8.12 - it no longer touches `ODC_jobs`); `job_dir` (a `Path`, passed directly - the bot's own per-run job directory, e.g. `ctx.job_file.parent`); `config` only for `browser_helpers.take_error_screenshot()` on timeout - same keys as `browser_helpers` above |
| `pdf_auto_copy` | `config["env"]` (`prod`/`live`/`dev`), `config["pdf_auto"]["base_path"]` |
| `validate_username` | nothing |
| `grab_all` | `tables["jobs"]`, `tables["grab_all_data"]`, `dsn`; `allocate()` needs the same config as `file_allocation` |
| `grab_all_progress` | `tables["grab_all_cycle"]`, `tables["grab_all_progress"]`, `dsn` |
| `sftp_upload` | `config["sftp"]`; `pending_files()` also `tables["jobs"]`, `tables["job_details"]`, `tables["scrape_data"]`, optional `tables["grab_all_data"]`, `dsn` |
| `login_failure` | `config["env"]`, optional `config["login_failure_notification"]`, `config["graph"]`, `config["pdf_auto"]["base_path"]`. Toolkit reporting (0.14.0): optional `tables["report_login_failure"]` / `tables["report_login_success"]` and `dsn`, read from the whole config (`config["tables"]["live"]` when `config["env"]` is `prod`/`live`, else `["dev"]`; `config["database"]["dsn"]`) unless passed as `tables=` / `dsn=` |

`login_failure` is the one module that reads `tables` and `dsn` out of the
whole `config` rather than taking them as arguments, because
`handle_login_failure(errors, config, ...)` is already called by every bot
with `config` only. Both new tables keys are optional and never raise when
absent (unlike `tables["suppliers"]` below).

Graph credentials are never hardcoded in this package. A caller that omits
`tenant_id`, `client_id`, or `client_secret` gets a `ValueError`.

**Breaking for every existing caller of `jobstodo.get_job_details()`** (added
0.8.1, not just the human-wait/RDP suppliers): `tables` now requires a
`suppliers` key (`ODC_suppliers`) alongside the existing ones - `get_job_details()`
now left-joins it for the new `human_in_loop` column (§3.2/§4.3). Every
supplier project's `config.yaml`, not only `automation-odc-energia`'s, needs
this key added before it can take this version - see CLAUDE.md Outstanding
TODOs.

---

## 3. Public API

### 3.1 Shape of the API

`odc_core/__init__.py` re-exports the twelve **modules**, not their individual
functions:

```python
from odc_core import jobstodo, file_allocation, file_save_as
rows = jobstodo.get_job_details(process_id, job_id, tables, dsn)
```

This is a deliberate divergence from `automation_core`, which flattens its
seven public callables into the package namespace. Flattening roughly forty
functions across nine modules here would collide on the short verbs this API
uses (`save`, `copy`, `update`, `allocate`, `validate`) and read far worse than
the module-qualified form. Callers should not import private helpers (leading
underscore); everything else in a module is public.

### 3.2 `jobstodo` - job claiming and retrieval

```python
MULTI_CREDENTIAL_SENTINEL = "multi_credential"

is_job_claimed(job_id: str, tables: dict, dsn: str) -> bool
get_client_location(job_id: str, tables: dict, dsn: str) -> str | None
is_multi_credential_job(username: str | None, password: str | None) -> bool
get_job_details(process_id: str, job_id: str, tables: dict, dsn: str) -> list[dict]
get_multi_credentials(client_id: str, supplier_id: str, tables: dict, dsn: str) -> list[dict]
revert_to_pending(job_detail_id: str, tables: dict, dsn: str) -> None
clear_job_claim(job_id: str, tables: dict, dsn: str) -> None
```

`set_human_wait()`/`set_human_wait_complete()`/`clear_human_wait()` (added
0.8.0-0.8.1, the job-level human-assisted-login signal on `ODC_jobs`) were
**removed entirely in 0.8.12**, not deprecated - inse-toolkit switched fully
to polling Control Room's own job record, fed by a file-based
`assist.request`/`assist.release` protocol instead (§3.2a, §4.2). The four
`ODC_jobs` columns they wrote (`human_wait_status`, `human_wait_deadline`,
`rdp_host`, `rdp_sessionID`) were dropped via DDL the same day - see §4.2.

`get_job_details()` stamps `ODC_jobs.process_id` **before** reading
`ODC_job_details`, so two concurrent runs of the same job cannot both claim it.
It then branches on the job's own credentials:

- Single-credential job: returns only rows with `status = 'pending'`.
- Multi-credential job (`username` and `password` both equal
  `multi_credential`, case-insensitive): returns every row whose trimmed,
  uppercased status is not one of `DOWNLOADED`, `FOUND`, `FAILED`,
  `NOT REQUIRED`, `PARTIALLY DOWNLOADED`, `NOT FOUND`.

Returns `[]` when the job row does not exist. Each returned dict carries the
joined `ODC_jobs` and `ODC_job_details` columns keyed by column name, plus
`sug_internal_id` from an inner join to `ODC_scrape_accounts` on
`scrape_accounts_id` (added 0.7.0, for every client, not just Inspired PLC).
A `job_details` row with no matching `scrape_accounts` row is excluded from
the result.

### 3.2a `human_in_loop` - the generalised human-assisted-login mechanism

```python
request_assist(job_id: str, reason: str, job_dir: Path | str) -> None
release_assist(job_id: str, job_dir: Path | str) -> None

wait_for_human_login(
    page: Any,
    is_logged_in: Callable[[Any], bool],
    job_id: str,
    job_dir: Path | str,
    timeout_s: int,
    config: dict,
    started_message: str = DEFAULT_STARTED_MESSAGE,
) -> bool
```

**0.8.12 re-architected this mechanism entirely**, per
`automation-odc-energia`'s `docs/lib-odc-core-requirements.md`. Control
Room now has its own native "assist" feature (a node agent resident on
each automation host) that provisions and tears down a human-assisted VNC
session on its own - this library's job is only to trigger it and to
signal when it's no longer needed, via a small file-based protocol (§4.2),
not to provision anything itself. Everything below describes the current
design; see CLAUDE.md's Change Log and Known Gotchas for the superseded
`ODC_jobs`-signal/tvnserver-launching design this replaced (removed
entirely, not deprecated - `get_current_hostname()`, `get_current_session_id()`,
`start_vnc_server()`, and `prepare_vnc_session()` no longer exist).

The old single `wait_for_human_login()` call used to both signal "need a
human" and block polling for login completion - which made it impossible
to trigger the signal early (before `page.goto()` navigates anywhere)
without also blocking on a not-yet-navigated page. It is now two calls:

- **`request_assist(job_id, reason, job_dir)`** - non-blocking. Writes
  `assist.request` (`{"reason": reason}`, via a temp-file-then-rename - see
  §4.2) into `job_dir`, signalling Control Room's node agent to provision a
  human-assisted VNC session. Safe, and intended, to call **before**
  `page.goto()` - the node agent's own provisioning (an unknown, possibly
  non-trivial delay) then overlaps with the browser's own navigation and
  cookie-banner handling instead of happening strictly after it. Failures
  (job_dir doesn't exist, permissions, disk full) are logged and swallowed,
  never raised - the browser-side flow still proceeds either way, just
  without an assist session for a human to join.
- **`wait_for_human_login(...)`** - unchanged otherwise from the previous
  design (banner, confirm button, poll loop - see below), but no longer
  triggers assist itself; that already happened via `request_assist()`.
  Calls `release_assist(job_id, job_dir)` in its own `finally` on every
  exit path instead of writing to `ODC_jobs`.

`job_dir` (both functions) is the bot's own per-run job directory - the
same one Control Room's own agent already told the bot about at launch
(e.g. `ctx.job_file.parent`, where `ctx = automation_core.setup(...)`
resolved it from `--job-file`/`CR_JOB_FILE`; the same directory `lib-core`
already writes a `cr_errors.json` sidecar into). This library does not
resolve or guess this path itself - Control Room decides it per run and
could put it anywhere, so the caller supplies it explicitly, the same
philosophy as `dsn`/`tables` being caller-supplied everywhere else in this
package.

`started_message` (0.8.4, trailing/defaulted - existing positional call
sites are unaffected) is the banner text shown while waiting, default
`DEFAULT_STARTED_MESSAGE` ("Automation started - please log in, then click
'I'm logged in' (bottom right)"), generic across every human_in_loop
supplier. A caller with a more specific instruction for the human - e.g.
Energia's "Please resolve the reCAPTCHA challenge, then click 'I'm logged
in'" - passes its own text rather than this library guessing at
portal-specific wording. Only the *started* banner is overridable this way;
the "taking over" and "no response" banners stay fixed, generic text, since
neither references anything portal-specific.

Added 0.8.1, generalised out of `automation-odc-energia`'s Phase 3 (see
`docs/energia-human-assisted-login-control-room-contract.md` in that repo).
For any job flagged by `ODC_jobs.human_in_loop`, falling back to
`ODC_suppliers.human_in_loop` when that is NULL (0.13.3; surfaced as the
`human_in_loop` column on every row `jobstodo.get_job_details()` returns -
§3.2), `request_assist()`/`wait_for_human_login()` are the two calls a
supplier project needs instead of hand-rolling the file protocol and the
banner/button/poll loop itself.

`page` is assumed to already be sitting on (or navigating to) the login page
- `wait_for_human_login()` does not navigate there itself, since portal
navigation and cookie-banner dismissal (see
`browser_helpers.dismiss_cookie_banner()`) are each supplier's own concern.
`is_logged_in(page) -> bool` is the one genuinely supplier-specific piece
this function cannot provide: a check for whatever marks a successful
login on that particular portal (a URL change, a dashboard element, etc.).
**It does not end the wait on its own** (0.8.2 - see below); it is called
every poll tick and must be defensive regardless - an exception it raises
propagates out of `wait_for_human_login()` itself (ending the wait early,
though `release_assist()` in the `finally` still runs).

What `wait_for_human_login()` does, end to end:

1. Injects a fixed "I'm logged in - continue automation" button (a DOM
   attribute - `element.dataset.confirmed` - read back via `page.evaluate()`
   each tick; not `page.expose_function()`, and not a `window.*` global -
   see the module's own comments above `_LOGIN_CONFIRM_BUTTON_JS` for why:
   0.8.3 found a `window.*` global unreliable under `automation-odc-energia`'s
   use of `patchright`, a stealth-patched Playwright fork whose isolated-JS-world
   script injection shares the DOM but not `window`) and an on-page banner,
   then polls every 1.5s (`human_in_loop.POLL_INTERVAL_S`) until the button is
   clicked - the sole trigger for success (0.8.2 - see below), logging a
   heartbeat every 20s (`HEARTBEAT_INTERVAL_S`) so a stalled wait is visible
   in the log. `is_logged_in(page)` is called every tick too and included in
   the heartbeat log, but purely as a diagnostic: a URL/DOM-based marker can
   read true on an intermediate page mid-login (a reCAPTCHA redirect, for
   instance), so treating it as an equal, independent trigger risked the bot
   taking over while the human was still mid-task - found in live testing
   against `automation-odc-energia`, fixed in 0.8.2. The explicit button
   click has no such ambiguity.
2. On success: shows a "taking over" banner, clears the confirm button,
   then sleeps 5s (`TAKEOVER_PAUSE_S`) before returning `True`, giving the
   human a moment to read the banner and stop interacting while the assist
   session is still live - `release_assist()` (step 4 below) only runs
   after this sleep, so the VNC session isn't torn out from under a human
   still reading the banner.
3. On timeout (no success within `timeout_s`): shows a "no response"
   banner, logs, and takes an error screenshot via
   `browser_helpers.take_error_screenshot()`, then returns `False`.
4. `release_assist(job_id, job_dir)` runs in a `finally`, regardless of
   which path above was taken - including an exception propagating from
   `is_logged_in()`/the poll loop. This is the equivalent guarantee the
   previous design got from a `finally` around `jobstodo.clear_human_wait()`
   - but note the limit that guarantee always had and still has: it only
   covers this process exiting through its own Python call stack. A hard
   kill (crash, `SIGKILL`, power loss) before that line runs writes
   nothing - closing that gap needs Control Room's node agent to
   independently detect a dead bot process, which is outside this
   library's own reach and, as of 0.8.12, unconfirmed either way (see
   `docs/lib-odc-core-requirements.md` item 4 and CLAUDE.md Known
   Gotchas).

### 3.3 `duplicate_check` - pre-download guard

```python
is_duplicate(account_reference: str, supplier: str, client_name: str,
             unique_file_ref: str, tables: dict, dsn: str) -> bool
```

**Call this before downloading a document, not after.** Callers skip the
download entirely when it returns `True`.

- Standard clients: counts matching rows across `jobs -> job_details -> scrape_data`.
- `client_name` of `"inspired plc"` or `"ignite"` (case-insensitive; the
  query binds the caller's `client_name` against `scrape_accounts.client_name`): counts against a
  `UNION ALL` of `scrape_data`-derived rows (joined through `scrape_accounts`,
  `zip_address IS NULL`) and the older `web_scrape_data` pipeline, because
  either table can independently already hold the record.

### 3.4 `file_allocation` - target path convention

```python
allocate(client_name, customer_name, account_reference, supplier,
         client_location, utility, meter_number, doc_type,
         bill_date_corrected, file_extension, invoice_number,
         config: dict, sug_internal_id: str | None = None) -> dict
```

Returns `{"folder_location": str, "complete_filename": str, "client_filepath": str}`
where `complete_filename` excludes the extension. Creates the directory tree as
a side effect.

Ignite (0.11.0) takes the Inspired PLC column. It has no `sug_internal_id`, so
its company folder is `customer_name`.

Routing is delegated to `file_allocation_core.routing.destination_folder`
(lib-file-allocation, 0.12.0). On a production run (`config["env"] == "prod"`)
with a `sug_internal_id`, `company_name` below is replaced by the folder
`Titan_INSE.dbo.XDRIVE_CUSTOMER_MASTER` holds for that Sugar account, renamed
first when Sugar's name has changed (`file_allocation_core.customer_folders`).
Folder names are made safe for Windows (`safe_folder_name`).

| | Inspired PLC, Ignite | Every other client |
|---|---|---|
| Folder | `{client_location}/{company_name}/{INVOICE\|LETTER}/NEW/{utility}` | `{client_location}/{YYYY-MM}` |
| Filename | `{supplier}_{account_reference}_{utility}_{invoice_number}_{YYYYMMDD}` | `{supplier}_{account_reference}_{meter_number}_{utility}_{invoice_number}_{YYYYMMDD}`, or without `_{meter_number}` when `include_meter=False` (0.13.4, used by `grab_all.allocate()`) |
| Extra | Builds the full doc_type/status/utility tree when the destination is missing (no `sugar_id.txt` from 0.12.0) | Creates the month folder only |

`doc_type == "O"` maps to `LETTER`; anything else maps to `INVOICE`. Utility is
normalised to `Elec` or `Gas` by substring match, otherwise passed through.

`company_name` (added 0.7.0) is resolved by calling
`sugar_client.get_company_name(sug_internal_id, config["sugar"]["dsn"])` and
falls back to the raw `customer_name` when `sug_internal_id` is `None`,
`config["sugar"]["dsn"]` is absent, or the SugarCRM lookup finds no active
account. This replaced keying the folder on `customer_name` directly, which
let two job rows for the same company land in different folders if their
free-text `customer_name` differed.

### 3.4b `grab_all` - "grab all" jobs (0.9.0)

A grab-all job (`ODC_jobs.grab_all = 1`) does not loop `ODC_job_details`: the
supplier walks every account the portal lists and downloads every bill dated
on or after `ODC_jobs.grab_all_start_date` (NULL = no limit) that is not
already in `ODC_grab_all_data`. Account reference, meter, utility and
customer name all come from the portal.

```python
get_job(job_id, tables, dsn) -> dict | None
is_grab_all_job(job: dict | None) -> bool
claim_job(job_id, process_id, tables, dsn) -> None
is_duplicate(account_reference, supplier, client_name, unique_file_ref,
             tables, dsn) -> bool
allocate(*, client_name, customer_name, account_reference, supplier,
         client_location, utility, doc_type,
         bill_date_corrected, file_extension, invoice_number,
         config, meter_number="", sug_internal_id=None) -> dict
save(*, staging_path, target_path, job_id, account_reference,
     unique_file_ref, bill_date, bill_date_corrected, original_filename,
     complete_filename, file_extension, client_filepath, customer_name,
     doc_type, download_location, process_id, tables, dsn) -> bool
```

- `get_job()` returns the job row with the same job-level keys as
  `jobstodo.get_job_details()` rows, plus `id`, `grab_all`,
  `grab_all_start_date`. It does not claim; `claim_job()` runs the same
  `process_id` stamp `get_job_details()` does.
- `is_duplicate()` has the same argument order as
  `duplicate_check.is_duplicate()`, but checks `ODC_grab_all_data` joined to
  `ODC_jobs` on `job_id` (for supplier/client). It never consults
  `ODC_scrape_data`, and is not keyed on job_id, so recreating a job does not
  re-download.
- `allocate()` (0.13.4) names a grab-all bill by the portal's account and
  invoice number with no meter:
  `{supplier}_{account_reference}_{utility}_{invoice_number}_{YYYYMMDD}`.
  It calls `file_allocation.allocate(..., include_meter=False)`, so the
  folder is the account-search one. `meter_number` is optional and ignored.
  A blank `utility` becomes `UNKNOWN`. Before 0.13.4 the meter was in the
  name, with `UNKNOWN` for a blank one.
- `save()` behaves like `file_save_as.save()` (move, insert, VOID if under
  1 KB) but inserts `ODC_grab_all_data`'s own column set, which has no
  `job_details_id`/`account_type`/`zip_address`. The insert uses
  `OUTPUT INSERTED.id`, and the VOID update targets that id. Keyword-only.

#### Completion email to the toolkit user (0.13.8)

```python
notify_requester(config, *, job, job_id, process_id, tables, dsn) -> bool
find_requester(process_id, config, dsn) -> tuple[str, str] | None   # (email, display_name)
count_saved(job_id, process_id, tables, dsn) -> tuple[int, int]     # (bills, accounts)
build_completion_email(*, job, job_id, bills, accounts, recipient_name="") -> tuple[str, str]
```

- A supplier calls `notify_requester()` once a grab-all run has finished end
  to end with no errors (`not errors.has_errors()`, after the SFTP summary).
- The recipient is the inse-toolkit user whose run row has
  `control_room_job_id = process_id`
  (`Titan_INSE.dbo.TOOLKIT_PORTAL_SCRAPE_ASSIST_RUN` joined to
  `TOOLKIT_USER.email`, the toolkit's own tables, on `Titan_INSE` for DEV and
  LIVE runs alike). A scheduled run has no row: nothing is sent.
- The bill and account counts are this run's `ODC_grab_all_data` rows
  (`job_id` and `process_id`, VOID excluded).
- Config, all optional:
  ```yaml
  grab_all_notification:
    enabled: true            # false: never send
    sender_address: noreply_automation@inspiredenergy.co.uk
    toolkit_runs_table: Titan_INSE.dbo.TOOLKIT_PORTAL_SCRAPE_ASSIST_RUN
    toolkit_users_table: Titan_INSE.dbo.TOOLKIT_USER
  ```
- Never raises. A failed lookup or send is logged at ERROR and returns
  False; it is not added to the team alert, because the run succeeded.

### 3.4c `grab_all_progress` - resuming a grab-all job (0.13.8)

```python
open_cycle(supplier, client_name, login_username, job_id, tables, dsn) -> Cycle
Cycle.is_done(company_name, account_reference="") -> bool
Cycle.status_of(company_name, account_reference="") -> str | None
record(cycle, company_name, account_reference, status, *, bills_saved=0, job_id, process_id, tables, dsn) -> None
close_cycle(cycle, job_id, tables, dsn) -> None
```

- A cycle is one full pass over every company and account a login can see.
  Its key is supplier + client + login (`ODC_jobs.username`), not job id:
  a new job row is created each day for the same login.
- `open_cycle()` returns the open cycle (`completed_at_utc IS NULL`) for the
  key, or inserts one, under `UPDLOCK, HOLDLOCK`; a filtered unique index
  allows only one open cycle per key. It loads every recorded result.
- Statuses: `DONE`, `FAILED`, `NO_ACCOUNTS`, `NOT_AUTHORISED`. `is_done()`
  is True for all but `FAILED`, which is always retried.
- `record()` is update-then-insert on (cycle, company, account), so a later
  result replaces an earlier one. Company-level rows have
  `account_reference = ""`. Names are stored with whitespace collapsed and
  compared case-insensitively.
- `close_cycle()` sets `completed_at_utc` once a run reaches the end of the
  list. The caller decides when: Electric Ireland retries the cycle's
  `FAILED` rows once first, then closes it regardless.
- Tables `tables["grab_all_cycle"]` and `tables["grab_all_progress"]`, DDL in
  automation-odc-electric-ireland `migrations/001`-`003`.
- Progress is bookkeeping: a caller should log a failure here and carry on
  downloading without resume rather than stop the run.
- 0.13.9, re-running a failed job:

  ```python
  heartbeat(cycle, process_id, tables, dsn) -> bool            # never raises
  claim_heartbeat(supplier, client_name, login_username, tables, dsn) -> CycleHeartbeat | None
  CycleHeartbeat(cycle_id: int, process_id: str | None, age_s: int | None)
  grab_all.claimed_by(job_id, tables, dsn) -> str | None
  grab_all.release_claim(job_id, process_id, tables, dsn) -> bool
  ```

  - `open_cycle(..., process_id=...)` and `record()` also write the heartbeat
    (`ODC_grab_all_cycle.process_id`, `heartbeat_at_utc`). If the columns are
    missing, the first failure is logged and the cycle stops trying.
  - `claim_heartbeat()` reads the open cycle only, with no lock; `None`
    means no cycle is open (the last one closed). The age is computed by the
    database.
  - `release_claim()` clears `ODC_jobs.process_id` only where it still equals
    the caller's, so a run never releases a job another run has taken over.

### 3.4a `sugar_client` - SugarCRM account lookup

```python
get_company_name(sug_internal_id: str, dsn: str) -> str | None
```

Looks up `accounts.NAME` in SugarCRM (`DSN=Sugar Corp`, MySQL, not
Titan/Jupiter) for the given internal id, filtered to `deleted = 0`. Returns
`None` when no matching active account exists. Takes `dsn` directly rather
than a `tables` dict: `accounts` is SugarCRM's own fixed schema table, not an
ODC-owned table.

### 3.5 `file_save_as` - move and record

```python
save(staging_path, target_path, job_id, job_details_id, account_reference,
     unique_file_ref, bill_date, bill_date_corrected, original_filename,
     complete_filename, file_extension, folder_location, client_filepath,
     customer_name, doc_type, download_location, process_id,
     tables: dict, dsn: str) -> bool
```

Creates the target's parent directory, moves the file from staging, inserts one
`ODC_scrape_data` row, and marks that row `status = 'VOID'` when the moved file
is under 1024 bytes (treated as a failed or empty download). Returns `True`.

All values are bound as query parameters. Do not pre-escape quotes before
calling: pyodbc handles quoting, and escaping first stores the doubled quote
literally. `folder_location` is currently accepted but unused; it is scheduled
for removal at the next MAJOR version.

### 3.6 `updatejobdetails` - status transitions

```python
VALID_STATUSES: frozenset[str]
update(job_detail_id: str, status: str, update_parent_account: bool,
       tables: dict, dsn: str) -> None
```

Validates `status` against `VALID_STATUSES` and raises `ValueError` before
opening a connection if it does not match, then calls
`{db_name}.dbo.spODC_job_details_UpdateStatus`. `update_parent_account` is sent
to the proc as the string `"true"` or `"false"`.

`REQUIRES RETRY` and `MISSING PARENT` (added in 0.6.0) are for suppliers with
parent/child account grouping: `REQUIRES RETRY` marks a row that failed in a
way that should not be treated as permanently `FAILED`/`ERROR`; `MISSING
PARENT` marks a row searched under a parent account reference where the
portal reports the actual document lives under a specific child account
instead. Neither is re-fetched automatically by `jobstodo.get_job_details()`
for a single-credential job (see 3.2) - only `pending` rows are re-queried,
so something else must reset the row to `pending` if it needs to run again.

### 3.7 `graph_client` - Microsoft Graph

```python
send_mail(config: dict, recipient: str, subject: str, body: str, *,
          reply_to: str | None = None, sender_address: str | None = None,
          attachments: Iterable[str | Path] | None = None) -> None
read_otp_code(config: dict, mailbox: str, login_time: datetime, *,
              subject_contains: str, body_start: str, body_end: str,
              timeout_s: int = 3600, poll_interval_s: int = 10,
              for_address: str | None = None) -> str
```

`send_mail()` sends as `sender_address` if given, else
`config["graph"]["sender_address"]`, sets Reply-To when `reply_to` is given
(0.13.7), attaches `attachments` as Graph file attachments (0.13.12; a
missing, unreadable or oversized file, past 3 MB in total, is skipped with a
warning), and raises `RuntimeError` on any non-2xx Graph response.

`read_otp_code()` polls `mailbox` for messages received after `login_time` whose
subject contains `subject_contains`, extracts the first 4-8 digit group found
between `body_start` and `body_end`, and returns it. Poll errors are logged and
retried. Raises `TimeoutError` when `timeout_s` elapses with no code. A message
that matches the subject but contains no digit group is skipped rather than
accepted, so polling continues. With `for_address` (0.15.0), a message is
accepted only if that address (case ignored) is on its From, Sender, To or Cc,
or appears in its body, which is where an Outlook forward quotes the original
recipient; others are logged once and skipped. Pass it whenever the mailbox is
shared by more than one login, or a run can submit another login's code.

### 3.7b `process_failure` - uniform non-login error reporting (0.14.2)

```python
class ProcessErrorKind(StrEnum):  # portal unavailable, session expired, navigation failed,
    ...                           # search failed, document list failed, download failed, file save
                                  # failed, database error, configuration error, browser crashed,
                                  # unhandled exception, other
report_process_error(errors, config, *, supplier_name, job_id, kind, detail=None, page=None,
                     account_ref=None, job_details_id=None, exception=None, screenshot=None,
                     screenshot_label=None, process_id=None, username=None, team_alert=True,
                     extra_selectors=()) -> dict
screenshot_for(page, config, kind, label=None) -> Path | None
collect_errors(ctx)  # context manager, yields automation_core's ErrorCollector
```

`collect_errors(ctx)` is `automation_core.collect_errors` with one difference: a `sys.exit()`
inside the block no longer loses the errors already collected. automation_core (v1.16.0)
writes `cr_errors.json` and sends the summary only when its block ends normally or with an
`Exception`; `SystemExit` is neither, so a bot that reported a failed login and then called
`sys.exit(1)` reached the Control Room with nothing. The wrapper catches the `SystemExit`
inside automation_core's block, lets it end normally (sidecar `is_critical: false`, summary
dispatched as usual), then re-raises the same `SystemExit`, so the exit code is unchanged.
Exceptions pass straight through (critical, as before); an exit with no errors is unchanged.
Supplier bots import it in place of automation_core's.

Bots call it for every error that fails an account or ends the run, while the page is still
open, so there is a screenshot of each kind of error before the process ends. Status values
are unchanged: `NOT FOUND` stays a business fact and is not reported as an error.

Multi-credential (in `login_failure`): per failed login
`handle_credential_login_failure(errors, config, supplier, supplier_name=, job_id=, row=, username=,
portal_url=, page=, credential_index=, credential_total=) -> CredentialFailure`; when every login
failed, `report_all_credentials_failed(errors, supplier_name=, job_id=, failures=, row=,
pending_accounts=)`.

### 3.7a `login_failure` - uniform login-failure handling (0.13.7; SystemsLink recipient 0.13.11; toolkit reporting 0.14.0, moved to the Control Room 0.14.1)

**0.14.1 supersedes the toolkit-reporting parts of this section.** `report_login_failure()` and
`report_login_success()` are no-ops and `handle_login_failure()` does not call them. It always
`errors.add()`s a job-level failure with `details=failure_details(...)` (`source`, `category`,
`kind`, `odc_job_id`, `supplier`, `client`, `username`, `portal_url`, `screenshot`,
`multi_credential`, `process_id`, `detail`), and reports each owner-fixable failed login of a
multi-credential job (`team_alert=False`) naming it. `category_for(kind)` maps kinds to the
Control Room's categories: `login_error`, `otp_not_received`, `recaptcha_not_completed`
(`LoginFailureKind.RECAPTCHA_NOT_COMPLETED`, new), `other`.

**0.14.2 - specific failure kinds.** So Control Room triage can tell login failures apart
instead of seeing `other`, bots set the stage the login failed at:

| Kind (`details.kind`) | Set when | Category |
|---|---|---|
| `credentials rejected` | The portal shows an invalid username/email/password message | `login_error` |
| `account locked` | Locked / suspended / too many attempts message | `login_error` |
| `password change required` | Forced password-change page (`password_change`) | `login_error` |
| `otp not received` | OTP page reached, no code arrived in the mailbox | `otp_not_received` |
| `otp rejected` | Code entered, portal said invalid/expired | `other` |
| `otp page not reached` | Credentials submitted, OTP entry page never appeared | `other` |
| `landing page not reached` | Credentials submitted, no error shown, expected post-login page never loaded | `other` |
| `login form not found` | Login page loaded, username/password fields never appeared | `other` |
| `portal unavailable` | `goto` failed/timed out, or maintenance / unavailable message | `other` |
| `recaptcha not completed` | Human-assisted login not completed in time | `recaptcha_not_completed` |
| `other` | None of the above | `other` |

`category` keeps its four values (inse-toolkit rejects any other). `escalate()` ranks the
credential kinds highest, then the further the login got the higher (OTP kinds > OTP page
not reached > landing page not reached > login form not found > portal unavailable > other).
`classify_portal_message()` also recognises OTP-rejected and portal-unavailable messages.
`describe(kind)` / `KIND_DESCRIPTIONS` give a one-line label. `diagnose_page(page)` returns
`PageDiagnosis(kind, portal_message, page_url)`: a forced password change, else the visible
error/alert elements' text (never the whole body) classified. `handle_login_failure()` gains
`portal_message=`, `page_url=` and `page=`; with `page` it diagnoses the still-open page,
fills the two fields and raises (never lowers) the kind. `failure_details()` adds
`kind_description`, `portal_message` and `page_url`, and the `errors.add()` message now reads
`"{supplier} login failed for job {id} ({kind}): {description}. Detail: {detail} | Portal said: '...' | Page: ..."`.

```python
class LoginFailureKind(StrEnum):
    CREDENTIALS_REJECTED, ACCOUNT_LOCKED, PASSWORD_CHANGE_REQUIRED,
    OTP_NOT_RECEIVED,  # 0.14.0; set by the bot, never by classify_portal_message()
    OTHER
classify_portal_message(text: str | None) -> LoginFailureKind
escalate(current, new) -> LoginFailureKind
handle_login_failure(errors, config: dict, *, supplier_name: str, job_id,
                     row: dict | None = None, detail: str | None = None,
                     kind=None, username: str | None = None,
                     portal_url: str | None = None, client_name: str | None = None,
                     team_alert: bool = True,
                     screenshot: str | Path | None = None,
                     process_id=None, multi_credential: bool | None = None,
                     tables: dict | None = None, dsn: str | None = None) -> bool

# 0.14.0
@dataclass(frozen=True)
class LoginFailureReport:
    failure_id: int | None
    paused: bool
    has_owner: bool
report_login_failure(config: dict, *, job_id, kind, detail: str | None = None,
                     username: str | None = None, portal_url: str | None = None,
                     screenshot: str | Path | None = None, process_id=None,
                     multi_credential: bool = False,
                     tables: dict | None = None, dsn: str | None = None
                     ) -> LoginFailureReport | None
report_login_success(config: dict, *, job_id, process_id=None,
                     tables: dict | None = None, dsn: str | None = None) -> bool
```

`screenshot` (0.13.12) is the path `browser_helpers.take_error_screenshot()`
returned for the failed page; it is attached to the SystemsLink notice when
the file exists, and the body then says a screenshot is attached.

Every supplier bot's `main.py` reports a failed login through
`handle_login_failure()`, passing the supplier's `_login_failure_detail` and
`_login_failure_kind`. It logs one ERROR line, calls
`errors.add("<supplier> login failed for job <id> (<kind>): <detail>")`
unless `team_alert=False` or SystemsLink is notified, and emails SystemsLink
(`login_failure_notification.recipient`, default `support@systems-link.com`,
who contact the client; returns True) when all of: the kind is one of the
three credential kinds; `client_name` is not an Inspired-process client
(Inspired PLC, Ignite); `config["env"]` is prod (a dev run sends to
`login_failure_notification.dev_recipient` if set, else nothing); and no
marker for the same supplier+login is younger than `cooldown_hours`. Never
raises. The email is plain text from `noreply_automation@inspiredenergy.co.uk`
(no Reply-To unless `reply_to` is set), names the client, supplier, login
(from `row`, or the `username` override), portal and ODC job, and never
includes the password. Before 0.13.11 it went to the client's login address,
and only when that was an email address.

Suppliers set `_login_failure_kind` from `classify_portal_message()` on text
the portal displayed on its login page, combined across retries with
`escalate()`, or explicitly from a dedicated check (an invalid-credentials
banner, a forced password-change page). Never from exception text.

#### Reporting to inse-toolkit (0.14.0)

Login failures are being diverted from team alerts and SystemsLink emails to
the inse-toolkit web app, which pauses job creation for the service and lets
the service's named owners fix the login. Two stored procedures do the work.
They are owned by inse-toolkit, not this library, and exist on
`Titan_INSE_DEV` only so far:

```
spODC_ReportLoginFailure
    @job_id INT, @kind VARCHAR(40), @detail NVARCHAR(1000) = NULL,
    @username NVARCHAR(100) = NULL, @portal_url NVARCHAR(300) = NULL,
    @screenshot_path NVARCHAR(500) = NULL, @process_id INT = NULL,
    @multi_credential BIT = 0,
    @failure_id INT OUTPUT, @paused BIT OUTPUT, @has_owner BIT OUTPUT
spODC_ReportLoginSuccess
    @job_id INT, @process_id INT = NULL, @resolved BIT OUTPUT
```

Config: two optional keys in the per-env tables dict, `report_login_failure`
and `report_login_success`, each a fully qualified procedure name. A missing
or blank key means "not configured": no database call, no error, and
behaviour identical to 0.13.12. The tables dict is `tables=` if passed, else
`config["tables"]["live"]` when `config["env"]` is `prod` or `live` and
`config["tables"]["dev"]` otherwise (the same choice every bot's `main.py`
makes). The DSN is `dsn=` if passed, else `config["database"]["dsn"]`. A key
that is set with no DSN available logs a warning and counts as not
configured.

`report_login_failure()` records the failure and returns
`LoginFailureReport`, or None when not configured. `kind` is sent as the
`LoginFailureKind` string. For a credential kind on a single-credential
service the procedure pauses job creation for that client + supplier service
(`paused`). `has_owner` means the service has named owners in the toolkit,
whom the toolkit emails. `detail` is cut to 1000 characters, `username` to
100, `portal_url` to 300, and `screenshot` is stored as its path string (UNC
form, via `to_unc()`), cut to 500. `job_id` and `process_id` are bound as
integers (`process_id` that is not a number is sent as NULL). The password is
never passed or logged. Raises on a database error, a non-numeric `job_id`, or
a procedure name with characters other than letters, digits, `_`, `.`, `[`
and `]`.

`handle_login_failure()` calls it straight after the ERROR log line, inside a
try/except, with `multi_credential` resolved as: the keyword if given, else
`not team_alert` (bots call it per failed credential with `team_alert=False`
in a multi-credential loop), or True when `row`'s job-level login is the
`multi_credential` sentinel. Then:

- Report succeeded, `paused`, `has_owner`, the kind is in
  `CLIENT_NOTIFIABLE_KINDS`, and not multi-credential: the toolkit owns the
  failure. No SystemsLink email, no cooldown marker, no `errors.add()`. One
  INFO line says the failure was recorded as failure id N, the service is
  paused and its owners will be notified by the toolkit. Returns False.
- Anything else (not configured, no owner, not paused, `OTHER`,
  multi-credential): the rules above apply unchanged.
- The report call raised: the rules above apply unchanged, the exception is
  logged, and the team also gets `errors.add("<supplier> login failure for
  job <id> could not be recorded for the toolkit", exception=exc)`, so they
  know the diversion failed.

`report_login_success()` calls `spODC_ReportLoginSuccess`, which resolves any
open failure for the job's service and clears the pause, and is a cheap no-op
otherwise. Returns True when a failure was resolved. Returns False without a
database call when not configured. Never raises: an error is logged as a
warning and returns False. A single-credential bot should call it once, right
after a successful login.

Both calls go through `db.run()` (§3.11), so a transient SQLSTATE is retried.
The procedures return only OUTPUT parameters, which pyodbc cannot read
directly, so each call is one batch that declares the outputs, runs `EXEC`
with named parameters, and selects the outputs back as one row. Only `str`,
`int` and `None` are bound, and the unit commits.

The bots are not updated yet. Each bot needs the two tables keys in its
`config.yaml` (the `dev` block only for now) and a `report_login_success()`
call after login. Until a bot calls it, the toolkit infers a passed test from
the test job's results.

### 3.7b `password_change` - forced password-change detection (0.13.11)

```python
detect_password_change(page, *, extra_selectors=(), extra_url_patterns=()) -> str | None
wait_for_password_change(page, *, done=None, timeout_s=10.0,
                         extra_selectors=(), extra_url_patterns=()) -> str | None
url_signal(url, extra_url_patterns=()) -> str | None
form_signal(count: int, desc: str, text: str) -> str | None
message_signal(count: int, text: str) -> str | None
```

Returns a short reason when any signal fires, else None; never raises.
Signals, checked on the page and every frame: (1) the URL path or fragment
(not the query string) names a password change and is not a forgot-password
route; (2) two or more visible `input[type=password]` and either an
old/current plus a new/confirm password, or "new password", in the fields'
name/id/placeholder/aria-label/autocomplete/label or the visible text;
(3) a `login_failure.password_change_phrase()` match in the visible text on a
page that does not have exactly one password field; (4) any
`extra_selectors` visible or `extra_url_patterns` matching. A bare "Change
Password" link or heading is never a signal.

Supplier bots call it only during login, after their own logged-in check
fails: `wait_for_password_change(page, done=<logged-in check>)` after each
submit, `detect_password_change(page)` at the start of each retry and before
giving up. On a hit they set `_login_failure_kind` to
`PASSWORD_CHANGE_REQUIRED`, put the reason in `_login_failure_detail`, take a
screenshot and stop retrying.

### 3.8 `validate_username`

```python
validate(username: str) -> bool
```

`True` when the username retains at least one word character after stripping
non-word characters. Guards against blank or punctuation-only portal usernames.

### 3.9 `pdf_auto_copy`

```python
copy(source_filepath: str, client_name: str, config: dict) -> Path
```

Copies the filed invoice to `{base}/{LIVE|DEV}/PDFAuto/{client_name}/{filename}`,
verifies it, and returns the destination.
- `base` comes from `config["pdf_auto"]["base_path"]`, defaulting to
  `\\inspiredenergysolutions.local\DFS\Public\!IES\BPI\Automation Team\Automated Processes\ODC`.
  That is the UNC form of `I:\BPI\...`, so it works for run-node accounts
  without the I: drive mapped.
- The `LIVE`/`DEV` folder comes from `config["env"]` (0.10.0): `prod` or `live`
  maps to `LIVE`, and `dev` (the default) maps to `DEV`. Any other value raises
  `ValueError`. These are the folders `spODC_job_details_UpdateStatus` writes
  into `ODC_job_details_pdfauto.filepath`, so the two must stay in step.
- After copying, the destination must exist with the source's size, or
  `PdfAutoCopyError` (an `OSError`) is raised.

Call only when the job's `pdf_auto` flag is set.

### 3.9a `sftp_upload` (0.10.0)

```python
is_enabled_for(client_name: str | None, config: dict) -> bool
is_uploaded(local_path) -> bool
pending_files(supplier: str, client_name: str, since: date, tables: dict, dsn: str) -> list[str]

# 0.13.6 staging
staging_dir(client_name: str, supplier: str, config: dict) -> Path
stage(local_path, staging) -> Path       # raises SftpStagingError / OSError
staged_files(staging) -> list[Path]      # raises OSError if unlistable

with SftpSession(config) as session:      # raises SftpUploadError if it cannot connect
    session.upload(local_path, remote_name=None, *, sidecar=True) -> bool   # never raises
    session.upload_staged(staged_path) -> bool                             # never raises
```

- Staging (0.13.6), the recommended flow, the same pattern as `pdf_auto_copy`:
  - `staging_dir()` is `{base}\{LIVE|DEV}\SFTP\{client_name}\{supplier}`. `base` is `pdf_auto.base_path`, or else the I: drive's UNC path. LIVE/DEV comes from `config["env"]`, as in `pdf_auto_copy`.
  - There is one folder per supplier, so bots for the same client running at the same time never sweep each other's files.
  - `stage()` copies the saved bill to `<name>.part`, checks the size, and renames it.
  - `upload_staged()` uploads without a sidecar and deletes the copy on success, returning True even if the delete fails. On a failure the copy stays.
  - `staged_files()` (skips `.part`, oldest first) is the sweep's queue.
  - Nothing reads the client folder, so a bill saved on one runner is uploaded by whichever runner sweeps next.
  - `pending_files()` and the sidecars are the pre-0.13.6 flow, kept for callers that have not moved.

- Enabled per client by `config["sftp"]["clients"]` (case/space-insensitive
  match on `ODC_jobs.client_name`). No database column.
- Protocol (0.13.0): `config["sftp"]["protocol"]`, `"ftps"` (default) or
  `"sftp"`; `port` defaults to 21 or 22 to match. FTPS is explicit
  (`AUTH TLS` on connect, `PROT P` for data, binary `TYPE I`), verifies the
  server certificate and hostname against the system CA store, and reuses
  the control channel's TLS session on data connections. Both protocols sit
  behind the same small interface (`size`/`put`/`replace`/`remove`/`alive`),
  so the upload steps below are identical.
- `upload()`: `<name>.part` in `remote_dir` (blank = login folder), remote
  size check, rename (SFTP: `posix_rename`, plain rename fallback; FTPS:
  `RNFR`/`RNTO`, deleting the target first if refused), then a local
  `<file>.uploaded` JSON sidecar (UTC time, protocol, host, remote path, size). A
  remote file of the same size counts as uploaded. One reconnect on a
  dropped connection; if that fails the session is `broken` and every later
  upload returns False. A server-side error on a live connection fails
  that file only.
- `atomic_rename` (0.13.2, default true): false puts the file straight to
  its final name and skips the rename; the size check still runs and a
  mismatch removes the remote file. For receivers that process a file as
  soon as its upload finishes and ignore renames (AWS Transfer Family),
  which otherwise pick up `<name>.part`. Accepts a YAML bool or
  `true/false/yes/no/1/0/on/off` text; anything else raises
  `SftpUploadError` when the session is built.
- SFTP host keys: a configured `host_key` is the only key accepted
  (`RejectPolicy`). Otherwise trust-on-first-use: the first key is saved to
  `known_hosts_file` and its SHA256 fingerprint logged at WARNING; any other
  key afterwards (including a different key type) refuses the connection.
  Never `AutoAddPolicy`.
- `accept_any_host_key` (0.13.5, default false): true accepts any SFTP host
  key with no pin and no save; `host_key` and `known_hosts_file` are
  ignored, and the offered fingerprint is logged at WARNING on every
  connection. Opt-in per bot, for a network that re-signs SSH with a
  changing key. Same true/false parsing as `atomic_rename`.
- `pending_files()`: `client_file_path` from `ODC_scrape_data` (via
  `ODC_job_details` -> `ODC_jobs`) and, when `tables` has `grab_all_data`,
  `ODC_grab_all_data` (via `ODC_jobs`), for the supplier/client with
  `bill_date_corrected >= since`; minus files with a sidecar, files missing
  locally, and files under 1 KB (VOID; `ODC_scrape_data` has no `status`).
- Credentials are never logged.

### 3.10 `browser_helpers`

```python
human_delay(config: dict) -> None
move_mouse_toward(page, locator) -> None
human_click(page, locator) -> None
human_type(page, selector: str, text: str, config: dict) -> None
take_error_screenshot(page, label: str, config: dict) -> Path | None
dismiss_cookie_banner(page) -> bool
dismiss_cookie_banners(page) -> None
```

Supplier-agnostic Playwright/patchright helpers taking `page` and `config`
explicitly rather than living on a base class, since each supplier is now its
own project rather than a dynamically dispatched module. `locator` may be a
Locator or a CSS/text selector string. Pacing comes from `config["delays"]`.

`take_error_screenshot()` never raises: a screenshot failure must not interrupt
the run. It writes `{_process_id}_{_supplier_name}_{label}_{timestamp}.png` into
`config["_logs_dir"]` and returns that path (None when no screenshot was
taken; 0.13.12, earlier versions always returned None).

### 3.11 `db` - connection and transient-failure retry

```python
TRANSIENT_SQLSTATES: frozenset[str]   # 08001, 08S01, HYT00, HYT01, 40001
sqlstate(exc: BaseException) -> str
is_transient(exc: BaseException) -> bool
run(dsn, work, *, description, attempts=4, base_delay_s=1.0) -> T
connect(dsn, *, description, attempts=4, base_delay_s=1.0)  # context manager
```

The single entry point for MSSQL access in this library. `run()` opens a trusted
DSN connection, calls `work(conn)`, closes the connection, and retries the whole
unit on a fresh connection when the failure carries a transient SQLSTATE, with
1s/3s/9s backoff. Anything else, a syntax error or a constraint violation,
propagates on the first attempt: retrying those wastes the run and buries the
cause.

Every ODC bot runs for hours against Jupiter over the corporate network, so a
momentary DBNETLIB drop is normal and used to cost whatever account was in
flight. Replaying the units in this library is safe because a transient SQLSTATE
means the connection or transaction failed, so nothing was committed, and `40001`
is the deadlock victim which SQL Server has already rolled back. Do not wrap a
partially-committed multi-statement unit in `run()` without checking that
replaying it is idempotent.

`connect()` retries only the connect and hands the caller a live handle, closing
it on the way out. Prefer `run()`: a drop part way through a query is not covered
by `connect()`, because by then the body of the `with` block is already running.

---

## 4. Database Contracts

All access goes through the `db` module: `pyodbc` with trusted connections
(`DSN={dsn}`, no credentials in the connection string), parameterised queries, and
retry on transient SQLSTATEs only. `db.run()` closes the connection it opened;
callers that mutate data commit explicitly inside their `work(conn)` callable.

| Object | Used by | Purpose |
|--------|---------|---------|
| `ODC_jobs` | `jobstodo`, `duplicate_check` | One row per supplier job. `process_id` is the claim marker. No longer carries any human-assisted-login signal columns - `human_wait_status`/`human_wait_deadline`/`rdp_host`/`rdp_sessionID`/`rdp_username`/`rdp_password` (added and dropped across 0.8.0-0.8.9) were all dropped via DDL by 0.8.12; see §4.2 for the file-based protocol that replaced them. |
| `ODC_job_details` | `jobstodo`, `duplicate_check`, `updatejobdetails` | One row per account to collect. Carries `status`. |
| `ODC_scrape_data` | `file_save_as`, `duplicate_check` | One row per downloaded document. |
| `ODC_grab_all_data` | `grab_all` | One row per document downloaded by a grab-all job. 17 columns (Titan_INSE_DEV, 2026-09-29): `id, created_at_utc, job_id, client_customer_name, account_reference, bill_date, unique_file_ref, file_name, file_type, download_location, bill_date_corrected, process_id, original_file_name, doc_type, client_file_path, notif_process_id, status`. There is no `job_details_id`. |
| `ODC_scrape_accounts` | `jobstodo`, `duplicate_check` | Inspired PLC account pool; also the source of `sug_internal_id` for every client via `jobstodo.get_job_details()`. |
| `ODC_suppliers` | `jobstodo` | One row per supplier (pre-existing, not owned by this library). Source of `human_in_loop` (§4.3), left-joined by `jobstodo.get_job_details()`. |
| `ODC_multi_credentials`, `ODC_credentials` | `jobstodo` | Shared credential pool for multi-credential jobs. |
| `jupiter.aa[_dev].web_scrape_data` | `duplicate_check` | Older parallel pipeline, consulted for Inspired PLC only. |
| `spODC_job_details_UpdateStatus` | `updatejobdetails` | The only supported way to change a job_details status. |
| SugarCRM `accounts` (`DSN=Sugar Corp`) | `sugar_client` | Resolves the Inspired PLC company name from `sug_internal_id`. Owned by SugarCRM, not Titan. |

This library issues no DDL. Schema ownership sits with the Titan database.

### 4.1 Status vocabulary

Shared across every supplier. Written to `ODC_job_details.status` via
`updatejobdetails.update()`:

```
DOWNLOADED, PARTIALLY DOWNLOADED, NOT REQUIRED, NOT FOUND, ERROR, FAILED,
IN PROGRESS, FOUND, REQUIRES RETRY, MISSING PARENT
```

`ODC_scrape_data.status` additionally uses `VOID`, set by `file_save_as.save()`
for sub-1 KB downloads. `pending` (lowercase) is the pre-run state of a
`job_details` row and is not part of the vocabulary above.

### 4.2 Assist file protocol (0.8.12; supersedes the 0.8.0-0.8.9 `ODC_jobs` human-wait signal)

The job-level human-assisted-login signal no longer lives on `ODC_jobs` at
all. Control Room now has its own native "assist" feature (a node agent
resident on each automation host); this library's role shrank to two file
writes into the bot's own per-run job directory, which the node agent
watches directly:

- `human_in_loop.request_assist()` writes **`assist.request`**:
  ```json
  {"reason": "captcha on the Energia portal"}
  ```
- `human_in_loop.release_assist()` writes **`assist.release`** (empty file).

Both are written via a temp-file-then-rename (`human_in_loop._atomic_write()`)
so the node agent never observes a partially-written file - `Path.replace()`,
the same atomicity guarantee as `os.replace()` (`MoveFileEx` with
`MOVEFILE_REPLACE_EXISTING` on Windows, a single `rename()` syscall on
POSIX). Both writes are best-effort: a failure (job_dir doesn't exist,
permissions, disk full) is logged and swallowed, never raised.

Once assist is active, Control Room's own existing job-state endpoint
(`GET /api/v1/jobs/{job_id}` - not a new endpoint) carries these additional
fields on the job record, which `inse-toolkit` polls directly - this
library neither implements this endpoint nor reads these fields itself:

| Field | Meaning |
|---|---|
| `assist_phase` | `null` -> `starting` -> `live` -> `stopped`. `null` = not requested/not currently assisted. |
| `assist_url` | The noVNC join URL. Populated only once `assist_phase == "live"`. |
| `assist_reason` | Echo of whatever the bot wrote to `assist.request`'s `reason` field. |
| `assist_expires_in_s` | A countdown, in seconds. |

**Status: several details here are best-effort implementations of a
protocol described secondhand, not yet independently verified against
Control Room's real API/node-agent docs** - see
`automation-odc-energia/docs/lib-odc-core-requirements.md` items 3-6 and
CLAUDE.md's Known Gotchas/Outstanding TODOs for the full list of open
items (exact `assist_phase` vocabulary/casing, whether `assist_url` is
unconditionally usable as an `<iframe src>` with no extra credential,
`assist_expires_in_s`'s authoritative-vs-advisory semantics, the node
agent's actual noVNC port, and the exact `assist.request`/`assist.release`
file schema/atomicity itself). None of these are lib-odc-core's own fields
to confirm - they're Control Room/`inse-toolkit`'s.

**Crash-path teardown is not fully guaranteed.** `release_assist()` runs
from `wait_for_human_login()`'s own `finally`, covering every exit through
this process's own Python call stack (success, failure, timeout, or an
exception from `is_logged_in()`). A hard kill (crash, `SIGKILL`, power
loss) before that line runs writes nothing at all - closing that gap needs
Control Room's node agent to independently detect a dead bot process,
which is outside this library's own reach and unconfirmed either way (see
`docs/lib-odc-core-requirements.md` item 4).

**Historical note, kept for the record:** `ODC_jobs` previously carried
`human_wait_status`/`human_wait_deadline` (0.8.0), `rdp_host`/
`rdp_username`/`rdp_password` (0.8.1, RDP-era), `rdp_sessionID` (0.8.9,
after the 0.8.8 revert to VNC). `rdp_username`/`rdp_password` were dropped
via DDL in 0.8.8 once the mechanism reverted to VNC (no credential
needed); the remaining four (`human_wait_status`, `human_wait_deadline`,
`rdp_host`, `rdp_sessionID`) were dropped via
`ALTER TABLE ... DROP COLUMN` on both `Titan_INSE_DEV` and the live
`Titan_INSE` on 2026-09-14, confirmed via `INFORMATION_SCHEMA.COLUMNS`
immediately after, the same day 0.8.12 stopped writing to them. See
CLAUDE.md's Change Log for the full sequence if that history is ever
needed.

### 4.3 `ODC_suppliers.human_in_loop` (pre-existing column, first consumed 0.8.1)

A pre-existing, Titan-owned column - not added by this library, and not part
of the §4.2 DDL. `human_in_loop` (nullable `tinyint`) lives on `ODC_suppliers`,
one row per supplier (`Wave`, `British Gas`, `Energia`, ...), **not** on
`ODC_jobs` - it is a per-supplier configuration flag, not a per-job or
per-account one. Confirmed present on both `Titan_INSE_DEV` and the live
`Titan_INSE` directly: as of 2026-09-09 only the `Energia` row has it set to
`1`; every other supplier row has it `NULL` (not `0` - both read as falsy).

`jobstodo.get_job_details()` left-joins `ODC_suppliers` on
`ODC_jobs.supplier_id` (§3.2) and returns `human_in_loop` on every row, so a
caller can branch on it directly:

```python
rows = jobstodo.get_job_details(process_id, job_id, tables, dsn)
if rows and rows[0]["human_in_loop"]:
    human_in_loop.request_assist(job_id, "captcha on the portal", job_dir)  # before page.goto()
    # ... browser launch, page.goto(), cookie-banner dismissal ...
    success = human_in_loop.wait_for_human_login(...)  # §3.2a
```

A left join, not the inner join `scrape_accounts` uses: a job row with no
matching `ODC_suppliers` row still comes back, with `human_in_loop` as
`None` rather than being silently excluded (unlike the `scrape_accounts`
gotcha - see CLAUDE.md Known Gotchas).

---

## 5. Library Internal Structure

```
src/odc_core/
├── __init__.py            # module re-exports + __version__
├── db.py                  # trusted DSN connect + transient-SQLSTATE retry
├── jobstodo.py            # claim a job, fetch job_details, multi-credential pool
├── human_in_loop.py       # generalised human-assisted-login: request_assist()/
│                          # release_assist() (assist.request/assist.release file
│                          # protocol), banner, confirm button, poll loop
├── duplicate_check.py     # pre-download "already have it?" guard
├── file_allocation.py     # target folder/filename convention
├── file_save_as.py        # move file into place, insert scrape_data row
├── updatejobdetails.py    # spODC_job_details_UpdateStatus wrapper
├── sugar_client.py        # SugarCRM account name lookup by internal id
├── graph_client.py        # Graph send_mail + read_otp_code
├── login_failure.py       # uniform login-failure log/team alert/SystemsLink email
├── password_change.py     # forced password-change page detection during login
├── validate_username.py   # portal username sanity check
├── pdf_auto_copy.py       # copy into the PDF Auto drop folder
└── browser_helpers.py     # human pacing, screenshots, cookie banners
```

Each module owns one concern and holds its SQL as module-private `_UPPER`
constants with `{}` placeholders for table names, formatted from the caller's
`tables` dict at call time. Table names are never taken from user input.

---

## 6. Implementation Notes

- Every module starts with `from __future__ import annotations` (the package
  `__init__.py` does not, matching `automation_core`).
- Every module takes its logger via `logging.getLogger(__name__)` and prefixes
  messages with its own uppercase tag, for example `"JOBSTODO - ..."`. Logging
  uses `%s` lazy formatting, never f-strings. This library never configures
  logging; the calling project does that through `automation_core.setup()`.
- No `print()` anywhere in the library.
- No bare `except:` and no silently swallowed exceptions. Where a failure must
  not interrupt a run (cosmetic browser pacing, error screenshots), the handler
  logs at debug with `exc_info=True` rather than passing.
- `pathlib.Path` for all filesystem paths, never `os.path`.
- Type hints on every function signature, PEP 604 `X | None` unions.
- No em-dashes in code, comments, docstrings, log messages, or documentation.
- The library holds no module-level mutable state, so nothing needs resetting
  between test runs.

---

## 7. Versioning and Release Process

Semantic versioning. PATCH for a bug fix, MINOR for a backward-compatible
addition or behaviour fix, MAJOR for a signature, return-shape, or required
config change.

The version lives in exactly two hand-maintained places that must always match:
`pyproject.toml` `[project] version` and `src/odc_core/__init__.py` `__version__`.

`RELEASING.md` holds the full runbook. In short: bump both versions, add a
`CHANGELOG.md` entry and a `CLAUDE.md` change-log line, update this spec if the
API or config schema moved, run `pytest`, tag `vX.Y.Z`, build the wheel with
`py -m build --wheel --outdir dist`, and publish a GitHub Release with the wheel
attached as an asset. Tags are never moved and releases are never deleted.

---

## 8. Out of Scope

This library deliberately does not provide:

- Logging or notification setup. That is `automation-core`'s job; supplier
  projects call `automation_core.setup()` and use `collect_errors()`.
- Config file loading. Supplier projects own their `config.yaml`.
- Supplier-specific login or search logic. A supplier project supplies its own
  `login()`/`search()` and calls into this library.
- Any Control Room entry point. This is a library and has no `main()`.
