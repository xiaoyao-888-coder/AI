"""Export accepted Stage 26 results for the existing Lab 05 UI; no model calls."""
import argparse
import hashlib
import json
from pathlib import Path


def export(project_root: Path, destination: Path, input_dir: Path | None = None):
    provenance = Path("重设计实验_20261219/阶段二十六回包验收_20261225")
    source = input_dir if input_dir is not None else project_root / provenance
    summary = json.loads((source / "summary.json").read_text(encoding="utf-8"))
    execution = json.loads((source / "execution_summary.json").read_text(encoding="utf-8"))
    records = [json.loads(line) for line in (source / "reviewed60.jsonl").read_text(encoding="utf-8").splitlines()]
    assert len(records) == 60 and execution["n"] == 120
    assert summary["review_status"] == "codex_agent_provisional"
    assert summary["frozen_replay_equal"] and summary["H_auto"] is None
    for basis in ("frozen_by_type", "reviewed_by_type"):
        for group in summary[basis].values():
            for row in group.values():
                assert row["supported"] + row["wrong"] + row["necessary_refusal"] + row["avoidable_refusal"] + row["invalid"] + row["review"] == row["n"]
    selected = [r for r in records if r["relation"]["structural"]["parse_state"] == "invalid"]
    assert len(selected) == 5
    selected.sort(key=lambda r: (not r["preserve_refusal"]["normalized"], r["pair"]))
    explanations = {
        5: "原输出的 JSON 语法错误；抽取 Strong winds 恢复了有据答案。",
        12: "证据谈湖泊深度，问题问面积排名。原模型已明确拒答；冻结回退却抽取 Lake Faro，产生错答。",
        25: "早班乘客中的比例不能代替全体乘客比例。保留原来的明确拒答，避免抽取 12.5% 作答。",
        27: "步行者中结伴的比例不能代替全体人员步行比例。保留明确拒答，避免用 80% 回答。",
        28: "模型把 36 人写成 36%，并非明确拒答；回退抽取 43 仍错误。候选保留此错误，没有把它计作修复。",
    }
    cases = [{**r, "explanation": explanations[r["pair"]]} for r in selected]
    destination.mkdir(parents=True, exist_ok=True)
    sources = []
    for name in ("summary.json", "execution_summary.json", "review_decisions.json", "逐条复核60.csv", "reviewed60.jsonl", "delivery_validation.json"):
        content = (source / name).read_bytes()
        (destination / name).write_bytes(content)
        sources.append({"name": name, "project_path": (provenance / name).as_posix(), "sha256": hashlib.sha256(content).hexdigest(), "bytes": len(content)})
    bundle = {
        "version": 1,
        "acceptedDate": "2026-12-25",
        "sample": {"pairs": 30, "contexts": 60, "generations": execution["n"], "kind": "合成开发诊断", "target": "可见英文证据下的英文中间答案"},
        "summary": summary,
        "execution": {k: execution[k] for k in ("n", "input_tokens", "output_tokens", "generation_seconds", "hit_token_limits", "evidence_truncations")},
        "fallbackCases": cases,
        "sources": sources,
    }
    (destination / "diagnostics.json").write_text(json.dumps(bundle, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (destination / "sources.json").write_text(json.dumps(sources, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    report = """# 阶段二十六：证据与拒答诊断

验收日期：2026-12-25。30 对合成问题、60 条上下文、120 次已完成生成。
评价可见英文证据下的英文中间答案；不并入 Test299。

- summary.json 保存冻结原始评分、英文证据代理复核和事后候选；review_status=codex_agent_provisional。
- 关系提示未改善成对通过。保留拒答候选将错答 29→26、必要拒答 1/30→4/30，正例支持维持 30/30（代理复核口径）。
- 探索性全量校验在本批成对通过 29/30，但在历史 34 题误拒 6 条有据答案，未全量采用。
- 事后候选仅重放保存输出，未新增训练、生成或 MiniLM 推理；默认系统仍以 C＋为参照。
- 3 条等义短答由代理暂定支持，不属于独立人工标注；最终豪萨语事实性与自然样本泛化尚未验证，H_auto=null。

逐条结果：[CSV](逐条复核60.csv)；[完整逐条输出](reviewed60.jsonl)；[评分汇总](summary.json)；[等义复核](review_decisions.json)；[执行汇总](execution_summary.json)；[验收记录](delivery_validation.json)；[来源与摘要](sources.json)。

来源：项目根目录下 重设计实验_20261219/阶段二十六回包验收_20261225。
网页只读取导出的保存结果，不触发实时大模型推理。公开页面未接入事后候选作为默认问答策略。
"""
    (destination / "README.md").write_text(report, encoding="utf-8")
    print(json.dumps({"destination": str(destination), "records": len(records), "fallback_cases": len(cases), "source_files": len(sources)}, ensure_ascii=False))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--project-root", type=Path, help="Original workspace root; optional for the portable package")
    parser.add_argument("--input-dir", type=Path, help="Accepted input directory; defaults to packaged stage26/data/accepted")
    parser.add_argument("--output", type=Path, default=Path(__file__).resolve().parents[2] / "web/public/lab05/stage26")
    args = parser.parse_args()
    input_dir = args.input_dir
    if input_dir is None and args.project_root is None:
        input_dir = Path(__file__).resolve().parent / "stage26/data/accepted"
    export((args.project_root or Path.cwd()).resolve(), args.output.resolve(), input_dir.resolve() if input_dir is not None else None)
