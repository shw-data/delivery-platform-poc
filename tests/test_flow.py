"""End-to-end test of the whole flow with the fake model, in a temporary folder (your approvals are not touched).
Expected values come from the answer key (knowledge-layer/packs/claims-v0/expected_results.md), not from the code.

  python tests/test_flow.py
"""
import csv
import tempfile
from pathlib import Path

import duckdb

from common import KL, Run

tmp = Path(tempfile.mkdtemp(prefix="flow-"))
run = Run(tmp)
check, approve_pending = run.check, run.approve_pending


def rows(sql):
    con = duckdb.connect(str(tmp / "dp" / "fake" / "warehouse.duckdb"), read_only=True)
    out = con.execute(sql).fetchall()
    con.close()
    return out


def ids(sql):
    return [r[0] for r in rows(sql)]


run("kb", "build", contains=["0 rejected", "broken 0"])
run("dp", "bronze", "src_claim", code=2, contains=["STOPPED", "not approved"])
run("dp", "gold", code=1, contains=["not approved"])

for t in ("src_claim", "src_policy", "src_payment"):
    approve_pending("bronze", t)
    run("dp", "bronze", t, contains=["STD-004 ok"])
run("dp", "bronze", "src_claim", contains=["Table now 12 rows"])               # re-run does not duplicate
file_rows = list(csv.reader((KL / "sources/claims-v0/data/src_claim.csv").open(encoding="utf-8")))[1:]
loaded = [list(r) for r in rows("SELECT * EXCLUDE (_load_ts,_source_file,_batch_id) FROM bronze.claim")]
check("bronze keeps values unchanged", sorted(loaded) == sorted(file_rows))

for t in ("src_claim", "src_policy"):
    approve_pending("silver", t)
    run("dp", "silver", t)
run("dp", "silver", "src_payment", code=2, contains=["open question"])          # stops and asks
check("silver claim: 10 rows", len(rows("SELECT 1 FROM silver.claim")) == 10)
check("silver claim: latest CL004", ids("SELECT claim_amount::INT FROM silver.claim WHERE claim_id='CL004'") == [40000])
check("silver claim: EUR held", ids("SELECT claim_id FROM silver.claim_quarantine") == ["CL010"])
check("flag report before loss", ids("SELECT claim_id FROM silver.claim WHERE flag_report_before_loss") == ["CL006"])
check("flag payment before report", ids("SELECT claim_id FROM silver.claim WHERE flag_payment_before_report") == ["CL009"])
check("silver policy: two held", ids("SELECT policy_id FROM silver.policy_quarantine ORDER BY 1") == ["P006", "P007"])

run("dp", "design", "claim.large", code=2, contains=["open question"])
approve_pending("gold", "claim.large")
run("kb", "answer", "test", "Q-004", "Out of scope: the flag only")
run("dp", "design", "claim.large", contains=["Proposed"])
run("dp", "gold", code=1, contains=["not approved"])                            # design gate
run("dp", "approve-design", "test")
run("dp", "gold", contains=["large claims (4): CL002, CL003, CL004, CL007"])
check("gold: 10 rows", len(rows("SELECT 1 FROM gold.fact_claim")) == 10)

approve_pending("gold", "claim.payable")
run("dp", "design", "claim.payable", contains=["net_claim_amount"])
run("dp", "approve-design", "test")
run("dp", "gold", contains=["every claim has a usable policy"])
want = {"CL001": 7500, "CL002": 50000, "CL003": 39000, "CL004": 25000, "CL005": 2000, "CL006": 0, "CL007": 25250,
        "CL008": 0, "CL009": 11750, "CL011": 6700}
check("net amounts", dict(rows("SELECT claim_id, net_claim_amount::INT FROM gold.fact_claim")) == want,
      str(rows("SELECT claim_id, net_claim_amount::INT FROM gold.fact_claim")))

run("dp", "bronze", "src_claim", "--batch", "2", contains=["Table now 14 rows"])
run("dp", "bronze", "src_claim", "--batch", "2", contains=["Table now 14 rows"])
run("dp", "silver", "src_claim")
run("dp", "gold", contains=["large claims (4)"])                                # CL012 = 25,000 exactly: not large
check("exactly 25,000 is not large", ids("SELECT large_claim_flag FROM gold.fact_claim WHERE claim_id='CL012'") == ["N"])

run("dp", "impact", contains=["no impact"])
run("kb", "receive", "memo-0610", contains=["CHANGED BR-012", "30,000"])
run("dp", "impact", contains=["large_claim_flag", "BR-012 changed", "Not affected"])
run("dp", "gold", code=1, contains=["knowledge changed"])
run("dp", "design", "claim.large", code=2, contains=["not approved: BR-012"])   # old approval did not carry over
run("kb", "approve", "test", "BR-012")
run("dp", "design", "claim.large")
run("dp", "approve-design", "test")
run("dp", "gold", contains=["large claims (3): CL002, CL003, CL004", "previous build (4)"])
run("dp", "status", contains=["gold.fact_claim"])
run("dp", "show", "gold.fact_claim", contains=["CL012"])

print(f"\n{run.passed}/{run.passed + run.failed} passed   (temporary folder: {tmp})")
raise SystemExit(1 if run.failed else 0)
