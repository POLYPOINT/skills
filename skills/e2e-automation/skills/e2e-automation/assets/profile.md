<!-- Project profile. The orchestrator fills it during `/e2e-automation setup` (derive first, ask for the gaps); the owner confirms it. Lives at <e2e-root>/profile.md. It never holds a secret, only where secrets are kept. -->

# E2E profile — <project>

Last confirmed by the owner: <date>. Derived from: <agent docs, build files, pipeline definitions, …>.

## Applications in scope

| Application | What it is | Repository and path | Read at ref                | Notes                                               |
| ----------- | ---------- | ------------------- | -------------------------- | --------------------------------------------------- |
| <name>      | <one line> | <repo/path>         | <branch or ref, read-only> | <embedded in a host application? companion client?> |

## Toolchain binding

| Role                      | Tool            | How to reach it                                         | Who has access                   |
| ------------------------- | --------------- | ------------------------------------------------------- | -------------------------------- |
| Test-management tool      | <tool>          | <connector or API; container or project key>            | <people; agents through …>       |
| Requirements tracker      | <tool>          | <connector; project keys; keys that must not be opened> | <…>                              |
| Legacy test documentation | <tool or files> | <root page or path>                                     | <…>                              |
| Automation framework      | <tool>          | <version; where the harness lives>                      | —                                |
| Companion client(s)       | <client>        | <how it is driven; single session?>                     | <…>                              |
| Environment provisioner   | <tool>          | <API or CLI; which identity>                            | <who may create, who may delete> |
| Identity provider         | <tool>          | <sign-in entry; lockout policy>                         | —                                |
| CI system                 | <tool>          | <project; pipeline names; runner pool>                  | <who may queue>                  |

Sections of `references/toolchain-notes.md` that apply: <list, or "none yet">.

## Test-writing standard

<Link or path to the organisation's standard | "default in `references/03-cases.md`">. Language of case texts: <language>.

## E2E root

Path: <path>. Repository: <name>. Long-lived branch: <branch> (never pushed directly). Work branch: <branch>.

## Shared stages and their hazards

| Stage   | Sends real messages?                 | Wipe or reset endpoints (never call) | Stage-wide switches shared with others | Deployment window          | Who else uses it |
| ------- | ------------------------------------ | ------------------------------------ | -------------------------------------- | -------------------------- | ---------------- |
| <stage> | <yes: text, mail, push / no: mocked> | <paths>                              | <mocks, global rules, flags>           | <daily from–to, time zone> | <teams>          |

Is a window for stage-wide changes announced to other teams? <yes: where / no>, decided by the owner on <date>.
Dead mail domain for test users: <domain>. Where sent messages can be checked: <stage-side log or in-product record>.

## Environment provisioner facts

- Limits: <per owner> environments, <in flight> at once. Cost: <amount> per environment-day.
- Time-to-live: default <n> days, cap <n> days. Build time: <minutes>. Clone time: <minutes>.
- Who can delete an environment: <identity>. Test instance of the provisioner: <where, or none>.
- Network the runner needs (ports, allow-list): <…>.

## Secrets (paths only)

| What                            | Path                        | Readable by | Put there by           |
| ------------------------------- | --------------------------- | ----------- | ---------------------- |
| <secrets file of environment …> | <path outside the E2E root> | user only   | <owner / seeding step> |

Low-stakes declaration by the owner: <none | "secrets of <throw-away infrastructure> may be used in-process", date>.

## Model lanes

| Lane     | Model   | Set by the owner on | Accepted deviation |
| -------- | ------- | ------------------- | ------------------ |
| Analyst  | <model> | <date>              | <none>             |
| Builder  | <model> | <date>              | <none>             |
| Runner   | <model> | <date>              | <none>             |
| Simplify | <model> | <date>              | <none>             |

## Who approves what

| Decision                                                | Who     | Notes                        |
| ------------------------------------------------------- | ------- | ---------------------------- |
| Suite tree; every case-text change                      | <owner> | <…>                          |
| Filing a ticket; editing documentation                  | <owner> | <one text or page at a time> |
| Commit, push, pull request                              | <owner> | <or a standing OK below>     |
| Marking a case automated; sending results               | <owner> | <…>                          |
| Enabling the schedule                                   | <owner> | <after one green manual run> |
| Creating, extending, sharing, destroying an environment | <owner> | <…>                          |
| A stage-wide change                                     | <owner> | <named window only>          |

## Standing OKs

Start empty. Everything that is not listed here is asked each time.

| OK         | Exact scope | Given on | Ends |
| ---------- | ----------- | -------- | ---- |
| <none yet> |             |          |      |

## Ruled out of scope by the owner (do not ask again)

| What                                 | Decided on | Reason |
| ------------------------------------ | ---------- | ------ |
| <product part, client, kind of case> | <date>     | <…>    |

## Conventions for talking about cases

- Case reference: `<tool id> (<case key>, <short title>)`. Never the runner's internal notation.
- Links to the test-management tool: only in messages to <people with access>.
- Tickets: project <key>, sprint or backlog <name>, label <label>, required fields <fields>.
- Reports end with "Decisions needed", numbered.
