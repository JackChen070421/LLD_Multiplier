# 技术架构（ARCHITECTURE）

> 目标：一份数据、一套计算内核、三个外壳（本地网页 → 公网站点 → 鸿蒙应用）。
> 状态：v0.1（2026-12-07），阶段 1 开工前可改。

---

## 1. 四条原则

1. **单核多端**：算法只写一遍，放在 `src/core/`，纯函数、无 DOM、无网络、无依赖。
2. **数据与代码分离**：曲线是数据（`data/v0.x/model.json`），不是散落在代码里的常量；改数据不改代码。
3. **可复现**：任何数字都能从源数据 + 一条命令重算出来；产物内嵌版本号与日期。
4. **零后端优先**：阶段 1、2 都是静态文件，不需要服务器、数据库、账号，天然没有患者数据落地。

---

## 2. 目标目录（阶段 1 落地后）

```
LLD_Multiplier/
├── src/
│   ├── core/                  # 计算内核（ESM，可被 Web / ArkTS / Node 复用）
│   │   ├── model.js           # 载入并校验 model.json，冻结为不可变对象
│   │   ├── interp.js          # PCHIP（保形单调三次插值）
│   │   └── predict.js         # 预测主入口
│   └── web/                   # 本地网页预测器
│       ├── index.html
│       ├── app.js
│       └── style.css
├── data/
│   ├── reference/             # 外部参照数据转录（只读，不随版本号变）
│   ├── v0.1/  v0.2/           # 历史交付物归档（xlsx；日龄 CSV 不入库）
│   ├── v0.4/model.json        # 前端唯一数据源
│   ├── v0.4/detail.csv        # 逐日龄明细（给人看，不进前端）
│   └── v0.4/SOURCES.md        # 本版来源、假设、裁决
├── tools/
│   ├── build_model.py         # 源数据 → model.json（含 §DATA_SPEC 校验）
│   ├── bundle.py              # model.json + src/web → dist/index.html（自包含单文件）
│   └── eval/                  # 准确性评估脚本（留出验证、敏感性）
├── tests/
│   ├── core.test.js           # 不变量 + 黄金样例
│   └── fixtures/              # 输入输出快照
├── dist/                      # 构建产物（git 忽略，发布时用）
├── doc/                       # ROADMAP / ARCHITECTURE / DATA_SPEC / reviews
└── Knowledge/
```

**为什么要 `bundle.py` 内联数据**：`file://` 下浏览器禁止 `fetch` 本地 JSON。
内联成单文件后，双击即可用、可直接丢到任意静态托管、也能被鸿蒙 Web 组件直接加载。

---

## 3. 数据流

```
论文/参照数据（人工转录，带出处）
        │  tools/build_model.py   ← 校验、插值、加数据等级
        ▼
data/v0.4/model.json  ────────────►  src/core（查表 + 插值 + 预测）
        │                                   │
        │  tools/bundle.py                  ▼
        ▼                          src/web 页面（输入 / 结果 / 声明）
dist/index.html  ──────────────►  阶段 2 静态托管  ──►  阶段 3 Web 组件
```

---

## 4. 计算内核契约

```js
import { createModel, predict } from './core/index.js';

const model = createModel(modelJson);           // 校验失败抛 ModelError

const r = predict(model, {
  sex: 'male',            // 'male' | 'female'
  ageYears: 9.5,          // 0–18
  currentLengthCm: 62.0,  // 可选；不给则只返回乘数与参考长度
  segment: 'total'        // 'total' | 'femur' | 'tibia'；分骨需与数据一致
});

// => {
//   input: { sex, ageYears, segment },
//   multiplier: 1.3064,
//   grade: 'B',                       // A | B | C
//   matureLengthCm: 79.8,
//   predictedAdultLengthCm: 81.0,     // currentLengthCm × multiplier
//   remainingGrowthCm: 19.0,
//   velocityCmPerYear: 3.74,
//   warnings: ['年龄位于 8 岁拼接区，速度仅供参考']
// }
```

