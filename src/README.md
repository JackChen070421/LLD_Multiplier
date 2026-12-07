# src/ —— 产品代码

```
src/
├── core/lld-core.js   计算内核：查表 + PCHIP 插值 + 预测 + 双侧比较
└── web/               第一版网页 demo
    ├── index.html     页面骨架（换数据版本只改底部那行 script 路径）
    ├── app.js         交互：读输入 → 调内核 → 渲染
    └── styles.css     样式（美化只动这里）
```

## 约束

- `core/` 不得引用浏览器 API 或 Node API，便于日后被 ArkTS 复用或对拍；
- 医学结论文案由 `web/` 负责，`core/` 只返回结构化结果与 `warnings`；
- 改算法先改 `tests/core.test.js` 的期望，再改实现；
- 页面不内嵌任何数据：数据一律从 `data/<版本>/model.js` 读。

## 打开方式

双击 `src/web/index.html`。不需要服务器、不需要 npm install。
（原因见 `doc/ARCHITECTURE.md` §3.1：`file://` 下 ESM 与 fetch 都会失败，所以用经典脚本。）
