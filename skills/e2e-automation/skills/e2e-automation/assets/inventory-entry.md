<!-- Template for a feature inventory (Phase 1): the head of the file, then one entry per feature. Filled by the feature-inventory agent. -->

# Feature inventory — <application>

- **Source:** <repositories> at commit <commit>. **Scope:** <what is in, what is "covered elsewhere">.
- **Method:** routes → screens → client calls → server endpoints → services; indexes in `indexes/`.
- **Risk bands:** commits since <cut-off> per feature (path lists in `indexes/<file>`).
  High: <limit> or more, or several recent bug fixes. Medium: <range>. Low: <limit>.

| Area   | What       | Features | High | Medium | Low | Change activity            |
| ------ | ---------- | -------- | ---- | ------ | --- | -------------------------- |
| <area> | <one line> | <n>      | <n>  | <n>    | <n> | <commits, notable changes> |

## Top findings for the E2E design

1. <fact that will shape scenarios, environments or data>

## <Area>

#### <APPLICATION>-<AREA>-<nn> <Feature name in business words>

- **Where:** <route, or "API only", or "job"> (`<file>:<lines>`). **Roles:** <roles>.
- **Behaviour:** <what the user can do, step by step in one or two sentences>.
- **Endpoints:** `<METHOD> <path>` → `<Service.method>` (`<file>:<lines>`):
  - **<Rule or validation>:** <what is checked, in which order>. Error `<ERROR_CODE>` (`<file>:<lines>`).
  - **<Rule or validation>:** <…>
- **Dependencies:** <external or legacy system and the call used> (available from version <version>) | none.
- **Flags and permissions:** `<flag>`; right `<permission>` checked in `<file>:<lines>` | none.
- **Data needed:** <the state a test needs before it can use the feature>.
- **Existing coverage:** <tests above unit level and how they run today> | none.
- **Risk:** <High | Medium | Low> (<commit count, bug fixes, why>).
- **Guesses and not found:** <what could not be confirmed in the code> | none.
