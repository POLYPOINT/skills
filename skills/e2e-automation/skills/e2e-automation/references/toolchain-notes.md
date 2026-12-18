# Toolchain notes — known quirks of concrete tools

The rest of this skill is tool-neutral. This is the only file that names concrete tools. A section applies only
when `profile.md` binds a role to the tool named in its heading; skip the others.

Every note is experience from one effort in late 2026. Tools change. **Verify a note with one small probe before
you rely on it**, and correct or delete it here when it no longer holds. When the profile binds a role to a tool
that has no section yet, add one as you learn its quirks: symptom first, then the workaround.

## Test-management tool: Qase (through its connector)

| Quirk                                                                                                                                                                                    | Workaround                                                                                                                                                 |
| ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------- |
| A step text whose first line is `Scenario Outline:` or `Scenario:` fails with an internal error, and the error fails the whole bulk call                                                 | Start step texts with the first Given line. Probe one case of each shape before any bulk write                                                             |
| `Examples:` tables are silently dropped from steps                                                                                                                                       | Keep the `<placeholders>` in the steps. Put the table in the description, under the line "Scenario Outline: run the steps once per example row."           |
| The search index lags behind writes, and behind filters on the automation field (832 of 1,016 cases found right after writing)                                                           | Read back through plain listing with paging and filter locally                                                                                             |
| An update is rejected without the title                                                                                                                                                  | Send the unchanged title with every update                                                                                                                 |
| There is no bulk endpoint for the automation field                                                                                                                                       | One write per case, each read back; queue them in a file                                                                                                   |
| Reading a case does not return its external issue links                                                                                                                                  | Keep the links in the local case files; do not infer "no link" from a read                                                                                 |
| Enum values are accepted as label or as numeric id                                                                                                                                       | Use one form, and check the result by read-back                                                                                                            |
| The connector may be unavailable inside sub-agents, can drop in the middle of a session (every 30 to 60 minutes in one effort), and after a licence switch returns only in a new session | Queue writes in a file. Apply from the main session. A freshly started delegated session has a fresh connection. If it stays down, the owner reconnects it |
| Defects are created from a failed result                                                                                                                                                 | A red labelled `KNOWN` must not create a new defect: link it to its ticket instead                                                                         |
| Screenshots and traces can be attached to results                                                                                                                                        | Send evidence paths only and keep upload opt-in: such files hold live session data                                                                         |

## Automation framework: Playwright

| Quirk                                                                                                                                    | Workaround                                                                                                                           |
| ---------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------ |
| A browser context created inside a test inherits the file-level stored sign-in state. A second actor was silently signed in as the first | Give the new context an explicitly empty stored state                                                                                |
| Traces record typed values, cookies and page snapshots                                                                                   | Discard the trace of every test that types a secret or injects a session; do not publish traces by default                           |
| Request routing cannot intercept a redirect                                                                                              | Route the request that causes the redirect, fetch it without following redirects, read the `Location` header, then navigate yourself |
| Listing tests can have side effects when the configuration creates run folders                                                           | Know this before you use a listing as an offline check; keep folder creation out of the configuration where you can                  |
| Hidden pages of a single-page application stay in the document                                                                           | Filter locators to visible elements                                                                                                  |
| Overlay panels render outside their container                                                                                            | Scope to the overlay; match by role and accessible name                                                                              |
| An option's accessible name may include an icon's alternative text                                                                       | Match the label element, or use a name pattern that allows the prefix                                                                |
| Automatic retries hide flaky tests and repeat sign-ins                                                                                   | `retries: 0`. Start with one worker; add slots only when casts are isolated                                                          |
| Browser engines are installed per machine                                                                                                | Install the engines as part of runner setup; a new runner had none                                                                   |

## Environment provisioner: DeployMate

| Quirk                                                                                                          | Workaround                                                                                                                |
| -------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------- |
| Only the owner identity can delete an environment; an administrator can only schedule a later destroy          | The pipeline's service identity owns its clones, waits for each destroy, and sweeps its own orphans at the start of a run |
| A cancel takes effect only after the current provisioning step                                                 | Teardown polls until the environment is gone, and deletes again if it reached a final state meanwhile                     |
| "Done" is not "healthy": services can be dead on a finished environment                                        | Run the readiness checks (every service registered and passing its health check) before any seed                          |
| The template reuse check cannot see the seed bundle, so a refresh after a seed change silently reuses old data | Force a refresh after every seed change                                                                                   |
| A refresh refuses a run whose seed step crosses midnight                                                       | Start the refresh early enough that seeding ends on the same day                                                          |
| Clones of a hook-built template keep the builder's mail domain                                                 | Give each clone its own sign-in identifier (`references/06-environments-and-seed.md`)                                     |
| A clone request must repeat track, version and stage, and must carry no seed configuration                     | Build the clone request from the template's record, not from the template's create request                                |
| A time-to-live extension adds to the current value, up to a hard cap                                           | Compute the new end before asking the owner; do not extend "to be safe"                                                   |
| A stop rotates the external address                                                                            | Switch automatic stop off for the length of a run; refresh allow-lists after a start                                      |
| Quotas apply per owner and to environments in flight                                                           | Plan the number of parallel clones against both; ask for a raise before the first full run                                |
| The build hook must be reported on every path, or the revision stays "building"                                | Report failure from the failure and cancel paths as well; then delete the failed revision                                 |
| A template cannot be deleted, only its revisions                                                               | Retire and delete old revisions; expect empty template records to remain                                                  |
| Credentials of an environment are revealed once                                                                | Write them straight into a file only the user can read; never to the console                                              |

