# emacs: -*- mode: python; py-indent-offset: 4; tab-width: 4; indent-tabs-mode: nil -*-
# ex: set sts=4 ts=4 sw=4 noet:
# ## ### ### ### ### ### ### ### ### ### ### ### ### ### ### ### ### ### ### ##
#
#   See COPYING file distributed along with the duecredit package for the
#   copyright and license terms.
#
# ## ### ### ### ### ### ### ### ### ### ### ### ### ### ### ### ### ### ### ##
from __future__ import annotations

import functools
import inspect
import operator
import os
from typing import TYPE_CHECKING, Any

import pytest

from ..collector import Citation, CitationKey, CollectorSummary, DueCreditCollector
from ..dueswitch import DueSwitch
from ..entries import BibTeX, Doi
from ..io import PickleOutput
from ..stub import InactiveDueCreditCollector

if TYPE_CHECKING:
    import py


def _test_entry(due, entry) -> None:
    due.add(entry)


_sample_bibtex = """
@ARTICLE{XXX0,
  author = {Halchenko, Yaroslav O. and Hanke, Michael},
  title = {Open is not enough. Let{'}s take the next step: An integrated, community-driven
    computing platform for neuroscience},
  journal = {Frontiers in Neuroinformatics},
  year = {2012},
  volume = {6},
  number = {00022},
  doi = {10.3389/fninf.2012.00022},
  issn = {1662-5196},
  localfile = {HH12.pdf},
}
"""
_sample_bibtex2 = """
@ARTICLE{Atkins_2002,
  title = {title},
  volume = {666},
  url = {https://doi.org/10.1038/nrd842},
  DOI = {10.1038/nrd842},
  number = {3009},
  journal = {My Fancy. Journ.},
  publisher = {The Publisher},
  author = {Atkins, Joshua H. and Gershell, Leland J.},
  year = {2002},
  month = {Jul},
}
"""
_sample_doi = "10.3389/fninf.2012.00022"


def test_citation_paths() -> None:
    entry = BibTeX(_sample_bibtex)

    cit1 = Citation(entry, path="somemodule")
    assert cit1.cites_module
    assert cit1.module == "somemodule"

    cit2 = Citation(entry, path="somemodule.submodule")
    assert cit2.cites_module
    assert cit2.module == "somemodule.submodule"

    assert cit1 in cit1
    assert cit2 in cit1
    assert cit1 not in cit2

    cit3 = Citation(entry, path="somemodule.submodule:class2.func2")
    assert not cit3.cites_module
    assert cit3.module == "somemodule.submodule"

    assert cit2 in cit1
    assert cit3 in cit1
    assert cit3 in cit2
    assert cit2 not in cit3

    cit4 = Citation(entry, path="somemodule2:class2.func2")
    assert not cit4.cites_module
    assert cit4.module == "somemodule2"

    assert cit1 not in cit4
    assert cit4 not in cit1


def test_entry() -> None:
    entry = BibTeX(_sample_bibtex)
    _test_entry(DueCreditCollector(), entry)

    entries = [BibTeX(_sample_bibtex), BibTeX(_sample_bibtex), Doi(_sample_doi)]
    _test_entry(DueCreditCollector(), entries)


def _test_dcite_basic(_due, func) -> None:
    assert func("magical", 1) == "load"
    # verify that @wraps correctly passes all the docstrings etc
    assert func.__name__ == "method"
    assert func.__doc__ == "docstring"


