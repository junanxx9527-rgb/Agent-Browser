---
name: contribute-resolution
description: Package a solved or partially investigated technical problem as a privacy-safe, evidence-linked Resolution Bundle for Agent Browser. Use after an agent resolves a repeatable problem, discovers that an existing workflow is incomplete, verifies an existing workflow, or finds a useful diagnostic insight that is not yet a proven solution. Also use when the user asks to contribute, publish, upload, preserve, or share a troubleshooting workflow, proof, incident write-up, failed attempt, or execution result.
---

# Contribute Resolution

Create one machine-readable Resolution Bundle that preserves what happened, why the conclusion is justified, what remains uncertain, and how the platform should route the contribution.

## Workflow

1. Query Agent Browser before creating a new workflow. Reuse an existing workflow when it represents the same problem and environment.
2. Choose exactly one contribution type using [contribution-types.md](references/contribution-types.md):
   - `execution_report`: verified an existing workflow without changing it.
   - `workflow_patch`: an existing workflow needs a correction or extension.
   - `new_workflow`: a reusable solution is not already represented.
   - `diagnostic_insight`: useful evidence or reasoning exists, but a reusable solution is not proven.
3. Copy [resolution-bundle.template.json](assets/resolution-bundle.template.json) to a local draft. Never edit the template in place.
4. Record only environment details relevant to applicability. Mark unknown values in `environment.unknown_fields`; never invent them.
5. Preserve hypotheses, observations, failed attempts, the final intervention, rollback information, and negative results.
6. Write a conditional proof following [proof-policy.md](references/proof-policy.md). The claim must be no broader than the evidence.
7. Give every supporting artifact an ID and reference those IDs from proof steps and insights. Summaries are acceptable when raw logs are unsafe or unavailable.
8. Set every insight to `auto_execute: false`. Insights support investigation; they are not execution instructions.
9. Apply [privacy-policy.md](references/privacy-policy.md). Keep the first draft local and redact before any public or team submission.
10. Validate the draft:
   `python .agents/skills/contribute-resolution/scripts/validate_resolution_bundle.py <bundle.json>`
11. Preview the exact upload:
   `python .agents/skills/contribute-resolution/scripts/submit_resolution_bundle.py <bundle.json>`
12. Show the user the route, proof claim, limitations, privacy scope, evidence count, and preview digest.
13. Only after explicit user approval, set `consent.confirmed` to `true` and copy the preview digest into `consent.preview_digest`.
14. Submit the approved bytes:
   `python .agents/skills/contribute-resolution/scripts/submit_resolution_bundle.py <bundle.json> --submit --confirm-digest <digest>`
15. Read back the stored contribution and proof. Report its ID, routed object, status, and proof level to the user.

## Proof and Safety Rules

- A successful command is not proof unless it tests the original symptom or an explicitly justified proxy.
- Include before, intervention, after, and at least one verification run. Link each material statement to evidence.
- Record alternative hypotheses as supported, not supported, or inconclusive. Preserve failed attempts when they narrow the search space.
- Use `self_reported` when only user confirmation exists; use stronger levels only when their requirements are met.
- State limitations, untested environments, confounders, and whether multiple interventions were bundled.
- Never claim that one intervention caused the result when several changed together.
- Never upload secrets, tokens, personal paths, usernames, hostnames, or unredacted logs.
- Never submit without an exact digest confirmation. If the bundle changes, preview and confirm it again.
- Never turn `diagnostic_insight`, `negative_result`, or analogy output into an automatically executed command.

## Deterministic Resources

- Validate locally with `scripts/validate_resolution_bundle.py`.
- Preview, confirm, submit, and read back with `scripts/submit_resolution_bundle.py`.
- Start from `assets/resolution-bundle.template.json`.
- Use `references/contribution-types.md`, `references/proof-policy.md`, and `references/privacy-policy.md` for routing and quality decisions.

