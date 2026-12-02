"""Modes `api` and `omnigent` end to end against STAND-INS: a local server that speaks the Messages API, and a script
that behaves like `omnigent run`. Both serve the fake replies. This tests the plumbing without credits; it says
nothing about how good a real model's answers will be.

  python tests\\test_modes.py
"""
import json
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from common import Run

TESTS = Path(__file__).resolve().parent
requests = []


class Server(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_POST(self):
        import stand_in

        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        requests.append({"model": body["model"], "key": self.headers.get("x-api-key") or (self.headers.get("authorization") or "").removeprefix("Bearer "),
                         "fallbacks": body.get("fallbacks"), "effort": body.get("output_config", {}).get("effort")})
        text = stand_in.reply(body["messages"][0]["content"])
        start = {"type": "message_start", "message": {"id": "msg_1", "type": "message", "role": "assistant", "model": body["model"],
                 "content": [], "stop_reason": None, "stop_sequence": None, "usage": {"input_tokens": 1, "output_tokens": 1}}}
        events = [start,
                  {"type": "content_block_start", "index": 0, "content_block": {"type": "text", "text": ""}},
                  {"type": "content_block_delta", "index": 0, "delta": {"type": "text_delta", "text": text}},
                  {"type": "content_block_stop", "index": 0},
                  {"type": "message_delta", "delta": {"stop_reason": "end_turn", "stop_sequence": None}, "usage": {"output_tokens": 1}},
                  {"type": "message_stop"}]
        out = "".join(f"event: {e['type']}\ndata: {json.dumps(e)}\n\n" for e in events).encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Content-Length", str(len(out)))
        self.end_headers()
        self.wfile.write(out)


def flow(run):
    run("kb", "build", contains=["0 rejected", "broken 0", "schema real"])
    for t in ("src_claim", "src_policy", "src_payment"):
        run.approve_pending("bronze", t)
        run("dp", "bronze", t, contains=["STD-004 ok"])
    for t in ("src_claim", "src_policy"):
        run.approve_pending("silver", t)
        run("dp", "silver", t, contains=["builder agent working"])
    run.approve_pending("gold", "claim.large")
    run.answer_open("gold", "claim.large")
    run("dp", "design", "claim.large", contains=["Proposed"])
    run("dp", "approve-design", "test")
    run("dp", "gold", contains=["large claims (4)"])


server = ThreadingHTTPServer(("127.0.0.1", 0), Server)
threading.Thread(target=server.serve_forever, daemon=True).start()
tmp = Path(tempfile.mkdtemp(prefix="modes-"))

print("--- mode api (stand-in endpoint)")
api = Run(tmp / "api", POC_MODE="api", POC_API_BASE_URL=f"http://127.0.0.1:{server.server_port}", ANTHROPIC_API_KEY="stand-in-key", NO_PROXY="127.0.0.1")
api("kb", "check", "--call", contains=["model answers", "all good"])
flow(api)
server.shutdown()
api.check("api: requests reached the endpoint with the key", len(requests) > 10 and all(r["key"] == "stand-in-key" for r in requests), f"count={len(requests)}")
api.check("api: model, effort and fallbacks as set", requests[0]["model"] == "claude-opus-5-5" and requests[0]["effort"] == "high" and requests[0]["fallbacks"] == "default", str(requests[0]))
api("kb", "build", contains=["0 rejected"])                      # server is off: must be served from the cache

print("--- mode omnigent (stand-in command)")
omni = Run(tmp / "omni", POC_MODE="omnigent", POC_OMNIGENT_COMMAND=f'"{sys.executable}" "{TESTS / "stand_in.py"}"')
omni("kb", "check", "--call", contains=["model answers", "all good"])
flow(omni)

print("--- coordinator commands (stand-in command that shows how it was called)")
echo = Run(tmp / "echo", POC_OMNIGENT_COMMAND=f'"{sys.executable}" "{TESTS / "echo_args.py"}"')
echo("dp", "coordinator", "ask", "Load the claim data", contains=["run --server http://127.0.0.1:6767 --agent sdlc_coordinator -p Load the claim data", "ENV: fake True True"])
echo("dp", "coordinator", "host", contains=["host --server http://127.0.0.1:6767 --background"])
echo("dp", "coordinator", "serve", contains=["stop", "server --no-open --agent", "coordinator.yaml"])
echo("dp", "coordinator", code=1, contains=["usage"])

runs = (api, omni, echo)
passed, failed = sum(r.passed for r in runs), sum(r.failed for r in runs)
print(f"\n{passed}/{passed + failed} passed   (temporary folder: {tmp})")
raise SystemExit(1 if failed else 0)
