---
id: "2026-12-29_offlineimap-one-account-blocks-all"
title: "One failing account stops every account from loading"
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

# Task: One failing account stops every account from loading

> Backlog tasks are DOING the work defined in CIPs (HOW).
> Use `related_cips` to link to CIPs. Don't link directly to requirements.

## Description

Accounts sync in turn and the first failure raises. A page that lists
several accounts cannot load when one of them needs a new sign-in, although
the others are available.

## Acceptance Criteria

- [x] The remaining accounts sync after one fails
- [x] A warning names the failed account and the likely cause
- [x] The load still raises when no account is up to date
- [x] A failed account is retried sooner than the refresh interval
- [x] Mistakes in the configuration still raise

## Implementation Notes

Mail already on disk for the failed account stays readable, so the page
may show old mail for it. The warning is the only sign of that here; showing
it on the page belongs in the application.

## Related

- CIP: 0005

## Progress Updates

### 2026-12-29

Task created. Fixed, with tests, on `fix/offlineimap-sync-failures`.
