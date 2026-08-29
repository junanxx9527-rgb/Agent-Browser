# Privacy and consent policy

- Draft locally first. Public upload is a separate, explicit action.
- Include only applicability-relevant environment fields.
- Remove or summarize usernames, home-directory names, hostnames, IP addresses, tokens, cookies, account IDs, private URLs, and unrelated file contents.
- Prefer evidence summaries and cryptographic digests over raw artifacts. A digest proves identity, not correctness.
- Set every artifact's `redaction_status` to `not_needed`, `redacted`, or `reviewed`.
- For `team` or `public` scope, resolve every sensitive-data finding before submission.
- Preview creates a digest over the upload content. User approval applies only to that digest; any change invalidates consent.
- Store authenticated identity in provenance when available, but do not let an Agent invent it.

