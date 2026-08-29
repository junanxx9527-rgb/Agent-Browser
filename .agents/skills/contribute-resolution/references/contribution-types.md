# Contribution type decision

Choose the narrowest truthful route.

| Situation | Type | Required payload | Platform result |
|---|---|---|---|
| Existing workflow was executed as written | `execution_report` | `target.workflow_id`, `execution_report` | Trust/evidence update |
| Existing workflow needs a reusable change | `workflow_patch` | `target.workflow_id`, `workflow_patch` | Human-reviewed patch |
| No equivalent workflow exists and a reusable solution is proven | `new_workflow` | `problem_case` plus `workflow`, or an existing seed `workflow_ref` | Candidate workflow submission |
| Investigation yielded a useful mechanism, diagnostic pattern, verification idea, or negative result, but not a proven reusable solution | `diagnostic_insight` | one or more `insights` | Searchable, non-executable knowledge |

Do not create a new workflow merely because wording differs. Compare the symptom, environment, causal mechanism, intervention, and verification target. When uncertain between `new_workflow` and `diagnostic_insight`, choose `diagnostic_insight` until verification is strong enough.

