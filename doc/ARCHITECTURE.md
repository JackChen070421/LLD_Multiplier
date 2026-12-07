# 技术架构（ARCHITECTURE）

> 目标：一份数据、一套计算内核、三个外壳（本地网页 → 公网站点 → 鸿蒙应用）。
> 状态：v0.2（2026-12-07）｜ 已落地第一版网页 demo。

---

## 1. 四条原则

1. **单核多端**：算法只写一遍，放在 `src/core/lld-core.js`，纯函数、无 DOM、无网络、无依赖。
2. **数据与代码分离**：曲线是数据（`data/<版本>/model.json`），不是散落在代码里的常量；改数据不改代码。
3. **可复现**：任何数字都能从工作簿 + 一条命令重算出来；产物内嵌版本号与生成日期。
4. **零后端**：阶段 1、2 都是静态文件，不需要服务器、数据库、账号，天然没有患者数据落地。

---

## 2. 当前目录

```
LLD_Multiplier/
├── src/
│   ├── core/lld-core.js       计算内核（经典脚本 + 全局 LLD，见 §3 取舍）
│   └── web/
│       ├── index.html         页面骨架（换数据版本只改这里的一行 script 路径）
│       ├── app.js             交互：读输入 → 调内核 → 渲染
│       └── styles.css         样式（后续美化只动这个文件）
├── data/
│   ├── reference/             外部参照数据（只读）
│   ├── v0.1/  v0.2/           历史交付物
│   └── v0.2/model.json        生成的模型（机器读、测试用）
│       └── model.js           同一份数据的 JS 包装（页面 <script> 加载）
├── tools/
│   └── build_model.py         工作簿 → model.json / model.js，带 7 条校验
├── tests/
│   └── core.test.js           内核测试（node --test）
├── doc/                       ROADMAP / ARCHITECTURE / DATA_SPEC / reviews
├── dist/                      发布产物（阶段 2 用，暂未创建；git 忽略）
└── Knowledge/
```

**阶段 2/3 新增**（尚未创建）：公网部署配置、`apps/harmony/`。

---

## 3. 关键技术取舍

### 3.1 为什么不是 ESM，而是「经典脚本 + 全局 `LLD`」

页面要能**双击打开**（`file://`）。浏览器在 `file://` 下禁止 `fetch` 本地 JSON，也禁止 `type="module"`
的外部脚本（CORS，origin 为 null）。两个选择：

- 要求用户起本地服务器（`python -m http.server`）→ 临床同事不会；
- 用经典脚本 + 全局命名空间 → 双击即用，且 Node 里 `require()` 也能直接跑测试。

选后者。代价是全局变量，收益是零构建、零依赖、离线可用。要改回 ESM，只需把
`lld-core.js` 的导出改成 `export`，页面改成 `type="module"` 并起服务器——约 3 行改动。

### 3.2 为什么同时生成 `model.json` 和 `model.js`

`model.json` 是规范产物（测试、将来的构建脚本、其他语言端都用它）；
`model.js` 是同一份 JSON 的包装（`window.LLD_MODEL = {...}`），只为 `file://` 下能被 `<script>` 加载。
两者由同一个脚本一次生成，不会漂移。

### 3.3 数据流

```
工作簿（data/v0.2/*.xlsx，人工维护）
        │  python tools/build_model.py   ← 校验：长度/单调/末值/空值/等级
        ▼
model.json + model.js  ──────────────►  src/core/lld-core.js
        │                                     │  createModel → predict / compareSides
        │                                     ▼
        │                              src/web/app.js（渲染）
        ▼                                     ▼
   测试 / 其他端                        index.html（双击或静态托管）
```

---

## 4. 计算内核契约

