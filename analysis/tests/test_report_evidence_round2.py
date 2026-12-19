import pytest
from crucible.service import report_evidence as evidence
from crucible.service.reports import _fact_rows


@pytest.mark.parametrize("value", [(1, 2), {1: "x"}, {"x": float("inf")}, {"x": {1, 2}}])
def test_plain_json_refuses_coercion(value):
    with pytest.raises(evidence.EvidenceError):
        evidence.canonical_bytes(value)


def test_plain_json_control():
    assert evidence.canonical_bytes({"b": [True, None, 4.0], "a": 1}) == (
        b'{"a":1,"b":[true,null,4.0]}'
    )


@pytest.mark.parametrize(
    "left,right,expected",
    [
        (True, 1, False),
        (False, 0, False),
        (4.0, 4, True),
        ({"x": [True]}, {"x": [1]}, False),
        ([1, 2.0], [1.0, 2], True),
    ],
)
def test_json_equality(left, right, expected):
    assert evidence.json_equal(left, right) is expected
    rows = _fact_rows({"x": left}, [{"source": "/x", "value": right, "claim": "x"}])
    assert rows[0]["status"] == ("match" if expected else "mismatch")


def test_depth_refusals():
    value = 1
    for _ in range(102):
        value = [value]
    with pytest.raises(evidence.EvidenceError, match="depth"):
        evidence.canonical_bytes(value)
    with pytest.raises(evidence.EvidenceError):
        evidence.parse_payload(b"[" * 2000 + b"0" + b"]" * 2000)


def valid_payload():
    digest = "a" * 64
    return {
        "format": evidence.EVIDENCE_FORMAT,
        "study": "_ci_smoke",
        "template": "summary",
        "report": "summary.md",
        "output": "latest",
        "requested_scope": {"kind": "pooled"},
        "run_id": None,
        "inputs_fingerprint": digest,
        "analysis_version": None,
        "report_body_sha256": digest,
        "template_sources": {"summary.md.j2": digest},
        "caveats": {"status": "absent", "source_sha256": None, "bound_inputs_fingerprint": None},
        "facts": [
            {
                "claim": "fingerprint",
                "source": "/inputs_fingerprint",
                "value": digest,
                "expected": digest,
                "status": "match",
            }
        ],
        "inventory": [],
    }


@pytest.mark.parametrize("status", [[], {}, None, 1, 1.5, True, "invalid"])
@pytest.mark.parametrize("site", ["fact", "caveat"])
def test_status_types_are_typed(status, site):
    payload = valid_payload()
    evidence.validate_payload(payload)
    row = payload["facts"][0] if site == "fact" else payload["caveats"]
    row["status"] = status
    with pytest.raises(evidence.EvidenceError):
        evidence.validate_payload(payload)
    with pytest.raises(evidence.EvidenceError):
        evidence.parse_payload(evidence.canonical_bytes(payload))


def test_plain_and_equality_mutations(monkeypatch):
    with pytest.raises(evidence.EvidenceError):
        evidence.canonical_bytes({"x": (1, 2)})
    assert (
        _fact_rows({"x": True}, [{"source": "/x", "value": 1, "claim": "x"}])[0]["status"]
        == "mismatch"
    )
    with monkeypatch.context() as patch:
        patch.setattr(evidence, "require_plain_json", lambda value: None)
        assert evidence.canonical_bytes({"x": (1, 2)}) == b'{"x":[1,2]}'
    monkeypatch.setattr(evidence, "json_equal", lambda a, b: a == b)
    assert (
        _fact_rows({"x": True}, [{"source": "/x", "value": 1, "claim": "x"}])[0]["status"]
        == "match"
    )


@pytest.mark.parametrize("site", ["fact", "caveat"])
def test_status_guard_mutation_hits_membership(site):
    from pathlib import Path

    source = Path(evidence.__file__).read_text()
    if site == "fact":
        source = source.replace('            or not isinstance(row["status"], str)\n', "", 1)
    else:
        source = source.replace("not isinstance(status, str) or status not in", "status not in", 1)
    namespace = {"__name__": "round2_mutant"}
    exec(compile(source, "round2-status-mutant", "exec"), namespace)
    payload = valid_payload()
    row = payload["facts"][0] if site == "fact" else payload["caveats"]
    row["status"] = []
    with pytest.raises(evidence.EvidenceError):
        evidence.validate_payload(payload)
    with pytest.raises(TypeError, match="unhashable"):
        namespace["validate_payload"](payload)


def test_depth_boundary_mutation(monkeypatch):
    value = 0
    for _ in range(102):
        value = [value]
    with pytest.raises(evidence.EvidenceError, match="depth"):
        evidence.canonical_bytes(value)
    monkeypatch.setattr(evidence, "require_plain_json", lambda value: None)
    assert evidence.canonical_bytes(value).count(b"[") == 102
