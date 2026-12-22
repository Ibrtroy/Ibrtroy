"""The GoldTrap diagnostic takes half an hour. A restart must not lose finished accounts, and a
resumed run must end with the same numbers as a run that was never interrupted."""
import importlib.util
import json

import pytest

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _runner():
    s = importlib.util.spec_from_file_location("goldtrap_diag", ROOT / "runs" / "goldtrap" / "goldtrap_diag.py")
    mod = importlib.util.module_from_spec(s)
    s.loader.exec_module(mod)
    return mod


def _count(mod, monkeypatch, stop_at=None):
    real, calls = mod.year_runs, []

    def counted(*a):
        if stop_at is not None and len(calls) == stop_at:
            raise KeyboardInterrupt
        calls.append(1)
        return real(*a)

    monkeypatch.setattr(mod, "year_runs", counted)
    return calls


def _numbers(folder):
    d = json.loads((folder / "goldtrap_diag.json").read_text())
    d.pop("run_utc"), d.pop("seconds")
    return d, (folder / "grid.csv").read_text()


def test_interrupted_run_resumes_without_repeating_or_changing_anything(tmp_path, monkeypatch):
    mod = _runner()
    whole, cut = tmp_path / "whole", tmp_path / "cut"
    whole.mkdir(), cut.mkdir()

    with monkeypatch.context() as mp:
        all_calls = len_of(_count(mod, mp), lambda: mod.main(dry=True, out_dir=whole))
    with monkeypatch.context() as mp:
        _count(mod, mp, stop_at=3)
        with pytest.raises(KeyboardInterrupt):
            mod.main(dry=True, out_dir=cut)
    assert not (cut / "goldtrap_diag.json").exists()
    with monkeypatch.context() as mp:
        second = len_of(_count(mod, mp), lambda: mod.main(dry=True, out_dir=cut))

    assert second == all_calls - 3
    assert _numbers(cut) == _numbers(whole)
    assert not list(cut.glob("partial/*"))


def test_a_checkpoint_of_another_registration_is_ignored(tmp_path, monkeypatch):
    mod = _runner()
    with monkeypatch.context() as mp:
        _count(mod, mp, stop_at=1)
        with pytest.raises(KeyboardInterrupt):
            mod.main(dry=True, out_dir=tmp_path)
    saved = next((tmp_path / "partial").glob("*.json"))
    d = json.loads(saved.read_text())
    d["stamp"][0] = "another spec"
    saved.write_text(json.dumps(d))
    with monkeypatch.context() as mp:
        calls = _count(mod, mp, stop_at=1)
        with pytest.raises(KeyboardInterrupt):
            mod.main(dry=True, out_dir=tmp_path)
    assert len(calls) == 1                                       # the first account was computed again


def len_of(calls, run):
    run()
    return len(calls)
