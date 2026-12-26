# 本轮验收

2026-12-26 在独立源码目录执行。

- stage18-clean-replay.json：2696 条逐题评分、12 行汇总、674 个累计曲线位置和成对差值核对通过。已保存 Bootstrap 区间完成完整性检查，本轮未重算抽样。
- stage26-clean-replay.json：24 个冻结输入哈希、120 次保存生成、60 条诊断、历史 34 条输出及候选路由重放通过。
- stage26-route-tests.txt：11 项原始拒答边界测试通过。
- clean-web-smoke.json：从本源码包独立启动后端与已构建网页，核对两种评分口径、案例和六个下载文件。
- lab05-browser.json、stage26-browser.json：制作视频前对相同网页源码执行的完整回归和响应式、可访问性检查。
- publication-audit.json：发布文件和 ZIP 内文本的常见凭据模式检查，无命中；无单文件超过 100 MiB。该检查不替代全面安全审计。
- 视频的媒体参数与逐帧抽检记录见 ../../deliverables/video-validation.json。

完整文件清单由根目录 SOURCE_MANIFEST.json 记录，运行 python -B -X utf8 tools/verify_release.py 核对。以上离线检查没有训练、生成或独立人工事实标注。
