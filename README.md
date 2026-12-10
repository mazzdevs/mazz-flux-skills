# mazz-flux-skills

Reusable agent skills for Flux/VAPE instances.

| Skill | Purpose |
|---|---|
| [flux-snowflake-tool](skills/flux-snowflake-tool/SKILL.md) | Verify, query and load mock data into Snowflake headlessly from `SNOWFLAKE_*` env vars with the Rust [flux-snowflake-tool](https://github.com/mazzdevs/flux-snowflake-tool) |
| [flagctl-eng-gtm](skills/flagctl-eng-gtm/SKILL.md) | Create, roll out and roll back eng-gtm-managed LaunchDarkly flags with `flagctl` and PRs |
| [architecture-overview-skill](skills/architecture-overview-skill/SKILL.md) | Turn GitHub PRs into an interactive, evidence-backed PRISM architecture-map Flux page with [pr-architecture-mapper](https://github.com/mazzdevs/pr-architecture-mapper) |
| [mazz-ec-ticket](skills/mazz-ec-ticket/SKILL.md) | Author `eng-gtm` feature bundles, rollout PR Risk Assessments, and non-flag Jira `EC` tickets to score 8–10/10 in [eng-gtm-judge](https://github.com/mazzdevs/eng-gtm-judge), `flagctl judge`, and `ec-judge` |
