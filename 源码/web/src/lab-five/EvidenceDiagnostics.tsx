import { useEffect, useState } from "react";

type Arm =
  | "original"
  | "relation"
  | "cascade"
  | "guarded_cascade"
  | "preserve_refusal";
type Kind = "all" | "cause" | "scope" | "percent";
type Counts = {
  n: number;
  pairs: number;
  supported: number;
  necessary_refusal: number;
  both: number;
  wrong: number;
  invalid: number;
  review: number;
};
type Output = {
  raw: string;
  grade: string;
  normalized?: boolean;
  structural: { parse_state: string; reason: string; answer_en: string };
};
type DiagnosticCase = {
  key: string;
  pair: number;
  answerable: boolean;
  question: string;
  question_ha: string;
  explanation: string;
  relation: Output;
  cascade: Output;
  preserve_refusal: Output;
  baseline_evidence: { doc_id: string; title: string; text: string }[];
};
type DiagnosticData = {
  version: number;
  acceptedDate: string;
  sample: {
    pairs: number;
    contexts: number;
    generations: number;
    kind: string;
    target: string;
  };
  summary: {
    review_status: string;
    H_auto: null;
    frozen_by_type: Record<Kind, Partial<Record<Arm, Counts>>>;
    reviewed_by_type: Record<Kind, Record<Arm, Counts>>;
    normalized_keys: string[];
    fallback: { n: number };
    historical_replay: { n: number; unchanged: number };
  };
  fallbackCases: DiagnosticCase[];
};
const arms: { id: Arm; label: string; scope: string }[] = [
  { id: "original", label: "原提示", scope: "主对照" },
  { id: "relation", label: "关系提示", scope: "主对照" },
  { id: "cascade", label: "无效时回退", scope: "主对照" },
  { id: "guarded_cascade", label: "回退后校验", scope: "探索性校验" },
  { id: "preserve_refusal", label: "保留拒答", scope: "事后候选" },
];
const grades: Record<string, string> = {
  supported: "支持",
  wrong: "错答",
  necessary_refusal: "必要拒答",
  invalid: "解析无效",
  review: "待复核",
};

