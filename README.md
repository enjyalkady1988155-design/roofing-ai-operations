![Roofing AI Operations](banner.svg)

# Roofing AI Operations — Pilot Kit

A same-day follow-up system for roofing free-inspection leads: intake,
scoring, consent gating, suppression handling and a daily brief — with **no
sending capability at all**. A human approves and sends every message.

![Roofing AI Operations demo — synthetic data](docs/screenshot.svg)

## What it does

Reads an intake CSV of inspection leads plus a suppression list, removes
duplicates, scores and tiers every lead (hot/warm/cold), decides — with a
machine-readable reason — whether a human would even be *allowed* to contact
each lead, and writes a daily brief: who to act on first, who needs human
review, who is blocked and why, and which follow-ups are due. Every decision
is written to a tamper-evident, hash-chained audit log.

## The problem

Roofing companies lose inspection leads when follow-up is slow and lists are
messy — but the obvious fix, blasting purchased lists, is exactly what gets
numbers flagged and creates legal exposure. The real problem is operational:
no consent proof on file, no suppression/opt-out handling, no owner, no
priority order, and sensitive cases (active leaks, angry customers, legal
mentions) treated like ordinary leads.

## How it works

1. **Intake** — leads arrive in a fixed CSV template (`templates/`) with
   source, source detail and consent evidence fields.
2. **Dedupe** — by normalised phone, email, or name+ZIP.
3. **Score** — service type, urgency, roof age, insurance claim, decision
   maker and consent proof combine into a 0–100 score and hot/warm/cold tier.
4. **Contact gate** — a lead may be contacted only if *all* hold: consent is
   `proven` with non-empty evidence and source detail, the phone/email is not
   suppressed or opted out, and the kill switch has been deliberately turned
   off. The kill switch is **ON by default** and there is no send function in
   the code — the engine only decides and documents.
5. **Daily brief + audit** — `daily-brief.md`, `leads-evaluated.csv` and a
   sha256 hash-chained `audit.jsonl` that can be verified after the fact.
6. **Human sends** — copy-paste reply/follow-up scripts (`scripts-en.md`),
   including opt-out and sensitive-case handoff scripts, used only for leads
   the gate allows.

## Quick start

Requires Python 3.9+ only — no installs, no network, no API keys.

```bash
python3 engine.py data/demo-leads.csv --suppression data/demo-suppression.csv --out outputs
python3 -m unittest test_engine -v
```

## Example output (synthetic demo, actually run 2026-12-20)

```text
# Daily Brief — 2026-12-20

- Kill switch: **ON (no contact allowed)**
- Leads after dedupe: 11 (duplicates removed: 1)
- Hot: 5 · Warm: 3 · Cold: 3
- Blocked (consent unproven/missing): 2
- Suppressed / opted out: 2
- Needs human review: 2 · Unowned: 3 · Follow-ups due: 4

## Act first (hot, consent proven, owned)
- L001 Demo Alice — replacement/this_week, score 85, owner owner-a, decision BLOCKED_KILL_SWITCH_ON
- L005 Demo Erin — repair/emergency, score 88, owner owner-b, decision BLOCKED_KILL_SWITCH_ON

## Blocked — fix consent proof or drop (never contact)
- L003 Demo Carol — BLOCKED_CONSENT_UNPROVEN
- L010 Demo Ivy — BLOCKED_CONSENT_EVIDENCE_MISSING
...
audit chain valid: True
```

Note the demo deliberately includes a purchased-list lead with no consent
proof, an opted-out lead, a suppressed lead and an emergency/insurance case —
all correctly blocked or routed to a human.

## Features

- Consent gate with explicit block reasons (`BLOCKED_CONSENT_UNPROVEN`,
  `BLOCKED_SUPPRESSED`, `BLOCKED_OPTED_OUT`, `BLOCKED_KILL_SWITCH_ON`, …)
- Sensitive-keyword routing: legal/complaint/emergency/injury mentions go to
  `human_review`, never to a script
- Unowned-lead flagging and follow-up due list in every brief
- Tamper-evident audit log (hash chain, verifiable)
- Intake/suppression CSV templates and EN reply scripts included

## Tech stack

Python 3 standard library only · CSV/Markdown/JSONL in/out · zero network calls

## Tests

11/11 unit tests passing (`python3 -m unittest test_engine -v`, run
2026-12-20): kill-switch default, proven-consent path, unproven/missing
evidence, suppression beating proven consent, opt-out, phone-format dedupe,
hot/cold scoring, sensitive-case routing, unowned flagging, audit hash chain.

## Original vs ready-made (honest)

Original, dependency-free code — not a fork and not a CRM. Ready-made roofing
CRMs (JobNimbus, ServiceTitan, GoHighLevel, HubSpot) are far more complete —
pipelines, automations, invoicing — but they are paid subscriptions, they
assume you will send from inside the platform, and none of them enforces
"no proven consent = no contact" as a hard gate with an audit trail.
This kit is the lightweight, zero-cost pilot layer a small crew can run from
a spreadsheet export before committing to a CRM. It deliberately cannot send
messages, book jobs or take payments.

## Where it sits in the lead pipeline

GCC prospect research → ReachPilot (cleanup) → LeadPro (pipeline/CRM) →
**Roofing AI Operations (sector application)**. This is the final, vertical
stage: the same lead discipline, specialised for roofing inspections,
consent and suppression.

## Status (honest)

Working pilot kit, tested end-to-end on synthetic data. Pre-revenue: pilot
outreach has been sent to roofing companies and replies are awaited; no
paying client yet, and no live lead data has been processed.

## Privacy note

This repository contains no client data, no prospect lists, no credentials and
no personal contact details. All demo/sample data is synthetic (`example.com`
addresses, fictional names and businesses).

---

Part of the portfolio of **Enjy Alkady** — AI operations & automation for small
businesses (Egypt / GCC). More projects: https://github.com/enjyalkady1988155-design