## CI system and repository host: Azure DevOps

| Quirk                                                                                                                        | Workaround                                                                                                |
| ---------------------------------------------------------------------------------------------------------------------------- | --------------------------------------------------------------------------------------------------------- |
| A stage cannot be retried while later stages of the same run are waiting or running                                          | Queue a new run with only that profile                                                                    |
| Environment checks for business hours default to weekdays                                                                    | Set the days explicitly when runs happen at the weekend                                                   |
| A pipeline in one project can use repositories of another through repository resources                                       | The build identity needs read access to each repository, and the job authorisation scope must allow it    |
| Variable groups, environments, secure files and agent pools belong to one project                                            | Create them in the project that runs the pipeline; keep the logic in templates inside the test repository |
| A small number of organisation-wide parallel slots is shared with every other pipeline (a weekday run held 3 of 6 for hours) | Run on quiet days by default; say so when a weekday run is requested                                      |
| A definition error shows only when a run starts                                                                              | Preview the pipeline definition through the service's preview call before queueing                        |
| A run uses the repository state of the moment it was queued                                                                  | A fix pushed later needs a new run                                                                        |
| Pull request descriptions are limited to 4,000 characters                                                                    | Keep the description short; link to a file in the branch                                                  |

## Requirements tracker and wiki: Jira and Confluence

| Quirk                                                                                           | Workaround                                                                                                                  |
| ----------------------------------------------------------------------------------------------- | --------------------------------------------------------------------------------------------------------------------------- |
| Page exports can lose rendered status icons (a fallback format was served after a server error) | State the fidelity of each export; never infer "not tested" from a missing icon                                             |
| Pages may contain clear-text passwords                                                          | Replace them with `[redacted]` when saving a page; report it; recommend rotation, because the page history keeps old values |
| Creating an issue through the connector fails or lands wrong without the team's required fields | Record the required fields, the sprint and the label in the profile; read the issue back after creating it                  |
| A workflow transition may clear fields (the assignee was cleared on close)                      | Read the issue back after a transition                                                                                      |
| The connector may fail to load                                                                  | Wait a minute, try once more, then stop and report; do not work without the pages                                           |

## Agent host

| Quirk                                                                          | Workaround                                                                                   |
| ------------------------------------------------------------------------------ | -------------------------------------------------------------------------------------------- |
| Session timers may not fire in some hosts, and die with the session everywhere | A background waiter that ends on its own; due items written in the hand-over                 |
| Background waiters have a time cap (about two hours)                           | End the waiter before the cap (110 minutes); re-arm the next one first on every wake-up      |
| Connectors belong to one session                                               | Queue writes in a file; apply them from the main session or a fresh one                      |
| Sub-agents may be refused file writes or connectors                            | The agent returns the content as an appendix of its final message; the orchestrator saves it |
| A pending permission prompt stops unattended work without any error            | No command that could prompt during an unattended stretch                                    |
| A background or compound command from an agent may be refused                  | Run the one-case runner in the foreground, as one plain command                              |
| Copying from the terminal display drops text in wrapped lines                  | Paste blocks with lines of at most about 75 characters; verify the saved file                |

## Shell and remote traps

| Quirk                                                                                                                       | Workaround                                                                                     |
| --------------------------------------------------------------------------------------------------------------------------- | ---------------------------------------------------------------------------------------------- |
| macOS has no `timeout` command (exit 127)                                                                                   | Every helper that can hang bounds itself                                                       |
| zsh does not split an unquoted variable into words; a lock helper created one lock named after two keys                     | Use a tested helper, or run it under `bash -c`                                                 |
| PowerShell reading a script from standard input over SSH waits for a trailing blank line, and answers with carriage returns | Send files instead (about one second more per call, no hangs); strip `\r` before exact matches |
| A remote database wrapper returned no exit code and continued after errors                                                  | Return the real exit code; treat error prefixes in the output as failure                       |
| launchd refuses to run scripts from some user folders such as Downloads (exit 126)                                          | Keep pipeline scripts in a normal path                                                         |
| A quiet text search (`grep -q`) ends a pipe early and fails the step under strict pipe failure mode                         | Test report scripts with real artifacts; avoid early-exit commands inside such pipes           |
| Command echo (`set -x`) prints keys into CI logs                                                                            | Never enable it around a secret                                                                |
