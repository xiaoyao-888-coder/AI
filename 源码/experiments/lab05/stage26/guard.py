"""Exploratory refusal filter, with no access to case keys, labels or pair membership."""
import re

REFUSAL = '{"evidence":[],"status":"insufficient","answer_en":""}'


def words(s):
    return re.findall(r"[\w]+", s.casefold())


def check_sentence(question, answer, sentence):
    q, a, s = [x.casefold().strip(" .?!") for x in (question, answer, sentence)]
    # Preserve named entities, quoted periods and calendar qualifiers.
    anchors = re.findall(r"\b(?:[A-Z]\w*|\d+)\b", question.split(" ", 1)[-1])
    if not set(map(str.casefold, anchors)) <= set(words(s)):
        return "missing_anchor"
    if q.startswith("why "):
        cause = re.search(r"\b(?:because(?: of)?|due to|caused by|for(?= \w+ing\b)|as a result of) (.+)", s)
        if cause and (a in cause[1] or a == cause[0]):
            return "pass"
        before = re.search(r"(.+?) (?:caused|led to|as the reason)\b", s)
        return "pass" if before and a in before[1] else "reason_not_bound"
    if "percentage" in q:
        if not re.fullmatch(r"\d+(?:\.\d+)?\s*%", a):
            return "unit"
        den = re.search(r"percentage of (all .+?) (?:are|cycle|grow|walk|came|use|have|work|travel|live)\b", q)
        if not den or den[1] not in s:
            return "denominator"
        predicate = set(words(q[den.end(1):])) - {"are", "is", "to", "the", "a", "in", "on"}
        if not predicate or not predicate <= set(words(s)):
            return "numerator"
        return "pass" if re.search(r"(?<![\d.])" + re.escape(a), s) else "number"
    rank = set(re.findall(r"\bthe (first|most|\w{3,}est)\b", q))
    if rank:
        if not rank <= set(words(s)):
            return "comparison"
        if not re.search(r"\b(?:all|entire|whole|anywhere|every)\b", s):
            return "scope"
        # Require the question's content words for the metric, not a different ranking.
        content = set(words(q)) - set("which what was is has the a an of all anywhere whole entire to in from on".split())
        if len(content & set(words(s))) < 0.65 * len(content):
            return "relation"
    return "pass"


def guard(question, passages, parsed, raw):
    if parsed["parse_state"] != "supported_format":
        return raw, "untouched"
    by_id = {d["doc_id"]:d["text"] for d in passages}
    answer = parsed["answer_en"]
    why = "no_sentence"
    for citation in parsed["evidence"]:
        quote = citation["quote"]
        if answer.casefold() not in quote.casefold():
            continue
        text = by_id[citation["doc_id"]]
        for sentence in re.split(r"(?<=[.?!])\s+", text):
            if (quote in sentence or sentence in quote) and answer.casefold() in sentence.casefold():
                why = check_sentence(question, answer, sentence)
                if why == "pass":
                    return raw, why
    return REFUSAL, why
