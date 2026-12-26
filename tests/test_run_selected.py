import os

from meverd_scanner import run_selected


def test_latest_report_ignores_stale_exchange_workbooks(tmp_path, monkeypatch):
    monkeypatch.setattr(run_selected, "REPORTS", tmp_path)
    old = tmp_path / "MEVERD_Wallex_Spot_Full_Universe_Scan_20261225_120000.xlsx"
    new = tmp_path / "MEVERD_Wallex_Spot_Full_Universe_Scan_20261226_120000.xlsx"
    old.write_bytes(b"old")
    new.write_bytes(b"new")
    os.utime(old, ns=(100, 100))
    os.utime(new, ns=(200, 200))

    assert run_selected.latest_report("Wallex", not_before_ns=150) == new
    assert run_selected.latest_report("Wallex", not_before_ns=250) is None