```js
const model = LLD.createModel(modelJson);   // 校验失败抛 ModelError('INVALID_MODEL')

const r = LLD.predict(model, {
  sex: 'male',                 // 'male' | 'female'
  ageYears: 9.5,               // 0–18（化疗队列）/ 0–8（正常队列）
  cohort: 'chemo',             // 'chemo' | 'normal'，默认 'chemo'
  lengths: { femur: 32, tibia: 27 },   // cm；也可只给 { total: 59 }
});

// r = {
//   modelVersion, cohortLabel, ageDisplay, grade,
//   multipliers: { femur, tibia, total },
//   rows:  [{ segment, currentCm, multiplier, predictedCm, remainingCm, grade }],
//   totals:{ currentCm, multiplier, predictedCm, remainingCm, grade } | null,
//   warnings: ['…']
// }

const both = LLD.compareSides(model, {
  sex: 'male', ageYears: 9.5,
  right: { femur: 32, tibia: 27 },
  left:  { femur: 30.5, tibia: 26 },
});
// both = { right, left, lld: { totalCm, shortSide, growthInhibitionPct } | null, warnings }
```

| 约定 | 规则 |
|---|---|
| 取值范围 | `0 ≤ ageYears ≤ 18`；长度 > 0；越界抛 `OUT_OF_RANGE` |
| 单位 | 长度 cm、年龄 岁；内核不做单位换算 |
| 精度 | 内部全精度，只在渲染层舍入（见 DATA_SPEC §5） |
| 纯函数 | 不读时钟、不写存储、不发请求 |
| 错误 | `ModelError { code, message }`，code ∈ `INVALID_MODEL` / `INVALID_INPUT` / `OUT_OF_RANGE` |
| 数据等级 | 每个结果带 `A/B/C`；`C` 表示外推，界面必须显示 |

**总长与分骨**：化疗队列同时提供 `femur/tibia/total` 乘数；正常队列只有 `total`。
当用户给的是股骨+胫骨时，正常队列用两段之和乘 `M_total`（因此没有分骨行）。

---

## 5. 跨端策略

| 阶段 | 外壳 | 复用方式 |
|---|---|---|
| 1 本地网页 | 浏览器（双击 HTML） | 直接引用 `src/core` |
| 2 公网站点 | 同一份 `src/web/` + 域名 + HTTPS | 零改动（唯一变化：不是 file://） |
| 3 鸿蒙应用 | ArkTS 页面 + `Web` 组件加载同一页面 | 默认方案，一套 UI 保两端一致 |
| 3' 原生体验备选 | ArkTS 重写 `core`（约 300 行） | 用 `tests/core.test.js` 的用例逐条对拍，误差必须为 0 |

---

## 6. 部署与运行（阶段 2）

- 纯静态：把 `src/web/` + `data/v0.2/` 按相对路径一起上传即可（GitHub Pages / OSS / Nginx）。
- HTTPS 必须；不设 Cookie、不接第三方统计脚本。
- 中国大陆域名需备案；不想备案就用境外托管并在页脚说明。
- **不采集任何输入**：所有计算在浏览器本地完成，输入不出设备。

---

## 7. 测试与质量

| 层 | 内容 | 命令 / 门槛 |
|---|---|---|
| 数据校验 | `tools/build_model.py` 内 7 条（长度、单调、末值=1、空值位置、等级枚举…） | 不过不写文件 |
| 内核单测 | 单调性、过点、边界、等级、双侧对称、PCHIP 过点 | `node --test tests/core.test.js` |
| 页面冒烟 | 三个状态：有值 / 单侧 / 越界 | 手动或 headless 截图 |
| 数据一致性 | 内核预测值 vs 工作簿原值（8 岁节点 1.397/1.39） | 已进单测 |

---

## 8. 迁移清单（研究区 → 仓库）

| 现在 | 去处 | 状态 |
|---|---|---|
| `中国儿童0至8岁下肢长真实参照数据.xlsx` | `data/reference/` | ✅ |
| `analysis/…_v0.1.xlsx`、`优化版/…_平滑优化版.xlsx` | `data/v0.1/`、`data/v0.2/` | ✅ |
| `优化版/..._平滑优化日龄.csv`（4.36 MB） | `data/v0.2/` 本地保留 | ✅ 已忽略 git |
| `analysis/build_curves.py` | `tools/legacy/build_v01.py` | ⬜ 绝对路径改相对、`paley_clean.json` 入库 |
| `analysis/make_excel.py` | `tools/legacy/make_v01_xlsx.py` | ⬜ 同上 |
| `优化版_分析/评估报告_*.docx/pdf` | `doc/reviews/` | ⬜ |
| `_work/metrics2.py` | `tools/eval/metrics.py` | ⬜ 参数化 |
