# Changelog

All notable changes to this project are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/).

## [0.15.0] - 2026-12-21
### Added
- `graph_client.read_otp_code(for_address=...)`: the login the code was requested for. When given, a message is only accepted if that address is on its From, Sender, To or Cc, or in its body (an Outlook forward quotes the original "To:" line); any other code in the mailbox is logged once and skipped. Without it, behaviour is unchanged: the newest matching code is taken whoever it was for.
### Fixed
- Several logins forwarding their codes into one shared mailbox could take each other's codes: a login whose own codes never arrived submitted the code another login's run had just requested, and the portal refused it. Callers must pass `for_address` to get the fix.
### Note
- `_list_recent_messages()` now also selects `id`, `from`, `sender`, `toRecipients` and `ccRecipients`.

## [0.14.5] - 2026-12-17
### Fixed
- `classify_portal_message()` reads "Please check your username and password" (and the same with a user name, user id, email address or login, "or" or "/", and "verify") as `credentials rejected`. Some portals only ever word a refused login that way, and it was `other`: the failure's category was then `other` too, so the Control Room could not hand it to inse-toolkit and SystemsLink was not emailed. Both halves are required, so "check your email for a code" stays `other`.
### Note
- A bot on a portal with this wording now behaves as it does for any refused login: category `login_error`, and the SystemsLink email where `login_failure_notification` is enabled.

## [0.14.4] - 2026-11-25
### Changed
- The SystemsLink email's "Action required" line agrees with the toolkit link: instead of asking SystemsLink to get the client "to supply the current password" (which read as sending it back to us), it asks them to enter it, or record the fix, in the Inspired toolkit using the link below. One wording per kind (credentials rejected, account locked, password change required, OTP not received). The paragraph with the link now opens "Update the login here; the bots will then test it and start collecting again:". With `login_failure_notification.toolkit_url` turned off, the email is worded as in 0.14.2.

## [0.14.3] - 2026-11-24
### Added
- The SystemsLink login-failure email links to the login problem in inse-toolkit, so the service desk can fix the login there (enter the new password, tick, Save and test the login) and the bots retest it: `https://toolkit.inspiredenergy.co.uk/tools/odc-collection-report/login-problems/job/<ODC job id>`, with `?login=<failed login>` on a job that signs in with several logins. The link names the ODC job because the bot emails before the failure reaches the toolkit (through the Control Room) and cannot know the toolkit's problem id; the toolkit finds the problem for the job. `toolkit_problem_url(config, job_id, *, username=, multi_credential=)`; `build_client_email(toolkit_url=)`; `notify_client(multi_credential=)`, passed by `handle_login_failure()`.
- `login_failure_notification.toolkit_url` (default `https://toolkit.inspiredenergy.co.uk`); `""` or `none` leaves the link out.

## [0.14.2] - 2026-11-12
### Added
- New `process_failure` module: `report_process_error(errors, config, *, supplier_name, job_id, kind, detail, page, account_ref, job_details_id, exception, ...)` gives every non-login failure the same detail as a login failure. It screenshots the page (named after the kind, e.g. `download_failed_<account>`), reads the portal's error text and the URL, logs one `PROCESS_ERROR` line and `errors.add()`s it with `details` (`source: odc_process_error`, `category: other`, `kind`, `kind_description`, `account_ref`, `job_details_id`, `portal_message`, `page_url`, `screenshot`, `exception_type`, `detail`). `ProcessErrorKind`: portal unavailable, session expired, navigation failed, search failed, document list failed, download failed, file save failed, database error, configuration error, browser crashed, unhandled exception, other. A session-expired or unavailable message on the page sharpens a vague kind. Never raises.
- `process_failure.collect_errors(ctx)`: use in place of `automation_core.collect_errors`. Errors reported just before `sys.exit(1)` (a failed login, all credentials failed) now reach the Control Room (`cr_errors.json`) and the summary notification; automation_core (v1.16.0) skipped both on `SystemExit`. The same `SystemExit` is re-raised, so the exit code is unchanged; exceptions and runs with no errors behave as before.
- Multi-credential jobs report the same way in every bot: `handle_credential_login_failure(errors, config, supplier, ...)` reports one failed login (diagnosed and screenshotted as a single login) and resets the supplier's `_login_failure_*` attributes; `report_all_credentials_failed(...)` is the job-level report, with each login's kind, message, URL and screenshot in `details["credentials"]` (category `other`; owner-fixable logins were already reported one by one). Pass `credential_total=`: when some logins worked and only the last failed with accounts pending, the report says "failed on N of M credential(s)" and `all_credentials_failed` is False.
- `handle_login_failure(page=...)` takes a screenshot (`login_<kind>`) when the bot passed none, and logs its path.
- Specific login-failure kinds, so Control Room triage can separate failures that were all `other`: `LoginFailureKind.PORTAL_UNAVAILABLE`, `LOGIN_FORM_NOT_FOUND`, `LANDING_PAGE_NOT_REACHED`, `OTP_PAGE_NOT_REACHED`, `OTP_REJECTED`. All are triage category `other` (inse-toolkit accepts no new categories), none is emailed to SystemsLink or owner-fixable. `escalate()` ranks them by how far the login got, below the credential kinds.
- `describe(kind)` / `KIND_DESCRIPTIONS`: a one-line description per kind ("Invalid credentials - ...", "Landing page not reached - ...").
- `diagnose_page(page) -> PageDiagnosis(kind, portal_message, page_url)` and `read_portal_messages(page)`: read the visible error/alert elements (and a forced password-change page) off the page a login ended on, so an "invalid email or password" banner is always classified as `credentials rejected`. Never reads the whole page body; never raises.
- `handle_login_failure(portal_message=, page_url=, page=)`. With `page`, the still-open page is diagnosed: the two fields are filled and the kind raised (never lowered).
- `failure_details()` adds `kind_description`, `portal_message`, `page_url`.
### Changed
- `classify_portal_message()` also returns `OTP_REJECTED` ("the code you entered is incorrect", "verification code has expired") and `PORTAL_UNAVAILABLE` ("service temporarily unavailable", "under maintenance"); both were `OTHER`.
- The `LOGIN_FAILURE` ERROR log line and the `errors.add()` message now carry the description, the portal's message and the page URL. Nothing parses the old wording (inse-toolkit reads `details`).

## [0.14.1] - 2026-11-11
### Changed
- The Control Room's failure triage now decides what a failed run was and hands inse-toolkit the failures a business owner can fix (decided 2026-11-11). The bot's part is to give the Control Room something it can triage, every time:
  - `handle_login_failure()` always calls `errors.add()` for a job-level failure, including when SystemsLink was emailed or was within its cooldown (0.13.x and 0.14.0 stayed silent then). The message text is unchanged.
  - The call now passes `details=failure_details(...)`: `source` (`odc_login_failure`), `category`, `kind`, `odc_job_id`, `supplier`, `client`, `username`, `portal_url`, `screenshot` (UNC path), `multi_credential`, `process_id` and `detail` (cut to 1000 characters). Never the password. On an `automation_core` whose `ErrorCollector.add()` has no `details` keyword, it falls back to the plain message.
  - On a multi-credential job, a single failed login (`team_alert=False`) with an owner-fixable kind is now reported too, naming that login, so inse-toolkit can switch off just that login. A per-login `OTHER` stays quiet, as before.
