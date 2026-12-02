# Runbook (Windows)

Two folders that work together. Keep them **side by side**:

| Folder | What it does |
|---|---|
| `knowledge-layer` | Documents and source facts → knowledge → context; human approvals |
| `delivery-platform` | Context → bronze, silver, mapping, gold, checks, data contract; Omnigent coordinator |

All data and documents are fictional.

## 1. The three modes

| Mode | Who drafts | Needs | Use it for |
|---|---|---|---|
| `fake` (default) | Hand-written replies in the packs | No key, no network after setup | Demo, rehearsal, tests |
| `api` | A model at your endpoint, with your key | Endpoint, key; costs money | Real results without Omnigent |
| `omnigent` | A model through the `omnigent` command | Omnigent and its credentials; costs money | Real results with Omnigent |

Checks, approval gates, context selection and SQL execution are the same code in all three. `fake` writes to a `fake` area; `api` and `omnigent` share a `real` area. Approvals never cross between them.

## 2. Prerequisites

| Item | Notes |
|---|---|
| Windows 10 or 11, PowerShell | |
| Python 3.10 or newer | Tested with 3.13. No admin rights needed if installed for your user |
| Git | To clone |
| Python packages | `knowledge-layer\requirements.txt`: pyyaml, openpyxl, duckdb, fastembed, anthropic |
| Embedding model | `BAAI/bge-small-en-v1.5`, downloaded on first use (about 130 MB). Optional: `embeddings: false` skips it |
| For `api` | An endpoint address (optional), a key, a model name |
| For `omnigent` | The `omnigent` command and its credentials. **Not yet tried on Windows** |

DuckDB is a Python package: no database server.

### On a company laptop, check first
- You may bring this code in.
- pip may need your company's package index or proxy.
- The embedding model comes from Hugging Face, which may be blocked. Copy the `knowledge-layer\.models` folder from another machine, or set `embeddings: false`.
- In `api` and `omnigent` modes your documents are sent to a model. Use an approved endpoint.

## 3. Install

```powershell
git clone <knowledge-layer repo url>
git clone <delivery-platform repo url>
```

```powershell
python -m venv knowledge-layer\.venv
knowledge-layer\.venv\Scripts\python.exe -m pip install -r knowledge-layer\requirements.txt
```

```powershell
cd delivery-platform
. .\shortcuts.ps1
kb check
```

`kb check` should end with `all good`.

If PowerShell refuses to run `shortcuts.ps1`, paste this from inside `delivery-platform` instead:

```powershell
$d = (Get-Location).Path
$py = "$d\..\knowledge-layer\.venv\Scripts\python.exe"
function kb { & $py "$d\..\knowledge-layer\run.py" @args }
function dp { & $py "$d\run.py" @args }
```

## 4. Settings

Defaults are in `settings.yaml` in each folder. **Don't edit them.** Put only what differs into `settings.local.yaml` next to it. Keys go in `knowledge-layer\.env`. None of these three is committed.

Priority: command line `--mode`, environment variables, `settings.local.yaml`, `settings.yaml`.

### knowledge-layer

| Setting | Default | Meaning | Environment variable |
|---|---|---|---|
| `mode` | `fake` | `fake`, `api`, `omnigent` | `POC_MODE` |
| `pack` | `packs/claims-v0` | project pack folder | `POC_PACK` |
| `state_dir` | `state` | database and review sheets | `POC_STATE_DIR` |
| `embeddings` | `true` | `false` = no model download | `POC_EMBEDDINGS` |
| `embedding_model`, `embedding_dim` | bge-small, 384 | change both together | `POC_EMBEDDING_MODEL`, `POC_EMBEDDING_DIM` |
| `embedding_cache_dir` | `.models` | where the downloaded model lives | `POC_EMBEDDING_CACHE_DIR` |
| `api.provider` | `anthropic` | `anthropic`, `bedrock`, `foundry`, `vertex` | `POC_API_PROVIDER` |
| `api.base_url` | empty | gateway address | `POC_API_BASE_URL` |
| `api.api_key_env` | `ANTHROPIC_API_KEY` | **name** of the variable holding the key | `POC_API_API_KEY_ENV` |
| `api.model` | `claude-opus-5-5` | model id at your provider | `POC_API_MODEL` |
| `api.max_tokens`, `api.effort` | 64000, high | reply size and depth | `POC_API_MAX_TOKENS`, `POC_API_EFFORT` |
| `api.fallbacks` | `true` | retry a declined request on another model | `POC_API_FALLBACKS` |
| `api.region`, `api.resource`, `api.project_id` | empty | for bedrock, foundry, vertex | `POC_API_REGION`, ... |
| `omnigent.command` | `omnigent` | a path, or several words | `POC_OMNIGENT_COMMAND` |
| `omnigent.timeout`, `omnigent.server_url` | 600, `http://127.0.0.1:6767` | | `POC_OMNIGENT_TIMEOUT`, ... |
| `omnigent.coordinator_drafting_mode` | `fake` | who drafts while the coordinator drives | `POC_OMNIGENT_COORDINATOR_DRAFTING_MODE` |

### delivery-platform

| Setting | Default | Meaning |
|---|---|---|
| `knowledge_layer` | `../knowledge-layer` | where the other folder is (or `KNOWLEDGE_LAYER`) |
| `pack` | `packs/claims-v0` | fake replies and next-day data |
| `work_dir` | `work` | warehouse, mapping files, code, contracts |

`POC_PYTHON` overrides the Python the shortcuts use.

## 5. Run in `fake` mode

Follow [DEMO.md](DEMO.md) (about 15 minutes).

## 6. Run in `api` mode

1. Create `knowledge-layer\.env`:

