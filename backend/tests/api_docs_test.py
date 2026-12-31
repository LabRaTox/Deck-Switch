"""The description at /api/docs is complete and English.

    cd backend
    d=$(mktemp -d)
    env XDG_CONFIG_HOME=$d XDG_DATA_HOME=$d ../.venv/bin/python tests/api_docs_test.py
"""
import _wache  # stops instead of writing to the real config

_wache.sichere_umgebung()

import json
import re
import sys
import warnings

from deckswitch import api_docs
from deckswitch.runtime import Runtime
from deckswitch.server import create_app

FAILS = []


def check(name, condition, detail=""):
    print(f"  {'✔' if condition else '✘'} {name}" + (f"  ({detail})" if detail else ""))
    if not condition:
        FAILS.append(name)


def texts(node):
    """Every summary and description in the schema."""
    if isinstance(node, dict):
        for key, value in node.items():
            if key in ("summary", "description") and isinstance(value, str):
                yield value
            else:
                yield from texts(value)
    elif isinstance(node, list):
        for value in node:
            yield from texts(value)


with warnings.catch_warnings(record=True) as caught:
    warnings.simplefilter("always")
    schema = create_app(Runtime(), host="127.0.0.1", port=8770).openapi()

calls = [f"{m.upper()} {p}" for p, ops in schema["paths"].items() for m in ops]
written = [call for section in api_docs.ENDPOINTS.values() for call in section]
missing = sorted(set(calls) - set(written))
stale = sorted(set(written) - set(calls))
check("every endpoint has a text", not missing, ", ".join(missing))
check("no text without an endpoint", not stale, ", ".join(stale))
check("no endpoint is listed twice", len(written) == len(set(written)))

ids = [op["operationId"] for ops in schema["paths"].values() for op in ops.values()]
check("ids are unique", len(ids) == len(set(ids)))
check("no warnings", not caught, "; ".join(str(w.message) for w in caught))

german = re.compile(r"[äöüßÄÖÜ—]|\b(der|die|das|und|nicht|ein|eine|für|wird|ist)\b")
found = [t for t in texts(schema) if german.search(t)]
check("all texts are English", not found, "; ".join(found[:3]))
check("the schema is valid JSON", bool(json.dumps(schema)))

if FAILS:
    print(f"\n{len(FAILS)} failed: {', '.join(FAILS)}")
    sys.exit(1)
print("\nall green")