- `report_login_failure()` and `report_login_success()` (0.14.0) do nothing: they always return None and False, with no database call, whatever the tables keys say. With the bot and the Control Room both writing to the toolkit's tables, every failure would be counted twice. `handle_login_failure()` no longer calls them; its `tables` and `dsn` keywords are accepted and ignored. The tables keys `report_login_failure` / `report_login_success` can be removed from bots' config and are harmless if left.
### Added
- `LoginFailureKind.RECAPTCHA_NOT_COMPLETED`: a human-assisted login nobody completed before the wait ran out. Not a credential problem: not notifiable to SystemsLink, not owner-fixable, and ranked with `OTHER` by `escalate()`. Set by the bot.
- `category_for(kind) -> str`: `login_error` (credentials rejected, account locked, password change required), `otp_not_received`, `recaptcha_not_completed` or `other`.
- `OWNER_FIXABLE_KINDS` and the `CATEGORY_*` constants.
- `failure_details(...) -> dict`, the block above.
### Unchanged
- The SystemsLink email. inse-toolkit emails SystemsLink as a service's owner once it is live for that service; turn this one off then (`login_failure_notification.enabled: false`) or SystemsLink is told twice.
### Why
- 0.14.0 had the bot record failures in the database itself. inse-toolkit now receives them from the Control Room's triage instead (POST /api/odc-management/login-failures), which needs the failure as fields, and needs each failed login of a multi-credential service named.

## [0.14.0] - 2026-11-11
### Added
- `login_failure.report_login_failure(config, *, job_id, kind, detail=None, username=None, portal_url=None, screenshot=None, process_id=None, multi_credential=False, tables=None, dsn=None) -> LoginFailureReport | None`: records a failed login for inse-toolkit by calling the stored procedure named in the new optional tables key `report_login_failure` (`spODC_ReportLoginFailure`). Returns the frozen dataclass `LoginFailureReport(failure_id, paused, has_owner)`, or None (no database call) when the key is missing or blank. Raises on a database error. `detail` is cut to 1000 characters, `username` to 100, `portal_url` to 300 and the screenshot path (stored as a UNC path string) to 500. The password is never passed.
- `login_failure.report_login_success(config, *, job_id, process_id=None, tables=None, dsn=None) -> bool`: calls the procedure named in the new optional tables key `report_login_success` (`spODC_ReportLoginSuccess`), which resolves any open failure for the job's service and clears the pause. True when a failure was resolved. Never raises; False when not configured. A single-credential bot should call it once, right after a successful login.
- `handle_login_failure(..., process_id=None, multi_credential=None, tables=None, dsn=None)`: new keywords. `multi_credential=None` means `not team_alert`, or a `row` whose job-level login is the `multi_credential` sentinel.
- `LoginFailureKind.OTP_NOT_RECEIVED` (`"otp not received"`): the portal accepted the password and sent a one-time code that never reached the OTP mailbox, because the login's registered email address does not deliver or forward there. A credential kind (in `CLIENT_NOTIFIABLE_KINDS`), so it goes to the toolkit's owners when the service is paused and owned, and otherwise to SystemsLink with its own wording, instead of a team alert. Ranked below the password kinds in `escalate()`. The procedure records a first OTP miss without pausing and pauses on a second in a row; when it reports a first miss (not paused) on a service with an owner, `handle_login_failure()` logs a WARNING and returns False with no SystemsLink email and no `errors.add()`. Set by the bot that was waiting for the OTP; `classify_portal_message()` never returns it. Needs `spODC_ReportLoginFailure` to accept the kind (automation-odc-accounts-and-jobs-refresh `sql/dev/15`); before that the procedure records it as `other`. First consumer: automation-odc-pozitive-energy.
- Two optional keys in the per-env tables dict: `report_login_failure` and `report_login_success` (fully qualified procedure names, e.g. `Titan_INSE_DEV.dbo.spODC_ReportLoginFailure`). The tables dict and DSN are taken from `config["tables"][live|dev]` (by `config["env"]`) and `config["database"]["dsn"]`, or from the `tables=` / `dsn=` keywords.
### Changed
- `handle_login_failure()` records the failure for the toolkit first, when `report_login_failure` is configured. If the procedure reports the service paused and owned, the kind is a credential kind (rejected / locked / password change required) and the failure is not multi-credential, the toolkit owns it: no SystemsLink email, no `errors.add()`, one INFO line naming the failure id, and the function returns False. In every other case (no owner, not paused, `OTHER` kind, multi-credential) the 0.13.12 behaviour is unchanged. If the report call raises, the 0.13.12 behaviour still runs and the team also gets "`<supplier>` login failure for job `<id>` could not be recorded for the toolkit". Still never raises.
- Backwards compatible: a bot whose config has neither key makes no database call and behaves exactly as on 0.13.12. A missing key never raises.
- Why: login failures are being diverted to inse-toolkit, which pauses job creation for the service and lets the service's named owners fix the login. DEV only so far: the procedures exist on `Titan_INSE_DEV` only.
- The bots are not updated yet. Each bot needs the two tables keys in its `config.yaml` (the `dev` block only for now) and a `report_login_success()` call after login. Until a bot calls it, the toolkit infers a passed test from the test job's results.

