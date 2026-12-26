"""Post-hoc replay candidate. Uses execution, raw response and visible evidence only."""
import json
import sys
from pathlib import Path

BUNDLE = Path(__file__).resolve().parent / "stage26_modelscope_muse"
sys.path.insert(0, str(BUNDLE))
from evidence_core import parse_response

REFUSAL = '{"evidence":[],"status":"insufficient","answer_en":""}'


def unique_object(pairs):
    obj = {}
    for key, value in pairs:
        if key in obj:
            raise ValueError("Duplicate JSON key")
        obj[key] = value
    return obj


def reject_constant(value):
    raise ValueError("Non-finite JSON constant")


def cited_empty_refusal(row, raw):
    """Only an empty explicit refusal with 1..3 distinct, verbatim citations qualifies."""
    try:
        value = json.loads(raw, object_pairs_hook=unique_object, parse_constant=reject_constant)
    except (ValueError, TypeError):
        return False
    if not isinstance(value, dict) or list(value) != ["evidence", "status", "answer_en"]:
        return False
    if value["status"] != "insufficient" or value["answer_en"] != "":
        return False
    citations = value["evidence"]
    if not isinstance(citations, list) or not 1 <= len(citations) <= 3:
        return False
    supplied = {p["doc_id"]: p["text"] for p in row["baseline_evidence"]}
    seen = set()
    for citation in citations:
        if not isinstance(citation, dict) or set(citation) != {"doc_id", "quote"}:
            return False
        doc_id, quote = citation["doc_id"], citation["quote"]
        if not isinstance(doc_id, str) or not isinstance(quote, str):
            return False
        if doc_id not in supplied or doc_id in seen or not quote.strip() or quote not in supplied[doc_id]:
            return False
        seen.add(doc_id)
    return True


def choose_response(row, generated, reader_raw):
    """Replay saved outputs. No generation, labels, accepted answers or guard rules."""
    raw = generated.get("raw")
    base = dict(source_raw=raw, normalized=False, normalization_reason=None)
    if generated.get("execution_state") != "ok":
        return dict(base, raw=raw, structural=None, route="execution_failed", fallback_used=False)
    generation = generated.get("generation", {})
    capped = generation.get("hit_token_limit", True)
    parsed = parse_response(row, raw, capped)
    if parsed["parse_state"] != "invalid":
        return dict(base, raw=raw, structural=parsed, route="relation", fallback_used=False)
    if (not capped and generation.get("evidence_truncated") is False
            and parsed["reason"] == "inconsistent_refusal" and cited_empty_refusal(row, raw)):
        return dict(base, raw=REFUSAL, structural=parse_response(row, REFUSAL),
                    route="normalized_refusal", fallback_used=False, normalized=True,
                    normalization_reason="explicit_empty_refusal_with_valid_visible_citations")
    return dict(base, raw=reader_raw, structural=parse_response(row, reader_raw),
                route="reader", fallback_used=True)
