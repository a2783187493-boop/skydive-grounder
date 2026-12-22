# VERDICT — Solfan-v1 0.8B live HTTP grounder (`:8790`, **mode=gated**, side≤1920) on ScreenSpot-Pro FULL 1,581 — paired vs single & UI-Venus

_2026-12-22 12:08 CST · host lan5070a RTX 5070 · prereg `strelka_probe/SOLFAN_SSPRO_SIDE1920_GATED_PREREG.md` (10:32, before run) · job `gpu5070a__23_solfan_sspro_side1920_gated` (10:55–12:06, JOB_OK, elapsed 4,188.9 s) · data `strelka_probe/solfan_sspro_side1920_gated_summary.json` + `D:\holo\sspro_full1581_side1920_solfan_gated_http.jsonl`._

## 0. 判词（按 prereg §2 技术门，锁死）

**标签：`VALID RUN`；按 prereg §2.5 描述性判读档 = `SUCCESS-ish`（≥50%）。** 主读数：**overall hit = 819/1581 = 51.80%**（Wilson 95% CI **49.34–54.26%**），`err=0`、`technical_unparse=0`、`model_abstain=0`、n=1581 完整。

| 预注册门 | 门槛 | 观测 | 过/否 |
|---|---|---:|---|
| 完整 | n=1581 | 1581 / 1581 | ✅ |
| err | ≤1%（≤15） | **0** | ✅ |
| technical_unparse | ≤2%（≤31） | **0** | ✅ |
| model_abstain | 单列（非失效门） | 0 | — |
| smoke（前 8 条） | mean_ms ≤ 20s ∧ err=0 ∧ tech_unparse=0 | 3/8 hit（37.5%），mean 2,292.5 ms，err 0，tech 0 | ✅（accuracy 非门） |
| stop-loss（前 200 条 acc < 25%） | 未触发 | 未触发 | ✅ |
| time-box 120 min | — | 4,188.9 s（69.8 min，0.38/s；paused 0，maxutil 55） | ✅ |

- 延迟：mean **2357.8 ms** / p50 2701 / p95 3073 / max 5538（比 single side mean 1,202.7ms 慢，gated 2-pass/zoom 代价）。
- 运行方式：停 UIV :8791 → 起 Solfan SYSTEM 任务 `HoloGsSolfanSys` :8790 → 跑完恢复 `HoloGsUivenusSys` :8791（UIV health ok，12:06:34）；未影响其它 lane。

## 1. 主结果（n=1,581）

| slice | n | acc | Wilson 95% |
|---|---:|---:|---|
| **overall** | 1581 | **51.8%** | 49.34–54.26% |
| text | 977 | 64.38% | 61.33–67.32% |
| icon | 604 | 31.46% | 27.88–35.27% |
| windows | 927 | 46.93% | 43.73–50.14% |
| macos | 604 | 59.11% | 55.14–62.96% |
| linux | 50 | 54.0% | 40.4–67.03% |
| Creative | 341 | 46.92% | 41.69–52.22% |
| Dev | 299 | 49.16% | 43.54–54.81% |
| CAD | 261 | 36.78% | 31.16–42.78% |
| Scientific | 254 | 57.87% | 51.73–63.78% |
| Office | 230 | 73.91% | 67.88–79.16% |
| OS | 196 | 50.51% | 43.57–57.43% |

**Gated 机制拆解**：zoomed 1,056/1,581（66.8%）；adopted zoom 811（51.3%）；pass-1-only 命中 643（**40.67%** = 与同协议 single 完全一致，确认单变量 mode 对照）；gated 相对 pass-1 **rescued +196 / broken −20，净 +11.13pp**；每千题 pass-2 调用 667.9。

## 2. Paired gated − single（同 j 1,581 题；同协议单变量）

| slice | n | gated | single | Δ (pp) | b / c | bootstrap 95% CI | McNemar p |
|---|---:|---:|---:|---:|---|---|---:|
| **overall** | 1581 | 51.80% | 40.67% | **+11.13** | 196 / 20 | [+9.42, +12.90] | 0 |
| icon | 604 | 31.46% | 18.87% | **+12.58** | 84 / 8 | [+9.77, +15.56] | 0 |
| text | 977 | 64.38% | 54.15% | **+10.24** | 112 / 12 | [+7.98, +12.38] | 0 |
| linux | 50 | 54.00% | 36.00% | **+18.00** | 12 / 3 | [+4.00, +32.00] | 0.035 |
| macos | 604 | 59.11% | 49.83% | **+9.27** | 62 / 6 | [+6.62, +11.92] | 0 |
| windows | 927 | 46.93% | 34.95% | **+11.97** | 122 / 11 | [+9.71, +14.35] | 0 |