| 约定 | 规则 |
|---|---|
| 取值范围 | `0 ≤ ageYears ≤ 18`；`0 < currentLengthCm ≤ 120`；越界抛 `OUT_OF_RANGE` |
| 单位 | 长度 cm、速度 cm/年、年龄 岁；内核**不做**单位换算 |
| 精度 | 内部 float64 全精度，只在展示层舍入（见 DATA_SPEC §5） |
| 纯函数 | 不读时钟、不写存储、不发请求；同一输入必须同一输出 |
| 版本 | 返回值带 `modelVersion`，便于线上排障 |
| 错误 | `ModelError { code, message, detail }`，UI 只展示 message |

---

## 5. 跨端策略

| 阶段 | 外壳 | 复用方式 |
|---|---|---|
| 1 本地网页 | 浏览器（双击 HTML 或本地静态服务） | 直接引用 `src/core` |
| 2 公网站点 | 同一份 `dist/` + 域名 + HTTPS | 零改动 |
| 3 鸿蒙应用 | ArkTS 页面 + `Web` 组件加载 `dist/index.html` | **默认方案**：一套 UI 保两端一致 |
| 3' 原生体验备选 | ArkTS 重写 `core`（约 300–500 行） | 用 `tests/fixtures` 逐例对拍，误差必须为 0 |

**决策点（待定，见 ROADMAP §6）**：Web 组件方案省事但受 WebView 限制；原生方案体验好但有两套实现。
先做 Web 组件，等阶段 3 再按性能与审查要求决定。

---

## 6. 部署与运行（阶段 2）

- 纯静态：`dist/index.html` 一个文件即可上线（GitHub Pages / 阿里云 OSS / Nginx 均可）。
- HTTPS 必须；不设 Cookie、不接第三方统计脚本（或用自托管匿名计数）。
- 中国大陆域名需备案；不想备案就用境外托管并在页脚说明。
- **不采集任何患者输入**：所有计算在浏览器本地完成，输入不出设备。

---

## 7. 测试与质量

| 层 | 内容 | 门槛 |
|---|---|---|
| 数据校验 | `build_model.py` 内 7 条校验（DATA_SPEC §6） | 不过不产出 |
| 内核单测 | 单调性、过点、边界、非法输入、NaN | 全绿 |
| 黄金样例 | 10 组「输入 → 输出」快照，改动后必须显式更新 | 差异需人工确认 |
| 回归对拍 | 新版本 vs v0.2 产物，同输入差值列表 | 差值 > 0.5 mm 必须解释 |
| 页面冒烟 | 三种性别/年龄段的端到端检查 | 手动 |

---

## 8. 迁移清单（研究区 → 仓库）

| 现在 | 去处 | 状态 |
|---|---|---|
| `中国儿童0至8岁下肢长真实参照数据.xlsx` | `data/reference/` | ✅ 已归档 |
| `analysis/中国正常儿童下肢生长乘数系数表_v0.1.xlsx` | `data/v0.1/` | ✅ 已归档 |
| `优化版/中国化疗儿童生长潜能_平滑优化版.xlsx` | `data/v0.2/` | ✅ 已归档 |
| `优化版/..._平滑优化日龄.csv`（4.36 MB） | `data/v0.2/` 本地保留 | ✅ 已放好，**git 忽略**，由脚本再生成 |
| `analysis/build_curves.py` | `tools/legacy/build_v01.py` | ⬜ 待迁：绝对路径改相对，`paley_clean.json` 改为仓库内数据文件 |
| `analysis/make_excel.py` | `tools/legacy/make_v01_xlsx.py` | ⬜ 待迁：同上；图输出到 `dist/figures/` |
| `analysis/normal_china_coefficients.csv/json` | `data/v0.1/` | ⬜ 待迁：作为历史版本留存 |
| `优化版_分析/评估报告_*.docx/pdf` | `doc/reviews/` | ⬜ 待迁：保留，作为方法学证据 |
| `_work/metrics2.py` | `tools/eval/metrics.py` | ⬜ 待迁：去掉硬编码路径，参数化 |

迁移时保持**源数据可追溯**：每个脚本头部注明输入文件的来源与版本。
