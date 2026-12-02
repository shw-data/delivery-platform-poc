"""Test double for a model: picks the fake reply that matches the request. Also runs as a stand-in `omnigent` command."""
import json
import sys

import yaml

from common import DP, KL


def load(path):
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def reply(message):
    if "Return ONLY this JSON object" in message:
        return '{"ok": true}'
    if message.startswith("Extract knowledge"):
        fake = load(KL / "packs/claims-v0/fake_model.yaml")
        doc = message.split("\n\nDOCUMENT ")[1].split(" ")[0]
        found = fake.get(doc, [])
        return json.dumps({"statements": found, "subjects": {s["subject"]: fake["_subjects"].get(s["subject"], {}) for s in found}}, default=str)
    context = json.loads(message[message.rindex('\n{\n "context"') + 1:])["context"]
    if message.startswith("Propose"):
        return json.dumps({"columns": load(DP / "packs/claims-v0/fake_design.yaml")["requirements"][context["requirement"]["subject"]]})
    return json.dumps(load(DP / "packs/claims-v0/fake_silver.yaml")[context["target"]])


if __name__ == "__main__":
    print(reply(sys.argv[sys.argv.index("-p") + 1]))
