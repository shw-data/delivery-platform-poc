"""Function tools of the Omnigent coordinator: stdlib only, each runs one run.py command. Deliberately NO tool to approve,
answer a question, approve a design or receive documents: those are human actions, typed by a person.
"""
import os
import subprocess
import sys
from pathlib import Path

DP = Path(__file__).resolve().parents[1]
KL = Path(os.environ.get("KNOWLEDGE_LAYER") or DP.parent / "knowledge-layer")


def _run(repo: Path, *args: str) -> str:
    python = os.environ.get("POC_PYTHON") or sys.executable
    p = subprocess.run([python, str(repo / "run.py"), *args], capture_output=True, text=True, encoding="utf-8",
                       errors="replace", timeout=900)
    return f"exit code {p.returncode}\n{(p.stdout + p.stderr)[-6000:]}"


def list_requirements() -> str:
    """All requirements with their ids, subjects and approval status."""
    return _run(KL, "sql", "select req_id, subject, title, status from requirements where valid_to is null order by 1")


def get_context(layer: str, target: str) -> str:
    """Context for a request. layer: bronze|silver (target: source table such as src_claim) or gold (target: requirement)."""
    return _run(KL, "context", layer, target)


def trace(requirement: str) -> str:
    """Requirement to rules to columns to source quotes."""
    return _run(KL, "trace", requirement)


def ingest_bronze(table: str, batch: str = "1") -> str:
    """Load a source table into bronze."""
    return _run(DP, "bronze", table, "--batch", batch)


def build_silver(table: str) -> str:
    """Build the silver table from bronze, following approved rules."""
    return _run(DP, "silver", table)


def design_gold(requirement: str) -> str:
    """Propose the source-to-target mapping for a requirement. A human must approve it afterwards."""
    return _run(DP, "design", requirement)


def build_gold() -> str:
    """Build the gold table from the human-approved mapping."""
    return _run(DP, "gold")


def show_table(table: str) -> str:
    """Print rows of bronze.x, silver.x or gold.x."""
    return _run(DP, "show", table)


def impact() -> str:
    """What a knowledge change makes out of date."""
    return _run(DP, "impact")


def status() -> str:
    """Design approval state and built tables."""
    return _run(DP, "status")
