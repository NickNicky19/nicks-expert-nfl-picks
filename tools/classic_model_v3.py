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
ENGINE = dict(previous.ENGINE, **{
    "pull/build.py": "2e21a75c016ad97597c3456c5ff7cdcc9e9926ab4e845f8da5673c5873143f55",
    "pull/scoring.py": "2f99a10341024de523853d71011737d40b88edde1781bb45d2b9dadf5ae617a9",
    "pull/matchup.py": "9c986ed1a96f0cc805a14a1778ad9c33f4b679367928236f0ba7b8a368da1118",
    "pull/history_admission_v1.py": "1ff3dc1c320a8bccaa4fad0711aa84aa1313e11edc06371c0e351f0a1281a3b9",
    "pull/history_source_anchors_v1.json": "0c416bafec3dd8a33150814f964323fd3703fea657f24b6a4e758d64c8838c5d",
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
    if SOURCE_FREEZE_PENDING or any(not isinstance(value, str) or len(value) != 64
                                    for value in ENGINE.values()):
        raise ValueError("VERIFIED_HISTORY_SOURCE_REGISTRATION_PENDING")
    root = Path(root).resolve()
    for name, expected in ENGINE.items():
        path = root / name
        if path.is_symlink() or not path.resolve().is_relative_to(root) or path.stat().st_size > 2 << 20:
            raise ValueError("CURRENT_ENGINE_SCOPE")
        if hashlib.sha256(path.read_bytes()).hexdigest() != expected:
            raise ValueError("UNRECOGNIZED_VERIFIED_HISTORY_SOURCE: " + name)
    return descriptor()


def run_builder(builder):
    """Explicit versioned feature adapter; default refresh/other rules stay put."""
    return builder.run(history_admission_version=HISTORY_VIEW)
