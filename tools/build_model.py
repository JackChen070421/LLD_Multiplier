# -*- coding: utf-8 -*-
"""从 v0.2 工作簿生成前端模型（model.json + model.js）。

用法：
    python tools/build_model.py
    python tools/build_model.py --workbook data/v0.2/xxx.xlsx --out-dir data/v0.2

设计原则：
1. 工作簿是唯一数据源，本脚本只读取、校验、转换，不改数据。
2. 校验不通过 → 退出码 1，不写任何文件（防止坏数据进前端）。
3. 输出两份：model.json（机器读/测试）、model.js（浏览器 file:// 直接 <script> 加载）。
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import date
from pathlib import Path

from openpyxl import load_workbook

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_WORKBOOK = REPO_ROOT / "data" / "v0.2" / "中国化疗儿童生长潜能_平滑优化版.xlsx"
DEFAULT_OUT_DIR = REPO_ROOT / "data" / "v0.2"

SCHEMA = "lld-multiplier/1"
VERSION = "0.2.0"

# 列名 → 语义。用列名而不是列号，工作簿调整列序也不会错位。
COLUMNS = {
    "months": "月龄",
    "normal_total": "正常LL M",
    "paley_femur": "Paley 股骨",
    "paley_tibia": "Paley 胫骨",
    "paley_total": "Paley 均值",
    "chemo_femur": "新版 化疗股骨",
    "chemo_tibia": "新版 化疗胫骨",
    "chemo_total": "新版 化疗均值",
    "kind": "数据性质",
}

# 工作簿里的中文标签 → 数据等级（见 doc/DATA_SPEC.md §4）
GRADE_MAP = {
    "外推（未验证）": "C",
    "Li表2原值": "A",
    "Li表2插值": "B",
}

# 正常参照数据的 12 个节点（0,3,6,9,12,24…96 月），用于给正常曲线定等级
NORMAL_NODES_MONTHS = [0, 3, 6, 9, 12, 24, 36, 48, 60, 72, 84, 96]

SEX_SHEETS = {"male": ("男", "男童_月龄"), "female": ("女", "女童_月龄")}

COHORTS = {
    "chemo": {
        "label": "中国化疗儿童",
        "segments": ["femur", "tibia", "total"],
        "ageRangeYears": [0, 18],
    },
    "normal": {
        "label": "中国正常儿童",
        "segments": ["total"],
        "ageRangeYears": [0, 8],
    },
}

ASSUMPTIONS = [
    "8–18 岁：Li 2016 Table 2 实测乘数（分股骨/胫骨），A 级",
    "0–8 岁化疗：以中国正常儿童下肢长形状外推，C 级，非实测",
    "中国正常儿童乘数只有总长，且只覆盖 0–8 岁",
    "乘数为群体中位数派生值，不含个体离散度，不是预测区间",
]


class BuildError(Exception):
    pass


def read_sheet(path: Path, sheet_name: str) -> list[dict]:
    wb = load_workbook(path, data_only=True, read_only=True)
    if sheet_name not in wb.sheetnames:
        raise BuildError(f"缺少工作表：{sheet_name}（现有：{wb.sheetnames}）")
    ws = wb[sheet_name]
    rows = list(ws.iter_rows(values_only=True))
    wb.close()
    if not rows:
        raise BuildError(f"工作表为空：{sheet_name}")

    header = [str(c).strip() if c is not None else "" for c in rows[0]]
    index = {}
    for key, name in COLUMNS.items():
        if name not in header:
            raise BuildError(f"{sheet_name} 缺少列「{name}」，实际表头：{header}")
        index[key] = header.index(name)

    out = []
    for r in rows[1:]:
        if all(c is None for c in r):
            continue
        out.append({key: r[i] if i < len(r) else None for key, i in index.items()})
    return out


def num(value, label: str) -> float:
    if value is None or isinstance(value, str):
        raise BuildError(f"{label} 不是数值：{value!r}")
    return float(value)


def clean_series(values: list, label: str) -> list:
    out = []
    for i, v in enumerate(values):
        if v is None:
            out.append(None)
        else:
            out.append(round(num(v, f"{label}[{i}]"), 6))
    return out


def assert_monotone_desc(series: list, label: str, tol: float = 1e-9) -> None:
    prev = None
    for i, v in enumerate(series):
        if v is None:
            continue
        if prev is not None and v > prev + tol:
            raise BuildError(f"{label} 在第 {i} 个月非单调递增：{prev} → {v}")
        prev = v


def build_sex(rows: list[dict], label: str) -> dict:
    months = [num(r["months"], f"{label}.月龄") for r in rows]
    if len(months) != 217:
        raise BuildError(f"{label}：期望 217 个逐月节点，实际 {len(months)}")
    if [int(round(m)) for m in months] != list(range(217)):
        raise BuildError(f"{label}：月龄不是 0…216 连续")

    series = {
        "chemo": {
            "femur": clean_series([r["chemo_femur"] for r in rows], f"{label}.化疗股骨"),
            "tibia": clean_series([r["chemo_tibia"] for r in rows], f"{label}.化疗胫骨"),
            "total": clean_series([r["chemo_total"] for r in rows], f"{label}.化疗均值"),
        },
        "normal": {
            "total": clean_series([r["normal_total"] for r in rows], f"{label}.正常"),
        },
        "paley": {
            "femur": clean_series([r["paley_femur"] for r in rows], f"{label}.Paley股骨"),
            "tibia": clean_series([r["paley_tibia"] for r in rows], f"{label}.Paley胫骨"),
            "total": clean_series([r["paley_total"] for r in rows], f"{label}.Paley均值"),
        },
    }

    # 等级
    chemo_grade = []
    for i, r in enumerate(rows):
        raw = r["kind"]
        if raw not in GRADE_MAP:
            raise BuildError(f"{label} 第 {i} 个月数据性质未知：{raw!r}")
        chemo_grade.append(GRADE_MAP[raw])
    normal_grade = [
        ("A" if m in NORMAL_NODES_MONTHS else "B") if m <= 96 else None for m in range(217)
    ]

    # 校验
    for cohort in ("chemo", "paley"):
        for seg, values in series[cohort].items():
            if any(v is None for v in values):
                raise BuildError(f"{label}.{cohort}.{seg} 存在空值")
            assert_monotone_desc(values, f"{label}.{cohort}.{seg}")
            if abs(values[-1] - 1.0) > 1e-6:
                raise BuildError(f"{label}.{cohort}.{seg} 末节点不是 1：{values[-1]}")
            if values[0] + 1e-9 < max(values):
                raise BuildError(f"{label}.{cohort}.{seg} 首节点不是最大值")

    normal_total = series["normal"]["total"]
    if any(v is not None for v in normal_total[97:]):
        raise BuildError(f"{label}.normal 在 8 岁以后出现数值（应为空）")
    if any(v is None for v in normal_total[:97]):
        raise BuildError(f"{label}.normal 在 0–8 岁存在空值")
    assert_monotone_desc(normal_total[:97], f"{label}.normal")

    return {
        "label": label,
        "ageMonths": list(range(217)),
        "series": series,
        "grade": {"chemo": chemo_grade, "normal": normal_grade},
    }


def build(workbook: Path) -> dict:
    sexes = {}
    for key, (label, sheet) in SEX_SHEETS.items():
        rows = read_sheet(workbook, sheet)
        sexes[key] = build_sex(rows, label)

    return {
        "schema": SCHEMA,
        "version": VERSION,
        "generatedAt": date.today().isoformat(),
        "source": {
            "workbook": workbook.relative_to(REPO_ROOT).as_posix(),
            "sheets": [s for _, s in SEX_SHEETS.values()],
            "data": [
                "Li 2016 Table 2（8–18 岁，分股骨/胫骨，半岁节点）",
                "中国 0–8 岁下肢长参照（张亚钦 2021，表 3）",
                "Paley 2000 Tables I–V（对照用）",
            ],
        },
        "assumptions": ASSUMPTIONS,
        "cohorts": COHORTS,
        "sexes": sexes,
        "warnings": [
            "研究性工具，不用于手术决策",
            "0–8 岁化疗段为外推情景（C 级）",
        ],
    }


def write_outputs(model: dict, out_dir: Path) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    json_text = json.dumps(model, ensure_ascii=False, indent=1)

    json_path = out_dir / "model.json"
    json_path.write_text(json_text, encoding="utf-8")

    js_path = out_dir / "model.js"
    js_path.write_text(
        "/* 自动生成，请勿手改。重新生成：python tools/build_model.py */\n"
        "(function (root, model) {\n"
        "  if (typeof module !== 'undefined' && module.exports) module.exports = model;\n"
        "  if (typeof window !== 'undefined') window.LLD_MODEL = model;\n"
        "})(typeof globalThis !== 'undefined' ? globalThis : this, "
        + json_text
        + ");\n",
        encoding="utf-8",
    )
    print(f"写出 {json_path.relative_to(REPO_ROOT)} / {js_path.relative_to(REPO_ROOT)}")


def main() -> int:
    ap = argparse.ArgumentParser(description="生成前端模型")
    ap.add_argument("--workbook", type=Path, default=DEFAULT_WORKBOOK)
    ap.add_argument("--out-dir", type=Path, default=DEFAULT_OUT_DIR)
    args = ap.parse_args()

    try:
        model = build(args.workbook)
    except BuildError as exc:
        print(f"[校验失败] {exc}", file=sys.stderr)
        return 1
    write_outputs(model, args.out_dir)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
