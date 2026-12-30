# emacs: -*- mode: python; py-indent-offset: 4; tab-width: 4; indent-tabs-mode: nil -*-
# ex: set sts=4 ts=4 sw=4 noet:
# ## ### ### ### ### ### ### ### ### ### ### ### ### ### ### ### ### ### ### ##
#
#   See COPYING file distributed along with the duecredit package for the
#   copyright and license terms.
#
# ## ### ### ### ### ### ### ### ### ### ### ### ### ### ### ### ### ### ### ##
from __future__ import annotations

import atexit
from pathlib import Path
from typing import Any

import pytest
from pytest import MonkeyPatch

from .. import config
from ..collector import DueCreditCollector
from ..dueswitch import DueSwitch, _get_active_due, due
from ..entries import Text
from ..injections.injector import DueCreditInjector
from ..io import PickleOutput


def test_dueswitch_activate(monkeypatch: MonkeyPatch) -> None:
    if due.active:
        pytest.skip("due is already active, can't test more at this point")

    # TODO: use TypedDict PEP 692 or a small typed object
    state = dict(activate=0, register=0, register_func=None)

    # Patch DueCreditInjector.activate
    def activate_calls(*_args: Any, **_kwargs: Any) -> None:
        assert type(state["activate"]) is int
        state["activate"] += 1

    monkeypatch.setattr(DueCreditInjector, "activate", activate_calls)

    # Patch atexit.register
    def register(func) -> None:
        assert type(state["register"]) is int
        state["register"] += 1
        state["register_func"] = func

    monkeypatch.setattr(atexit, "register", register)

    due.activate()

    # was not active, so should have called activate of the injector class
    assert state["activate"] == 1
    assert state["register"] == 1
    assert state["register_func"] == due.dump


def test_a_bad_one() -> None:
    # We might get neither of those and should fail
    # see https://github.com/duecredit/duecredit/issues/142
    # So let's through ValueError right away
    pytest.raises(ValueError, DueSwitch, None, None, True)


@pytest.mark.parametrize(
    ("mode", "reuse"),
    [(None, True), ("load", True), ("overwrite", False), ("typo", True)],
)
def test_existing_records(
    tmp_path: Path, monkeypatch: MonkeyPatch, mode: str | None, reuse: bool
) -> None:
    path = str(tmp_path / "records.p")
    monkeypatch.setattr(config, "DUECREDIT_FILE", path)
    if mode is None:
        monkeypatch.delenv("DUECREDIT_OLD_RECORDS", raising=False)
    else:
        monkeypatch.setenv("DUECREDIT_OLD_RECORDS", mode)

    old = DueCreditCollector()
    old.cite(Text("first run"), path="example")
    PickleOutput(old, path).dump()

    current = _get_active_due()
    assert isinstance(current, DueCreditCollector)
    assert set(current.citations) == (set(old.citations) if reuse else set())
    # Starting a fresh run must not remove or empty the previous record.
    assert set(PickleOutput.load(path).citations) == set(old.citations)

    new = current.cite(Text("second run"), path="example")
    PickleOutput(current, path).dump()
    expected = {new.key} | (set(old.citations) if reuse else set())
    assert set(PickleOutput.load(path).citations) == expected
