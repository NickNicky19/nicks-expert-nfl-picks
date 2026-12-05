"""Check the owner exchange closure and optionally execute B's isolated review."""
import argparse
import hashlib
import json
import shutil
import subprocess
import sys
from pathlib import Path

CODE = "9e0168ea0676d77b6f355df995cec608d3a58a22"
PREFIX = Path("reports/probability-first-website-v1/agreement-v1")
BOUND_MANIFEST = "6a4733e99d2d71d8fe52dc7e6e5436bf33245d8cb0d71343e0877c3020b767fc"


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def check(path, expected):
    if not path.is_file() or digest(path) != expected:
        raise ValueError(f"Missing or different bytes: {path}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("closure", type=Path, help="Unpacked authorized private handoff")
    parser.add_argument("--repo", type=Path, help="Website checkout at the immutable reporting revision")
    parser.add_argument("--review", type=Path, help="New empty output location for an independent policy replay")
    parser.add_argument("--witness-dir", type=Path, help="Optional retained originals for both source-admission reviews")
    args = parser.parse_args()
    root = args.closure.resolve()
    manifest = root / "MANIFEST.json"
    check(manifest, BOUND_MANIFEST)
    records = json.loads(manifest.read_bytes())
    for name, rec in records.items():
        path = root / name
        check(path, rec["sha256"])
        if path.stat().st_size != rec["bytes"]:
            raise ValueError(f"Length differs: {name}")
    print(f"Reopened {len(records)} content-bound bodies.", flush=True)
    if args.review is None:
        if args.witness_dir:
            parser.error("--witness-dir requires --review and --repo")
        return
    if args.repo is None:
        parser.error("--review requires --repo")
    checkout = args.repo.resolve()
    out = args.review.resolve()
    source = checkout / PREFIX
    if subprocess.check_output(["git", "-C", str(checkout), "rev-parse", "HEAD"], text=True).strip() != CODE:
        raise ValueError("Unexpected Website revision")
    changed = subprocess.check_output(["git", "-C", str(checkout), "status", "--porcelain", "--",
                                       "tools", "pull", str(PREFIX)])
    if changed:
        raise ValueError("Reviewer requires a clean code and input tree")
    out.mkdir(mode=0o700)
    inp = out / "inputs"
    inp.mkdir()
    for source_input in (root / "inputs").iterdir():
        if source_input.name != "website-graded-policy-slots-v1.json.gz":
            if source_input.name.startswith("website-grade-overlay-"):
                shutil.copyfile(source_input, inp / source_input.name)
            else:
                (inp / source_input.name).symlink_to(source_input, target_is_directory=source_input.is_dir())
    py = sys.executable
    subprocess.run([py, str(source / "selection.py"), str(inp), str(out / "FROZEN_LISTS.json")], check=True)
    check(out / "FROZEN_LISTS.json", records["website/FROZEN_LISTS.json"]["sha256"])
    shutil.copyfile(source / "measure.py", out / "measure.py")
    subprocess.run([py, str(out / "measure.py"), str(inp)], check=True)
    for name in ("POLICY_RESULTS.json", "POINT_AND_DIRECTION_RESULTS.json.gz"):
        check(out / name, records["website/" + name]["sha256"])
    name = "website-graded-policy-slots-v1.json.gz"
    check(inp / name, records["inputs/" + name]["sha256"])
    print("Reproduced frozen lists, policy and numerical/direction summaries, and graded slots.", flush=True)
    if args.witness_dir is None:
        print("Source admission replay requires the original source bodies. Scope: policy/results only.")
        return
    witnesses = args.witness_dir.resolve()
    (inp / "sources").symlink_to(witnesses, target_is_directory=True)
    for version in (1, 2):
        witness_manifest = root / f"bindings/SOURCE_WITNESSES_V{version}.json"
        for filename, rec in json.loads(witness_manifest.read_bytes()).items():
            check(witnesses / filename, rec["sha256"])
        # Historical verifier unions these two mappings. Persist the exact combined
        # witnessed values and preserve the original source-observation clocks.
        (inp / "source-reads.json").write_bytes(witness_manifest.read_bytes())
        (inp / "football-sources.json").write_text("{}")
        subprocess.run([py, str(source / "verify_grades.py"), str(inp), str(version)], check=True)
        name = f"website-grade-overlay-v{version}.zip"
        check(inp / name, records["inputs/" + name]["sha256"])
    print("Reproduced both admission overlays from the hash-bound source bytes.")


if __name__ == "__main__":
    main()