```text
ANTHROPIC_API_KEY=your-key-here
```

2. Create `knowledge-layer\settings.local.yaml`:

```yaml
mode: api
api:
  model: claude-opus-5-5      # claude-sonnet-5-5 costs about half
```

3. Check it. `--call` makes one very small paid request:

```powershell
kb check --call
```

4. Build and review:

```powershell
kb build
```

```powershell
kb sql "select req_id, subject, title, status from requirements"
```

5. Continue as in the demo, with these differences:
   - IDs and subject names differ from the fake ones. Approve the IDs that `kb context ...` lists.
   - Use the requirement's id (such as `REQ-008`) with `kb context gold`, `kb trace` and `dp design`.
   - Replies are cached, so a rebuild costs nothing. `kb reset` clears them.

**Supported endpoints** are those that speak the Claude Messages API: Anthropic directly, a gateway in front of it, Amazon Bedrock, Microsoft Foundry, Google Vertex. An OpenAI-style endpoint is **not** supported. For `bedrock` or `vertex`, also run `pip install "anthropic[bedrock]"` or `"anthropic[vertex]"`.

### Through a Databricks gateway (documented route; not tried against a real workspace)

Databricks documents calling Claude with the Anthropic Messages API. Ask your admin for:

| Need | Notes |
|---|---|
| Endpoint address | `https://<workspace-host>/ai-gateway/anthropic` or `https://<workspace-host>/serving-endpoints/anthropic` |
| Model name | Exactly as your workspace lists it (for example `system.ai.claude-...` or `databricks-claude-...`) |
| Credential | Databricks' examples use a personal access token; your company may use a service principal |
| Feature access | Claude's Messages API is documented as beta and may need enabling by an admin |

```yaml
# knowledge-layer\settings.local.yaml
mode: api
embeddings: false
api:
  base_url: https://<workspace-host>/ai-gateway/anthropic
  api_key_env: DATABRICKS_TOKEN
  model: <exact model name>
  fallbacks: false
  effort: ""
  max_tokens: 16000
```

Put `DATABRICKS_TOKEN=...` in `knowledge-layer\.env`. If you get a 401 or 403, the token may need to be sent as an `Authorization: Bearer` header the way Databricks documents; that is a small code change.

## 7. Run in `omnigent` mode

**Not yet tried on native Windows.** The code has been tested with a stand-in for the `omnigent` command, and earlier on Linux with the real one.

Set Omnigent's model credentials with `omnigent setup`. The coordinator uses the `claude-sdk` harness, so it needs a Claude model.

**a. Omnigent as the model caller:**

```yaml
# knowledge-layer\settings.local.yaml
mode: omnigent
```

```powershell
kb check --call
```

A request longer than about 30,000 characters is refused, because of the Windows command-line limit; use `api` mode for very long documents.

**b. Omnigent as the coordinator** (plain-language requests):

Omnigent accepts the coordinator's Python tools only when the person running the server registers the agent. That marks the code in `tools\coordinator_tools.py` as trusted on that machine. **Ask first on a company system.**

Terminal 1, stays running:

```powershell
dp coordinator serve
```

This runs `omnigent stop` first, which ends other Omnigent sessions on the machine.

Terminal 2, once:

```powershell
dp coordinator host
```

Then send requests:

```powershell
dp coordinator ask "Load the claim data into bronze"
```

The tools draft with the `fake` replies unless you change `omnigent.coordinator_drafting_mode`, so you pay only for the coordinator.

The coordinator has **no tool to approve**, answer a question or sign off a mapping. When it stops, type the command it shows in another window:

```powershell
kb approve YourName SRC-src_claim STD-001 STD-002 STD-003 STD-004 STD-010
```

Not yet verified: whether the `claude-sdk` harness offers its own shell tool. A policy asks you before any such use; **refuse it** if it tries to approve something.

Finish with `omnigent stop`.

## 8. Tests

From `delivery-platform`. No key or credits needed.

```powershell
..\knowledge-layer\.venv\Scripts\python.exe tests\test_flow.py
```

```powershell
..\knowledge-layer\.venv\Scripts\python.exe tests\test_modes.py
```

## 9. What has been tested

| | Native Windows |
|---|---|
| `fake`, full flow (51 checks) | Passed |
| `api`, against a local stand-in endpoint | Passed |
| `omnigent` as model caller, against a stand-in command | Passed |
| `coordinator serve/host/ask` build the right commands, against a stand-in | Passed |
| A real model through Omnigent: extraction | Ran earlier on Linux; **quality not good enough** (lost a threshold, duplicated requirements) |
| A real model: one mapping draft | Ran earlier on Linux; rejected, then passed after clearer instructions |
| Real Omnigent server and coordinator | Worked on Linux; **not tried on Windows** |
| `api` against a real endpoint, a Databricks gateway | **Not tested** |

## 10. Problems

| Message | What to do |
|---|---|
| `nothing built yet: run build first` | `kb build` |
| `knowledge layer not found` | Put both folders side by side, or set `knowledge_layer` |
| `MISSING embedding model` | Copy `.models` from another machine, or `embeddings: false` |
| `DLL load failed` | The embedding package may need the Microsoft Visual C++ runtime; or `embeddings: false` |
| `endpoint rejected the key` | Check `.env` and `api.api_key_env` |
| `model or endpoint not found` | Check `api.model` and `api.base_url` |
| Error naming `fallbacks` or `effort` | `api.fallbacks: false` or `api.effort: ""` |
| `close the review sheet (Excel)` | Close the file, run again |
| `omnigent not found` | Install it, set `omnigent.command`, or use `api` mode |
| A command stops with `STOPPED` | Expected: it lists what a person must approve or answer |
