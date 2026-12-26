---
id: "0006"
title: "A mu query table can use mu to decode message contents"
status: "Implemented"
priority: "High"
created: "2026-12-26"
last_updated: "2026-12-26"
related_tenets: []
stakeholders:
- Flows that list or assess mail bodies and attachments
tags:
- requirement
- mu
- access
---

# REQ-0006: A mu query table can use mu to decode message contents

## Description

When a flow reads `type: mu`, message body text and extracted attachments
come from the mu client, not from a second MIME parser in the plugin.
Maildir files remain the store. `type: maildir` still works without mu.

## Acceptance Criteria

- [x] `type: mu` listing `body` is decoded by mu
- [x] `attachments_dir` extraction uses mu
- [x] `type: maildir` still reads bodies without requiring mu
- [x] Decoded files are not written into the Maildir
- [x] CI tests do not need a live mu index

## Notes

HOW: CIP-0006.
