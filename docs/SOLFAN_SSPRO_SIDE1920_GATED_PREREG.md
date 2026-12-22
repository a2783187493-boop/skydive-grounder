# PREREG — Solfan-v1 0.8B live HTTP grounder (`:8790`, mode=gated = deployed config) on ScreenSpot-Pro FULL 1,581 with client-side resize (longest side ≤ 1920)

_写于 2026-12-22 10:32 CST，BEFORE running（未运行、未入队；关联 job 脚本 `strelka_probe/job_solfan_sspro_side1920_gated_5070a.sh` 09:54 起草，本文件补锁判据）。Host: lan5070a RTX 5070（先停 UIV :8791 → 起 Solfan SYSTEM 任务 `HoloGsSolfanSys` :8790 → 跑后恢复 `HoloGsUivenusSys` :8791）。前置：`SOLFAN_SSPRO_SIDE1920_VERDICT.md`（同协议 single 40.67%）、`UIV_SSPRO_HTTP_SIDE1920_VERDICT.md`（UIV 46.81%）、`SOLFAN_SSPRO_SIDE1920_PREREG.md`（single 版协议模板）。_

## 0. 目的

- 在**同一 side1920 协议**（与 `gpu5070a__19_solfan_sspro_side1920` 完全相同的 1,581 行数据、resize、PNG b64、1 in-flight、util>85% pause、2 retries、resume-safe、point-in-bbox 判定）上，把 Solfan 的请求模式从 `single` 换成 **`gated`（= 部署配置：server 端 zoom_ratio 0.5、lp_thresh −0.35、PACE winner-stays 仅当 lp2 > lp1 时采纳 zoom 点；最终 `x_norm/y_norm` 判 hit）**。
- 问题：在 side1920（1080p-side）部署口径下，Solfan gated 相对同协议 single（40.67%）提升多少？gated 是否追平/超过 UIV-2B single side1920（46.81%）？gated 的延迟代价？
- **eval only，报告性**：只跑这一个模式；不改 prompt、不调阈值/zoom ratio、不挑子集；不追其它变体。gated 是 `pipeline/src/skydive_pipeline/client.py` 对 Solfan 的**默认部署模式**（`mode = "gated" if backend == "solfan"`），本 run 是它首次在全量 SS-Pro 上按 side1920 口径量化。

## 1. 数据与协议

