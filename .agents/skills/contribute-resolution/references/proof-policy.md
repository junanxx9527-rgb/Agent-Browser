# Resolution proof policy

A Resolution Proof is a compact causal argument, not a success label.

The minimum chain is:

1. `before`: observable evidence that the original problem existed.
2. `intervention`: the exact relevant change, including combined interventions.
3. `after`: observable evidence after the change.
4. `verification_runs`: a repeat of the original interaction, command, or a justified proxy with expected and actual results.
5. `alternative_hypotheses`: competing explanations and what the evidence did or did not rule out.
6. `limitations`: scope boundaries, confounders, untested environments, and missing evidence.

Proof levels:

- `self_reported`: based primarily on user or agent observation without captured objective evidence.
- `instrumented_local`: before/after evidence was captured on one environment.
- `repeated_local`: the verification passed more than once or after a controlled rollback/reapply cycle.
- `independently_reproduced`: a separate principal or environment reproduced the result.
- `contested`: material counterevidence exists; retain the contribution but do not present it as a reliable execution candidate.

Use high confidence only when the claim is narrow, evidence-linked, verified against the original symptom, and not undermined by unresolved confounders. The proof level describes provenance strength; confidence describes how strongly the evidence supports this particular claim.