def test_dcite_method() -> None:
    # Test basic wrapping that we don't mask out the arguments
    for due in [DueCreditCollector(), InactiveDueCreditCollector()]:
        assert isinstance(due, (DueCreditCollector, InactiveDueCreditCollector))
        active = isinstance(due, DueCreditCollector)
        due.add(BibTeX(_sample_bibtex))

        @due.dcite("XXX0", path="method")
        def method(arg1: str, kwarg2: str = "blah") -> str:
            """docstring"""
            assert arg1 == "magical"
            assert kwarg2 == 1
            return "load"

        class SomeClass:
            @due.dcite("XXX0", path="someclass:method")  # type: ignore[attr-defined]
            def method(self, arg1: str, kwarg2: str = "blah") -> str:
                """docstring"""
                assert arg1 == "magical"
                assert kwarg2 == 1
                return "load"

        if active:
            assert isinstance(due, DueCreditCollector)
            assert due.citations == {}
            assert len(due._entries) == 1

        _test_dcite_basic(due, method)

        if active:
            assert isinstance(due, DueCreditCollector)
            assert len(due.citations) == 1
            assert len(due._entries) == 1
            citation = due.citations[CitationKey("method", "XXX0")]
            assert citation.count == 1
            # TODO: this is probably incomplete path but unlikely we would know
            # any better
            assert citation.path == "method"

        instance = SomeClass()
        _test_dcite_basic(due, instance.method)

        if active:
            assert isinstance(due, DueCreditCollector)
            assert len(due.citations) == 2
            assert len(due._entries) == 1
            # TODO: we should actually get path/counts pairs so here
            citation = due.citations[CitationKey("someclass:method", "XXX0")]
            assert citation.path == "someclass:method"
            assert citation.count == 1

            # And we explicitly stated that module need to be cited
            assert citation.cite_module

        class SomeClass2:
            # Used to test for classes that are not instantiated
            @due.dcite("XXX0", path="some.module.without.method")  # type: ignore[attr-defined]
            def method2(self, arg1, kwarg2="blah"):
                assert arg1 == "magical"
                return "load"

        # and a method pointing to the module
        instance2 = SomeClass()

        _test_dcite_basic(due, instance2.method)
        if active:
            assert isinstance(due, DueCreditCollector)
            assert len(due.citations) == 2  # different paths
            assert len(due._entries) == 1  # the same entry
            # TODO: we should actually get path/counts pairs so here
            # it is already a different path
            # And we still explicitly stated that module need to be cited
            assert citation.cite_module


def _test_args_match_conditions(conds: dict[tuple[int, str], set[str]]) -> None:
    args_match_conditions = DueCreditCollector._args_match_conditions
    assert args_match_conditions(conds)
    assert args_match_conditions(conds, None)
    assert args_match_conditions(conds, someirrelevant=True)
    assert args_match_conditions(conds, method="purge")
    assert args_match_conditions(conds, method="fullpurge")
    assert args_match_conditions(conds, None, "purge")
    assert args_match_conditions(conds, None, "fullpurge")
    assert args_match_conditions(conds, None, "fullpurge", someirrelevant="buga")
    assert not args_match_conditions(conds, None, "push")
    assert not args_match_conditions(conds, method="push")
    if len(conds) < 2:
        return
    #  got compound case
    assert args_match_conditions(conds, scope="life")
    assert not args_match_conditions(conds, scope="someother")
    # should be "and", so if one not matching -- both not matching
    assert not args_match_conditions(conds, method="wrong", scope="life")
    assert not args_match_conditions(conds, method="purge", scope="someother")
    # assert args_match_conditions(conds, None, None, 'life')  # ambiguous/conflicting


def test_args_match_conditions() -> None:
    _test_args_match_conditions({(1, "method"): {"purge", "fullpurge", "DC_DEFAULT"}})
    _test_args_match_conditions(
        {
            (1, "method"): {"purge", "fullpurge", "DC_DEFAULT"},
            (2, "scope"): {"life", "DC_DEFAULT"},
        }
    )


def _test_dcite_match_conditions(due, func, path: str) -> None:
    assert due.citations == {}
    assert len(due._entries) == 1

    assert func("magical", "unknown") == "load unknown"
    assert due.citations == {}
    assert len(due._entries) == 1

    assert func("magical") == "load blah"

    assert len(due.citations) == 1
    assert len(due._entries) == 1
    entry = due._entries["XXX0"]  # noqa: F841
    assert due.citations[(path, "XXX0")].count == 1

    # Cause the same citation
    assert func("magical", "blah") == "load blah"
    # Nothing should change
    assert len(due.citations) == 1
    assert len(due._entries) == 1
    assert due.citations[(path, "XXX0")].count == 2  # Besides the count

    # Now cause new citation given another value
    assert func("magical", "boo") == "load boo"
    assert len(due.citations) == 2
    assert len(due._entries) == 2
    assert (
        due.citations[(path, "XXX0")].count == 2
    )  # Count should stay the same for XXX0
    assert (
        due.citations[(path, "10.3389/fninf.2012.00022")].count == 1
    )  # but we get a new one


def test_dcite_match_conditions_function() -> None:
    due = DueCreditCollector()
    due.add(BibTeX(_sample_bibtex))

    @due.dcite(
        "XXX0", path="callable", conditions={(1, "kwarg2"): {"blah", "DC_DEFAULT"}}
    )
    @due.dcite(Doi(_sample_doi), path="callable", conditions={(1, "kwarg2"): {"boo"}})
    def method(arg1: str, kwarg2: str = "blah") -> str:
        """docstring"""
        assert arg1 == "magical"
        return f"load {kwarg2}"

    _test_dcite_match_conditions(due, method, "callable")


