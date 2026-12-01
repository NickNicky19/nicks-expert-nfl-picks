"""Exact old-v2 test inputs, never the new engine under an old model ID."""
from contextlib import contextmanager
from functools import lru_cache
import hashlib
from pathlib import Path
import subprocess
import tempfile

import classic_model_v2 as presence

ROOT = Path(__file__).resolve().parents[1]
REVISION = "ab10cbe2dd3e1d3dbd20fb6d54e45902a1e5cd6f"


@lru_cache(maxsize=128)
def retained_bytes(name):
    raw = subprocess.check_output(["git", "--no-replace-objects", "-C", str(ROOT), "show", REVISION + ":" + name])
    if name in presence.ENGINE and hashlib.sha256(raw).hexdigest() != presence.ENGINE[name]:
        raise AssertionError("Retained old-v2 source does not match its immutable manifest: " + name)
    return raw


def copy_engine(target):
    target = Path(target)
    for name in presence.ENGINE:
        path = target / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(retained_bytes(name))


@contextmanager
def engine_root():
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        copy_engine(root)
        yield root


def descriptor():
    with engine_root() as root:
        return presence.contract(root)


@contextmanager
def policy_root(policy):
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        for name in set(policy["website_code_sha256"]) | {"config/weekly-derived-selected-policy-v2.json"}:
            path = root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(retained_bytes(name))
        yield root
