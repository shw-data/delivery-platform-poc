"""Delivery: takes approved knowledge and builds bronze, silver and gold, with a human gate on the design.

  python run.py <command> [args] [--mode fake|api|omnigent]

  bronze <source table> [--batch 2]   ingest a file as received
  silver <source table>               clean it, following the approved silver rules
  design <requirement>                source-to-target (S2T) mapping for the gold table (status: Proposed)
  approve-design <your name>          your approval of the S2T
  gold                                build the gold table from the approved S2T, run checks, write the data contract
  show <layer.table> [where]          print rows
  impact                              what a knowledge change makes out of date
  status                              where things stand
  reset                               delete this schema's warehouse, design and code
  coordinator serve|host|ask "<request>"   Omnigent coordinator: plain-language requests

Reads knowledge through kl.knowledge.context_data only. Mode `fake` uses hand-written agent replies in the pack; `api` and
`omnigent` call an agent. All go through the same checks. DP_STATE=<dir> keeps output elsewhere (used by tests).
"""
import csv
import datetime
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import duckdb
import yaml

REPO = Path(__file__).resolve().parents[2]


def local_settings():
    out = {}
    for name in ("settings.yaml", "settings.local.yaml"):
        if (REPO / name).exists():
            out.update(yaml.safe_load((REPO / name).read_text(encoding="utf-8")) or {})
    return out


def resolve(value):
    p = Path(os.path.expandvars(value)).expanduser()
    return p if p.is_absolute() else (REPO / p).resolve()


KL = resolve(os.environ.get("KNOWLEDGE_LAYER") or local_settings()["knowledge_layer"])
if not (KL / "src" / "kl").exists():
    raise SystemExit(f"knowledge layer not found at {KL}: set knowledge_layer in settings.local.yaml or KNOWLEDGE_LAYER")
sys.path.insert(0, str(KL / "src"))
from kl import knowledge as kv, settings as kl_settings   # noqa: E402
from kl.model import complete_json, omnigent_command     # noqa: E402

PACK = resolve(local_settings()["pack"])
TABLE = "fact_claim"


def kpack():
    return kv.current_pack()


def quoted(path):
    return str(path).replace("'", "''")


def state():
    base = Path(os.environ["DP_STATE"]) if os.environ.get("DP_STATE") else resolve(local_settings()["work_dir"]) / PACK.name
    d = base / kv.SCHEMA
    d.mkdir(parents=True, exist_ok=True)
    return d


def warehouse():
    con = duckdb.connect(str(state() / "warehouse.duckdb"))
    for layer in ("bronze", "silver", "gold"):
        con.execute(f"CREATE SCHEMA IF NOT EXISTS {layer}")
    return con


def load(name):
    return yaml.safe_load((PACK / name).read_text(encoding="utf-8"))


def short(table):
    return table.removeprefix("src_")


def save_code(name, text):
    f = state() / "code" / name
    f.parent.mkdir(exist_ok=True)
    f.write_text(text, encoding="utf-8")
    return f


def header(title, ctx_rules, standards):
    lines = [f"-- {title}", f"-- generated {datetime.date.today()} by the {kv.SCHEMA} agent; edit the knowledge, not this file"]
    lines += [f"-- rule {r['id']} v{r['version']}: {r['statement']}" for r in ctx_rules]
    lines += [f"-- standard {s['id']}: {s['title']}" for s in standards]
    return "\n".join(lines) + "\n"


def require_ready(ctx, what):
    if ctx["ready"]:
        return
    print(f"STOPPED: {what} not started. Needs a human first:")
    for s in ctx["stops"]:
        print("   -", s)
    raise SystemExit(2)


