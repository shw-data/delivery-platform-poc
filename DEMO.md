# Demo steps (fake mode, about 15 minutes)

Windows, PowerShell. Install first: see [RUNBOOK.md](RUNBOOK.md).
Replace `Kumar` with the name you want recorded as approver. IDs below are for `fake` mode. All data is fictional.

## Setup (before the audience arrives)

From the `delivery-platform` folder:

```powershell
. .\shortcuts.ps1
```

Clean start. This erases earlier fake approvals and output. Close any open review sheet first.

```powershell
kb reset
dp reset
kb build
```

## 1. From messy documents to knowledge (2 min)

Say: "These are a BRD, meeting transcripts, notes and an old spreadsheet. They disagree."

```powershell
kb doc fin-0506
kb trace claim.large
```

Point at: the exact quote behind each rule, the old 10,000 value kept as history, and the current 25,000.

## 2. Nothing runs without a person (1 min)

```powershell
kb context gold claim.large
dp bronze src_claim
```

Both stop. Point at: the list of what needs a human.

## 3. Bronze: "ingest the claim data" (2 min)

```powershell
kb context bronze src_claim
```

Point at: source facts and bronze standards only, no business rules.

```powershell
kb approve Kumar SRC-src_claim SRC-src_policy SRC-src_payment STD-001 STD-002 STD-003 STD-004 STD-010
dp bronze src_claim
dp bronze src_policy
dp bronze src_payment
```

## 4. Silver: "clean it" (2 min)

```powershell
kb context silver src_claim
kb approve Kumar STD-005 STD-006 STD-007 BR-001 BR-008 BR-009 BR-015 BR-023 BR-002 BR-003 BR-004
dp silver src_claim
dp silver src_policy
```

Point at: 12 rows to 10, the EUR claim held (not converted), CL006 and CL009 flagged, two bad policies held.

```powershell
dp silver src_payment
```

Point at: it **stops and asks**, because two payment questions are still open. It does not guess.

## 5. Gold: "flag large claims" (3 min), the main highlight

```powershell
kb context gold claim.large
kb approve Kumar REQ-008 BR-012 STD-008 STD-009
kb answer Kumar Q-004 "Out of scope for now, flag only"
kb context gold claim.large
dp design claim.large
```

Open the mapping file and show that each derived column cites a rule and version:
`work\claims-v0\fake\fact_claim_s2t.csv`

```powershell
dp gold
```

It stops: the design is not approved yet.

```powershell
dp approve-design Kumar
dp gold
```

Expect 10 rows and 4 large claims: CL002, CL003, CL004, CL007.

## 6. Second request on the same table (1 min)

```powershell
kb approve Kumar REQ-009 BR-013 BR-014 BR-024
dp design claim.payable
dp approve-design Kumar
dp gold
dp show gold.fact_claim
```

## 7. Next day's data (1 min)

```powershell
dp bronze src_claim --batch 2
dp bronze src_claim --batch 2
dp silver src_claim
dp gold
dp show gold.fact_claim "claim_id='CL012'"
```

Point at: loading twice adds no duplicates, and CL012 at exactly 25,000 is not large.

## 8. A requirement changes (3 min), the second highlight

A Finance memo raises the threshold to 30,000.

```powershell
kb receive memo-0610
dp impact
dp gold
```

Point at: only the large claim flag is out of date, and the old approval did not carry over.

```powershell
kb approve Kumar BR-012
dp design claim.large
dp approve-design Kumar
dp gold
```

Expect 3 large claims (CL007 at 26,000 drops out), with the previous result shown beside it.

```powershell
kb trace claim.large
```

## 9. Close (1 min)

```powershell
kb test
dp status
```

Show the data contract:
`work\claims-v0\fake\fact_claim_contract.yaml`
Generated code is in the `code` folder next to it.

## Say this honestly

- The "model" here is hand-written replies. The checks, gates, context selection, SQL execution and impact analysis are real.
- The documents, source system details and engineering standards are made up for the demo.
- These steps run without Omnigent.

## Real models

See sections 6 and 7 of [RUNBOOK.md](RUNBOOK.md). Not yet tried with a real model.
