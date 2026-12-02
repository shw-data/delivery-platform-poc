"""Shared by the tests: runs the two run.py entry points with their output in a temporary folder."""
import os
import subprocess
import sys
from pathlib import Path

DP = Path(__file__).resolve().parents[1]
KL = Path(os.environ.get("KNOWLEDGE_LAYER") or DP.parent / "knowledge-layer").resolve()


class Run:
    def __init__(self, folder, **env):
        self.folder = folder
        base = {k: v for k, v in os.environ.items() if not k.startswith("POC_") and k != "ANTHROPIC_AUTH_TOKEN"}
        defaults = dict(KL_STATE=str(folder / "kl"), DP_STATE=str(folder / "dp"), KNOWLEDGE_LAYER=str(KL), POC_MODE="fake",
                        POC_PACK="packs/claims-v0")
        self.env = {**base, **defaults, **env}
        self.passed = self.failed = 0

    def raw(self, tool, *args):
        repo = KL if tool == "kb" else DP
        return subprocess.run([sys.executable, str(repo / "run.py"), *args], capture_output=True, text=True, encoding="utf-8",
                              errors="replace", env=self.env)

    def check(self, name, ok, detail=""):
        self.passed, self.failed = self.passed + bool(ok), self.failed + (not ok)
        print(("ok   " if ok else "FAIL ") + name + ("" if ok else f"\n{detail}"))

    def __call__(self, tool, *args, code=0, contains=()):
        p = self.raw(tool, *args)
        out = p.stdout + p.stderr
        self.check(f"{tool} {' '.join(args)[:60]}", p.returncode == code and all(c in out for c in contains), out[-900:])
        return out

    def approve_pending(self, layer, target):
        """Test only: approve whatever this request needs."""
        out = self.raw("kb", "context", layer, target).stdout
        line = next((x for x in out.splitlines() if "not approved:" in x), "")
        if line:
            self("kb", "approve", "test", *[x.strip() for x in line.split("not approved:")[1].split(",")])

    def answer_open(self, layer, target):
        """Test only: answer the open questions this request is blocked on."""
        for x in self.raw("kb", "context", layer, target).stdout.splitlines():
            if x.strip().startswith("- open question "):
                self("kb", "answer", "test", x.split("open question ")[1].split()[0], "flag only")