def fill(sql, rules):
    """{claim.large_threshold} -> the approved value. {list:claim.status_codes} -> 'O','C',..."""
    def value(m):
        kind, subject = m[1], m[2]
        if subject not in rules:
            raise SystemExit(f"STOPPED: code refers to rule '{subject}' which is not in the context")
        v = str(rules[subject]["value"])
        if kind:
            return ",".join("'" + x.strip().replace("'", "''") + "'" for x in v.split(","))
        if not re.fullmatch(r"\d+(\.\d+)?", v):
            raise SystemExit(f"STOPPED: value of '{subject}' is not a number: {v}")
        return v

    return re.sub(r"\{(list:)?([a-z_]+\.[a-z_]+)\}", value, sql)


def one_select(sql):
    parts = duckdb.extract_statements(sql)
    if len(parts) != 1 or parts[0].type != duckdb.StatementType.SELECT:
        raise SystemExit("STOPPED: agent code must be a single SELECT:\n" + sql)
    return sql.strip().rstrip(";")


def agent(name, instructions, payload):
    print(f"   {name} agent working ...", flush=True)
    message = instructions + "\n\n" + json.dumps(payload, indent=1, default=str)
    return complete_json(name, message, state() / "llm-cache", REPO / "agents")


# ------------------------------------------------------------------ bronze
def bronze(table, batch="1"):
    ctx = kv.context_data(kpack(), "bronze", table)
    require_ready(ctx, f"bronze {table}")
    info = ctx["sources"][table]
    path = (kpack().path("sources") / "data" if batch == "1" else PACK / "data" / f"batch{batch}") / f"{table}.csv"
    if not path.exists():
        raise SystemExit(f"no file for batch {batch}: {path}")
    name, batch_id = f"bronze.{short(table)}", f"{table}:batch{batch}"
    read = f"read_csv('{quoted(path)}', all_varchar=true, header=true)"
    full = info["load_type"] == "full"
    code = header(f"Ingest {table} into {name} ({info['load_type']} load)", [], ctx["standards"]) + (
        f"CREATE TABLE IF NOT EXISTS {name} AS SELECT *, now() AS _load_ts, '' AS _source_file, '' AS _batch_id FROM {read} LIMIT 0;\n"
        + (f"DELETE FROM {name};  -- full source: replace the snapshot\n" if full else f"DELETE FROM {name} WHERE _batch_id = '{batch_id}';  -- re-run safe\n")
        + f"INSERT INTO {name} SELECT *, now(), '{path.name}', '{batch_id}' FROM {read};\n")
    save_code(f"bronze_{short(table)}.sql", code)
    con = warehouse()
    con.execute("BEGIN")
    for stmt in duckdb.extract_statements(code):
        con.execute(stmt)
    in_file = con.execute(f"SELECT count(*) FROM {read}").fetchone()[0]
    loaded = con.execute(f"SELECT count(*) FROM {name} WHERE _batch_id=?", [batch_id]).fetchone()[0]
    if in_file != loaded:
        con.execute("ROLLBACK")
        raise SystemExit(f"FAILED STD-004: {in_file} rows in file, {loaded} loaded. Nothing kept.")
    con.execute("COMMIT")
    total = con.execute(f"SELECT count(*) FROM {name}").fetchone()[0]
    print(f"{name}: batch {batch}: {in_file} rows in file = {loaded} loaded (STD-004 ok). Table now {total} rows.")
    print(f"code: {state() / 'code' / f'bronze_{short(table)}.sql'}")
    return 0


# ------------------------------------------------------------------ silver
SILVER_TASK = """Write DuckDB SQL that turns the bronze table into silver, applying EXACTLY the rules given and nothing else.
All bronze columns are VARCHAR: cast them. Keep one row per business key (latest version).
Return ONLY JSON: {"clean": "<one SELECT>", "quarantine": "<one SELECT with a reason column>", "rules": ["<subject of every rule applied>"]}
Rows failing a check go to quarantine with a reason; flags stay in clean as boolean columns named flag_*."""


