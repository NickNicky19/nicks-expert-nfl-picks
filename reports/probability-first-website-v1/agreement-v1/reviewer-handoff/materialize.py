"""Stage the immutable Website reviewer inputs without copying private data between owners."""
import argparse
import hashlib
import json
import shutil
import urllib.request
import zipfile
from pathlib import Path

from review import BOUND_MANIFEST, check

REGISTRY = Path(__file__).parent / "INPUTS_V1.json"
ORDER = ("website/RESULT_RECEIPT.json", "inputs/board-refs.json")
PERMITTED = {"NickNicky19/nicks-expert-nfl-picks", "NickNicky19/NFL-forecasting-NGS-C"}


def source(name, binding, root, exchange):
    if name == "inputs/board-refs.json":
        records = json.loads((root / ORDER[0]).read_bytes())["board_inputs"]
        return (json.dumps(records, indent=2) + "\n").encode()
    if binding.get("approved_private"):
        if exchange is None:
            return None
        original = exchange / binding["exchange_name"]
        if not original.is_file():
            raise FileNotFoundError(f"{original.name} is required from the unchanged private owner exchange")
        return original.read_bytes()
    if "member" in binding:
        archive = root / binding["source"]
        if not archive.is_file() and exchange is None:
            return None
        with zipfile.ZipFile(archive) as z:
            return z.read(binding["member"])
    repo, revision, path = (binding[key] for key in ("repository", "revision", "path"))
    if repo not in PERMITTED or len(revision) != 40:
        raise ValueError(f"Unexpected origin for {name}")
    url = f"https://raw.githubusercontent.com/{repo}/{revision}/{path}"
    with urllib.request.urlopen(url, timeout=90) as response:
        return response.read()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--exchange", type=Path, help="Existing authorized folder containing the five original named files")
    args = parser.parse_args()
    check(REGISTRY, BOUND_MANIFEST)
    records = json.loads(REGISTRY.read_bytes())
    root = args.directory.resolve()
    root.mkdir(exist_ok=True, mode=0o700)
    # Source receipts precede derived mappings, and private archives precede member extraction.
    names = list(ORDER) + [x for x in records if x not in ORDER]
    available = 0
    for name in names:
        record = records[name]
        dest = root / name
        if not dest.exists():
            body = source(name, record["binding"], root, args.exchange)
            if body is None:
                continue
            if len(body) != record["bytes"] or hashlib.sha256(body).hexdigest() != record["sha256"]:
                raise ValueError(f"Wrong source bytes for {name}")
            dest.parent.mkdir(parents=True, exist_ok=True)
            with dest.open("xb") as out:
                out.write(body)
        check(dest, record["sha256"])
        available += 1
    if not (root / "MANIFEST.json").exists():
        shutil.copyfile(REGISTRY, root / "MANIFEST.json")
    check(root / "MANIFEST.json", BOUND_MANIFEST)
    print(f"Reopened {available}/{len(records)} bound objects; private exchange supplied={args.exchange is not None}")
    if args.exchange is not None and available != len(records):
        raise ValueError("Incomplete review closure")


if __name__ == "__main__":
    main()