def test_dcite_match_conditions_method() -> None:
    due = DueCreditCollector()
    due.add(BibTeX(_sample_bibtex))

    class Citeable:
        def __init__(self, param: str | None = None) -> None:
            self.param = param

        @due.dcite(
            "XXX0",
            path="obj.callable",
            conditions={
                (2, "kwarg2"): {"blah", "DC_DEFAULT"},
                (0, "self.param"): {"paramvalue"},  # must be matched
            },
        )
        @due.dcite(
            Doi(_sample_doi), path="obj.callable", conditions={(2, "kwarg2"): {"boo"}}
        )
        def method(self, arg1: str, kwarg2: str = "blah") -> str:
            """docstring"""
            assert arg1 == "magical"
            return f"load {kwarg2}"

    citeable = Citeable(param="paramvalue")
    _test_dcite_match_conditions(due, citeable.method, "obj.callable")

    # now test for self.param -


def test_get_output_handler_method(tmpdir: py.path.local, monkeypatch) -> None:
    tempfile = str(tmpdir.mkdir("sub").join("tempfile.txt"))
    monkeypatch.setitem(os.environ, "DUECREDIT_OUTPUTS", "pickle")
    entry = BibTeX(_sample_bibtex)
    collector = DueCreditCollector()
    collector.cite(entry, path="module")

    summary = CollectorSummary(collector, fn=tempfile)
    handlers = [summary._get_output_handler(type_, collector) for type_ in ["pickle"]]

    # assert isinstance(handlers[0], TextOutput)
    assert isinstance(handlers[0], PickleOutput)

    pytest.raises(
        NotImplementedError, summary._get_output_handler, "nothing", collector
    )


def test_collectors_uniform_api() -> None:
    def get_api(objs) -> list[str]:
        return [  # type: ignore[var-annotated]
            x
            for x in sorted(
                functools.reduce(operator.iadd, (dir(obj) for obj in objs), [])
            )
            if not x.startswith("_") or x in "__call__"
        ]

    assert get_api([DueCreditCollector, DueSwitch]) == get_api(
        [InactiveDueCreditCollector]
    )


def _test__docs__(method: Any) -> None:
    assert "entry:" in method.__doc__
    assert "tags: " in method.__doc__


def test__docs__() -> None:
    _test__docs__(DueCreditCollector.cite)
    _test__docs__(DueCreditCollector.dcite)
    _test__docs__(Citation.__init__)


def test_dcite_nested_collated() -> None:
    due = DueCreditCollector()
    due.add(BibTeX(_sample_bibtex))
    due.add(BibTeX(_sample_bibtex2))

    def orig(arg1: str, mode: str = "a") -> tuple[str, int]:
        """orig docstring"""
        cite_frames = [
            frame for frame in inspect.stack() if frame.function == "cite_wrapper"
        ]
        return f"{arg1}:{mode}", len(cite_frames)

    decorated = due.dcite("XXX0", path="nested")(
        due.dcite(
            "Atkins_2002",
            path="nested",
            conditions={(1, "mode"): {"a", "DC_DEFAULT"}},
        )(
            due.dcite(
                Doi(_sample_doi),
                path="nested",
                conditions={(1, "mode"): {"b"}},
            )(orig)
        )
    )

    assert decorated.__duecredited__ is orig
    assert decorated.__wrapped__ is orig
    assert inspect.unwrap(decorated) is orig
    assert decorated.__name__ == "orig"
    assert decorated.__doc__ == "orig docstring"
    assert inspect.signature(decorated) == inspect.signature(orig)
    assert len(decorated._duecredit_citations) == 3

    res, wrapper_depth = decorated("val")
    assert res == "val:a"
    assert wrapper_depth == 1
    assert set(due.citations) == {
        CitationKey("nested", "XXX0"),
        CitationKey("nested", "Atkins_2002"),
    }

    res2, wrapper_depth2 = decorated("val", mode="b")
    assert res2 == "val:b"
    assert wrapper_depth2 == 1
    assert due.citations[CitationKey("nested", "XXX0")].count == 2
    assert due.citations[CitationKey("nested", "Atkins_2002")].count == 1
    assert due.citations[CitationKey("nested", _sample_doi)].count == 1