def silver(table):
    ctx = kv.context_data(kpack(), "silver", table)
    require_ready(ctx, f"silver {table}")
    rules = {r["subject"]: r for r in ctx["rules"]}
    name = f"silver.{short(table)}"
    con = warehouse()
    have = {f"{s}.{t}" for s, t in con.execute("SELECT table_schema, table_name FROM information_schema.tables").fetchall()}
    if f"bronze.{short(table)}" not in have:
        raise SystemExit(f"STOPPED: load bronze {table} first")
    if kv.SCHEMA == "real":
        columns = {t: [c[0] for c in con.execute(f"DESCRIBE {t}").fetchall()] for t in sorted(have) if t.startswith("bronze.")}
        spec = agent("builder", SILVER_TASK, {"context": ctx, "bronze_tables": columns})
    else:
        spec = load("fake_silver.yaml").get(table)
        if not spec:
            raise SystemExit(f"STOPPED: the fake agent has no silver code for {table}")
    missing = sorted(set(rules) - set(spec.get("rules", [])))
    if missing:
        raise SystemExit("REJECTED: the code does not apply these approved rules: " + ", ".join(missing))
    clean = one_select(fill(spec["clean"], rules))
    bad = one_select(fill(spec["quarantine"], rules))
    code = (header(f"{name} from bronze.{short(table)}", ctx["rules"], ctx["standards"])
            + f"CREATE OR REPLACE TABLE {name} AS\n{clean};\n\nCREATE OR REPLACE TABLE {name}_quarantine AS\n{bad};\n")
    save_code(f"silver_{short(table)}.sql", code)
    con.execute("SET enable_external_access=false")
    con.execute("BEGIN")
    try:
        for stmt in duckdb.extract_statements(code):
            con.execute(stmt)
    except duckdb.Error as e:
        raise SystemExit(f"FAILED: {name} code did not run: {e}\nIf bronze.payment is missing, load bronze src_payment first.")
    key = ctx["sources"][table]["business_key"]
    count = lambda sql: con.execute(sql).fetchone()[0]
    keys_in = count(f"SELECT count(DISTINCT ({key})) FROM bronze.{short(table)}")
    n_clean, n_bad = count(f"SELECT count(*) FROM {name}"), count(f"SELECT count(*) FROM {name}_quarantine")
    unique = count(f"SELECT count(DISTINCT ({key})) FROM {name}") == n_clean
    checks = {"one row per business key (STD-005)": unique, "no key lost: clean + quarantine = keys received (STD-006)": n_clean + n_bad == keys_in}
    if not all(checks.values()):
        con.execute("ROLLBACK")
        raise SystemExit(f"FAILED checks, nothing kept: {checks}")
    con.execute("COMMIT")
    rows = count(f"SELECT count(*) FROM bronze.{short(table)}")
    print(f"{name}: {rows} bronze rows, {keys_in} distinct {key} -> {n_clean} clean, {n_bad} quarantined")
    for check in checks:
        print("   check ok:", check)
    for row in con.execute(f"SELECT {key}, reason FROM {name}_quarantine ORDER BY 1").fetchall():
        print(f"   quarantined {row[0]}: {row[1]}")
    for col, *_ in con.execute(f"DESCRIBE {name}").fetchall():
        if col.startswith("flag_"):
            hit = [r[0] for r in con.execute(f"SELECT {key} FROM {name} WHERE {col} ORDER BY 1").fetchall()]
            print(f"   {col}: {', '.join(hit) or 'none'}")
    print(f"code: {state() / 'code' / f'silver_{short(table)}.sql'}")
    return 0


# ------------------------------------------------------------------ design (S2T)
DESIGN_TASK = """Propose the source-to-target mapping for the gold table, ONLY for what this requirement adds.
Aliases: c = silver.claim, p = silver.policy. Columns already designed are listed; do not repeat them.
Return ONLY JSON: {"columns": [{"name", "type", "kind": "derived"|"direct", "sql": "<one DuckDB expression>",
"sources": ["src_table.column"], "rules": ["<rule subject>"], "logic": "<plain English>"}]}
Every gold rule in the context must be cited. Invent nothing: if a rule is missing, do not guess.
Formats, checked by code:
- "sources": the ORIGINAL source columns from context.sources, written "src_<table>.<column>" (for example
  "src_policy.annual_premium"), even though the expression uses the alias c or p. Never "silver....".
- "rules": only the value of "subject" of each rule (for example "policy.status_codes"), no id, version or other text.
- Yes/no flags are VARCHAR holding 'Y' or 'N'."""


