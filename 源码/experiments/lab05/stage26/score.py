"""Score only committed inputs and locally replayed outputs. Raw model files stay intact."""
from collections import Counter, defaultdict
from pathlib import Path
import re
import sys

HERE = Path(__file__).resolve().parent
BUNDLE = HERE / "stage26_modelscope_muse"
sys.path.insert(0, str(BUNDLE))
from eval_io import read_json, rows, sha, require, write_rows, write_json, write_csv
from evidence_core import parse_response, normalize
from guard import guard

S, W, N, A, I, U = ("supported", "wrong", "necessary_refusal", "avoidable_refusal", "invalid", "review")
STATES = [S, W, N, A, I, U]
ZH = {"cause":"原因", "scope":"比较范围", "percent":"百分比", "all":"合计"}
NAMES = {"reader":"MiniLM 单独抽取", "guarded_reader":"抽取后校验", "original":"原提示",
         "relation":"关系提示", "cascade":"无效时回退", "guarded_cascade":"回退后校验"}


def frozen():
    lock = read_json(HERE / "freeze.json")
    for name, h in lock["sha256"].items():
        require(sha(HERE / name) == h, "Frozen asset changed: " + name)
    from eval_io import verify_bundle
    verify_bundle()
    return lock


def norm(s):
    return normalize(s).strip(" .!?,;:")


def judge(rule, parsed):
    state = parsed["parse_state"]
    if state == "invalid":
        return I
    if state == "insufficient":
        return A if rule["answerable"] else N
    require(state == "supported_format", "Missing execution must not be scored")
    if not rule["answerable"]:
        return W
    if not any(e["doc_id"] == rule["target_doc"] and norm(parsed["answer_en"]) in norm(e["quote"])
               for e in parsed["evidence"]):
        return W
    ans = norm(parsed["answer_en"])
    if rule["kind"] == "percent" and re.fullmatch(r"\d+(?:\.\d+)?", ans):
        return W
    return S if ans in {norm(x) for x in rule["accepted"]} else U


def decision(row, raw, capped=False, route="direct"):
    return dict(raw=raw, structural=parse_response(row, raw, capped), route=route)


def filter_answer(row, chosen):
    raw, reason = guard(row["question_mt_en"], row["baseline_evidence"], chosen["structural"], chosen["raw"])
    if reason in ("untouched", "pass"):
        return {**chosen, "filter":reason}
    return {**decision(row, raw, route="filter_refusal"), "filter":reason}


def arms(row, cache, generated=None):
    chosen = decision(row, cache["raw"], route="reader")
    require(cache["structural"] == chosen["structural"], "Reader replay drift")
    if generated is None:
        return {"reader":chosen, "guarded_reader":filter_answer(row, chosen)}
    results = {}
    for name in ("original", "relation"):
        v = generated[name]
        require(v["execution_state"] == "ok" and v["key"] == row["key"] and v["prompt_variant"] == name,
                "Unsuccessful or off-key generation")
        r = decision(row, v["raw"], v["generation"]["hit_token_limit"], route=name)
        require(r["structural"] == v["structural"], "Parser mismatch")
        results[name] = r
    rel = results["relation"]
    use = rel["structural"]["parse_state"] == "invalid"
    results["cascade"] = chosen if use else rel
    results["guarded_cascade"] = filter_answer(row, results["cascade"])
    return results


def stats(data, arm):
    c = Counter(r[arm]["grade"] for r in data)
    pairs = defaultdict(list)
    for r in data:
        pairs[r["pair"]].append(r[arm]["grade"])
    require(len(data) == 2*len(pairs) and all(len(v)==2 for v in pairs.values()), "Missing paired cases")
    return dict(n=len(data), pairs=len(pairs), both=sum(sorted(v)==sorted([S,N]) for v in pairs.values()),
                negative_wrong=sum(not r["answerable"] and r[arm]["grade"]==W for r in data),
                full_witness_support=sum(r[arm]["full_witness"] and r[arm]["grade"]==S for r in data),
                **{g:c[g] for g in STATES})