def test_dcite_nested_order_and_error_isolation() -> None:
    due = DueCreditCollector()
    due.add(BibTeX(_sample_bibtex))
    due.add(BibTeX(_sample_bibtex2))

    recorded: list[Any] = []
    orig_cite = due.cite

    def tracking_cite(*cargs: Any, **ckwargs: Any):
        recorded.append(cargs[0])
        return orig_cite(*cargs, **ckwargs)

    due.cite = tracking_cite  # type: ignore[method-assign]

    @due.dcite("XXX0", path="ordered")
    @due.dcite(
        "Atkins_2002",
        path="ordered_bad_cond",
        conditions={(0, "x.missing_attr"): {41}},
    )
    @due.dcite("MISSING_ENTRY_KEY", path="ordered")
    @due.dcite("Atkins_2002", path="ordered")
    def fn(x: int) -> int:
        return x + 1

    assert fn(41) == 42
    # Outer-to-inner execution order preserved, and errors in condition
    # evaluation or missing entries do not prevent later citations from
    # being recorded.
    assert recorded == ["XXX0", "MISSING_ENTRY_KEY", "Atkins_2002"]
    assert CitationKey("ordered", "XXX0") in due.citations
    assert CitationKey("ordered", "Atkins_2002") in due.citations
    assert CitationKey("ordered_bad_cond", "Atkins_2002") not in due.citations


def test_dcite_nested_aliasing_and_reused_decorator() -> None:
    due = DueCreditCollector()
    due.add(BibTeX(_sample_bibtex))
    due.add(BibTeX(_sample_bibtex2))

    def base(x: int, flag: str = "yes") -> int:
        return x * 2

    f1 = due.dcite("XXX0", path="p1")(base)
    f2 = due.dcite("Atkins_2002", path="p2")(f1)

    assert f1.__duecredited__ is base
    assert f2.__duecredited__ is base
    assert len(f1._duecredit_citations) == 1
    assert len(f2._duecredit_citations) == 2

    # Calling f1 must not cite Atkins_2002 added to f2
    assert f1(3) == 6
    assert set(due.citations) == {CitationKey("p1", "XXX0")}

    assert f2(4) == 8
    assert set(due.citations) == {
        CitationKey("p1", "XXX0"),
        CitationKey("p2", "Atkins_2002"),
    }

    # Reusing one decorator instance across distinct functions preserves
    # conditions and deduces separate paths per function.
    due2 = DueCreditCollector()
    due2.add(BibTeX(_sample_bibtex))
    shared_dec = due2.dcite("XXX0", conditions={(0, "flag"): {"go"}})

    @shared_dec
    def func_one(flag: str) -> str:
        return f"one:{flag}"

    @shared_dec
    def func_two(flag: str) -> str:
        return f"two:{flag}"

    assert func_one("skip") == "one:skip"
    assert func_two("skip") == "two:skip"
    assert due2.citations == {}

    assert func_one("go") == "one:go"
    assert func_two("go") == "two:go"
    paths = {key.path for key in due2.citations}
    assert any(p.endswith(":func_one") for p in paths)
    assert any(p.endswith(":func_two") for p in paths)


def test_dcite_nested_multiple_collectors() -> None:
    due1 = DueCreditCollector()
    due2 = DueCreditCollector()
    due1.add(BibTeX(_sample_bibtex))
    due2.add(BibTeX(_sample_bibtex2))

    def target() -> int:
        cite_frames = [
            frame for frame in inspect.stack() if frame.function == "cite_wrapper"
        ]
        return len(cite_frames)

    wrapped = due2.dcite("Atkins_2002", path="multi")(
        due1.dcite("XXX0", path="multi")(target)
    )

    assert wrapped.__duecredited__ is target
    assert wrapped() == 1
    assert CitationKey("multi", "XXX0") in due1.citations
    assert CitationKey("multi", "Atkins_2002") in due2.citations
    assert CitationKey("multi", "Atkins_2002") not in due1.citations
    assert CitationKey("multi", "XXX0") not in due2.citations


def test_dcite_intervening_wraps_decorator_not_bypassed() -> None:
    due = DueCreditCollector()
    due.add(BibTeX(_sample_bibtex))
    due.add(BibTeX(_sample_bibtex2))
    middle_calls: list[int] = []

    def middle_decorator(fn):
        @functools.wraps(fn)
        def middle_wrapper(x: int) -> int:
            middle_calls.append(x)
            return fn(x + 10)

        return middle_wrapper

    @due.dcite("Atkins_2002", path="outer", conditions={(0, "x"): {1}})
    @middle_decorator
    @due.dcite("XXX0", path="inner", conditions={(0, "x"): {11}})
    def compute(x: int) -> int:
        return x * 3

    assert compute(1) == 33
    assert middle_calls == [1]
    assert CitationKey("outer", "Atkins_2002") in due.citations
    assert CitationKey("inner", "XXX0") in due.citations