## [0.13.12] - 2026-11-06
### Added
- `login_failure.handle_login_failure(..., screenshot=None)` and `notify_client(..., screenshot=None)`: the failed page's screenshot is attached to the SystemsLink notice when the file exists, and the email then says so. A missing file sends the email without it.
- `graph_client.send_mail(..., attachments=None)`: local files sent as Graph file attachments. A missing, unreadable or oversized file (over `MAX_ATTACHMENT_BYTES`, 3 MB in total, Graph's inline limit) is skipped with a warning; the email still goes.
- `build_client_email(..., screenshot_attached=False)`.
### Changed
- `browser_helpers.take_error_screenshot()` returns the saved `Path` (None if no screenshot was taken) instead of always None, so a bot can pass it on.
- The password-change notice only informs: "Please let the client know that the password on this login needs to be changed on the supplier portal." It no longer asks for the new password to be supplied.

## [0.13.11] - 2026-11-06
### Added
- `password_change` module: one check every supplier bot calls during login to spot a forced password-change page, so it is reported as `PASSWORD_CHANGE_REQUIRED` (and SystemsLink is told) instead of a generic failure.
  - `detect_password_change(page, extra_selectors=(), extra_url_patterns=()) -> str | None`: a reason when the URL path/fragment names a password change, the page (or any frame) has a password-change form (two or more visible password fields with old/current + new/confirm, or "new password"), or its visible text says the password must be changed (ignored on a page with exactly one password field, i.e. the sign-in form). A bare "Change Password" link or heading never counts. Never raises.
  - `wait_for_password_change(page, done=..., timeout_s=10)`: polls after a submit, for single-page apps that route after `networkidle`; stops early when the bot's own logged-in check `done()` is true.
  - Call only during login, after the bot's logged-in check failed.
- `login_failure.password_change_phrase(text)`: the matching password-change phrase, or None.
### Changed
- `classify_portal_message()` also maps "password must / needs to be changed|reset|updated" and "set / create / choose a new password" to `PASSWORD_CHANGE_REQUIRED`.
- `login_failure`: login-failure notices now go to SystemsLink (`support@systems-link.com`), who contact the client, instead of to the client's portal login address. Same rules otherwise: credential kinds only (rejected / locked / password change required), never Inspired PLC or Ignite, prod only (dev: `dev_recipient` or nothing), at most once per supplier+login per `cooldown_hours`, and no team alert once SystemsLink is notified.
  - The login username no longer has to be an email address; a non-email login is notified too.
  - New optional config key `login_failure_notification.recipient` (default `support@systems-link.com`).
  - `reply_to` now defaults to none (it was `support@systems-link.com`, which is now the recipient).
  - The email names the client, supplier, login, portal and ODC job, and says what to ask the client to do for each kind. Never the password.
  - `build_client_email()` gains `client_name` and `job_id` keywords and drops `reply_to`. `DEFAULT_REPLY_TO` is replaced by `DEFAULT_RECIPIENT`.
  - The team error raised when the notice email fails now reads "login-failure notice to SystemsLink failed".
- Why: a forced password change on TGP Mygateway (ODC job 5448, Control Room job 21090) needed SystemsLink to get the client to update the password.

## [0.13.10] - 2026-10-29
### Changed
- Mapped drive letters are translated to their UNC share before any file is touched, so a runner whose service account has no drive letters mapped (or maps them to other storage) still files to the right place. The map is `file_allocation_core.unc.DRIVE_MAP` (lib-file-allocation 0.1.3, now the pinned dependency): E, I, L, M, O, Q, R, S, T, U, V, W, X, Y.
  - `file_allocation.allocate()` / `grab_all.allocate()`: `client_location` (`X:\POST RECEIVED`) is filed through the share. The returned `folder_location` / `client_filepath` keep the drive letter they were given, because `client_filepath` is stored in `ODC_scrape_data.client_file_path` and automation-odc-pdf-auto matches on its `O:\ODC_Clients` prefix.
  - `file_save_as.save()`, `grab_all.save()`: `staging_path` and `target_path`.
  - `pdf_auto_copy.copy()`: the source and `pdf_auto.base_path`.
  - `sftp_upload`: `staging_dir()`'s base, `stage()`, `staged_files()`, `SftpSession.upload()` / `upload_staged()`, `sidecar_path()` / `is_uploaded()`.
  - `login_failure.notices_dir()`: `state_dir` and `pdf_auto.base_path`.
- No signature changed; a caller passing UNC or local (`C:`) paths sees no difference.

## [0.13.9] - 2026-10-20
### Added
- A grab-all job that fails part way can be re-run.
  - `grab_all.claimed_by(job_id, tables, dsn) -> str | None`: the process_id holding the job.
  - `grab_all.release_claim(job_id, process_id, tables, dsn) -> bool`: clears `ODC_jobs.process_id` only if that process still holds it. For a run that stopped before its cycle finished: inse-toolkit lists only unclaimed jobs, so the job reappears there, and the re-run resumes the cycle.
  - Cycle heartbeat: `ODC_grab_all_cycle.process_id` / `heartbeat_at_utc` (automation-odc-electric-ireland migrations 004/005). `open_cycle(..., process_id=...)` (new keyword) and `record()` stamp it; `heartbeat(cycle, process_id, tables, dsn)` stamps it at other quiet points. Never raises: if the columns are missing it warns once and stops trying.
  - `claim_heartbeat(supplier, client_name, login_username, tables, dsn) -> CycleHeartbeat | None`: the open cycle's last process_id and age in seconds (worked out by the database). A caller can take over a claim that its holder stopped working long ago, and refuse when the cycle is closed (the job finished) or was last worked by someone else.
- Why: a failed grab-all run left `process_id` set, so the job could not be started again from the toolkit or re-claimed by a scheduled run.

## [0.13.8] - 2026-10-20
### Added
- `grab_all_progress` module: a grab-all job resumes where the last run stopped instead of starting again at the first company.
  - A cycle is one full pass over everything a login can see, keyed on supplier + client + login (`ODC_jobs.username`), not job id, because a new job row is created every day for the same login.
  - `open_cycle(supplier, client_name, login_username, job_id, tables, dsn) -> Cycle` finds the open cycle or starts one, and loads what is recorded in it.
  - `Cycle.is_done(company_name, account_reference="")` is True for `DONE`, `NO_ACCOUNTS` and `NOT_AUTHORISED`. `FAILED` is always retried.
  - `record(cycle, company_name, account_reference, status, *, bills_saved=0, job_id, process_id, tables, dsn)` writes one company (`account_reference=""`) or account result, overwriting an earlier one.
  - `close_cycle(cycle, job_id, tables, dsn)` closes it once a run reaches the end of the list; the next run starts a new cycle from the top.
  - Needs `tables["grab_all_cycle"]` and `tables["grab_all_progress"]`. The DDL is in automation-odc-electric-ireland `migrations/001`-`003`, the first consumer.
- Why: Electric Ireland's portal ends the session about 65 minutes after login, and one Horizon login has 45 companies, one with 198 accounts. Two runs (2026-10-19 and 10-20) both died in that company, each after re-checking the same 13 companies first.
- `grab_all.notify_requester(config, *, job, job_id, process_id, tables, dsn) -> bool`: emails the inse-toolkit user who started a grab-all run once it has completed. Call it only when the run finished with no errors.
  - The user is found by matching the run's Control Room job id (`process_id`) to `Titan_INSE.dbo.TOOLKIT_PORTAL_SCRAPE_ASSIST_RUN.control_room_job_id`, joined to `TOOLKIT_USER.email`. A scheduled run has no toolkit row, so nobody is emailed.
  - Subject `{supplier} Grab-all process completed`. The email gives supplier, job, and the bills and accounts this run saved (from `ODC_grab_all_data` by `process_id`, VOID excluded). Sent from `noreply_automation@inspiredenergy.co.uk`.
  - New optional config block `grab_all_notification`: `enabled` (default true; false turns it off), `sender_address`, `toolkit_runs_table`, `toolkit_users_table`.
  - Never raises: a failed lookup or send is logged at ERROR, not added to the team alert, because the run itself succeeded.
  - Also `find_requester()`, `count_saved()` and `build_completion_email()`.

## [0.13.7] - 2026-10-19
### Added
- `login_failure` module: one login-failure path for every supplier bot.
  - `handle_login_failure(errors, config, *, supplier_name, job_id, row, detail, kind, username=None, portal_url=None, client_name=None, team_alert=True)` logs one ERROR line and emails the client when the rules allow; otherwise it raises the team alert through `errors.add()` with the same wording for every supplier. A client emailed now or within the cooldown gets no team alert. Never raises; a failed client email raises the team alert plus its own error.
  - Client email rules: kind is `CREDENTIALS_REJECTED`, `ACCOUNT_LOCKED` or `PASSWORD_CHANGE_REQUIRED` (our-side faults are `OTHER`, team only); client is not Inspired PLC or Ignite (`file_allocation_core.routing.is_inspired_client`); the login username is an email address; production run (a dev run sends to `login_failure_notification.dev_recipient` if set, else nothing); not already emailed for the same supplier+login within `cooldown_hours` (default 24, tracked by a marker file under `{pdf_auto.base_path}\{LIVE|DEV}\LOGIN_FAILURE_NOTICES`, fail-closed if unreadable).
  - Sent from `noreply_automation@inspiredenergy.co.uk` with Reply-To `support@systems-link.com`, signed "Many Thanks". Never contains the password.
  - `LoginFailureKind`, `classify_portal_message()` (portal-displayed text only, never exception text) and `escalate()` for suppliers to tag why a login failed.
  - `team_alert=False` for multi-credential loops, where one credential failing is not a job failure.
- `graph_client.send_mail()` gains keyword-only `reply_to` and `sender_address`. Defaults unchanged.

## [0.13.6] - 2026-10-16
### Added
- SFTP staging in `sftp_upload`, the same pattern as `pdf_auto_copy`:
  - `staging_dir(client_name, supplier, config)` gives `{base}\{LIVE|DEV}\SFTP\{client_name}\{supplier}`. `base` is `pdf_auto.base_path`, or else the I: drive's UNC path.
  - `stage(local_path, staging)` copies via `.part` and checks the size. It raises the new `SftpStagingError`.
  - `staged_files(staging)` lists the queue, skipping `.part` files, oldest first.
  - `SftpSession.upload_staged(path)` uploads with no sidecar and deletes the copy once it is on the server.
  - `SftpSession.upload(..., sidecar=True)` gains a keyword to skip the sidecar.
- Why: bots uploaded from the client folder (`X:\ODC_Clients\...`) and swept by querying the database. A runner whose `X:` is different storage could not see bills another runner saved, so they were silently skipped. SSE Airtricity hit this on 2026-10-16: "0 of 20 ... still to upload". The staging folder is a UNC path, the same from every runner.
- One folder per supplier, so bots for the same client never sweep each other's files when they run at the same time.
- `pending_files()` and sidecars are unchanged, for callers that have not moved yet.

## [0.13.5] - 2026-10-16
### Added
- `config["sftp"]["accept_any_host_key"]` (default `false`, so behaviour is
  unchanged). `true` turns SFTP host key checking off: any key the server
  offers is accepted, nothing is pinned or saved, and `host_key` /
  `known_hosts_file` are ignored. The offered fingerprint is logged at
  WARNING on every connection. Added for the bot runners, whose network
  presents a different 2048-bit key on each connection to
  `ftp.daisyprod.systems-link.com` (the server's own key, seen from outside
  that network, is RSA 4096 `SHA256:aF9D1o4YWFBuAlkiSsPys1c4ZScBAo5roFhfSRL2HaY`).
  With it on, a bot cannot tell the real server from anything in between.
  Accepts the same true/false text as `atomic_rename`.

## [0.13.4] - 2026-10-16
### Changed
- `grab_all.allocate()` leaves the meter out of the filename. A grab-all
  bill is now named by the account and invoice number the portal shows:
  `{supplier}_{account_reference}_{utility}_{invoice_number}_{YYYYMMDD}`
  (was `{supplier}_{account_reference}_{meter_number}_{utility}_...`, with
  `UNKNOWN` for a blank meter). Same for every grab-all bot (SSE Airtricity,
  Energia, Electric Ireland). The folder is unchanged. `meter_number` is now
  optional and ignored, so existing callers need no code change. A blank
  utility still becomes `UNKNOWN`.
### Added
- `file_allocation.allocate(..., include_meter=True)`. `False` drops
  `_{meter_number}` from a non-Inspired filename. The default keeps
  account-search names unchanged.

## [0.13.3] - 2026-10-15
### Changed
- `human_in_loop` on `jobstodo.get_job_details()` rows and on
  `grab_all.get_job()` now comes from the job first:
  `COALESCE(ODC_jobs.human_in_loop, ODC_suppliers.human_in_loop)`.
  `spODC_CreateJobsAndDetails` copies `ODC_services.human_in_loop` onto
  each new job, so the flag can now be set per service; a job with NULL
  still falls back to the supplier's flag as before. The column name is
  unchanged, so callers need no code change.
- **Requires `ODC_jobs.human_in_loop`** (`TINYINT NULL`, migration
  `sql/11` in `automation-odc-accounts-and-jobs-refresh`). Present on both
  `Titan_INSE_DEV` and `Titan_INSE` (checked 2026-10-15). Against a
  database without it, both queries fail with "Invalid column name".

## [0.13.2] - 2026-10-13
### Added
- `config["sftp"]["atomic_rename"]` (default `true`, so behaviour is
  unchanged). `false` uploads straight to the final name instead of
  `<name>.part` then rename, for both FTPS and SFTP. The size check and the
  "already on the server with the same size" short-circuit still apply; a
  size mismatch removes the remote file and fails the upload as before.
  Added because the Horizon receiver on systems-link
  (`ftp.daisystg.systems-link.com`, which reports itself as
  `AWS_SFTP_1.2`) picks files up as `<name>.part`: AWS Transfer Family runs
  its post-upload processing when the upload finishes and a rename does
  not trigger it. Not yet confirmed with systems-link.

## [0.13.1] - 2026-10-09
### Changed
- Depends on `file-allocation-core` 0.1.2: an Inspired PLC/Ignite customer
  folder is renamed to the exact Sugar account name (case, Ltd/Limited, &/and
  included) before filing. No API change.

## [0.13.0] - 2026-10-09
### Added
- `sftp_upload` speaks explicit FTPS (`AUTH TLS`, then `PROT P`, via
  `ftplib.FTP_TLS`), selected by the new `config["sftp"]["protocol"]`
  (`"ftps"` or `"sftp"`). The server certificate is verified against the
  system CA store with hostname checking, and data connections reuse the
  control connection's TLS session. Upload behaviour is unchanged: `.part`,
  size check (`SIZE`), rename (`RNFR`/`RNTO`, deleting the target first if
  the server refuses to overwrite), sidecar. The sidecar now also records
  `protocol`.
### Changed
- **`protocol` defaults to `"ftps"`**, and `port` defaults to 21 for FTPS
  and 22 for SFTP. The client's dev/staging and live servers both accept
  FTPS. A caller whose `config.yaml` still has `port: 22` and no `protocol`
  must either change `port` to 21 (or remove it) or set `protocol: sftp`.
  `host_key`/`known_hosts_file` apply to SFTP only. No signature changed.

## [0.12.1] - 2026-10-09
### Changed
- Depends on `file-allocation-core` 0.1.1, which reads
  `XDRIVE_CUSTOMER_MASTER.deleted` (renamed from `folder_missing` by
  automation-x-drive-post-report migration 004) and never files into or
  renames a deleted (e.g. merged) customer row. No API change.

## [0.12.0] - 2026-10-09
### Added
- Dependency on `file-allocation-core` (lib-file-allocation v0.1.0).
### Changed
- `file_allocation.allocate()` routes through
  `file_allocation_core.routing.destination_folder`. Inspired PLC/Ignite files
  with a `sug_internal_id` on a production run (`config["env"] == "prod"`) go
  into the folder `Titan_INSE.dbo.XDRIVE_CUSTOMER_MASTER` holds for that Sugar
  account (via `config["database"]["dsn"]`), renamed first if Sugar's name has
  changed. Sugar names are made safe for Windows folder names. The customer
  tree is built only when the destination folder is missing.
- `duplicate_check` uses the shared `is_inspired_client`.
### Removed
- `sugar_id.txt` is no longer written.
- `file_allocation._INSPIRED_PROCESS_CLIENTS`, `_normalise_utility`,
  `_create_inspired_folder_structure`, `duplicate_check._INSPIRED_PROCESS_CLIENTS`.
### Fixed
- A blank customer name for an Inspired-process client raises `ValueError`
  instead of building the customer tree directly in `client_location`.

## [0.11.0] - 2026-10-06
### Changed
- Ignite now follows the Inspired PLC process exactly.
  `file_allocation.allocate()` files Ignite invoices into per-customer folders
  (`{client_location}\{company}\{INVOICE|LETTER}\NEW\{utility}`, the
  Inspired PLC filename without meter number, full folder tree and
  `sugar_id.txt`) instead of the flat monthly folder. No Ignite account has a
  `sug_internal_id`, so the company folder is named from `customer_name` and
  `sugar_id.txt` is empty.
- `duplicate_check.is_duplicate()` sends Ignite through the Inspired PLC
  query (`ODC_scrape_data` via `ODC_scrape_accounts`, plus `web_scrape_data`).

### Fixed
- `duplicate_check`'s Inspired PLC query hardcoded
  `a.client_name = 'Inspired PLC'`; it now binds the caller's `client_name`.
  The Titan collation is case-insensitive, so Inspired PLC matching is
  unchanged and a casing difference no longer silently misses.

## [0.10.0] - 2026-10-05
### Added
- `sftp_upload` module: upload filed documents to a client's SFTP server.
  Switched on per client by `config["sftp"]["clients"]` (no database
  column). `SftpSession` (one connection per run, one reconnect on a
  dropped connection, then marks itself broken), `upload()` (atomic:
  `.part`, size check, rename, plus a local `<file>.uploaded` sidecar; a
  same-size remote file counts as done), `is_uploaded()`,
  `is_enabled_for()`, and `pending_files()` (filed documents for a
  supplier/client since a date that still lack a sidecar, from
  `ODC_scrape_data` and, when configured, `ODC_grab_all_data`), for a
  next-run sweep of failed uploads. Host keys are pinned trust-on-first-use
  (or a configured `host_key`); a changed key refuses the connection.
  First consumer: `automation-odc-electric-ireland` (client Horizon).
- New dependency: `paramiko>=4.0,<6`.

### Fixed
- `pdf_auto_copy.copy()` copied production files to `{base}\prod\PDFAuto`,
  because every supplier bot sets `config["env"] = "prod"` and the env was
  used verbatim as the folder name. `spODC_job_details_UpdateStatus` queues
  `{base}\LIVE\PDFAuto` paths, so every PDF Auto upload since 2026-10-01
  failed with "cannot find the file specified". `env` now maps to the folders
  the proc uses (`prod`/`live` to `LIVE`, `dev` to `DEV`); any other value
  raises `ValueError`.
- `pdf_auto_copy.copy()` now verifies each copy (the destination exists with
  the source's size) and raises the new `PdfAutoCopyError`, an `OSError`, if
  not. A failed copy no longer lets the account reach `Downloaded` and get
  queued for a file that isn't there.

## [0.9.0] - 2026-10-01
### Added
- `grab_all` module for "grab all" jobs (`ODC_jobs.grab_all = 1`), which
  walk every account on the portal instead of looping `ODC_job_details`:
  `get_job()` (now also `LEFT JOIN`s `{suppliers}` for `human_in_loop`,
  the same way `jobstodo._SELECT_JOB_DETAILS` already does, so a grab-all
  job - which has no `ODC_job_details` row to read that flag from - can
  still decide whether to request human-assisted login), `is_grab_all_job()`,
  `claim_job()`, `is_duplicate()` (checks the new `tables["grab_all_data"]`
  table only), `allocate()` (fills blank portal values with `UNKNOWN`, then
  delegates to `file_allocation.allocate()`) and `save()` (move plus insert
  into `ODC_grab_all_data`'s own column set, VOID by inserted id). First
  consumers: `automation-odc-sse-airtricity`, `automation-odc-energia`.
  `file_save_as` is unchanged.

### Changed
- `pdf_auto_copy`'s default base path is now the UNC form of the I: drive
  (`\\inspiredenergysolutions.local\DFS\Public\!IES\BPI\Automation Team\Automated Processes\ODC`)
  instead of `I:\BPI\...`, so the copy no longer depends on the run node's
  account having I: mapped. Every supplier repo's `pdf_auto.base_path` was
  updated to match.

## [0.8.12] - 2026-09-14
### Changed
- Replaced the human-assisted-login mechanism's job-level signal:
  Control Room now has its own native "assist" feature (a node agent
  resident on each automation host) that supersedes the
  `ODC_jobs.human_wait_status`/`rdp_host`/`rdp_sessionID` DB
  signal/VNC-provisioning design entirely. See
  automation-odc-energia's `docs/lib-odc-core-requirements.md` and
  `docs/energia-human-assisted-login-control-room-contract.md` for the
  full rationale.
- **Breaking**: `human_in_loop.wait_for_human_login()` no longer takes
  `rdp_host`/`session_id`/`tables`/`dsn` - it no longer touches
  `ODC_jobs` at all. Gained a required `job_dir` parameter instead (the
  bot's own per-run job directory, e.g. `ctx.job_file.parent` from
  `automation_core.setup()`), used to write `assist.release` on every
  exit path (success, failure, timeout, or an exception from
  `is_logged_in()`) via a `finally`, replacing the old
  `jobstodo.clear_human_wait()` call.
- **Breaking**: `jobstodo.set_human_wait()`, `set_human_wait_complete()`,
  and `clear_human_wait()` (and the `HUMAN_WAIT_PENDING`/
  `HUMAN_WAIT_COMPLETE` constants) are removed entirely - inse-toolkit no
  longer reads any of the columns they wrote.
- **Breaking**: `human_in_loop.get_current_hostname()`,
  `get_current_session_id()`, `start_vnc_server()`, and
  `prepare_vnc_session()` (and the tvnserver-path/registry helpers behind
  them) are removed entirely - VNC/websockify session provisioning is now
  Control Room's node agent's own responsibility, not this bot's or
  lib-odc-core's.
### Removed
- `ODC_jobs.human_wait_status`/`human_wait_deadline`/`rdp_host`/
  `rdp_sessionID` columns, dropped via `ALTER TABLE ... DROP COLUMN`
  against both `Titan_INSE_DEV` and the live `Titan_INSE` (2026-09-14),
  confirmed via `INFORMATION_SCHEMA.COLUMNS` immediately after - nothing
  reads or writes them anymore. One stale non-NULL row on DEV (job 145,
  earlier test data stuck at `PENDING_HUMAN`) and nothing on live were
  checked beforehand; nothing of value was lost.
### Added
- `human_in_loop.request_assist(job_id, reason, job_dir)` - non-blocking,
  writes `assist.request` (`{"reason": reason}`, temp-file-then-rename)
  into `job_dir`, signalling Control Room's node agent that this job needs
  a human-assisted session. Callable before `page.goto()`, unlike the old
  single combined call, so the node agent's own VNC provisioning can
  overlap with the browser's navigation instead of happening strictly
  after it.
- `human_in_loop.release_assist(job_id, job_dir)` - writes
  `assist.release` (empty file) into `job_dir`. Called automatically from
  `wait_for_human_login()`'s own `finally`.
### Known limitations
- The exact `assist.request`/`assist.release` file names, JSON schema, and
  atomicity approach are this library's best-effort implementation of a
  protocol described secondhand (not yet confirmed against Control Room's
  own API/node-agent docs) - see
  `docs/lib-odc-core-requirements.md` item 6 in automation-odc-energia.
- `release_assist()`'s guarantee only covers this process exiting through
  its own Python call stack; a hard kill (crash, `SIGKILL`, power loss)
  before that line runs writes nothing. Closing that gap needs Control
  Room's node agent to independently detect a dead bot process - outside
  this library's own reach. See `docs/lib-odc-core-requirements.md` item 4.

## [0.8.11] - 2026-09-11
### Fixed
- `start_vnc_server()`'s port poll timing out - `tvnserver -run` has no
  built-in notion of listening on `VNC_PORT_BASE + session_id` on its own;
  confirmed live that with no `RfbPort` registry value set, it listens on
  the plain default (5900) regardless of session, so a poll of the
  session-specific port (e.g. 5908) reliably timed out. Added
  `human_in_loop._set_tvnserver_port()`, writing `RfbPort` (`REG_DWORD`)
  under `HKCU\Software\TightVNC\Server` before launching - confirmed live
  this actually redirects the listener to the requested port. Also added
  `human_in_loop._stop_existing_tvnserver()`: a second `-run` while an
  instance is already active does not pick up a newly-written port on its
  own (confirmed live - it's a no-op), so a stale instance from an earlier
  attempt is now stopped first.

## [0.8.10] - 2026-09-11
### Fixed
- `start_vnc_server()` raising `FileNotFoundError` on a real run node with
  TightVNC installed - a bare `"tvnserver"` string only resolves via
  `subprocess`'s own `PATH` search, not the Windows "App Paths" registry
  key TightVNC's installer actually registers itself under. Added
  `human_in_loop._resolve_tvnserver_path()`: tries the new
  `ODC_TVNSERVER_PATH` environment variable, then that registry key, then
  TightVNC's default install locations, before falling back to the
  original bare `"tvnserver"` string.

## [0.8.9] - 2026-09-11
### Added
- `human_in_loop.get_current_session_id() -> int` - reads the run node's
  own Windows session id via `kernel32.ProcessIdToSessionId()` (stdlib
  `ctypes`, no new dependency). The toolkit needs this to build a job's VNC
  join URL as `5900 + session_id`, since a single `rdp_host` can run more
  than one session at once.
- `ODC_jobs.rdp_sessionID` (`INT`), on both `Titan_INSE_DEV` and the live
  `Titan_INSE`, holding this value.
- `human_in_loop.start_vnc_server(session_id, timeout_s=10.0) -> bool` -
  fire-and-forget launch of `tvnserver -run`, then polls
  `127.0.0.1:5900 + session_id` every 0.5s until it accepts a connection or
  `timeout_s` elapses (returns whether it did). Call this before launching
  the browser for any `human_in_loop=1` supplier, so the VNC session the
  toolkit's join URL points at is confirmed up, not just "probably
  starting".
- `human_in_loop.prepare_vnc_session(human_in_loop_flag, timeout_s=10.0) ->
  tuple[str, int] | None` - the fully generic pre-browser-launch step for
  any `human_in_loop=1` supplier: pass it a job row's `human_in_loop`
  value, get back `None` (falsy - nothing to prepare) or `(rdp_host,
  session_id)` (truthy - already resolved and the VNC server already
  started/confirmed). Wraps `get_current_hostname()`/
  `get_current_session_id()`/`start_vnc_server()` in one call, so a
  supplier project no longer needs to hand-roll that sequence itself.
### Changed
- `jobstodo.set_human_wait(job_id, timeout_s, rdp_host, session_id, tables,
  dsn)` - gained the required `session_id` parameter (breaking). Writes it
  to `rdp_sessionID`; `clear_human_wait()` nulls it again on a
  failure/timeout exit, matching `rdp_host`'s own lifecycle.
- `human_in_loop.wait_for_human_login(page, is_logged_in, job_id,
  timeout_s, rdp_host, session_id, tables, dsn, config,
  started_message=...)` - matching signature change (breaking).

## [0.8.8] - 2026-09-10
### Changed
- Reverted the human-assisted-login mechanism from RDP back to VNC
  (host-only), after tracing a live `human_in_loop.get_rdp_password()`
  failure back to the actual toolkit transport, which needs only a
  hostname - no username, no password.
- `jobstodo.set_human_wait(job_id, timeout_s, rdp_host, tables, dsn)` -
  dropped the `rdp_username`/`rdp_password` parameters (breaking).
- `human_in_loop.wait_for_human_login(page, is_logged_in, job_id,
  timeout_s, rdp_host, tables, dsn, config, started_message=...)` -
  matching signature change (breaking).
### Removed
- `human_in_loop.get_current_windows_username()` (0.8.4) and
  `human_in_loop.get_rdp_password()` (0.8.6) - no longer needed; VNC
  requires neither a username nor a password.
- `ODC_jobs.rdp_username`/`rdp_password` columns, dropped via
  `ALTER TABLE ... DROP COLUMN` against both `Titan_INSE_DEV` and the live
  `Titan_INSE` - nothing populates them any more, so they no longer exist
  rather than sitting unused. `rdp_host` is unaffected.

## [0.8.7] - 2026-09-10
### Added
- `human_in_loop.get_current_hostname()` - a thin `socket.gethostname()`
  wrapper for building the `rdp_host` argument to `wait_for_human_login()`,
  completing the set of three `rdp_*` helpers alongside
  `get_current_windows_username()` (0.8.4) and `get_rdp_password()` (0.8.6).
  Not a new capability - `automation-odc-energia`'s `main.py` had been
  calling `socket.gethostname()` inline for this since before the module
  existed - but it was never centralised here when the other two were
  added, despite that repo's own code comment arguing for exactly that
  ("every human_in_loop=1 supplier sources it the same documented way").

## [0.8.6] - 2026-09-10
### Changed
- `human_in_loop.get_current_windows_username()` now returns the account
  domain-qualified, `DOMAIN\username`, instead of the bare username -
  confirmed against a live RDP connection panel expecting exactly that
  form (e.g. `INSPIREDENERGYS\svc.UATbotrunner01`). `getpass.getuser()`
  alone only returns the bare name (from the `USERNAME` environment
  variable, which carries no domain); this now prepends `USERDOMAIN`, the
  environment variable Windows sets alongside it for exactly this purpose.
  Falls back to the bare username if `USERDOMAIN` is unset.
### Added
- `human_in_loop.get_rdp_password()` - the password half of
  `get_current_windows_username()`'s problem, but with no OS-derivable
  answer: Windows does not let a process read back its own logon password.
  Reads, in order of precedence, the `ODC_RDP_PASSWORD` environment
  variable, or a JSON object with an `rdp_password` key at
  `%APPDATA%\Inspired\rdp-credentials.json`. Mirrors
  `automation-odc-energia`'s `.claude/cr.py:settings()` - the org's only
  other precedent for a secret scoped to one specific machine rather than
  the whole team (`team.yaml` is the wrong shape: every RDS machine has a
  different account and password). Whatever provisions the run node -
  creates the local Windows account, sets its password - must write that
  same value to one of these two places; this function only reads it back
  and cannot discover or create the password itself. Raises `ValueError`
  if neither source has a value.

## [0.8.5] - 2026-09-09
### Changed
- `jobstodo.set_human_wait_complete()` no longer nulls `rdp_host`/
  `rdp_username`/`rdp_password` - it now only writes
  `human_wait_status = 'COMPLETE'`, leaving those columns (and
  `human_wait_deadline`) exactly as `set_human_wait()` wrote them. Found
  while testing v0.8.4: with `COMPLETE` now a persistent state, the RDP
  fields being nulled in the same update meant a completed row showed
  `COMPLETE` with the RDP details already gone, which the poller/audit use
  case needs visible. Requested directly: only `human_wait_status` should
  change once the reCAPTCHA is resolved; nothing else gets cleared.
  **Security note**: this means a successfully completed row's plaintext
  RDP password can now sit in Titan indefinitely, since nothing clears it
  automatically once `set_human_wait_complete()` runs - only
  `clear_human_wait()` still nulls it, and that is no longer called
  automatically on a success path (since 0.8.4). A caller that wants the
  credential eventually removed needs to call `clear_human_wait()` itself
  once it's done with the row.

## [0.8.4] - 2026-09-09
### Changed
- `human_in_loop.wait_for_human_login()` no longer calls
  `jobstodo.clear_human_wait()` after a successful login.
  `human_wait_status = 'COMPLETE'` is now a **persistent terminal state**,
  not a transient one - previously the row was cleared back to `NULL`
  moments after `COMPLETE` was written (the finally block ran
  unconditionally), leaving a poller's toolkit too small and racy a window
  to reliably observe `COMPLETE` and react. `clear_human_wait()` now only
  runs on a failure or timeout exit, where `COMPLETE` was never written in
  the first place, resetting the row straight to `NULL` from
  `PENDING_HUMAN`. A caller that wants a completed row eventually reset to
  `NULL` for some other reason may still call `clear_human_wait()` itself -
  it just no longer happens automatically as a follow-up to
  `set_human_wait_complete()`. `jobstodo.set_human_wait_complete()` and
  `clear_human_wait()`'s docstrings, and the module-level `human_wait_status`
  lifecycle comment in `jobstodo.py`, are updated to state this explicitly.
### Added
- `human_in_loop.get_current_windows_username()` - a thin `getpass.getuser()`
  wrapper for building the `rdp_username` argument to `wait_for_human_login()`
  from the Windows account the bot's own process is actually signed in as,
  rather than a static per-supplier config value. The human-assisted RDP
  session needs to connect as that same account to reach the desktop the
  bot is actually driving; a config value can drift once RDS machines are
  assigned dynamically per run.
- `wait_for_human_login()` gains a `started_message` parameter (trailing,
  defaulted to the existing generic wording as `DEFAULT_STARTED_MESSAGE` -
  non-breaking for existing positional call sites) so a caller can override
  the "started" banner text with a portal-specific instruction (e.g.
  "resolve the reCAPTCHA challenge") instead of this library's generic
  "please log in" wording. Only the started banner is overridable this way;
  the "taking over"/"no response" banners stay fixed generic text.

## [0.8.3] - 2026-09-09
### Fixed
- `human_in_loop`'s confirm-button signal now uses a DOM attribute
  (`element.dataset.confirmed`), not a `window.*` global. Found in live
  testing against `automation-odc-energia` immediately after 0.8.2: a human
  clicked "I'm logged in" (confirmed by the button's own text visibly
  updating), but `human_wait_status`/the wait itself never progressed - the
  heartbeat log kept showing `confirm_button_clicked=False` indefinitely.
  Root cause: `automation-odc-energia` drives the browser via `patchright`,
  a stealth-patched Playwright fork used specifically to avoid tripping
  this portal's reCAPTCHA bot detection. Patches like this commonly route
  injected scripts (`add_init_script`) through an isolated JS world to hide
  automation fingerprints from the page. The DOM is shared across worlds
  (so the button rendered and its own `textContent` update was visible),
  but a `window.*` global set inside that isolated world is not reliably
  visible to a separate `page.evaluate()` call reading it back - so the
  click was genuine but its signal never reached the poll loop. DOM state
  has no such isolation, so switching the flag to a DOM attribute removes
  this failure mode regardless of the exact stealth-patching mechanism in
  use.

## [0.8.2] - 2026-09-09
### Fixed
- `human_in_loop.wait_for_human_login()`'s poll loop no longer treats
  `is_logged_in(page)` as an equal, independent trigger alongside the
  confirm button - only the button click ends the wait successfully now.
  Found in live testing against `automation-odc-energia`: the "Automation
  taking over" banner (and the bot resuming control) could fire before a
  human had actually clicked "I'm logged in", because a URL/DOM-based
  marker can read as "logged in" on an intermediate page mid-login (e.g.
  during a reCAPTCHA redirect) - exactly the ambiguity the original
  `automation-odc-energia` code's own docstring flagged as "not fully
  confirmed against the live portal" when this was ported into 0.8.1's new
  `human_in_loop` module. `is_logged_in(page)` is still called every poll
  tick and logged at each heartbeat, now purely as a diagnostic - not as a
  second way to end the wait.

## [0.8.1] - 2026-09-09
### Changed
- `jobstodo.set_human_wait()` gains three new **required** parameters -
  `rdp_host`, `rdp_username`, `rdp_password` - inserted between `timeout_s`
  and `tables`. This is a breaking signature change from 0.8.0; no consumer
  had pinned to 0.8.0 yet (its wheel was never cut - see Outstanding TODOs),
  so nothing downstream needs a compatibility shim, but `automation-odc-energia`
  Phase 3's call site needs updating before it can take this version.
- `human_wait_status`'s vocabulary changes from a single `WAITING_FOR_HUMAN`
  sentinel to a three-state lifecycle - `NULL` -> `jobstodo.HUMAN_WAIT_PENDING`
  (`"PENDING_HUMAN"`) -> `jobstodo.HUMAN_WAIT_COMPLETE` (`"COMPLETE"`) ->
  `NULL` - see the new `set_human_wait_complete()` entry below.
- `jobstodo.get_job_details()` now left-joins the pre-existing `ODC_suppliers`
  table on `ODC_jobs.supplier_id` and returns its `human_in_loop` column
  (nullable `tinyint`) on every row. **Breaking for every existing caller**,
  not only human-wait/RDP suppliers: `tables` now requires a `suppliers` key.
### Added
- `ODC_jobs` gains three more nullable columns - `rdp_host`, `rdp_username`,
  `rdp_password` - written by `set_human_wait()` and cleared by
  `clear_human_wait()` alongside `human_wait_status`/`human_wait_deadline`.
  The human-assisted-login signal added in 0.8.0 turned out to need these to
  be useful at all: the login flow it signals for is itself an RDP session
  onto a per-job RDS machine, and the polling toolkit has no other way to
  learn which machine or login to use. Stored in plaintext, the same pattern
  already used for portal credentials in `ODC_credentials`/
  `ODC_job_details` - but flagged as a higher-privilege credential than a
  portal login. Combined with 0.8.0's DDL into one `ALTER TABLE` request -
  see spec §4.2. Confirmed applied to both `Titan_INSE_DEV` and the live
  `Titan_INSE` directly via `INFORMATION_SCHEMA.COLUMNS`.
- `jobstodo.set_human_wait_complete(job_id, tables, dsn)` - writes
  `human_wait_status = HUMAN_WAIT_COMPLETE` and nulls the three `rdp_*`
  columns, the cue for a poller's toolkit to disconnect the RDP session.
  Call it once the caller's own wait loop confirms the human actually
  finished logging in (detecting that is the caller's concern, not this
  library's). `clear_human_wait()` still needs calling afterwards on every
  exit path regardless of whether this new function was reached, exactly as
  before - it nulls all five columns together, keeping the
  plaintext-in-Titan window no longer than the wait itself and often
  shorter now that `set_human_wait_complete()` nulls the RDP fields as soon
  as the wait concludes successfully.
- New `human_in_loop` module: `wait_for_human_login(page, is_logged_in,
  job_id, timeout_s, rdp_host, rdp_username, rdp_password, tables, dsn,
  config) -> bool`. Generalises `automation-odc-energia`'s Phase 3 mechanism
  (on-page banner, an injected "I'm logged in" confirm button, a poll loop)
  for any supplier flagged by the new `human_in_loop` column above, and owns
  the full `set_human_wait()`/`set_human_wait_complete()`/`clear_human_wait()`
  sequencing internally - a caller supplies only `is_logged_in(page)`, the
  one genuinely portal-specific piece (e.g. a post-login URL/DOM marker).
  See spec §3.2a.
### Removed
- `human_wait_started_at` (added in 0.8.0, never applied to a real
  database) - nothing read it; only `human_wait_deadline` is needed to
  decide when a wait has timed out.

## [0.8.0] - 2026-09-07
### Added
- `jobstodo.set_human_wait(job_id, timeout_s, tables, dsn)` /
  `jobstodo.clear_human_wait(job_id, tables, dsn)` - a job-level "waiting for
  a human-assisted login" signal on three new nullable `ODC_jobs` columns
  (`human_wait_status`, `human_wait_started_at`, `human_wait_deadline`),
  requested as an additive schema change on `Titan_INSE`/`Titan_INSE_DEV`.
  Separate from `ODC_job_details.status` (§4.1 of the spec): that vocabulary
  is per-account and only meaningful once a supplier's `search()` starts,
  whereas a human-assisted login wait happens once per job, before any
  account is individually processed - there is no `job_details_id` to attach
  a per-account status to at that point. `human_wait_deadline` is computed
  from `SYSUTCDATETIME()` server-side so a poller never needs to separately
  know the caller's configured timeout. First consumer: `automation-odc-energia`
  Phase 3 (noVNC human-assisted login for a reCAPTCHA-gated portal). See
  spec §4.2.

## [0.7.0] - 2026-08-21
### Fixed
- Inspired PLC file allocation now names the company folder from the
  SugarCRM account name resolved via `sug_internal_id`, instead of the
  free-text `ODC_job_details.customer_name`. Two jobs for the same company
  with differently-typed `customer_name` values used to land in two
  different folders; they now land in the one SugarCRM-resolved folder.
  `sugar_id.txt` is now seeded with the real id instead of being left empty.
### Added
- New `sugar_client` module: `get_company_name(sug_internal_id, dsn)` looks
  up `accounts.NAME` in SugarCRM (`DSN=Sugar Corp`, MySQL) by internal id.
- `jobstodo._SELECT_JOB_DETAILS` now inner-joins `scrape_accounts` on
  `scrape_accounts_id` and returns `sug_internal_id`, for every client, not
  just Inspired PLC. A `job_details` row with no matching `scrape_accounts`
  row is now excluded from the result (previously included).
- `file_allocation.allocate()` gains an optional `sug_internal_id` parameter
  (default `None`, backward compatible) and falls back to the old
  `customer_name`-keyed folder when it is absent, or when the caller's
  config has no `sugar.dsn`, or when the SugarCRM lookup misses.
- New config key `sugar.dsn` (see README "Expected config shape").

## [0.6.0] - 2026-08-07
### Added
- `updatejobdetails.VALID_STATUSES` gains `REQUIRES RETRY` and
  `MISSING PARENT`, needed by the EDF Energy port's parent/child account
  grouping (a parent reference umbrella covering several `ODC_job_details`
  rows for individual meters). `REQUIRES RETRY` is for a failure that
  should not be treated as permanently `FAILED`/`ERROR`; `MISSING PARENT`
  is for a row searched under a parent account reference where the portal
  says the actual document lives under a specific child account instead.
  Neither is re-fetched automatically by `jobstodo.get_job_details()` for a
  single-credential job - only `pending` rows are re-queried - so a caller
  relying on either status being retried needs its own mechanism to reset
  the row back to `pending`.

## [0.5.0] - 2026-08-04
### Added
- New `db` module: `db.run(dsn, work)` opens a trusted DSN connection, runs a
  unit of work and retries it on transient SQLSTATEs only (`08001`, `08S01`,
  `HYT00`, `HYT01`, `40001`), 4 attempts with 1s/3s/9s backoff. `db.connect(dsn)`
  is a context manager that retries just the connect, for callers that cannot
  express their work as a replayable callable. Anything else, a syntax error or
  a constraint violation, still surfaces on the first attempt.
### Changed
- `jobstodo`, `duplicate_check`, `updatejobdetails` and `file_save_as` now go
  through `db.run()` instead of calling `pyodbc.connect()` directly. Every ODC
  bot runs for hours against Jupiter over the corporate network, so a momentary
  DBNETLIB drop used to cost whatever account was in flight: on 2026-08-02 a
  Pozitive Energy run lost accounts to `('08001', ... SQL Server does not exist
  or access denied ... ConnectionOpen (Connect()))` raised inside
  `duplicate_check.is_duplicate()`, and to `('HYT00', ... Login timeout
  expired)` raised inside `updatejobdetails.update()`. Replaying these units is
  safe: a transient SQLSTATE means nothing was committed, and `file_save_as`
  keeps its `shutil.move` outside the retry so only the insert is replayed.
- `__init__.__version__` was left at `0.4.0` while `pyproject.toml` said
  `0.4.1`; both now read `0.5.0`.
- Tests for the four DB modules patch `odc_core.db.pyodbc.connect` rather than
  each module's own `pyodbc`, which those modules no longer import.

## [0.4.1] - 2026-07-31
### Fixed
- `graph_client` no longer parses digits out of HTML markup as if they were the
  OTP. Graph returns the HTML alternative of the OTP mail by default, and the
  Wave code is wrapped in a styled element - `Your one-time code is: ... <div
  style="color:#202020">965206</div>` - so the 4-8 digit search matched the hex
  colour `202020` on **every** run and the portal rejected it as an invalid
  code. `_list_recent_messages()` now sends
  `Prefer: outlook.body-content-type="text"`, and `_parse_otp_from_body()`
  strips tags, unescapes entities and collapses whitespace before matching, so
  it is correct even if an HTML body arrives anyway (and tolerates a marker
  broken across tags).

## [0.4.0] - 2026-07-30
### Fixed
- `file_save_as.save()` no longer pre-escapes apostrophes before binding them
  as pyodbc query parameters. Values were being double-escaped, so a customer
  name like `Sainsbury's` was stored in `ODC_scrape_data` as `Sainsbury''s`.
  The `VOID` lookup used the same escaping, so both were changed together.
- `graph_client._parse_otp_from_body()` returns `""` instead of the raw
  remaining body text when no 4-8 digit group is found. Previously any email
  containing `body_start` ended the poll loop and returned body text as if it
  were the OTP; `read_otp_code()` now keeps polling.
- Replaced two silent `except Exception: pass` blocks in `browser_helpers`
  with `logger.debug(..., exc_info=True)`, per team-instructions section 11.
### Changed
- Runtime dependencies use minimum-version floors (`pyodbc>=5.3`, `msal>=1.31`,
  `requests>=2.32`) instead of exact pins, matching `lib-core`. Exact pinning
  belongs in the consuming supplier project's `requirements.txt`.
- Added `from __future__ import annotations` to all nine modules and completed
  the type hints on `jobstodo.get_multi_credentials()`.
- `__all__` no longer lists `__version__`, matching `automation_core`.
### Added
- `lib-odc-core-spec.md` - canonical functional/technical spec, mirroring
  `lib-core-spec.md`. `RELEASING.md` now requires keeping it current.
- `CLAUDE.md` `## Migrations` section (required by team-instructions section 5)
  and four new `## Known Gotchas` entries.
- `.cursor/team-instructions.mdc`, copied from `lib-core`.
- Test coverage for `browser_helpers.take_error_screenshot()` and
  `move_mouse_toward()`; hardened the OTP timeout test against a brittle
  fixed `time.time()` sequence.

## [0.3.0] - 2026-07-30
### Changed
- Migrated package layout to `src/odc_core` (setuptools `src`-layout), matching
  `lib-core`/`automation_core`. Import path (`import odc_core`) is unchanged.
- Added `__version__` to `odc_core/__init__.py`, kept in sync with `pyproject.toml`.
- Added `[project.optional-dependencies] dev` (`pytest`, `pytest-mock`) and
  `[tool.pytest.ini_options]` to `pyproject.toml`.
### Added
- Full `pytest` suite under `tests/` covering all 9 modules, mocking
  `pyodbc`/`requests`/`msal`/Playwright at the call site (no real DB/HTTP/browser).
- `RELEASING.md` manual release runbook, mirroring `lib-core`'s.

## [0.2.0] - 2026-07-29
### Added
- `duplicate_check.py` - fuller "already downloaded" check, with an
  `inspired plc` branch cross-checking `ODC_scrape_accounts`/`web_scrape_data`.
- `validate_username.py` - basic username sanity check before login.
### Removed
- Wave's `file_save_as.is_already_downloaded()` (a narrower duplicate of
  `duplicate_check.is_duplicate()`), removed in favour of the new module.

## [0.1.0] - 2026-07-29
### Added
- Package created, porting `shared_resources/` from the legacy
  `supplier_web_scrape` Automation Anywhere framework into an installable,
  config-driven library: `jobstodo`, `file_allocation`, `file_save_as`,
  `updatejobdetails`, `graph_client`, `browser_helpers`, `pdf_auto_copy`.