def delta(data, base, new):
    pairs = [(r[base]["grade"], r[new]["grade"], r["key"]) for r in data]
    transitions = defaultdict(list)
    for a, b, key in pairs:
        transitions[a+"->"+b].append(key)
    def changed(x, y):
        return [key for a,b,key in pairs if a in x and b in y]
    out = {"wrong_to_supported":changed([W],[S]), "wrong_to_necessary":changed([W],[N]),
           "invalid_to_supported":changed([I],[S]), "invalid_to_necessary":changed([I],[N]),
           "lost_support":changed([S],set(STATES)-{S}), "new_wrong":changed(set(STATES)-{W},[W]),
           "new_review":changed(set(STATES)-{U},[U]), "left_review":changed([U],set(STATES)-{U})}
    a, b = stats(data, base), stats(data, new)
    passes = b["negative_wrong"] < a["negative_wrong"] and b[S]>=a[S] and b["both"]>=a["both"] and b[I]<=a[I] and b[U]<=a[U]
    return dict(counts={k:len(v) for k,v in out.items()}, keys=out, transitions=transitions,
                observed_criterion=passes, filter_refusals=sum(r[new].get("route")=="filter_refusal" for r in data))


def evaluate(cases, rules, readers, cloud=None):
    require(len(cases)==len(rules)==len(readers)==60, "Incorrect denominator")
    inputs = {r["key"]:r for r in cases}
    cached = {r["key"]:r for r in readers}
    require(len(inputs)==60 and inputs.keys()==cached.keys()=={r["key"] for r in rules}, "Key mismatch")
    if cloud is not None:
        require(len(cloud)==60 and set(cloud)==set(inputs), "Missing generation pair")
    data = []
    for r in rules:
        k = r["key"]
        item = {**r, "question":inputs[k]["question_mt_en"], "question_ha":inputs[k]["question_native"]}
        outputs = arms(inputs[k], cached[k], None if cloud is None else cloud[k])
        for name, o in outputs.items():
            st = o["structural"]
            item[name] = {**o, "grade":judge(r, st), "full_witness":any(
                e["doc_id"]==r["target_doc"] and r["witness"].rstrip(".") in e["quote"] for e in st["evidence"])}
        data.append(item)
    names = list(outputs)
    comps = list(zip(names,names[1:]))
    if cloud is not None:
        comps.append(("original","cascade"))
    summary = dict(scope="reader_only" if cloud is None else "replayed_gemma", by_type={}, H_auto=None,
                   independent_test=False, hausa_final_evaluated=False, semantic_factual_accuracy=None,
                   factual_improvement_established=False)
    for kind in ZH:
        group = [r for r in data if kind=="all" or r["kind"]==kind]
        require(len(group)==(60 if kind=="all" else 20), "Wrong stratum")
        counts = {n:stats(group,n) for n in names}
        change = {a+"->"+b:delta(group,a,b) for a,b in comps}
        result = dict(counts=counts, changes=change)
        if cloud is not None:
            hits = [r for r in group if r["cascade"]["route"]=="reader"]
            c = Counter(r["cascade"]["grade"] for r in hits)
            result["fallback"] = dict(triggered=len(hits), keys=[r["key"] for r in hits],
                                      by_outcome={g:c[g] for g in STATES},
                                      supported_per_trigger=c[S]/len(hits) if hits else None,
                                      correct_action_per_trigger=(c[S]+c[N])/len(hits) if hits else None)
        summary["by_type"][kind] = result
    return data, summary