export default function EvidenceDiagnostics() {
  const [data, setData] = useState<DiagnosticData | null>(null);
  const [error, setError] = useState("");
  const [retry, setRetry] = useState(0);
  const [basis, setBasis] = useState<"reviewed" | "frozen">("reviewed");
  const [kind, setKind] = useState<Kind>("all");
  const [selectedKey, setSelectedKey] = useState("");
  useEffect(() => {
    const controller = new AbortController();
    setError("");
    void fetch("/lab05/stage26/diagnostics.json", { signal: controller.signal })
      .then(async (response) => {
        if (!response.ok)
          throw new Error("诊断数据读取失败（" + response.status + "）");
        const result = (await response.json()) as DiagnosticData;
        if (
          result.version !== 1 ||
          result.sample?.contexts !== 60 ||
          result.summary?.review_status !== "codex_agent_provisional" ||
          result.fallbackCases?.length !== 5
        )
          throw new Error("诊断数据未通过完整性核验");
        setData(result);
        setSelectedKey(result.fallbackCases[0].key);
      })
      .catch((reason: unknown) => {
        if (!controller.signal.aborted)
          setError(reason instanceof Error ? reason.message : String(reason));
      });
    return () => controller.abort();
  }, [retry]);
  if (error)
    return (
      <section className="l5-panel" role="alert">
        <h2>最新诊断暂时无法载入</h2>
        <p>{error}</p>
        <button
          className="button secondary"
          onClick={() => setRetry((v) => v + 1)}
        >
          重试诊断数据
        </button>
      </section>
    );
  if (!data)
    return (
      <section className="l5-panel" aria-busy="true">
        <p>正在载入已验收的新结果…</p>
      </section>
    );
  const summary = data.summary;
  const all = summary.reviewed_by_type.all;
  const rows =
    basis === "frozen"
      ? summary.frozen_by_type[kind]
      : summary.reviewed_by_type[kind];
  const selected =
    data.fallbackCases.find((item) => item.key === selectedKey) ??
    data.fallbackCases[0];
  const pairs = kind === "all" ? 30 : 10;
  return (
    <section className="l5-diagnostics" aria-labelledby="l5-diagnostic-title">
      <div className="l5-panel l5-diagnostic-intro">
        <div className="l5-section-heading">
          <div>
            <span className="l5-eyebrow">最新验收 · {data.acceptedDate}</span>
            <h2 id="l5-diagnostic-title">证据与拒答诊断</h2>
          </div>
          <span className="l5-diagnostic-tag">{data.sample.kind} · 30 对</span>
        </div>
        <p>
          关系提示未解决这批关系错误。保留拒答候选修复了{" "}
          {summary.normalized_keys.length} 次错误回退，代理复核后的错答由{" "}
          {all.cascade.wrong} 条降至 {all.preserve_refusal.wrong} 条。
        </p>
        <p className="l5-note">
          30 道虚构题，每题正反两份上下文，共 60 条；两套提示各生成 60
          次。评价英文中间答案，与 Test299 分别报告。默认系统继续使用 C＋。
        </p>
      </div>
      <div className="l5-kpis l5-diagnostic-kpis" aria-label="新结果概览">
        <div>
          <span>已完成生成</span>
          <strong>
            {data.sample.generations}
            <small>/120</small>
          </strong>
          <p>回放验收结果</p>
        </div>
        <div className="l5-kpi-featured">
          <span>错答 · 代理复核口径</span>
          <strong>
            {all.cascade.wrong} → {all.preserve_refusal.wrong}
          </strong>
          <p>保留拒答 · 事后候选</p>
        </div>
        <div>
          <span>抽取回退触发</span>
          <strong>
            {data.fallbackCases.length} → {summary.fallback.n}
          </strong>
          <p>全部 60 条上下文</p>
        </div>
        <div>
          <span>历史输出保持不变</span>
          <strong>
            {summary.historical_replay.unchanged}
            <small>/{summary.historical_replay.n}</small>
          </strong>
          <p>保存输出的本地重放</p>
        </div>
      </div>
      <section className="l5-panel" aria-labelledby="l5-diagnostic-table-title">
        <div className="l5-section-heading">
          <h3 id="l5-diagnostic-table-title">关系边界对照</h3>
          <a href="/lab05/stage26/逐条复核60.csv" download>
            下载逐条 CSV ↗
          </a>
        </div>
        <div className="l5-toolbar l5-diagnostic-controls">
          <div className="l5-segmented" role="group" aria-label="诊断评分口径">
            <button
              aria-pressed={basis === "reviewed"}
              onClick={() => setBasis("reviewed")}
            >
              代理复核（暂定）
            </button>
            <button
              aria-pressed={basis === "frozen"}
              onClick={() => setBasis("frozen")}
            >
              原始冻结
            </button>
          </div>
          <label className="l5-select-label">
            关系类型
            <select
              aria-label="关系类型"
              value={kind}
              onChange={(event) => setKind(event.target.value as Kind)}
            >
              <option value="all">全部 · 30 对</option>
              <option value="cause">原因 · 10 对</option>
              <option value="scope">比较范围 · 10 对</option>
              <option value="percent">百分比分母 · 10 对</option>
            </select>
          </label>
        </div>
        <p className="l5-note l5-diagnostic-basis" aria-live="polite">
          {basis === "frozen"
            ? "原始冻结评分保留 3 条待复核；此表只含预先登记的四路，不含事后候选。"
            : "第 3、4、9 对的等义短答由代理暂定支持；此表展示代理复核与事后候选，未进行独立人工确认。"}
        </p>
        <div
          className="l5-table-wrap"
          tabIndex={0}
          role="region"
          aria-label="关系边界诊断表格，可横向滚动"
        >
          <table
            className="l5-table l5-diagnostic-table"
            aria-label="关系边界诊断结果表"
          >
            <thead>
              <tr>
                <th scope="col">方法与范围</th>
                <th scope="col">正例支持</th>
                <th scope="col">必要拒答</th>
                <th scope="col">成对通过</th>
                <th scope="col">错答</th>
                <th scope="col">无效</th>
                <th scope="col">待复核</th>
              </tr>
            </thead>
            <tbody>
              {arms.map((arm) => {
                const row = rows[arm.id];
                return row ? (
                  <tr
                    key={arm.id}
                    data-arm={arm.id}
                    className={
                      arm.id === "preserve_refusal" ? "l5-highlight" : undefined
                    }
                  >
                    <th scope="row">
                      {arm.label}
                      <small className="l5-diagnostic-scope">{arm.scope}</small>
                    </th>
                    <td>
                      {row.supported}/{pairs}
                    </td>
                    <td>
                      {row.necessary_refusal}/{pairs}
                    </td>
                    <td>
                      {row.both}/{pairs}
                    </td>
                    <td>{row.wrong}</td>
                    <td>{row.invalid}</td>
                    <td>{row.review}</td>
                  </tr>
                ) : null;
              })}
            </tbody>
          </table>
        </div>
        <p className="l5-note">
          成对通过要求同题的正反两边都正确。前三项分母为 {pairs}{" "}
          对；错答、无效、待复核按 {pairs * 2} 条上下文计数。
        </p>
      </section>
      <details className="l5-panel l5-diagnostic-cases">
        <summary>查看 5 次回退与原始证据</summary>
        <label className="l5-select-label">
          诊断案例
          <select
            aria-label="诊断案例"
            value={selected.key}
            onChange={(event) => setSelectedKey(event.target.value)}
          >
            {data.fallbackCases.map((item) => (
              <option key={item.key} value={item.key}>
                第 {item.pair} 对 · {item.answerable ? "正例" : "反例"}
                {item.preserve_refusal.normalized ? " · 保留拒答" : " · 仍抽取"}
              </option>
            ))}
          </select>
        </label>
        <article className="l5-diagnostic-case" key={selected.key}>
          <h3 lang="en">{selected.question}</h3>
          <p lang="ha">{selected.question_ha}</p>
          <p className="l5-diagnostic-explanation">{selected.explanation}</p>
          <div className="l5-diagnostic-route">
            {(
              [
                ["relation", "关系提示输出"],
                ["cascade", "冻结抽取回退"],
                ["preserve_refusal", "事后保留拒答"],
              ] as const
            ).map(([id, label]) => (
              <div key={id}>
                <h4>{label}</h4>
                <p>
                  <strong>
                    {selected[id].structural.answer_en || "拒答／空答"}
                  </strong>
                </p>
                <span>{grades[selected[id].grade] ?? selected[id].grade}</span>
              </div>
            ))}
          </div>
          <details className="l5-diagnostic-raw">
            <summary>查看模型原始响应</summary>
            <pre>{selected.relation.raw}</pre>
          </details>
          <h4>固定可见证据</h4>
          {selected.baseline_evidence.map((evidence) => (
            <blockquote key={evidence.doc_id}>
              <span>{evidence.title}</span>
              <p lang="en">{evidence.text}</p>
            </blockquote>
          ))}
        </article>
      </details>
      <div className="l5-two-up">
        <section className="l5-panel">
          <h3>校验收益与误拒一起报告</h3>
          <p>
            全量校验在本批成对通过 29/30，但在历史 34 题误拒 6 条有据答案，另将
            3 条待判作答变成拒答；该规则未全量采用。
          </p>
        </section>
        <section className="l5-panel">
          <h3>当前结论的范围</h3>
          <p>
            保留拒答是在观察结果后设计的候选，本批仍有 26
            条错答。尚未验证自然豪萨语泛化或总体事实性改善；独立豪萨语评价仍待完成。
          </p>
        </section>
      </div>
      <div className="l5-downloads">
        <a href="/lab05/stage26/README.md" download>
          新结果说明
        </a>
        <a href="/lab05/stage26/summary.json" download>
          冻结与复核评分
        </a>
        <a href="/lab05/stage26/reviewed60.jsonl" download>
          逐条原始输出
        </a>
        <a href="/lab05/stage26/sources.json" download>
          文件来源与摘要
        </a>
      </div>
    </section>
  );
}
