import json

import pytest

from utils.report_generator import generate_reports


def test_report_generator_writes_self_contained_html_and_json(report_output_dir):
    json_path, html_path = generate_reports(
        [
            {"case_id": "pass-1", "name": "Pass", "status": "PASS"},
            {"case_id": "fail-1", "name": "Fail <case>", "status": "FAIL", "details": {"reason": "<unsafe>"}},
            {"case_id": "blocked-1", "name": "Blocked", "status": "BLOCKED"},
        ],
        report_output_dir,
    )
    report = json.loads(json_path.read_text(encoding="utf-8"))
    markup = html_path.read_text(encoding="utf-8")
    assert report["summary"] == {"total": 3, "pass": 1, "fail": 1, "blocked": 1}
    assert [case["status"] for case in report["cases"]] == ["PASS", "FAIL", "BLOCKED"]
    assert "&lt;case&gt;" in markup
    assert "&lt;unsafe&gt;" in markup


def test_report_rejects_invalid_status(report_output_dir):
    with pytest.raises(ValueError, match="Invalid status"):
        generate_reports(
            [{"case_id": "bad", "name": "Bad", "status": "UNKNOWN"}],
            report_output_dir,
        )
