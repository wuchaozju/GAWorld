"""Authorization, auditable diary cleaning and isolation of frozen partitions."""

import csv
import hashlib
import json

import pytest

from gaworld.human_behavior.contracts import HBEError
from gaworld.human_behavior.p4_data import prepare, read_metadata, read_split

DIARY = [
    "dataset_id",
    "respondent_id_pseudonymous",
    "household_id_pseudonymous",
    "diary_date",
    "start",
    "end",
    "activity_code",
    "weight",
    "stratum",
]
AGGREGATE = [
    "dataset_id",
    "reference_group",
    "activity_code",
    "metric",
    "value",
    "unit",
    "denominator",
    "stratum",
]


def entry(actor, household, day, start, end, activity, weight="2.5"):
    return ["sample", actor, household, day, start, end, activity, weight, "workers"]


def write_data(folder, rows, *, kind="diary", **overrides):
    raw = folder / "input.csv"
    with raw.open("w", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(DIARY if kind == "diary" else AGGREGATE)
        writer.writerows(rows)
    registry = {
        "dataset_id": "sample",
        "version": "1",
        "source_ref": "generated example",
        "retrieved_at": "2026-11-30T10:00:00+08:00",
        "checksum": hashlib.sha256(raw.read_bytes()).hexdigest(),
        "license_or_permission_ref": "synthetic fixture declaration",
        "allowed_uses": ["calibration", "validation", "test"],
        "redistribution_allowed": False,
        "contains_personal_data": False,
        "sensitivity": "synthetic",
        "geographic_population_scope": "synthetic",
        "time_scope": "2026",
        "sampling_design": "synthetic households",
        "weights": "survey weight",
        "retention_policy": "local test duration",
        "split_id": "split-1",
        "limitations": "synthetic only",
        "approval_status": "approved",
        "kind": kind,
        "timezone": "Asia/Shanghai",
        "synthetic": True,
        **overrides,
    }
    manifest = folder / "registry.json"
    manifest.write_text(json.dumps(registry))
    return manifest, raw


def groups():
    return [entry(f"r{i}", f"h{i}", "2026-01-01", "00:00", "24:00", "sleep") for i in range(8)]


@pytest.mark.parametrize(
    "overrides",
    [{"approval_status": "pending"}, {"allowed_uses": ["validation"]}, {"license_or_permission_ref": ""}],
)
def test_authorization_precedes_any_source_access(tmp_path, overrides):
    registry, source = write_data(tmp_path, groups(), **overrides)
    source.unlink()
    with pytest.raises(HBEError, match="DATA_UNAUTHORIZED"):
        prepare(registry, source, tmp_path / "data")
    assert not (tmp_path / "data").exists()


def test_checksum_then_authorized_weighted_split_and_local_permissions(tmp_path):
    registry, source = write_data(tmp_path, groups())
    source.write_text(source.read_text() + "\n")
    with pytest.raises(HBEError, match="DATA_INVALID"):
        prepare(registry, source, tmp_path / "bad")
    rows = [
        *groups(),
        entry("r0", "second-home", "2026-01-02", "00:00", "24:00", "leisure"),
        entry("sibling", "second-home", "2026-01-03", "00:00", "24:00", "meal"),
    ]
    registry, source = write_data(tmp_path, rows)
    root = tmp_path / "prepared"
    prepare(registry, source, root, seed=19)
    metadata = read_metadata(root)
    other = tmp_path / "copy"
    prepare(registry, source, other, seed=19)
    assert metadata == read_metadata(other)
    assert root.stat().st_mode & 0o077 == 0
    assert all(path.stat().st_mode & 0o077 == 0 for path in root.iterdir())
    partitions = [read_split(root, part) for part in ("calibration", "validation", "test")]
    assert all(partitions)
    assert sum(len(p) for p in partitions) == 10
    assert all(row["weight"] == 2.5 for p in partitions for row in p)
    for i, p in enumerate(partitions):
        for q in partitions[i + 1 :]:
            for key in ("respondent_id", "household_id"):
                assert not ({r[key] for r in p} & {r[key] for r in q})
    assert "second-home" not in "".join(p.read_text() for p in root.iterdir())
    (root / "test.json").write_text("[]")
    assert read_split(root, "calibration") == partitions[0]
    assert read_metadata(root) == metadata
    with pytest.raises(HBEError, match="DATA_INVALID"):
        read_split(root, "test")


def test_midnight_and_quarantine_whole_day_without_raw_identifiers(tmp_path):
    rows = [
        *groups(),
        entry("night", "night-home", "2026-01-01", "00:00", "21:30", "leisure"),
        entry("night", "night-home", "2026-01-01", "21:30", "06:15", "sleep"),
        entry("night", "night-home", "2026-01-02", "06:15", "24:00", "leisure"),
        entry("private-bad-person", "bad", "2026-01-01", "00:00", "12:00", "meal"),
        entry("private-bad-person", "bad", "2026-01-01", "11:30", "24:00", "sleep"),
        entry("private-gap-person", "gap", "2026-01-01", "01:00", "24:00", "sleep"),
        entry("invalid-weight", "badw", "2026-01-01", "00:00", "24:00", "sleep", "nan"),
    ]
    registry, source = write_data(tmp_path, rows)
    root = tmp_path / "prepared"
    prepare(registry, source, root)
    observed = [r for p in ("calibration", "validation", "test") for r in read_split(root, p)]
    assert len(observed) == 12
    assert sorted(r["duration_min"] for r in observed if r["duration_min"] < 1440) == [150, 375, 1065, 1290]
    raw_quarantine = (root / "quarantine.json").read_text()
    assert "overlap" in raw_quarantine and "gap" in raw_quarantine and "weight" in raw_quarantine
    assert "private" not in raw_quarantine


def test_marginal_reference_is_not_reconstructed_into_residents(tmp_path):
    registry, source = write_data(
        tmp_path,
        [
            ["sample", "survey-total", "sleep", "participation_rate", "0", "proportion", 25, "all"],
        ],
        kind="aggregate",
    )
    out = tmp_path / "stats"
    prepare(registry, source, out)
    metadata = read_metadata(out)
    assert metadata["kind"] == "aggregate"
    rows = [r for k in metadata["splits"] for r in read_split(out, k)]
    assert len(rows) == 1 and rows[0]["value"] == 0 and rows[0]["denominator"] == 25
    assert "respondent_id" not in rows[0] and "diary_date" not in rows[0]


def test_reject_duplicate_registry_keys_and_drift(tmp_path):
    registry, source = write_data(tmp_path, groups())
    registry.write_text(registry.read_text().replace('"approved"', '"pending", "approval_status":"approved"'))
    with pytest.raises(HBEError, match="DATA_INVALID"):
        prepare(registry, source, tmp_path / "out")


def test_withdrawn_bundle_refuses_partition_and_metadata_without_registry(tmp_path):
    registry, source = write_data(tmp_path, groups())
    root = tmp_path / "out"
    prepare(registry, source, root)
    (root / "withdrawn.json").write_text("{}")
    (root / "registry.json").unlink()
    with pytest.raises(HBEError, match="DATA_UNAUTHORIZED"):
        read_metadata(root)
    with pytest.raises(HBEError, match="DATA_UNAUTHORIZED"):
        read_split(root, "test")


def test_identity_whitespace_and_explicit_missing_codes(tmp_path):
    records = [
        *groups(),
        entry(" r0 ", " h0 ", "2026-01-02", "00:00", "24:00", "code1"),
        entry(" inapplicable ", "", "2026-01-02", "00:00", "24:00", "not_applicable"),
        entry(" unknown-activity-person ", "", "2026-01-02", "00:00", "24:00", "unknown"),
    ]
    registry, source = write_data(tmp_path, records, activity_mapping={"code1": "housework"})
    root = tmp_path / "out"
    prepare(registry, source, root)
    rows = [r for p in ("calibration", "validation", "test") for r in read_split(root, p)]
    assert len({r["respondent_id"] for r in rows}) == 8
    assert len({r["household_id"] for r in rows}) == 8
    assert [r["activity_code"] for r in rows if r["diary_date"] == "2026-01-02"] == ["housework"]
    reasons = (root / "quarantine.json").read_text()
    assert "activity_not_applicable" in reasons and "activity_missing" in reasons


def test_cross_midnight_invalid_activity_quarantines_both_affected_days(tmp_path):
    records = [
        *groups(),
        entry("r0", "h0", "2026-01-01", "22:00", "06:00", "bad-code"),
        entry("r0", "h0", "2026-01-02", "00:00", "24:00", "leisure"),
    ]
    registry, source = write_data(tmp_path, records)
    out = tmp_path / "out"
    prepare(registry, source, out)
    assert sum(len(read_split(out, k)) for k in ("calibration", "validation", "test")) == 7


def test_offset_transition_civil_day_is_quarantined(tmp_path):
    records = [*groups(), entry("r0", "h0", "2026-03-08", "00:00", "24:00", "leisure")]
    registry, source = write_data(tmp_path, records, timezone="America/New_York")
    out = tmp_path / "out"
    prepare(registry, source, out)
    assert "clock_offset_transition" in (out / "quarantine.json").read_text()


def test_connected_clusters_and_bound_read_detect_changed_release(tmp_path):
    rows = [
        *groups(),
        entry("r0", "second-home", "2026-01-02", "00:00", "24:00", "sleep"),
        entry("r8", "second-home", "2026-01-03", "00:00", "24:00", "meal"),
    ]
    registry, source = write_data(tmp_path, rows, unused_personal_note="omit from prepared copy")
    first = prepare(registry, source, tmp_path / "a", seed=19)
    second = prepare(registry, source, tmp_path / "b", seed=20)
    assert first["redistribution_allowed"] is False and first["sensitivity"] == "synthetic"
    assert "unused_personal_note" not in json.loads((tmp_path / "a/registry.json").read_text())
    all_rows = [
        r
        for k in first["splits"]
        for r in read_split(tmp_path / "a", k, expected_manifest=first["manifest_checksum"])
    ]
    from collections import Counter

    assert sorted(Counter(r["group_id"] for r in all_rows).values()) == [1] * 7 + [3]
    with pytest.raises(HBEError, match="IDENTITY_MISMATCH"):
        read_split(tmp_path / "a", "test", expected_manifest=second["manifest_checksum"])


def test_extreme_weights_quarantined_before_report_overflow(tmp_path):
    rows = [*groups(), entry("r10", "h10", "2026-01-01", "00:00", "24:00", "sleep", "1e308")]
    registry, source = write_data(tmp_path, rows)
    manifest = prepare(registry, source, tmp_path / "a")
    assert manifest["quarantined_items"] == 1
    assert "weight" in (tmp_path / "a/quarantine.json").read_text()
