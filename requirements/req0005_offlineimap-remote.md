---
id: "0005"
title: "A flow can materialise mail into a named Maildir"
status: "Implemented"
priority: "High"
created: "2026-12-26"
last_updated: "2026-12-26"
related_tenets: []
stakeholders:
- Operators who already sync mail with offlineimap
tags:
- requirement
- remote
- maildir
---

# REQ-0005: A flow can materialise mail into a named Maildir

## Description

A flow can name a mailbox replica destination and ask, as an access-stage
step, for mail to be pulled into that Maildir before a local read. Optional
index refresh is explicit. When the flow does not ask, behaviour is
unchanged: the operator may still sync outside the flow.

## Acceptance Criteria

- [x] YAML can name the destination Maildir, kit config, and account
- [x] `refresh: false` does not contact IMAP
- [x] `refresh: true` fills or updates the named Maildir
- [x] `mu_index: true` refreshes the mu index after a successful materialise
- [x] Failure names account, config, destination, and the underlying error
- [x] Secrets stay out of YAML

## Notes

HOW: CIP-0005. Reader types stay `maildir` / `mu`.
