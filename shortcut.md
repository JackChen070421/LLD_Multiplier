# 速查（shortcut）

> 一页纸：路径、命令、关键数字、常见坑。表格里的数字都注明版本，引用前先核对。

## 路径

| 想找 | 位置 |
|---|---|
| 项目门面 / AI 手册 | `README.md` / `AGENT.md` |
| 规划 / 架构 / 数据规格 | `doc/ROADMAP.md` / `doc/ARCHITECTURE.md` / `doc/DATA_SPEC.md` |
| **网页 demo** | `src/web/index.html`（双击即开，不用服务器） |
| 计算内核 | `src/core/lld-core.js`（`LLD.createModel` / `predict` / `compareSides`） |
| 前端模型（生成物） | `data/v0.2/model.json`、`model.js` |
| 最新研究代码（v0.3） | `build_global_growth.py` |
| 当前最新数据表（v0.2） | `data/v0.2/中国化疗儿童生长潜能_平滑优化版.xlsx` |
| 0–8 岁参照数据（P3–P97 / ±3SD） | `data/reference/中国儿童0至8岁下肢长真实参照数据.xlsx` |
| v0.1 表 | `data/v0.1/中国正常儿童下肢生长乘数系数表_v0.1.xlsx` |
| 技术评估报告 | 工作区 `优化版_分析/评估报告_平滑优化版.docx` |
| 论文 / PPT / Excel 计算器 | `Knowledge/` |

## 命令

```powershell
# --- 打开 demo（也可以直接双击 src\web\index.html）
start src\web\index.html

# --- 改数据后重建模型（校验不过会报错且不写文件）
& C:\Users\Lenovo\anaconda3\python.exe tools\build_model.py

# --- 内核测试
node --test tests/core.test.js

# --- v0.3 全局平滑（当前因缺 artifact_tool 跑不通，见 AGENT.md §6）
& C:\Users\Lenovo\anaconda3\python.exe build_global_growth.py

# --- 仓库
git -C D:\LLD_project\LLD_Multiplier status
git -C D:\LLD_project\LLD_Multiplier log --oneline -5
```

本机可用解释器：`C:\Users\Lenovo\anaconda3\python.exe`（有 numpy/scipy/matplotlib/openpyxl/pandas，无 `artifact_tool`）。

## 关键数字

| 项 | 值 | 出处 |
|---|---|---|
| Li 化疗乘数节点 | 21 个（8–18 岁，每 0.5 岁）× 股骨/胫骨/均值 | Li 2016 Table 2 |
| 正常下肢长节点 | 12 个（0, .25, .5, .75, 1, 2…8 岁）× P3–P97 / ±3SD | 张亚钦 2021 表 3、表 4 |
| 化疗组成熟骨长 | 男 42.3 / 36.9 cm；女 39.3 / 33.6 cm | Li 2016 Table 1 |
| 正常成年下肢长 | 79.8 / 73.2 cm（男 17 岁 / 女 14 岁 P50）；79.45 / 73.61（v0.1 自算） | 张亚钦 2021 / DATA_SPEC §8 |
| M(0) | 正常：男 4.67（v0.1）/ 4.75（v0.2），女 4.41 / 4.44；化疗：男 ≈ 4.94、女 ≈ 4.67（v0.2 均值） | v0.1 / v0.2 |
| M(8) | 正常 男 1.323 / 女 1.234（v0.1）；化疗 男 1.394 / 女 1.311 | v0.1 / Li 2016 |
| 化疗系数 c | 男 1.047–1.054；女 1.057–1.063（随口径变） | v0.1 / v0.2 |
| 成年差（化疗−正常） | −0.6 cm（男）/ −0.3 cm（女） | 来自基准差，非实测 |
| 日龄明细 | 6,575 行/性别 × 22 列，4.36 MB | v0.2 CSV |

## 一句话结论（引用时务必带版本与等级）

- 8 岁接缝的**速度**已连续（v0.2 局部三次修正；v0.3 改为全局平滑，加速度也连续）→ 等级 **B**
- 6–8 岁速度有下冲：男胫骨 −12.5%、女胫骨 −14.0%（v0.2）
- 8 岁处加速度不连续（v0.2），股骨 +0.37/+0.28、胫骨 −0.65/−1.34 cm/年²
- 股/胫长度比 Q 在 8 岁后先跌 1.7%（男）/1.3%（女）再回升（v0.2）
- 0–8 岁化疗段**全部是外推** → 等级 **C**，不能作为结论
- 「化疗儿童落后 4–5%」与测量口径差同量级 → **未确证**

## 常见坑

1. 看到 `M_化疗(8) > M_正常(8)` 就以为化疗儿童更长——那是**乘数**大，长度仍短；且对已等长的患儿会高估约 3 cm。
2. 用 3 位小数的 `M` 反算长度再差分求速度 → 锯齿全是舍入噪声。
3. 把 v0.1 的 79.45 和 v0.2 的 79.8 混用 → `c` 直接差 0.4%。
4. `_work/` 里的指标文本是历史快照，不同批次口径可能不一致，用前先看脚本。
5. Windows 下 CSV 用 `utf-8-sig` 写，否则 Excel 中文乱码。
6. `data/reference/*.xlsx` 的「派生乘数」列是公式且无缓存值，`data_only=True` 读出来是空——先重算或改数值。
7. 参照数据只覆盖 0–8 岁、只有 12 个节点，别拿它当 8–18 岁或逐月数据用。
