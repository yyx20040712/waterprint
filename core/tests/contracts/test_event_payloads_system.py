"""WP1 event_payloads_system 契约测试：reconciliation_report 与 lease_violation。

覆盖:  events-errors-idempotency §2.6（系统域二事件）；EVENT 域。
"""

from __future__ import annotations

import json

import pytest

from waterprint.contracts.event_payloads_system import (
    SYSTEM_EVENT_NAMES,
    LeaseViolation,
    ReconciliationReport,
)

ID = "11111111-1111-4111-8111-111111111111"
ID2 = "22222222-2222-4222-8222-222222222222"


def _load(model, payload):
    return model.model_validate_json(json.dumps(payload, ensure_ascii=False))


def test_reconciliation_report_counts_and_lists() -> None:
    report = _load(ReconciliationReport, {
        "report_id": "rep-1", "service_instance_id": "svc-1",
        "restart_kind": "crash",
        "scanned_counts": {"created": 2, "queued": 1},
        "reclassified_runs": [ID], "interrupted_ai_turns": [ID2],
        "orphan_actions": ["cas-orphan-1"], "details_ref": None})
    assert report.scanned_counts["created"] == 2
    again = _load(ReconciliationReport, json.loads(report.model_dump_json()))
    assert report == again
    with pytest.raises(Exception):
        _load(ReconciliationReport, {
            "report_id": "rep-1", "service_instance_id": "svc-1",
            "restart_kind": "crash", "scanned_counts": {"created": -1},
            "reclassified_runs": [], "interrupted_ai_turns": [],
            "orphan_actions": [], "details_ref": None})
    with pytest.raises(Exception):
        _load(ReconciliationReport, {
            "report_id": "rep-1", "service_instance_id": "svc-1",
            "restart_kind": "power_loss", "scanned_counts": {},
            "reclassified_runs": [], "interrupted_ai_turns": [],
            "orphan_actions": [], "details_ref": None})


def test_lease_violation_generation_contrast() -> None:
    violation = _load(LeaseViolation, {
        "project_id": ID, "violation_id": "v-1", "run_id": ID2,
        "expected_lease_generation": 2, "presented_lease_generation": 1,
        "operation": "submit_result", "worker_id": "worker-a",
        "request_id": "r-1"})
    assert violation.presented_lease_generation < violation.expected_lease_generation
    with pytest.raises(Exception):
        _load(LeaseViolation, {
            "project_id": ID, "violation_id": "v", "run_id": ID2,
            "expected_lease_generation": 0, "presented_lease_generation": 1,
            "operation": "op", "worker_id": "w", "request_id": "r"})
    with pytest.raises(Exception):
        _load(LeaseViolation, {
            "project_id": ID, "violation_id": "v", "run_id": ID2,
            "expected_lease_generation": 2, "presented_lease_generation": 1,
            "operation": "op", "worker_id": "w", "request_id": "r",
            "state_changed": True})


def test_system_event_names_catalog() -> None:
    assert SYSTEM_EVENT_NAMES == ("reconciliation_report", "lease_violation")
