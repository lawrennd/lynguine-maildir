---
id: "2026-12-29_offlineimap-errors-expose-secrets"
title: "Failed syncs put OAuth secrets in the error message"
status: "Completed"
priority: "High"
created: "2026-12-29"
last_updated: "2026-12-29"
category: "bugs"
related_cips: ["0005"]
owner: "Neil D. Lawrence"
dependencies: []
tags:
- backlog
- offlineimap
- remote
---

# Task: Failed syncs put OAuth secrets in the error message

> Backlog tasks are DOING the work defined in CIPs (HOW).
> Use `related_cips` to link to CIPs. Don't link directly to requirements.

## Description

When a token request fails, offlineimap prints its OAuth parameters,
including the refresh token and client secret. `remote.type: offlineimap`
copies that output into the `ValueError` it raises. Applications that log
the exception then write the secrets to their logs.

## Acceptance Criteria

- [x] A failed sync error contains no text copied from offlineimap output
- [x] The error still names the account and the likely cause
- [x] The error says how to see the full output
- [x] Tests use invented secrets in fake output

## Implementation Notes

Classify the output into a fixed set of causes. Do not try to redact it:
a pattern that misses one token format would leak that token.

## Related

- CIP: 0005

## Progress Updates

### 2026-12-29

Task created. Fixed, with tests, on `fix/offlineimap-sync-failures`.
