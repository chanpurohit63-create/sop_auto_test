"""Standardized QA test-case schema and self-contained HTML/JSON report generator."""

from __future__ import annotations

import html
import json
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


VALID_STATUSES = frozenset({"PASS", "FAIL", "BLOCKED"})


@dataclass
class TestCaseReport:
    """Structured record required for every executed or blocked QA test case."""

    __test__ = False

    test_case_id: str
    scenario: str
    preconditions: str
    steps: list[str]
    expected_result: str
    actual_result: str
    status: str  # PASS | FAIL | BLOCKED
    bug_description: str = ""
    screenshot_path: str = ""
    timestamp: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )
    diagnostics: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        normalized = self.status.strip().upper()
        if normalized not in VALID_STATUSES:
            raise ValueError(
                f"Invalid status {self.status!r}; expected one of {sorted(VALID_STATUSES)}."
            )
        self.status = normalized


def summarize_reports(cases: list[TestCaseReport]) -> dict[str, int]:
    return {
        "total": len(cases),
        "pass": sum(1 for c in cases if c.status == "PASS"),
        "fail": sum(1 for c in cases if c.status == "FAIL"),
        "blocked": sum(1 for c in cases if c.status == "BLOCKED"),
    }


def render_html_report(
    cases: list[TestCaseReport],
    *,
    title: str = "SOPTools QA Automation Report",
    generated_at: str | None = None,
) -> str:
    generated = generated_at or datetime.now(timezone.utc).isoformat()
    counts = summarize_reports(cases)

    rows_html: list[str] = []
    for case in cases:
        badge_class = case.status.lower()
        steps_html = "<br>".join(
            f"{idx}. {html.escape(step)}" for idx, step in enumerate(case.steps, 1)
        )
        screenshot_cell = (
            f"<code>{html.escape(case.screenshot_path)}</code>"
            if case.screenshot_path
            else "-"
        )
        rows_html.append(
            f"""
            <tr data-status="{badge_class}">
              <td><code>{html.escape(case.test_case_id)}</code></td>
              <td><strong>{html.escape(case.scenario)}</strong><br><small>{html.escape(case.preconditions)}</small></td>
              <td>{steps_html}</td>
              <td>{html.escape(case.expected_result)}</td>
              <td>{html.escape(case.actual_result)}</td>
              <td><span class="badge {badge_class}">{case.status}</span></td>
              <td>{html.escape(case.bug_description or '-')}</td>
              <td>{screenshot_cell}</td>
              <td><small>{html.escape(case.timestamp)}</small></td>
            </tr>
            """
        )

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <title>{html.escape(title)}</title>
  <style>
    body {{ font-family: system-ui, -apple-system, sans-serif; margin: 24px; background: #f8fafc; color: #0f172a; }}
    h1 {{ margin-bottom: 4px; }}
    .meta {{ color: #475569; margin-bottom: 20px; font-size: 14px; }}
    .cards {{ display: flex; gap: 12px; margin-bottom: 20px; flex-wrap: wrap; }}
    .card {{ background: #fff; border: 1px solid #e2e8f0; border-radius: 8px; padding: 12px 20px; min-width: 120px; }}
    .card .num {{ font-size: 24px; font-weight: 700; }}
    .pass {{ color: #166534; }}
    .fail {{ color: #991b1b; }}
    .blocked {{ color: #92400e; }}
    .filters {{ margin-bottom: 12px; display: flex; gap: 8px; }}
    button {{ padding: 6px 12px; border: 1px solid #cbd5e1; border-radius: 6px; background: #fff; cursor: pointer; }}
    table {{ width: 100%; border-collapse: collapse; background: #fff; border: 1px solid #e2e8f0; font-size: 13px; }}
    th, td {{ border: 1px solid #e2e8f0; padding: 8px 10px; text-align: left; vertical-align: top; }}
    th {{ background: #0f172a; color: #fff; position: sticky; top: 0; }}
    .badge {{ display: inline-block; padding: 2px 8px; border-radius: 999px; font-weight: 700; font-size: 11px; }}
    .badge.pass {{ background: #dcfce7; color: #166534; }}
    .badge.fail {{ background: #fee2e2; color: #991b1b; }}
    .badge.blocked {{ background: #fef3c7; color: #92400e; }}
    code {{ background: #f1f5f9; padding: 1px 4px; border-radius: 4px; font-size: 12px; }}
  </style>
</head>
<body>
  <h1>{html.escape(title)}</h1>
  <div class="meta">Generated (UTC): <code>{html.escape(generated)}</code></div>
  <div class="cards">
    <div class="card"><div>Total</div><div class="num">{counts['total']}</div></div>
    <div class="card pass"><div>PASS</div><div class="num">{counts['pass']}</div></div>
    <div class="card fail"><div>FAIL</div><div class="num">{counts['fail']}</div></div>
    <div class="card blocked"><div>BLOCKED</div><div class="num">{counts['blocked']}</div></div>
  </div>
  <div class="filters">
    <button onclick="filterRows('all')">All</button>
    <button onclick="filterRows('pass')">PASS</button>
    <button onclick="filterRows('fail')">FAIL</button>
    <button onclick="filterRows('blocked')">BLOCKED</button>
  </div>
  <table>
    <thead>
      <tr>
        <th>Test Case ID</th>
        <th>Scenario / Preconditions</th>
        <th>Steps</th>
        <th>Expected</th>
        <th>Actual</th>
        <th>Status</th>
        <th>Bug / Note</th>
        <th>Screenshot</th>
        <th>Timestamp</th>
      </tr>
    </thead>
    <tbody>
      {"".join(rows_html)}
    </tbody>
  </table>
  <script>
    function filterRows(status) {{
      for (const row of document.querySelectorAll('tbody tr')) {{
        row.style.display = (status === 'all' || row.dataset.status === status) ? '' : 'none';
      }}
    }}
  </script>
</body>
</html>
"""


def write_reports(
    cases: list[TestCaseReport],
    *,
    output_dir: Path,
    base_name: str = "soptools_qa_report",
    title: str = "SOPTools QA Automation Report",
) -> tuple[Path, Path]:
    """Write both JSON and self-contained HTML reports."""
    output_dir.mkdir(parents=True, exist_ok=True)
    generated_at = datetime.now(timezone.utc).isoformat()
    payload = {
        "title": title,
        "generated_at_utc": generated_at,
        "summary": summarize_reports(cases),
        "cases": [asdict(case) for case in cases],
    }
    json_path = output_dir / f"{base_name}.json"
    html_path = output_dir / f"{base_name}.html"
    json_path.write_text(
        json.dumps(payload, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    html_path.write_text(
        render_html_report(cases, title=title, generated_at=generated_at),
        encoding="utf-8",
    )
    return json_path, html_path


def generate_reports(
    cases: list[TestCaseReport | dict[str, Any]],
    output_dir: Path,
    *,
    base_name: str = "report",
    title: str = "SOPTools QA Automation Report",
) -> tuple[Path, Path]:
    """Compatibility wrapper accepting either TestCaseReport objects or dicts."""
    normalized: list[TestCaseReport] = []
    for item in cases:
        if isinstance(item, TestCaseReport):
            normalized.append(item)
            continue
        details = item.get("details") if isinstance(item.get("details"), dict) else {}
        normalized.append(
            TestCaseReport(
                test_case_id=str(item.get("case_id") or item.get("test_case_id") or "unknown"),
                scenario=str(item.get("scenario") or item.get("name") or ""),
                preconditions=str(item.get("preconditions") or "Pytest execution"),
                steps=list(item.get("steps") or ["Execute automated test."]),
                expected_result=str(item.get("expected_result") or "Assertions pass."),
                actual_result=str(
                    item.get("actual_result")
                    or details.get("reason")
                    or details.get("failure")
                    or item.get("status", "")
                ),
                status=str(item.get("status") or "PASS"),
                bug_description=str(item.get("bug_description") or details.get("failure") or ""),
                screenshot_path=str(item.get("screenshot_path") or ""),
                diagnostics=details,
            )
        )
    return write_reports(normalized, output_dir=output_dir, base_name=base_name, title=title)
