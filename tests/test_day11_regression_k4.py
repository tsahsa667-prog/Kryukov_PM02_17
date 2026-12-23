import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from shared_lib.billing_core import calculate_day_billing

def test_k4_release_vs_diagnostic_build_parity(monkeypatch):
    monkeypatch.setenv("DEBUG_DIAG", "0")
    res_release = calculate_day_billing([8, 7, 16], "V2")
    assert res_release.ok
    assert res_release.diag_trace == []

    monkeypatch.setenv("DEBUG_DIAG", "1")
    res_diag = calculate_day_billing([8, 7, 16], "V2")
    assert res_diag.ok
    assert len(res_diag.diag_trace) == 2

    assert res_release.total_minutes == res_diag.total_minutes == 31
    assert res_release.blocks == res_diag.blocks == 3
    assert res_release.amount_rub == res_diag.amount_rub == 270

def test_k4_detail_summary_format_v1_and_v2():
    r1 = calculate_day_billing([8, 16], "V1")
    assert "8 мин (1 бл.)" in r1.detail_summary and "16 мин (2 бл.)" in r1.detail_summary

    r2 = calculate_day_billing([8, 7, 16], "V2")
    assert "сумма 31 мин (3 бл.)" in r2.detail_summary