- 读法：**gated 在 side1920 同协议下显著优于 single：+11.13pp（CI [9.42, 12.90], b/c=196/20, p≈0）**；icon +12.58pp、text +10.24pp 均 CI>0；三个平台均 CI>0。增益来自 server-side zoom/pass2 机制（adopted 51.3%）。

## 3. Paired gated − UIV-2B single side1920（同 j 1,581；report-only）

| slice | n | gated | UIV | Δ (pp) | b / c | bootstrap 95% CI | McNemar p |
|---|---:|---:|---:|---:|---|---|---:|
| **overall** | 1581 | 51.80% | 46.81% | **+5.00** | 224 / 145 | [+2.78, +7.46] | 4.6e-05 |
| icon | 604 | 31.46% | 29.47% | **+1.99** | 75 / 63 | [-1.82, +5.79] | 0.35 |
| text | 977 | 64.38% | 57.52% | **+6.86** | 149 / 82 | [+3.99, +10.03] | 1.2e-05 |
| linux | 50 | 54.00% | 46.00% | **+8.00** | 12 / 8 | [-8.00, +26.00] | 0.5 |
| macos | 604 | 59.11% | 56.95% | **+2.15** | 82 / 69 | [-1.99, +6.13] | 0.33 |
| windows | 927 | 46.93% | 40.24% | **+6.69** | 130 / 68 | [+3.67, +9.60] | 1.2e-05 |

- 读法：**gated Solfan-0.8B 在 SS-Pro full side1920 反超 UIV-2B single：+5.00pp（CI [2.78, 7.46], b/c=224/145, McNemar p=4.6e-5）**；按 UI type：text +6.86pp 显著、icon +1.99pp 不显著；按平台：Windows +6.69pp 显著，macOS +2.15pp、Linux +8.00pp 不显著。

## 4. 跨协议参考（不可直接横比）

- side1920 ≠ native-4K ≠ leaderboard single 57.75：Solfan 5090 vLLM native 4K single 53.45% / gated 61.23%（+7.8pp）；本轮 side1920 gated 51.8% 低于 native gated（跨协议），但高于 side1920 single 40.67%（同协议）。
- UIV side1920 = 46.81%（`strelka_probe/sspro_full1581_side1920_uiv_http_summary.json`）；Solfan side1920 single = 40.67%（`strelka_probe/solfan_sspro_side1920_summary.json`）。

## 5. Caveats

- side1920 是缩图口径，不是 4K/native，也不是官方榜口径；gated-vs-single 才是同协议单变量对照（同数据/同图像/同 prompt/同判定，仅 mode 变）。
- gated 的 zoom 判定在 server 端（crop 中心=pass-1 点，crop 可能越界被 clip）；PACE winner-stays 只在 lp2>lp1 时采纳 zoom 点；pass1_only 与 single 40.67% 逐题相同验证了对照有效性。
- Solfan 用 holo system prompt + `{"x","y"}` JSON（0–1000）；UIV 用 native prompt + `[x,y]`；两者 prompt/输出格式差异是 paired vs UIV 的混杂因素；只对齐 resize/判定。
- 端到端延迟：gated mean 2.36s/条（p95 3.07s），比 single 1.20s 慢约 2×，是否可接受取决于产品时延预算；本 run 只量化精度/延迟，不改部署参数。
- 仍为自测、单机、单次 run；未提交官方 leaderboard、无第三方复现；跨协议不可横比。

## 6. 工件

- Mac：`strelka_probe/SOLFAN_SSPRO_SIDE1920_GATED_PREREG.md`、`eval_solfan_sspro_side1920_gated_5070a.py`、`analyze_solfan_sspro_side1920_gated.py`、`job_solfan_sspro_side1920_gated_5070a.sh`、`solfan_sspro_side1920_gated_summary.json`、本判词。
- 5070a：`D:\holo\sspro_full1581_side1920_solfan_gated_http.jsonl` / `.json`、`D:\holo\solfan_sspro_side1920_gated_exit.txt`。
- 日志：`local_scout/jobq/logs/gpu5070a__23_solfan_sspro_side1920_gated.log`。
