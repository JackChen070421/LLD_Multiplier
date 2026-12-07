# src/ —— 产品代码

阶段 1 之前这里是空的。计划中的结构（详见 `doc/ARCHITECTURE.md` §2）：

```
src/
├── core/      计算内核：纯 ESM、无 DOM、无依赖，三端共用
│   ├── model.js     载入并校验 model.json
│   ├── interp.js    PCHIP 保形插值
│   └── predict.js   预测主入口
└── web/       本地网页预测器（阶段 1）
    ├── index.html
    ├── app.js
    └── style.css
```

约束：

- `core/` 不得引用浏览器 API 或 Node API，便于日后被 ArkTS 复用或对拍；
- 所有医学结论文案由 `web/` 负责，`core/` 只返回结构化结果与 `warnings`；
- 新增逻辑先写测试（`tests/`），再写实现。