def design_path():
    return state() / "design.json"


def read_design():
    if design_path().exists():
        return json.loads(design_path().read_text())
    return {"table": TABLE, "status": "none", "decided_by": None, "requirements": [], "columns": [], "rules": {}}


def check_columns(columns, ctx, existing):
    errors, cited = [], set()
    rules = {r["subject"] for r in ctx["rules"]}
    for col in columns:
        n = col.get("name", "?")
        if not re.fullmatch(r"[a-z][a-z0-9_]*", n):
            errors.append(f"bad column name {n!r}")
        if n in existing:
            errors.append(f"{n} is already designed")
        for src in col.get("sources", []):
            t, _, c = src.partition(".")
            found = [x for x in ctx["sources"].get(t, {}).get("columns", []) if x["name"] == c]
            if not found:
                errors.append(f"{n}: source {src} is not in the context")
            elif found[0]["personal"]:
                errors.append(f"{n}: {src} is personal data (STD-010)")
        for subject in col.get("rules", []):
            if subject not in rules:
                errors.append(f"{n}: cites '{subject}', which is not in the context")
        if col.get("kind") == "derived" and not col.get("rules"):
            errors.append(f"{n}: derived column cites no rule (STD-009)")
        cited |= set(col.get("rules", []))
    for r in ctx["rules"]:
        if r["layer"] == "gold" and r["subject"] not in cited:
            errors.append(f"rule {r['id']} '{r['title']}' is not used by any column")
    return errors


def design(requirement):
    ctx = kv.context_data(kpack(), "gold", requirement)
    require_ready(ctx, f"design for {requirement}")
    subject = ctx["requirement"]["subject"]
    d = read_design()
    spec = load("fake_design.yaml")
    base = spec["base"]
    keep = [c for c in d["columns"] if c["requirement"] not in (subject, "base")]
    existing = {c["name"] for c in base} | {c["name"] for c in keep}
    if kv.SCHEMA == "real":
        new = agent("designer", DESIGN_TASK, {"context": ctx, "already_designed": sorted(existing)}).get("columns", [])
    else:
        new = spec["requirements"].get(subject)
        if not new:
            raise SystemExit(f"STOPPED: the fake agent has no design for {subject}")
    errors = check_columns(new, ctx, existing)
    if errors:
        print("REJECTED design (nothing saved):")
        for e in errors:
            print("   -", e)
        return 1
    d["columns"] = ([dict(c, requirement="base", rules=[]) for c in base] + keep + [dict(c, requirement=subject) for c in new])
    d["requirements"] = sorted(set(d["requirements"]) | {subject})
    for r in ctx["rules"]:
        d["rules"][r["subject"]] = {k: r[k] for k in ("id", "version", "value", "statement", "layer")}
    d.update(status="Proposed", decided_by=None)
    design_path().write_text(json.dumps(d, indent=1))
    with (state() / f"{TABLE}_s2t.csv").open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["target_column", "type", "kind", "sources", "logic", "expression", "rules", "requirement"])
        for c in d["columns"]:
            cites = ", ".join(f"{d['rules'][s]['id']} v{d['rules'][s]['version']}" for s in c.get("rules", []))
            w.writerow([c["name"], c["type"], c["kind"], ", ".join(c.get("sources", [])), c.get("logic", ""), c["sql"], cites, c["requirement"]])
    print(f"S2T for gold.{TABLE} (Proposed) - added for {ctx['requirement']['id']} {ctx['requirement']['title']}:")
    for c in new:
        cites = ", ".join(f"{d['rules'][s]['id']} v{d['rules'][s]['version']}" for s in c.get("rules", []))
        print(f"   {c['name']:18} {c['kind']:8} {c.get('logic', '')}  [{cites}]")
    for q in ctx["questions"]:
        print(f"   answered {q['id']} {q['title']}: {q['answer']}")
    print(f"checks ok: sources exist, rules cited, no personal data.\nfile: {state() / f'{TABLE}_s2t.csv'}\nNext: approve-design <your name>")
    return 0