- 数据/图像/判定：与 `SOLFAN_SSPRO_SIDE1920_PREREG.md` §1 完全相同（`D:\holo\sspro\sspro_full1581_data.json`、`D:\holo\sspro\images\`、`strelka_probe/sspro_full1581_subset.jsonl`）。
- Runner：`strelka_probe/eval_solfan_sspro_side1920_gated_5070a.py`（`--side 1920 --mode gated --abort_after 200 --abort_acc 0.25 --max_util ≤85`）；`POST /ground {image_b64, instruction, mode:"gated"}`；最终点取 `x_norm/y_norm`（0–1000），`parsed` = 存在且两坐标 ≥0；同时记录 `p1_xy/p1_ok`（pass-1 点及其 hit，供 paired gated-vs-single 用）、`zoomed/lp1/lp2/adopted_zoom`。
- 资源开关：v2（10:18 起）：`HoloGsSolfanSys` SYSTEM 任务起 :8790（交互式 `HoloGsSolfan` 会被 window-CLOSE 事件杀，PB orig 10:04/10:13 两次因此失败）；脚本结束前**无论成败** `schtasks /end /tn HoloGsSolfanSys` + `schtasks /run /tn HoloGsUivenusSys` 恢复 :8791 并等 health ok。

## 2. 预注册指标（冻结，跑后不增删）

1. 主：overall hit（n=1,581）acc_pct + Wilson 95% CI；by ui_type（icon/text）、by platform、by group、by application。
2. 有效性（技术门，同 single 版）：smoke（前 8 条）mean_ms ≤ 20,000 ∧ err=0 ∧ technical_unparse=0；全量 err ≤1%（≤15）∧ technical_unparse ≤2%（≤31）∧ n=1,581 完整；否则 **TECHNICAL STOP / INVALID RUN**（report-only 数字照报，不追变体）。
   - `technical_unparse` = parsed=false 且 raw 不含 `[-1`；`model_abstain`（raw 含 `[-1`）= 描述性单列。
3. 提前止损：前 200 条 acc < 25% → rc=4 abort。time-box 120 min（wrapper poll 240×30s）；endpoint down >5min → abort。
4. 参考点（**同协议可比**）：Solfan single side1920 **40.67%**（`strelka_probe/solfan_sspro_side1920_summary.json`，n=1,581）；UIV-2B single side1920 **46.81%**（`sspro_full1581_side1920_uiv_http.jsonl`）。跨协议仅作量级参照（不可横比）：Solfan 5090 vLLM native 4K single 53.45% / gated 61.23%（+7.8pp）；Solfan 250-subset native single 54.8% / gated 62.0%（+7.2pp）。
5. 判读档（report-only，无 pass/fail bar）：`SUCCESS-ish` ≥ 50% / `LOW` 35–50% / `FAIL` < 35%。
6. **Paired gated − single（同 j 1,581 题，single = `sspro_full1581_side1920_solfan_http.jsonl`）**：Δ（pp）、McNemar 精确 p、bootstrap 95% CI（overall + ui_type + platform）；同时报 pass-1-only 准确率与 rescued/broken、zoomed 比例、adopted 比例、延迟 mean/p50/p95。
7. **Paired gated − UIV single**（同 j；report-only）。
8. 增益判读（描述性，不进部署决策门槛）：若 paired Δ 的 bootstrap 95% CI 下界 > 0 且 |Δ| 与 native 参照（+7.2~7.8pp）同量级 → 记为「gated 在 side1920 有效」；CI 含 0 → 「side1920 下 gated 无显著增益」；另行报告每千题 pass-2 调用数 = zoomed_frac × 1000。

## 3. Caveats（必须写进报告/判词）

- side1920（longest side ≤1920）≠ native-4K ≠ leaderboard single 57.75 —— 跨协议不可横比；本 run 与 Solfan single side1920 是同协议单变量对照（仅 mode 变）。
- gated 的 zoom 判定在 server 端（crop 中心 = pass-1 点，crop 边框可能落在图外被 clip，见 `grounder_server_solfan.py crop_box`）；PACE winner-stays：仅 `lp2 > lp1` 采纳 zoom 点。
- Solfan 用 holo system prompt + `{"x","y"}` JSON（0–1000）；UIV 用 native prompt + `[x,y]`；同图同任务同判定。
- 运行期间 5070a 独占（UIV 已停）；恢复 UIV 后两 grounder 可能共存（记录不保证）。
- 若有 early abort / smoke fail → 标 partial / invalid，不续跑追数。

## 4. 工件

- Mac：`strelka_probe/{SOLFAN_SSPRO_SIDE1920_GATED_PREREG.md, eval_solfan_sspro_side1920_gated_5070a.py, run_solfan_sspro_side1920_gated.bat, job_solfan_sspro_side1920_gated_5070a.sh, analyze_solfan_sspro_side1920_gated.py}` → 输出 `strelka_probe/solfan_sspro_side1920_gated_{summary.json, summary_report.md}` → 判词 `strelka_probe/SOLFAN_SSPRO_SIDE1920_GATED_VERDICT.md`。
- 5070a：`D:\holo\solfan_sspro_side1920_gated_smoke.{log,json,jsonl}`、`D:\holo\sspro_full1581_side1920_solfan_gated_http.{jsonl,json}`、`D:\holo\sspro_full_side1920_solfan_gated_http.log`、`D:\holo\solfan_sspro_side1920_gated_exit.txt`；日志 `local_scout/jobq/logs/gpu5070a__*_solfan_sspro_side1920_gated.log`。
