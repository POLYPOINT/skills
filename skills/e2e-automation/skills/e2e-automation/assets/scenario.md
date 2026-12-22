<!-- Template for one scenario of the Phase 2 catalogue: a text block in scenarios.md plus its JSON record in scenarios.json. Filled by the area agent. -->

```text
### <PREFIX>-<nn> <The behaviour in one line>
> Data prerequisite: <the state that must exist before the start, in business words>.
> Pre: <settings, rights, language, connected systems>.
> Steps: 1. <As <role>, do …> 2. <Capture <response or message>> 3. <…>
> Expect: <fact 1>; <fact 2>; <fact 3>. (One checkable fact per clause.)
> Oracle: <where exactly the truth is read: a response field, a listing, a record in another system>.
> Evidence: <files to keep: screenshots, captured responses>.
> Source: <legacy row ids `<source id>#<n>`>; <feature ids> (`<file>:<lines>`).
> Notes: <guess, suspected defect id, open question id> | none.
```

```json
{
  "id": "<PREFIX>-<nn>",
  "area": "<area>",
  "title": "<the behaviour in one line>",
  "roles": ["<role>"],
  "run_mode": "<automated | human | dropped>",
  "runner": "<browser | companion | human>",
  "env": {
    "throwaway_environment": <true | false>,
    "real_integration": <true if a mock cannot stand in for an integrated system>,
    "shared_stage": "<stage name or null>",
    "external": ["<external system>"]
  },
  "setting_mutation": "<tenant-wide or global setting it changes, or null>",
  "data_needs": "<the data prerequisite in one line>",
  "actors": <number of distinct persons>,
  "exclusive": <true if it cannot run while others use the same environment>,
  "est_minutes": <rough effort to execute once>,
  "depends_on": ["<scenario id>"],
  "sources": ["<source id>#<n>", "<feature id>"],
  "expectations": ["<fact 1>", "<fact 2>", "<fact 3>"],
  "merged_into": null
}
```

Gap row (in `gaps.md`):

| gap    | feature ids                      | what is untested                      | risk (why)                       | recommendation     |
| ------ | -------------------------------- | ------------------------------------- | -------------------------------- | ------------------ |
| <G-nn> | <feature ids> (`<file>:<lines>`) | <the behaviour no legacy row touches> | <High / Medium / Low> — <reason> | <E2E <scenario id> | lower-level test, because <reason>> |
