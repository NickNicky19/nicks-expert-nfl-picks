"""Bind one existing Pages writer to its trigger, published Git head and assets.

This fence detects supersession; Git and Pages are not one atomic transaction.
The existing release owner must serialize source landing with the same writer.
No merge, force push, scheduler, deployment or job cancellation is performed.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
import zlib

VERSION="website-publication-fence-v1"
REPOSITORY="NickNicky19/nicks-expert-nfl-picks"
ROOT=Path(__file__).resolve().parents[1]
MAX_FILES=50000
MAX_BYTES=512<<20
MAX_HISTORY_FILES=256
MAX_HISTORY_BYTES=128<<20
MAX_HISTORY_DECODED=128<<20
MAX_HISTORY_INPUT=8<<20
MAX_HISTORY_MANIFEST=16<<20
MAX_HISTORY_RECORD=32<<20
MAX_CORRECTED_CAPTURES=16
MAX_CORRECTED_CAPTURE=8<<20
MAX_CORRECTED_CAPTURE_TOTAL=32<<20
MAX_CORRECTED_CAPTURE_DECODED=128<<20


class FenceError(ValueError):pass


def require(ok,code):
    if not ok:raise FenceError(code)


def canonical(value):return json.dumps(value,sort_keys=True,separators=(",",":"),allow_nan=False).encode()
def sha(body):return hashlib.sha256(body).hexdigest()


def git(root,*args):
    return subprocess.check_output(["git","--no-replace-objects","-c","core.hooksPath=/dev/null",*args],
                                   cwd=root,stderr=subprocess.DEVNULL)


def current_main(root):
    subprocess.run(["git","-c","core.hooksPath=/dev/null","fetch","--no-tags","origin","main"],
                   cwd=root,check=True,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=60)
    return git(root,"rev-parse","origin/main").decode().strip()


def context(root,env):
    source=env.get("GITHUB_SHA","")
    require(env.get("GITHUB_ACTIONS")=="true" and env.get("GITHUB_REPOSITORY")==REPOSITORY
        and env.get("GITHUB_REF")=="refs/heads/main"
        and env.get("GITHUB_EVENT_NAME") in {"push","schedule","workflow_dispatch"}
        and re.fullmatch(r"[1-9][0-9]{0,19}",env.get("GITHUB_RUN_ID",""))
        and re.fullmatch(r"[1-9][0-9]{0,3}",env.get("GITHUB_RUN_ATTEMPT",""))
        and re.fullmatch(r"[a-f0-9]{40}",source)
        and env.get("GITHUB_WORKFLOW_SHA")==source,"GENUINE_MATCHED_WORKFLOW_CONTEXT")
    return dict(repository=REPOSITORY,run_id=env["GITHUB_RUN_ID"],run_attempt=env["GITHUB_RUN_ATTEMPT"],trigger_source_sha=source)


def read(path):
    require(path.is_file() and not path.is_symlink() and path.stat().st_size<=8<<20,"BOUNDED_FENCE_RECEIPT")
    raw=path.read_bytes()
    def pairs(items):
        out={}
        for key,value in items:
            require(key not in out,"DUPLICATE_FENCE_KEY");out[key]=value
        return out
    result=json.loads(raw,object_pairs_hook=pairs,parse_constant=lambda _:(_ for _ in ()).throw(FenceError("NONFINITE_FENCE_JSON")))
    require(canonical(result)==raw,"EXACT_FENCE_ENCODING")
    return result


def create(path,value):
    require(not any(p.is_symlink() for p in (path,*path.parents)),"FENCE_SYMLINK")
    path.parent.mkdir(parents=True,exist_ok=True)
    body=canonical(value)
    require(len(body)<=8<<20,"FENCE_RECEIPT_CAP")
    descriptor,temp=tempfile.mkstemp(prefix=".publication-fence-",dir=path.parent)
    try:
        with os.fdopen(descriptor,"wb") as stream:
            stream.write(body);stream.flush();os.fsync(stream.fileno())
        try:os.link(temp,path)
        except FileExistsError:require(path.read_bytes()==body,"IMMUTABLE_FENCE_CONFLICT")
    finally:Path(temp).unlink(missing_ok=True)


def inventory(root):
    output=root/"output"
    require(output.is_dir() and not output.is_symlink(),"OUTPUT_ROOT_REQUIRED")
    tracked=set(git(root,"ls-files","-z","--","output").decode().split("\0"))
    files=[];total=0
    for path in sorted(output.rglob("*")):
        require(not path.is_symlink(),"OUTPUT_SYMLINK")
        if path.is_dir():continue
        name=path.relative_to(root).as_posix()
        require(name in tracked and path.is_file(),"UNTRACKED_OR_SPECIAL_OUTPUT")
        size=path.stat().st_size;total+=size
        require(len(files)<MAX_FILES and total<=MAX_BYTES,"FINITE_PAGES_OUTPUT_BOUND")
        digest=hashlib.sha256()
        with path.open("rb") as stream:
            for block in iter(lambda:stream.read(1<<20),b""):digest.update(block)
        require(path.stat().st_size==size,"OUTPUT_CHANGED_WHILE_HASHING")
        files.append(dict(path=name,bytes=size,sha256=digest.hexdigest()))
    require(files and not git(root,"status","--porcelain","--untracked-files=all","--","output"),"CLEAN_COMMITTED_OUTPUT_REQUIRED")
    return dict(files=len(files),bytes=total,manifest_sha256=sha(canonical(files)))


def begin(root,receipt,env):
    identity=context(root,env);head=git(root,"rev-parse","HEAD").decode().strip()
    require(head==identity["trigger_source_sha"]==current_main(root),"STALE_TRIGGER_OR_CHECKOUT")
    require(not git(root,"status","--porcelain","--untracked-files=all"),"CLEAN_TRIGGER_CHECKOUT_REQUIRED")
    create(receipt,dict(schema_version=VERSION+"-begin",**identity))
    return dict(state="TRIGGER_SOURCE_MATCHED",source_sha=head)


def generated_blob(root,head,name,limit):
    """Read the committed regular blob, after checking its immutable Git size."""
    tree=git(root,"ls-tree","-z",head,"--",name)
    require(tree.endswith(b"\0") and tree.count(b"\0")==1,"GENERATED_AUDIT_REGULAR_BLOB")
    record=tree[:-1].split(b"\t",1)
    fields=record[0].split(b" ")
    require(len(record)==2 and record[1].decode()==name and len(fields)==3
        and fields[0]==b"100644" and fields[1]==b"blob"
        and re.fullmatch(rb"[a-f0-9]{40}",fields[2]),"GENERATED_AUDIT_REGULAR_BLOB")
    object_id=fields[2].decode();size=git(root,"cat-file","-s",object_id).strip()
    require(re.fullmatch(rb"[0-9]{1,20}",size) and 0<int(size)<=limit,"GENERATED_AUDIT_FILE_CAP")
    body=git(root,"cat-file","blob",object_id)
    require(len(body)==int(size),"GENERATED_AUDIT_BLOB_SIZE")
    return body


def audit_decoded_size(body,compressed,limit):
    """Bound expansion and reject malformed/trailing data without publishing it."""
    if compressed:
        require(body[:8]==b"\x1f\x8b\x08\x00\x00\x00\x00\x00","GENERATED_AUDIT_GZIP_HEADER")
        inflater=zlib.decompressobj(16+zlib.MAX_WBITS)
        try:raw=inflater.decompress(body,limit+1)
        except zlib.error as error:raise FenceError("GENERATED_AUDIT_GZIP") from error
        require(len(raw)<=limit and inflater.eof and not inflater.unused_data
            and not inflater.unconsumed_tail,"GENERATED_AUDIT_DECODE_CAP_OR_TRAILING")
    else:raw=body
    require(len(raw)<=limit,"GENERATED_AUDIT_DECODE_CAP_OR_TRAILING")
    def pairs(items):
        out={}
        for key,value in items:
            require(key not in out,"DUPLICATE_GENERATED_AUDIT_KEY");out[key]=value
        return out
    try:
        value=json.loads(raw,object_pairs_hook=pairs,
            parse_constant=lambda _:(_ for _ in ()).throw(FenceError("NONFINITE_GENERATED_AUDIT_JSON")))
    except (UnicodeError,json.JSONDecodeError) as error:raise FenceError("GENERATED_AUDIT_JSON") from error
    require(type(value)is dict,"GENERATED_AUDIT_OBJECT_REQUIRED")
    return len(raw)


def read_board_asset(path):
    # The native builder writes compact JSON in insertion order. Its bytes
    # differ from fence receipts. Preserve them for the typed display digest.
    require(not path.is_symlink() and path.is_file() and path.stat().st_size <= 16<<20,
            "BOARD_ASSET_SIZE")
    body = path.read_bytes()
    audit_decoded_size(body,False,16<<20)
    return json.loads(body)


def validate_clock(root, now=None):
    """No new forecast at or past kickoff, including a publication race."""
    from datetime import datetime, timezone
    import sys
    sys.path.insert(0, str(ROOT / "pull"))
    try:
        from build import validate_issue_window
    finally:
        sys.path.pop(0)
    board = read_board_asset(root / "output/data/week.json")
    validate_issue_window(board, now or datetime.now(timezone.utc))
    return board


def bind_edition(root, *, now=None, write=False):
    """Pair the actual display with the compact issue and typed order.

    These are local readbacks. The subsequent Git commit binds all referenced
    files. A server persistence timestamp must be established separately.
    """
    import gzip
    import sys
    import weekly_selected_rankings as ranking
    sys.path.insert(0, str(ROOT / "pull"))
    try:
        from history_admission_v1 import retain_json
    finally:
        sys.path.pop(0)
    data = root / "output/data"
    board = validate_clock(root, now)
    board_hash = sha((data / "week.json").read_bytes())
    folder = f"issued-editions-v1/{board['season']}/w{board['week']:02d}"
    binding = board["issued_edition"]
    require(re.fullmatch("[a-f0-9]{64}",binding["sha256"]) and
            binding["path"] == folder + "/" + binding["sha256"] + ".json.gz", "ISSUE_PATH")
    path = data / binding["path"]
    require(not path.is_symlink() and path.resolve().is_relative_to(data.resolve())
            and path.stat().st_size == binding["bytes"] <= MAX_HISTORY_INPUT, "ISSUE_SIZE")
    body = path.read_bytes()
    require(sha(body) == binding["sha256"], "ISSUE_HASH")
    require(audit_decoded_size(body, True, MAX_HISTORY_RECORD) == binding["raw_bytes"], "ISSUE_RAW_SIZE")
    raw = gzip.decompress(body)
    require(sha(raw) == binding["raw_sha256"], "ISSUE_RAW_HASH")
    edition = json.loads(raw)
    archive_path = data / f"archive/{board['season']}_w{board['week']:02d}.json"
    archive = read_board_asset(archive_path)
    require(edition["schema_version"] == "website-issued-edition-v1"
            and archive.pop("issued_edition") == binding and edition["archive"] == archive
            and archive["saved_at"] == board["generated_at"], "ISSUE_ARCHIVE")
    pointer, document = ranking.read_public(data)
    overlay_pointer, selected = ranking.overlay.read_public(data.parent)
    require(overlay_pointer["sha256"] == pointer["overlay_sha256"]
            and overlay_pointer["display_board_sha256"] == board_hash, "ISSUE_SELECTED_GRAPH")
    ranking.overlay.validate_overlay(selected, board, board_hash)
    ranking.validate_document(document, pointer, board, board_hash, selected, root=data)
    manifest = dict(schema_version="website-final-issued-edition-v1",
                    generated_at=board["generated_at"], season=board["season"], week=board["week"],
                    display_board_sha256=board_hash, compact=binding, typed_order=pointer,
                    track_record_sha256=sha((data / "track_record.json").read_bytes()),
                    engine=board["execution_model"], venue_settlement="UNVERIFIED",
                    quote_clock="ONLY_WHERE_SOURCE_BOUND", server_persistence="EXTERNAL_PROOF_REQUIRED")
    if write:
        return retain_json(data, folder, manifest, compress=True)
    # A later verifier must reopen the exact existing manifest. Gzip output
    # varies across runtimes so match its raw canonical bytes.
    from history_admission_v1 import canonical as issue_canonical
    expected = issue_canonical(manifest) + b"\n"
    for candidate in sorted((data/folder).glob("*.json.gz")):
        if candidate.is_symlink() or candidate.stat().st_size > 65536:
            continue
        compressed = candidate.read_bytes()
        if sha(compressed) + ".json.gz" != candidate.name:
            continue
        with gzip.open(candidate, "rb") as stream:
            if stream.read(len(expected)+1) == expected:
                return {"path": str(candidate.relative_to(data)), "sha256": sha(compressed)}
    raise FenceError("FINAL_ISSUE_MANIFEST_REQUIRED")


def classic_generated(root,source,head):
    """Only create-only derived captures/state; response tapes never qualify."""
    changes=git(root,"diff","--name-status","--no-renames","-z",source,head).decode().split("\0")
    require(changes[-1]=="" and len(changes)%2==1,"GENERATED_CHANGESET_ENCODING")
    edition_count = 0
    history_count=history_bytes=history_decoded=corrected_count=corrected_bytes=corrected_decoded=0
    for status,name in zip(changes[::2],changes[1::2]):
        if name.startswith("data/current-classic/"):
            require(status=="A" and re.fullmatch(r"data/current-classic/[0-9]{4}/w[0-9]{2}/[a-f0-9]{64}\.json\.gz",name),"CLASSIC_CAPTURE_CREATE_ONLY")
        elif name.startswith("data/current-classic-verified-history/"):
            match=re.fullmatch(r"data/current-classic-verified-history/(20[0-9]{2}|21[0-9]{2}|2200)/w(0[1-9]|1[0-8])/([a-f0-9]{64})\.json\.gz",name)
            require(status=="A" and match is not None,"VERIFIED_HISTORY_CAPTURE_CREATE_ONLY")
            body=generated_blob(root,head,name,MAX_CORRECTED_CAPTURE)
            corrected_count+=1;corrected_bytes+=len(body)
            corrected_decoded+=audit_decoded_size(body,True,MAX_HISTORY_RECORD)
            require(corrected_count<=MAX_CORRECTED_CAPTURES and corrected_bytes<=MAX_CORRECTED_CAPTURE_TOTAL
                and corrected_decoded<=MAX_CORRECTED_CAPTURE_DECODED,"VERIFIED_HISTORY_CAPTURE_TOTAL_CAP")
        elif name.startswith("output/data/issued-editions-v1/"):
            edition_count += 1
            match = re.fullmatch(r"output/data/issued-editions-v1/20[0-9]{2}/w(0[1-9]|1[0-8])/([a-f0-9]{64})\.json\.gz", name)
            require(status == "A" and match and edition_count <= 3, "EDITION_CREATE_ONLY")
            body = generated_blob(root,head,name,MAX_HISTORY_INPUT)
            require(sha(body) == match.group(2), "EDITION_FILENAME_HASH")
            audit_decoded_size(body,True,MAX_HISTORY_RECORD)
        elif name.startswith("data/history-admission-v1/"):
            match=re.fullmatch(r"data/history-admission-v1/(inputs|runs)/([a-f0-9]{64})(\.json(?:\.gz)?)",name)
            require(status=="A" and match is not None
                and (match.group(1)=="inputs" or match.group(3)==".json.gz"),"HISTORY_ADMISSION_CREATE_ONLY")
            compressed=match.group(3)==".json.gz"
            limit=MAX_HISTORY_INPUT if match.group(1)=="inputs" and compressed else MAX_HISTORY_RECORD if compressed else MAX_HISTORY_MANIFEST
            body=generated_blob(root,head,name,limit)
            require(sha(body)==match.group(2),"HISTORY_ADMISSION_FILENAME_HASH")
            history_count+=1;history_bytes+=len(body)
            history_decoded+=audit_decoded_size(body,compressed,MAX_HISTORY_RECORD)
            require(history_count<=MAX_HISTORY_FILES and history_bytes<=MAX_HISTORY_BYTES
                and history_decoded<=MAX_HISTORY_DECODED,"HISTORY_ADMISSION_TOTAL_CAP")
        elif name.startswith("data/classic-r0-shadow/"):
            if name=="data/classic-r0-shadow/latest.json":
                require(status in {"A","M"},"CLASSIC_SHADOW_POINTER_REQUIRED")
                continue
            match=re.fullmatch(r"data/classic-r0-shadow/[a-f0-9]{64}/(.+)",name)
            require(match is not None,"CLASSIC_SHADOW_DERIVED_SCOPE")
            suffix=match.group(1)
            derived=(suffix in {"PAIR.json","ORIGINAL_SOURCE.json","native.json.gz"}
                or re.fullmatch(r"state/output/data/(?:week\.json|meta\.json|track_record\.json|(?:archive|weeks)/[^/]+\.json)",suffix)
                or re.fullmatch(r"state/data/cache/(?:stats_[0-9]{4}_[0-9]{2}\.json|espn_athletes\.json|injury_timeline\.json)",suffix))
            require(derived and status=="A","CLASSIC_SHADOW_CREATE_ONLY_DERIVED")


def sealed(root,receipt,env):
    first=read(receipt);identity=context(root,env)
    require(first==dict(schema_version=VERSION+"-begin",**identity),"EXACT_ORIGINAL_FENCE_REQUIRED")
    source=identity["trigger_source_sha"];head=git(root,"rev-parse","HEAD").decode().strip()
    require(head==current_main(root),"SUPERSEDED_PUBLISHED_HEAD")
    count=int(git(root,"rev-list","--count",source+".."+head))
    require(count in (0,1),"ONE_GENERATED_COMMIT_ONLY")
    if head!=source:
        require(git(root,"rev-parse",head+"^").decode().strip()==source,"SOURCE_PARENT_CHANGED")
        names=git(root,"diff","--name-only","-z",source,head).decode().split("\0")
        allowed=("output/data/","data/cache/","data/weekly-adaptive-audit/","data/forward/","data/history/",
                 "data/verification/","data/shadow/","data/offers/","data/outcomes/",
                 "data/current-classic/","data/classic-r0-shadow/",
                 "data/current-classic-verified-history/","data/history-admission-v1/")
        require(all(not name or name.startswith(allowed) for name in names),"GENERATED_COMMIT_CHANGED_SOURCE")
        classic_generated(root,source,head)
    result=dict(schema_version=VERSION+"-published",**identity,published_head_sha=head,output=inventory(root))
    create(receipt.with_suffix(".published.json"),result)
    return dict(state="PUBLISHED_SOURCE_AND_ASSETS_BOUND",published_head_sha=head,**result["output"])


def check(root,receipt,env,stage):
    original=read(receipt);identity=context(root,env)
    require(original==dict(schema_version=VERSION+"-begin",**identity),"EXACT_ORIGINAL_FENCE_REQUIRED")
    bound=read(receipt.with_suffix(".published.json"))
    require(set(bound)==set(identity)|{"schema_version","published_head_sha","output"}
        and bound["schema_version"]==VERSION+"-published"
        and all(bound[k]==v for k,v in identity.items()),"EXACT_PUBLISHED_FENCE_REQUIRED")
    require(git(root,"rev-parse","HEAD").decode().strip()==bound["published_head_sha"]==current_main(root),"SUPERSEDED_BEFORE_"+stage.upper())
    require(inventory(root)==bound["output"],"ASSETS_CHANGED_AFTER_PUBLICATION")
    return dict(state="PUBLICATION_FENCE_PASSED",stage=stage,published_head_sha=bound["published_head_sha"],**bound["output"])


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("operation",choices=["begin","sealed","check","bind-edition","verify-edition"])
    parser.add_argument("--root",type=Path,default=ROOT)
    parser.add_argument("--receipt",type=Path)
    parser.add_argument("--stage",choices=["upload","deploy","retry","postdeploy"],default="deploy")
    args=parser.parse_args()
    try:
        if args.operation in {"bind-edition", "verify-edition"}:
            result = bind_edition(args.root, write=args.operation == "bind-edition")
            validate_clock(args.root)
            print(json.dumps(result,sort_keys=True))
            return 0
        require(args.receipt is not None, "FENCE_RECEIPT_REQUIRED")
        result=begin(args.root,args.receipt,os.environ) if args.operation=="begin" else sealed(args.root,args.receipt,os.environ) if args.operation=="sealed" else check(args.root,args.receipt,os.environ,args.stage)
        if args.operation == "sealed" or (args.operation == "check" and args.stage != "postdeploy"):
            validate_clock(args.root)
        print(json.dumps(result,sort_keys=True));return 0
    except Exception as error:
        reason=str(error) if isinstance(error,FenceError) else "PUBLICATION_FENCE_FAILED"
        print(json.dumps(dict(state="PUBLICATION_REFUSED",reason=reason)));return 1


if __name__=="__main__":raise SystemExit(main())
