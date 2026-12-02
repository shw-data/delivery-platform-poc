"""Stand-in for the omnigent command that only shows how it was called."""
import os
import sys

print("CALLED:", " ".join(sys.argv[1:]))
print("ENV:", os.environ.get("POC_MODE"), os.environ.get("POC_PYTHON") is not None, os.environ.get("KNOWLEDGE_LAYER") is not None)
