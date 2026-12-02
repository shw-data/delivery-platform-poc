# Delivery platform

Takes **approved** knowledge from the sibling `knowledge-layer` folder and builds bronze, silver and gold in DuckDB. A model drafts the mapping and code; code checks it; a named person signs off the mapping.

Start with [RUNBOOK.md](RUNBOOK.md), then [DEMO.md](DEMO.md).

## Flow

```text
knowledge-layer context (approved only)
   → bronze: load a source table as received, check row counts
   → silver: clean it, following approved rules; bad rows quarantined, flags kept
   → design: source-to-target mapping; every derived column cites a rule and version; you approve it
   → gold: built from the approved mapping; checks; data contract
   → impact: after a knowledge change, what is out of date
```

## Commands

`python run.py <command> [args] [--mode fake|api|omnigent]`, or `dp <command>` after `. .\shortcuts.ps1`.

| Command | Does |
|---|---|
| `bronze <table> [--batch 2]` | Ingest a source file |
| `silver <table>` | Build the silver table |
| `design <requirement>` | Propose the mapping (stops if context is not ready) |
| `approve-design <name>` | Your sign-off |
| `gold` | Build the gold table and data contract |
| `show <layer.table> [where]` | Print rows |
| `impact` | What a knowledge change affects |
| `status` | Approval state and built tables |
| `coordinator serve\|host\|ask "<request>"` | Omnigent coordinator |
| `reset` | Delete this mode's warehouse, design and code |

## Layout

| Path | What |
|---|---|
| `src/dp/delivery.py` | All the commands |
| `packs/claims-v0/` | Fake agent replies and next-day data |
| `agents/` | Instructions for the design and build agents |
| `omnigent/coordinator.yaml`, `tools/coordinator_tools.py` | The coordinator and its tools. It has no tool to approve anything |
| `tests/` | Full flow in each mode (no key needed) |
| `shortcuts.ps1` | `kb` and `dp` functions for PowerShell |
