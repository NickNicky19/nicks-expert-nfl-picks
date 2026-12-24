"""Closed verified-history correction profile; older profiles stay immutable.

The native normalization cache is unchanged. The admitted historical feature
view and forecast/capture identities are new; neither is backfilled into old
forecasts or represented as a predictive-strength experiment.
"""
from pathlib import Path
import hashlib

import classic_model_v2 as previous

MODEL = "sleeper-matchup-classic-verified-history-v3"
CAPTURE = "baseline-capture-classic-verified-history-v3"
EXECUTION = "weekly-classic-verified-history-execution-v3"
CACHE = previous.CACHE
HISTORY_VIEW = "verified-history-admission-v1"
SOURCE_INDEX_SHA256 = "89d755d633f6d3e939b997c2ee7cf638c56be8f3f2ad263e0506d3fce58c1164"
GRADING = previous.GRADING
ORIGINAL_MODEL = previous.ORIGINAL_MODEL
ORIGINAL_SOURCE = previous.ORIGINAL_SOURCE
SHADOW_PROCEDURE = previous.SHADOW_PROCEDURE
PREVIOUS_MODEL = previous.MODEL
PREVIOUS_SOURCE = "ab10cbe2dd3e1d3dbd20fb6d54e45902a1e5cd6f"
OUTPUT_LANES = ("data/history-admission-v1",)

# Registered after the exact reviewed repair source bytes were finalized.
# Runtime source changes require a new reviewed binding, never an auto-hash scan.
SOURCE_FREEZE_PENDING = False
ORIGINAL_V3_ENGINE = dict(previous.ENGINE, **{
    "pull/build.py": "2e21a75c016ad97597c3456c5ff7cdcc9e9926ab4e845f8da5673c5873143f55",
    "pull/scoring.py": "2f99a10341024de523853d71011737d40b88edde1781bb45d2b9dadf5ae617a9",
    "pull/matchup.py": "9c986ed1a96f0cc805a14a1778ad9c33f4b679367928236f0ba7b8a368da1118",
    "pull/history_admission_v1.py": "1ff3dc1c320a8bccaa4fad0711aa84aa1313e11edc06371c0e351f0a1281a3b9",
    "pull/history_source_anchors_v1.json": "0c416bafec3dd8a33150814f964323fd3703fea657f24b6a4e758d64c8838c5d",
})


# Same numerical model, separate writer registration. Never accept a mixed
# checkout or derive authority by hashing whatever is installed at runtime.
ENGINE = dict(ORIGINAL_V3_ENGINE, **{
    "pull/build.py": "90592f5c8c8168e32b470fcc462bf9d0ba05c1ea6e4e2580d76b2245d3511c6b",
    "pull/books.py": "f5577a512850bccd0da5c06c2572840ab0e69d7bbd9ec042d9cc5f7e3e17dd15",
    "pull/grade.py": "96fd78790a1213249ab89c1201954c6232b038adea7861759c7a43a6f3598553",
    "pull/dec14_adjudication_v1.json": "ca02aeadd2655abc7af78bc66ef647989f69b60b5c06cf65cf3a124c9257a7b9",
})


def descriptor():
    return dict(schema_version=EXECUTION, model=MODEL, capture_schema=CAPTURE,
                normalized_stats_cache=CACHE, historical_feature_view=HISTORY_VIEW,
                historical_source_index_sha256=SOURCE_INDEX_SHA256,
                engine_sha256=dict(ENGINE), correction_of_model=PREVIOUS_MODEL,
                correction_of_source=PREVIOUS_SOURCE,
                matchup_strength=1, correction_kind="verified-history-input-and-membership-v1",
                original_shadow_model=ORIGINAL_MODEL, original_shadow_source=ORIGINAL_SOURCE,
                original_shadow_procedure=SHADOW_PROCEDURE, grading_version=GRADING)


def contract(root):
    return _contract(root, ENGINE)


def previous_writer_contract(root):
    """Readback only. Current use always goes through contract()."""
    return _contract(root, ORIGINAL_V3_ENGINE)


def _contract(root, manifest):
    if SOURCE_FREEZE_PENDING or any(not isinstance(value, str) or len(value) != 64
                                    for value in manifest.values()):
        raise ValueError("VERIFIED_HISTORY_SOURCE_REGISTRATION_PENDING")
    root = Path(root).resolve()
    for name, expected in manifest.items():
        path = root / name
        if path.is_symlink() or not path.resolve().is_relative_to(root) or path.stat().st_size > 2 << 20:
            raise ValueError("CURRENT_ENGINE_SCOPE")
        if hashlib.sha256(path.read_bytes()).hexdigest() != expected:
            raise ValueError("UNRECOGNIZED_VERIFIED_HISTORY_SOURCE: " + name)
    return dict(descriptor(), engine_sha256=dict(manifest))


def run_builder(builder):
    """Explicit versioned feature adapter; default refresh/other rules stay put."""
    return builder.run(history_admission_version=HISTORY_VIEW)