def approve_design(*who):
    d = read_design()
    if d["status"] == "none" or not who:
        raise SystemExit("usage: approve-design <your name> (after design)")
    stale = changes(d)
    if stale:
        raise SystemExit("cannot approve, the knowledge changed since this design: run design again\n   " + "\n   ".join(stale.values()))
    d.update(status="Approved", decided_by=" ".join(who), decided_at=datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"))
    design_path().write_text(json.dumps(d, indent=1))
    print(f"S2T for gold.{TABLE} approved by {d['decided_by']}")
    return 0


# ------------------------------------------------------------------ gold
def current_rules():
    con = kv.db(kpack())
    rows = con.execute("SELECT subject, rule_id, version, value, statement, status FROM rules WHERE valid_to IS NULL").fetchall()
    return {r[0]: dict(zip(["id", "version", "value", "statement", "status"], r[1:])) for r in rows}


def changes(d):
    """Rules the design relies on that are no longer what was designed against."""
    now = current_rules()
    out = {}
    for subject, used in d["rules"].items():
        cur = now.get(subject)
        if not cur:
            out[subject] = f"{used['id']} no longer exists"
        elif cur["statement"] != used["statement"] or str(cur["value"]) != str(used["value"]):
            out[subject] = f"{used['id']} changed: v{used['version']} \"{used['statement']}\" -> v{cur['version']} \"{cur['statement']}\" [{cur['status']}]"
        elif cur["status"] != "Approved":
            out[subject] = f"{used['id']} is no longer approved ({cur['status']})"
    return out


def gold():
    d = read_design()
    if d["status"] != "Approved":
        raise SystemExit(f"STOPPED: the S2T is not approved (status: {d['status']}). Run design, review the file, approve-design.")
    stale = changes(d)
    if stale:
        raise SystemExit("STOPPED: the knowledge changed since the S2T was approved. Run impact.\n   " + "\n   ".join(stale.values()))
    standards = {}
    for req in d["requirements"]:
        ctx = kv.context_data(kpack(), "gold", req)
        require_ready(ctx, "gold build")
        standards.update({s["id"]: s for s in ctx["standards"]})
    rules = d["rules"]
    joins = any(s.startswith("src_policy.") for c in d["columns"] for s in c.get("sources", []))
    con = warehouse()
    have = {f"{s}.{t}" for s, t in con.execute("SELECT table_schema, table_name FROM information_schema.tables").fetchall()}
    need = ["silver.claim"] + (["silver.policy"] if joins else [])
    if set(need) - have:
        raise SystemExit("STOPPED: build silver first: " + ", ".join(sorted(set(need) - have)))
    cols = []
    for c in d["columns"]:
        note = "".join(f" {rules[s]['id']} v{rules[s]['version']}" for s in c.get("rules", []))
        cols.append((f"    CAST({one_expr(fill(c['sql'], rules))} AS {c['type']}) AS {c['name']}", note))
    select = "\n".join(text + ("," if i < len(cols) - 1 else "") + (f"  --{note}" if note else "") for i, (text, note) in enumerate(cols))
    sql = f"SELECT\n{select}\nFROM silver.claim c" + ("\nLEFT JOIN silver.policy p ON p.policy_id = c.policy_id" if joins else "")
    used = [dict(v, subject=s) for s, v in rules.items()]
    code = header(f"gold.{TABLE}, from the S2T approved by {d['decided_by']}", used, standards.values()) + \
        f"CREATE OR REPLACE TABLE gold.{TABLE} AS\n{sql};\n"
    save_code(f"gold_{TABLE}.sql", code)
    names = [c["name"] for c in d["columns"]]
    before = None
    if f"gold.{TABLE}" in have and "large_claim_flag" in [c[0] for c in con.execute(f"DESCRIBE gold.{TABLE}").fetchall()]:
        before = [r[0] for r in con.execute(f"SELECT claim_id FROM gold.{TABLE} WHERE large_claim_flag='Y' ORDER BY 1").fetchall()]
    con.execute("SET enable_external_access=false")
    con.execute("BEGIN")
    for stmt in duckdb.extract_statements(code):
        con.execute(stmt)
    count = lambda q: con.execute(q).fetchone()[0]
    t = f"gold.{TABLE}"
    n = count(f"SELECT count(*) FROM {t}")
    checks = [("row count equals silver.claim", n == count("SELECT count(*) FROM silver.claim")),
              ("claim_id unique and not null", n == count(f"SELECT count(DISTINCT claim_id) FROM {t}"))]
    if "large_claim_flag" in names:
        checks.append(("large_claim_flag is Y or N", count(f"SELECT count(*) FROM {t} WHERE large_claim_flag NOT IN ('Y','N') OR large_claim_flag IS NULL") == 0))
    if "net_claim_amount" in names:
        checks.append(("net_claim_amount between 0 and claim_amount", count(f"SELECT count(*) FROM {t} WHERE net_claim_amount < 0 OR net_claim_amount > claim_amount") == 0))
        checks.append(("every claim has a usable policy", count(f"SELECT count(*) FROM {t} WHERE net_claim_amount IS NULL") == 0))
    failed = [c for c, ok in checks if not ok]
    if failed:
        con.execute("ROLLBACK")
        raise SystemExit("FAILED checks, previous table kept: " + "; ".join(failed))
    con.execute("COMMIT")
    contract = {"table": t, "version": datetime.date.today().isoformat(), "owner": "Claims programme", "approved_by": d["decided_by"],
                "requirements": d["requirements"], "grain": "one row per claim_id (latest version)",
                "columns": [{"name": c["name"], "type": c["type"], "meaning": c.get("logic", ""), "sources": c.get("sources", []),
                             "rules": [f"{rules[s]['id']} v{rules[s]['version']}" for s in c.get("rules", [])]} for c in d["columns"]],
                "quality_checks": [c for c, _ in checks], "personal_data": "none"}
    (state() / f"{TABLE}_contract.yaml").write_text(yaml.safe_dump(contract, sort_keys=False), encoding="utf-8")
    print(f"{t}: {n} rows, {len(names)} columns")
    for c, _ in checks:
        print("   check ok:", c)
    if "large_claim_flag" in names:
        large = [r[0] for r in con.execute(f"SELECT claim_id FROM {t} WHERE large_claim_flag='Y' ORDER BY 1").fetchall()]
        print(f"   large claims ({len(large)}): {', '.join(large)}")
        if before is not None and before != large:
            print(f"   previous build ({len(before)}): {', '.join(before)}")
    print(f"code: {state() / 'code' / f'gold_{TABLE}.sql'}\ncontract: {state() / f'{TABLE}_contract.yaml'}")
    return 0


def one_expr(expr):
    if ";" in expr or "--" in expr:
        raise SystemExit("STOPPED: not a single expression: " + expr)
    one_select(f"SELECT {expr}")
    return expr


# ------------------------------------------------------------------ look
def show(table, *where):
    if not re.fullmatch(r"(bronze|silver|gold)\.[a-z_]+", table):
        raise SystemExit("usage: show <bronze|silver|gold>.<table>")
    con = warehouse()
    con.execute("SET enable_external_access=false")
    hidden = "EXCLUDE (_load_ts, _source_file)" if table.startswith("bronze.") else ""
    con.sql(f"SELECT * {hidden} FROM {table} {'WHERE ' + ' '.join(where) if where else ''} ORDER BY 1").show(max_rows=60, max_width=200)
    return 0


def impact():
    d = read_design()
    if d["status"] == "none":
        print("nothing designed yet")
        return 0
    stale = changes(d)
    if not stale:
        print("no impact: the design matches the approved knowledge")
        return 0
    print("Knowledge changed since the design:")
    for line in stale.values():
        print("   -", line)
    hit = [c for c in d["columns"] if set(c.get("rules", [])) & set(stale)]
    print("Out of date:")
    for c in hit:
        print(f"   - gold.{TABLE}.{c['name']} (S2T row, code, contract) because of requirement {c['requirement']}")
    upstream = [d["rules"][s]["id"] for s in stale if d["rules"].get(s, {}).get("layer") == "silver"]
    if upstream:
        print("   - silver tables using " + ", ".join(upstream))
    print("Not affected: " + (", ".join(c["name"] for c in d["columns"] if c not in hit) or "nothing"))
    again = sorted({c["requirement"] for c in hit if c["requirement"] != "base"})
    print("Next: approve the changed knowledge, then: " + "; ".join(f"design {r}" for r in again) + "; approve-design; gold")
    return 0


def status():
    d = read_design()
    print(f"schema   : {kv.SCHEMA}")
    print(f"S2T      : {d['status']}" + (f" by {d['decided_by']}" if d["decided_by"] else "")
          + (f" for {', '.join(d['requirements'])}" if d["requirements"] else ""))
    con = warehouse()
    for s, t in con.execute("SELECT table_schema, table_name FROM information_schema.tables WHERE table_schema IN ('bronze','silver','gold') ORDER BY 1,2").fetchall():
        print(f"table    : {s}.{t} ({con.execute(f'SELECT count(*) FROM {s}.{t}').fetchone()[0]} rows)")
    print(f"files    : {state()}")
    return 0


def reset():
    shutil.rmtree(state(), ignore_errors=True)
    print(f"removed delivery output for schema {kv.SCHEMA}")
    return 0


def coordinator(action="", *words):
    """The Omnigent coordinator, in three parts (see the runbook):  serve | host | ask "<request>" """
    omnigent = kl_settings.load()["omnigent"]
    command, url = omnigent_command(omnigent), omnigent["server_url"]
    env = dict(os.environ, PYTHONPATH=os.pathsep.join(filter(None, [str(REPO), os.environ.get("PYTHONPATH", "")])),
               KNOWLEDGE_LAYER=str(KL), POC_PYTHON=sys.executable, POC_MODE=omnigent["coordinator_drafting_mode"])
    steps = {"serve": [["stop"], ["server", "--no-open", "--agent", str(REPO / "omnigent" / "coordinator.yaml")]],
             "host": [["host", "--server", url, "--background"]],
             "ask": [["run", "--server", url, "--agent", "sdlc_coordinator", "-p", " ".join(words)]]}
    if action not in steps or (action == "ask" and not words):
        raise SystemExit('usage: coordinator serve | coordinator host | coordinator ask "<request>"')
    code = 0
    for args in steps[action]:
        code = subprocess.call([*command, *args], cwd=REPO, env=env)
    return code


def main(argv):
    argv = kv.use_mode(argv)
    batch = None
    if "--batch" in argv:
        i = argv.index("--batch")
        batch = argv[i + 1]
        del argv[i:i + 2]
    commands = {"bronze": bronze, "silver": silver, "design": design, "approve-design": approve_design, "gold": gold,
                "show": show, "impact": impact, "status": status, "reset": reset, "coordinator": coordinator}
    if not argv or argv[0] not in commands:
        print(__doc__)
        return 1
    kwargs = {"batch": batch} if batch else {}
    return commands[argv[0]](*argv[1:], **kwargs)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
