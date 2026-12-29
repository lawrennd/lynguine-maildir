---
id: "2026-12-29_offlineimap-reload-does-not-resync"
title: "Reload does not sync again in a long-running process"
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

# Task: Reload does not sync again in a long-running process

> Backlog tasks are DOING the work defined in CIPs (HOW).
> Use `related_cips` to link to CIPs. Don't link directly to requirements.

## Description

The per-process sync memo never expires. After the first successful sync,
a server that reloads its flow reads the local Maildir without fetching new
mail until it is restarted.

## Acceptance Criteria

- [x] A load after the interval syncs again
- [x] Loads within the interval sync once, so a vstack still syncs once
- [x] `remote.refresh_interval` sets the interval in seconds
- [x] The mu index is updated after every sync when `mu_index: true`

## Implementation Notes

Applications also reload flows without the operator asking, for example
after a pipeline run. Syncing on every load would make those reloads slow,
so keep a memo with a time limit (300 seconds by default).

## Related

- CIP: 0005

## Progress Updates

### 2026-12-29

Task created. Fixed, with tests, on `fix/offlineimap-sync-failures`.
