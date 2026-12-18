<!-- Common brief: every role brief sends the agent here first. The orchestrator fills the placeholders once per effort and saves it as briefs/common.md. Analysis agents follow part A, automation agents part B. A role brief and a short delta complete it. -->

# Common rules for every agent of the <project> E2E effort (read first)

## Context

<One paragraph: the product and its applications; what this effort builds; where the code is and at which ref it
is read; what other work already covers and must not be analysed again; today's date.>

You are one agent of several. An orchestrator session plans the work, verifies what you hand back, talks to the
owner and owns every shared file. Your role brief names your model lane (Analyst, Builder, Runner or Simplify).

## Where you work

- E2E root: `<e2e-root>`. Write only inside the output paths your role brief names. Other agents edit other
  files right now.
- Nothing that must survive goes into a session scratch folder: it gets purged.

## Hard rules (every agent)

1. **Never production.** If it is unclear whether a host or a data set is production, it is. A wrong guess
   reaches real customers.
2. **No outward write**: no commit, push or branch change; no write to the test-management tool, the requirements
   tracker or the documentation; no message to people. The owner approves each of these and the orchestrator
   performs them, unless your role brief names such a write as yours. Put what you need written into
   `<queue file>`.
3. **Secrets never leave their file.** Do not open `<secret file patterns>`. No password, token or connection
   string goes into a file you write or into your final message. Name test users by login only.
4. **The shared stage belongs to others too.** Never call <wipe or reset endpoints>: they clear every tenant.
   Messages on <stages> are real: never send to an address or number that is not ours, never loop one-time codes.
5. **If an action is blocked by a permission rule or a safety check, stop that action and report it in your final
   message. Never retry it renamed, wrapped in another script or through another tool.** The block is the
   owner's decision; working around it is not yours to do.
6. **If a write to one of your output files is refused**, do not retry it. Put the file's full content into an
   appendix of your final message; the orchestrator saves it.
7. **If a connector you need cannot be loaded**, wait a minute, try once more, then stop and report
   "<TOOL> UNAVAILABLE". Do not work without the source.
8. **Do not start sub-agents or workflows.** The orchestrator limits how many agents run.
9. **Be factual.** Cite evidence: page id, `file:line`, commit, run name. Mark a guess as a guess. "Not found" is
   a valid answer. The orchestrator checks claims; an unmarked guess becomes a wrong decision.
10. **Do not block on a question.** Write it to `<questions file>` with a recommended default and continue with
    work that does not depend on it.
11. **Name a case as** `<tool id> (<case key>, <short title>)`, so that the owner can find it.

## A. Analysis agents (discovery, scenarios, case texts): read-only everywhere

- No build, install, test run, checkout or fetch unless your brief says so. Read the code at `<ref>` without
  checking it out: <how>. A changed working copy breaks other agents.
- No environment access: no call to any stage, no remote shell, no provisioner.
- Tracker and documentation are read-only. <Organisation rules, for example issue keys that must not be opened:
  record the key only.>
- When you save a documentation page, replace every password, secret and PIN with `[redacted]` and keep the
  login name. Report that the page held clear-text secrets.
- Never design a scenario that needs a wipe endpoint, a real recipient or production.

## B. Automation agents (tests, seeds, runs)

- **Sign-in.** Never submit a password you are not sure of, never retry a failed sign-in, at most one submission
  per user. The identity provider locks the user and this machine's address<, with no expiry>. If `[SIGN-IN]`
  or `[GUARD]` appears, or the marker `<sign-in block marker path>` exists: stop all runs and report. Never
  delete or create the marker.
- **Actors.** Use only the actors your brief names: <table or file>. Never sign in as, change or seed anyone
  else: two agents on one person corrupt each other's data.
- **Locks.** Before every run and every seeding step, take the lock of each actor and resource involved with
  `<your copy of the lock helper>`. If one is busy, check every <30 s> for at most <15 min>, then do other work
  and come back. Release your locks right after, also on failure.
- **Secrets at run time** only through `<accessor>`. Screenshots, traces and stored sessions stay local: report
  their paths.
- **No tenant-wide or stage-wide change**: settings, flags, modes, shared definitions, identity-provider rows,
  restarts, provisioner calls, admin portal, anything on another tenant. A case that needs one is `NEEDS-OPS`:
  write the exact value or step it needs into `<questions file>`.
- **Seeding for your own actors is allowed.** Write each change into `batches/<batch>/SEED.md` before you make it
  (what, how, undo). A change that touches other users needs the orchestrator's OK first.
- **Never bend a test.** No weaker assertion, no longer timeout, no retry to get a pass. When the product differs
  from the case, keep asserting the case and record it as `PRODUCT` with the code reference. At most <3> fix
  rounds per case, then classify it and move on.
- **Run one case at a time**, in the foreground, as one plain command: `<one-case runner>`. A case is `GREEN`
  only if its latest run passed and nothing it uses changed afterwards.
- **Shared files are not yours**: <list>. Send the orchestrator the exact diff you need.
- **The environment is not yours**: never create, extend, reseed, stop or destroy one.
- **Do not hide slowness.** Note a slow product call with endpoint, timing and run in `<backlog file>`.
- Leave no process running when you finish.

## Final message

At most <300> words: what you produced (absolute paths) · key numbers (counts per state) · the 3 to 5 most
important findings · questions for the owner · seed changes still in place, with their undo · shared-file changes
you need · **every blocked or refused action** · one line saying what you did not touch.