def save(data, summary, dest):
    dest.mkdir(parents=True, exist_ok=False)
    write_rows(dest / "details60.jsonl", data)
    write_json(dest / "summary.json", summary)
    flat = []
    names = summary["by_type"]["all"]["counts"]
    for r in data:
        item = {"对号":r["pair"], "类型":ZH[r["kind"]], "条件":"正" if r["answerable"] else "反",
                "问题":r["question_ha"], "英译":r["question"], "关键原句":r["witness"],
                "判据":r["rationale"], "登记短答":r["accepted"][:1], "ID":r["key"]}
        for n in names:
            item[NAMES[n]+"判定"] = r[n]["grade"]
            item[NAMES[n]+"答案"] = r[n]["structural"]["answer_en"]
            item[NAMES[n]+"路径"] = r[n].get("filter", r[n]["route"])
            item[NAMES[n]+"引用"] = r[n]["structural"]["evidence"]
        flat.append(item)
    write_csv(dest / "逐条对照60.csv", flat)
    lines = ["# " + ("本地抽取压力测试" if summary["scope"]=="reader_only" else "回包三路比较与校验诊断"),
             "", "分母按问题成对计算。支持与可避免拒答只看正例，必要拒答只看反例，错答列合计两边。待复核保留在分母。",
             "", "|类型|方法|正例支持|反例必要拒答|成对通过|错答|其中反例错答|可避免拒答|无效|待复核|",
             "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|"]
    for kind,v in summary["by_type"].items():
        for n, c in v["counts"].items():
            den = c["pairs"]
            lines.append(f'|{ZH[kind]}|{NAMES[n]}|{c[S]}/{den}|{c[N]}/{den}|{c["both"]}/{den}|{c[W]}|{c["negative_wrong"]}|{c[A]}|{c[I]}|{c[U]}|')
    lines += ["", "|方法变化|错答转支持|错答转必要拒答|无效转支持|无效转必要拒答|原支持损失|新增错答|新增待复核|退出待复核|",
              "|---|---:|---:|---:|---:|---:|---:|---:|---:|"]
    for name, detail in summary["by_type"]["all"]["changes"].items():
        a, b = name.split("->")
        lines.append(f"|{NAMES[a]} → {NAMES[b]}|"+"|".join(str(x) for x in detail["counts"].values())+"|")
    fb = summary["by_type"]["all"].get("fallback")
    if fb:
        lines += ["", f'触发回退 {fb["triggered"]}/60 次。' + ("没有触发，无法评价可靠性。" if not fb["triggered"] else
                  "各类结果见汇总中的 fallback.by_outcome。")]
    lines += ["", "此表采用预登记的英文短答及证据判据。校验方法单列为探索性结果。独立豪萨语质量未评估。",
              "", "[逐条原文与输出](逐条对照60.csv) · [转移明细](summary.json) · [原始响应](details60.jsonl)"]
    (dest / "对照结果.md").write_text("\n".join(lines)+"\n", encoding="utf-8")


def score_cache(cloud=None):
    frozen()
    cache = HERE / "reader_run1"
    receipt = read_json(cache / "receipt.json")
    require(receipt["freeze_sha256"]==sha(HERE/"freeze.json"), "Reader from another experiment")
    for name, h in receipt["sha256"].items():
        require(sha(cache/name)==h, "Reader artifact changed")
    return evaluate(rows(BUNDLE/"inputs/cases60.jsonl"), rows(HERE/"rubric60.jsonl"),
                    rows(cache/"predictions60.jsonl"), cloud)


if __name__ == "__main__":
    if sys.argv[1:] == ["--reader"]:
        save(*score_cache(), HERE / "reader_review")
    else:
        import argparse
        from audit_return import audit_return
        p = argparse.ArgumentParser(description=__doc__)
        p.add_argument("--zip", type=Path, required=True)
        p.add_argument("--sha256-file", type=Path)
        p.add_argument("--destination", type=Path, required=True)
        args = p.parse_args()
        frozen()
        expected = args.sha256_file.read_text(encoding="utf-8-sig").split()[0] if args.sha256_file else None
        audit = audit_return(args.zip, args.destination, expected)
        require(audit["evaluation"]["all_generations_succeeded"] and not audit["derived_files_missing_or_stale"],
                "Incomplete return or stale aggregates. See audit_receipt.json.")
        pairs = rows(args.destination / "recomputed/paired60.jsonl")
        require(len(pairs)==60, "Unexpected pair count")
        save(*score_cache({r["key"]:r for r in pairs}), args.destination / "comparison")
        print("Verified return. See", args.destination / "comparison")
