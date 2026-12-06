"""Guards for the family review export (T-25 step 3): no store decision is silently dropped."""
import pytest

from src.family_review import REVIEWED_FIELDS, export_rows

FAMS = {"period:a": {"rule": "period", "near": False, "units": ["u1", "u2", "u3"], "evidence": {}},
        "near:embedding:b": {"rule": "embedding", "near": True, "units": ["u4", "u5"], "evidence": {}}}


def test_confirm_with_drop_and_reject():
    rows, undecided = export_rows(FAMS, {
        "period:a": {"decision": "confirm", "dropped": ["u3"], "at": "t1"},
        "near:embedding:b": {"decision": "reject", "dropped": [], "at": "t2"}})
    got = {(r["family_key"], r["unit"]): r["decision"] for r in rows}
    assert got == {("period:a", "u1"): "confirmed", ("period:a", "u2"): "confirmed",
                   ("period:a", "u3"): "dropped", ("near:embedding:b", "u4"): "rejected",
                   ("near:embedding:b", "u5"): "rejected"}
    assert undecided == 0
    assert all(list(r) == REVIEWED_FIELDS for r in rows)


def test_undecided_counted_not_written():
    rows, undecided = export_rows(FAMS, {"period:a": {"decision": None, "dropped": ["u1"]}})
    assert rows == [] and undecided == 1


@pytest.mark.parametrize("store, msg", [
    ({"gone:x": {"decision": "confirm", "dropped": []}}, "not a family"),
    ({"period:a": {"decision": "confirm", "dropped": ["zz"]}}, "not in the family"),
    ({"period:a": {"decision": "maybe", "dropped": []}}, "unknown decision"),
    ({"near:embedding:b": {"decision": "confirm", "dropped": ["u4"]}}, "1 member"),
])
def test_unplaceable_documents_refused(store, msg):
    with pytest.raises(ValueError, match=msg):
        export_rows(FAMS, store)
