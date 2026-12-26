# 豪萨语 RAG：跨语言检索与答案约束

人工智能选修课项目源码与操作演示，题目为《面向豪萨语问答的跨语言检索增强与答案约束研究》。当前提交重点是实验五，包括 Python 后端、React/TypeScript 前端、固定预测数据、离线评估、阶段二十六拒答诊断，以及 **58 秒项目操作视频**。

[58 秒操作视频](deliverables/hausa-rag-demo-58s.mp4) · [中文字幕](deliverables/hausa-rag-demo-58s.srt) · [视频核验](deliverables/video-validation.json) · [阶段二十六离线复算](源码/experiments/lab05/stage26/README.md) · [来源与贡献边界](NOTICE.md)

## 启动现有网页

需要 Python 3.11 或以上。仓库已包含构建后的网页，运行和浏览无需 Node.js、GPU、模型密钥或大模型权重。

在仓库根目录执行：

~~~powershell
python -m venv .venv
.venv/Scripts/python.exe -m pip install -r 源码/requirements-web.txt
.venv/Scripts/python.exe -B -X utf8 源码/main.py web --port 8765
~~~

Windows PowerShell 使用上面的命令；Linux/macOS 将 .venv/Scripts/python.exe 换为 .venv/bin/python。

服务启动后打开：

- 四方法对比：http://127.0.0.1:8765/#/labs/lab05/comparison
- 逐题案例：http://127.0.0.1:8765/#/labs/lab05/cases
- 新增关系与拒答诊断：http://127.0.0.1:8765/#/labs/lab05/improvements

网页提供 Train/Dev/Test 切换、累计评估曲线、四方法逐题答案与来源、阶段二十六冻结/代理复核口径切换、三类关系筛选、五个回退案例和原始文件下载。浏览器操作回放已保存的实验结果。当前网页不提供在线大模型生成。

## 结果范围

四方法在同一 Test299 上的结果：

| 方法 | EM 命中 | EM | Token F1 |
| --- | ---: | ---: | ---: |
| A 原生 LLM | 36/299 | 12.04% | 0.1511 |
| B 豪萨语单语 RAG | 89/299 | 29.77% | 0.3920 |
| C 翻译＋英文检索 RAG | 117/299 | 39.13% | 0.4855 |
| C＋短答整理／名称保护 | 125/299 | 41.81% | 0.5064 |

Train 有 179 条输入、178 条标签；Dev 为 196 题；Test 为 299 题、279 个来源组。C＋在 Test 中额外使用 204 次唯一短答调用。答案匹配指标的改善不等于事实性或幻觉率的改善。

阶段二十六是独立列示的开发诊断：30 对合成题、60 个上下文、120 次已完成生成，评价英文中间答案。代理复核口径下，事后“保留明确拒答”候选将冻结回退的错答数由 29 降为 26、回退次数由 5 降为 2，历史 34 条输出不变。探索性全量校验在本批达到 29/30 对通过，但历史测试误拒 6 条有据答案，因此未全量采用。默认交付参照仍为 C＋。

三条等义短答采用 codex_agent_provisional 复核，尚无独立人工事实标注。H_auto=null；未验证自然未见豪萨语样本的总体事实性提升。原始冻结判定和代理复核结果均保留，未把两种口径混合。

## 离线复现

以下两条默认只使用 Python 标准库，不访问网络，不训练或调用模型。从仓库根目录执行：

~~~powershell
python -B -X utf8 源码/experiments/lab05/复现/reproduce_stage18.py --output-dir 复算结果/stage18
python -B -X utf8 源码/experiments/lab05/stage26/replay.py --output-dir 复算结果/stage26
~~~

第一条重算 2696 条逐题评分、12 行汇总、674 个累计曲线位置与成对差值，并核对已保存的区间。安装 NumPy 后可加 --bootstrap 重新计算来源组 Bootstrap 区间。第二条从保存的原始模型响应重新解析、评分并重放拒答路由，核对 60 条新诊断和历史 34 题。

核对源码包所有已登记文件的字节与 SHA256：

~~~powershell
python -B -X utf8 tools/verify_release.py
~~~

路由边界测试与网页数据导出：

~~~powershell
python -B -X utf8 -m unittest discover -s 源码/experiments/lab05/stage26 -p test_route_policy.py -v
python -B -X utf8 源码/experiments/lab05/export_stage26.py
~~~

导出器默认读取随包的阶段二十六验收数据，更新 web/public/lab05/stage26。导出后如需更新已构建网页，在 源码/web 下执行：

~~~powershell
npm ci
npm run build
~~~

主要文件：

| 内容 | 路径 |
| --- | --- |
| Python 网站与 API | 源码/main.py、源码/backend/ |
| 前端源码与构建 | 源码/web/src/、源码/web/dist/ |
| 四方法算法及历史方案源码 | 源码/experiments/lab05/源代码/ |
| 冻结逐题预测与评分 | 源码/experiments/lab05/数据/ |
| 新诊断展示组件 | 源码/web/src/lab-five/EvidenceDiagnostics.tsx |
| 拒答候选与解析器 | 源码/experiments/lab05/stage26/route_policy.py、stage26_modelscope_muse/evidence_core.py |
| 离线验收记录 | docs/validation/ |
| 文件完整性检查 | tools/verify_release.py、SOURCE_MANIFEST.json |
| 58 秒 DEMO | deliverables/hausa-rag-demo-58s.mp4 |

## 复现边界与来源

公开包支持现有网页、离线结果复算和策略回放。历史训练/生成源码保留原工作区假设，E5/NLLB/Gemma 预训练权重、LoRA 权重和原 GPU 环境未附带；重新训练或生成需要相应模型与原协议，不能把离线复算计作新的 GPU 结果。

共用网站框架及实验一至四来自上游课程项目，作为依赖和来源保留；本次课程报告和视频聚焦豪萨语问答。其他实验的全部模型资产未包含于本轮交付，其原说明作为历史资料保留。旧总清单用于上游历史版本；本次包以根目录 SOURCE_MANIFEST.json 为准。

本次未将他人的组号或身份信息用作提交人署名。上游地址、基线提交及保留说明见 [NOTICE.md](NOTICE.md)。本轮论文正文由独立写作流程维护，不随源码重复上传未填写身份信息的版本。
