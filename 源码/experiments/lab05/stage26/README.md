# 阶段二十六：可移植离线复算

本目录随课程源码提供 30 对合成诊断题、120 条已保存的生成记录、60 条本地抽取结果和历史 34 题回放输入。使用 Python 标准库即可复算，无需 GPU、模型权重、密钥或联网。

从仓库根目录运行：

~~~powershell
python -B -X utf8 源码/experiments/lab05/stage26/replay.py --output-dir 复算结果/stage26
python -B -X utf8 -m unittest discover -s 源码/experiments/lab05/stage26 -p test_route_policy.py -v
~~~

复算逐项核对 24 份源文件的 SHA256、原冻结四分支判定、三个关系类别和合计、三条等义代理复核、五个分支逐题输出、策略变化及历史 34 题输出。输出 verification.json、reviewed_summary.json 和 execution_summary.json。replay.py 是公开包入口；score.py 保留原文件，其原始命令行仍依赖完整云端冻结目录，不作为公开包启动命令。

策略从严格解析器判定为无效、原输出明确拒答且答案为空、引用确为可见原文、生成和证据均未截断的记录中保留拒答。仅调整 route_policy.py 的本地导入目录；决策逻辑与验收版本相同，原件在 reference_source/。评分标签和成对编号不进入路由决策。

代理复核口径下，冻结回退与事后候选的错答数为 29→26，回退次数 5→2，正例支持均为 30/30；历史 34 条输出完全一致。候选没有新增生成。探索性全量校验虽然在本批 29/30 对通过，但历史复核误拒 6 条有据答案，未设为默认策略。

review_status=codex_agent_provisional；三条等义判断不是独立人工标注。样本为合成开发诊断，评价英文中间答案；最终豪萨语事实性、自然未见样本泛化尚未建立，H_auto=null。默认交付参照仍为 C＋。本目录复算已保存记录，不重新执行原 A10 生成或训练，也不重新声称执行过云端环境验收。

输入来源与字节摘要见 input_manifest.json。data/accepted 内保留 2026-12-25 验收结果。历史环境日志及项目相对路径属于当时记录，不表示当前运行环境。
