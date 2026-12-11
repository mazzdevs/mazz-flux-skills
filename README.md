# mazz-flux-skills

Reusable agent skills for Flux/VAPE instances.

| Skill | Purpose |
|---|---|
| [final-review-bot](skills/final-review-bot/SKILL.md) | Review this instance's verified active PR set with a pinned [final-review-bot](https://github.com/mazzdevs/final-review-bot), Jev, live private logs and linked ADR evidence; one estimated $0.49 budget for the whole set; ADR-standard mode (for example loyalty-marketing-policies) up to $1.00 |
| [flux-snowflake-tool](skills/flux-snowflake-tool/SKILL.md) | Verify, query and load mock data into Snowflake headlessly from `SNOWFLAKE_*` env vars with the Rust [flux-snowflake-tool](https://github.com/mazzdevs/flux-snowflake-tool) |
| [flagctl-eng-gtm](skills/flagctl-eng-gtm/SKILL.md) | Create, roll out and roll back eng-gtm-managed LaunchDarkly flags with `flagctl` and PRs |
| [architecture-overview-skill](skills/architecture-overview-skill/SKILL.md) | Turn GitHub PRs into an interactive, evidence-backed PRISM architecture-map Flux page with [pr-architecture-mapper](https://github.com/mazzdevs/pr-architecture-mapper) |

## Final-review skill checks

```sh
python3 -m unittest discover -s tests -p 'test_final_review_skill.py' -v
```

These offline tests extract the skill's actual bootstrap and exercise it with fake Git/GitHub/compiler commands, including failed status, wrong pin/remote, dirty/untracked source, hash tampering and busy/partial/symlinked caches. They perform no GitHub requests or paid model calls. Library installation requires a proposal and user approval; a GitHub PR alone does not activate a skill.
