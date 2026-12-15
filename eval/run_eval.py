#!/usr/bin/env python3
"""校验层离线评测：30 条人工标注的合成用例，逐字段比对期望与预测。

评测对象是「规则校验 + 开票闸门层」，不是 LLM 抽取模型本身。
所有用例为合成数据（虚构抬头/税号），不含任何真实发票或公司信息。

用法:
    python eval/run_eval.py
    python eval/run_eval.py --json eval/report.json
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from src.validator import FIELD_LABELS, invoice_gate, validate_record  # noqa: E402

CASES = ROOT / "data" / "eval" / "eval_cases.json"


def ratio(num: int, den: int) -> float | None:
    return None if den == 0 else num / den


def pct(x: float | None) -> str:
    return "—" if x is None else f"{x * 100:.1f}%"


def evaluate(cases: list[dict]) -> dict:
    stats = {
        "missing": {"tp": 0, "fp": 0, "fn": 0},
        "invalid": {"tp": 0, "fp": 0, "fn": 0},
        "gate_correct": 0,
        "stage_correct": 0,
        "over_block": 0,   # 期望放行但被拦截（误拦）
        "under_block": 0,  # 期望拦截但被放行（漏拦）
        "expected_allowed": 0,
        "expected_blocked": 0,
        "follow_up_labels_total": 0,
        "follow_up_labels_hit": 0,
        "follow_up_should_be_empty": 0,
        "follow_up_empty_ok": 0,
        "mismatches": [],
    }
    for case in cases:
        fields = case["fields"]
        expect = case["expect"]
        result = validate_record(fields)
        gate = invoice_gate(fields, confirmed=bool(case.get("confirmed", False)))

        pred_missing = set(result.missing_fields)
        exp_missing = set(expect["missing"])
        stats["missing"]["tp"] += len(pred_missing & exp_missing)
        stats["missing"]["fp"] += len(pred_missing - exp_missing)
        stats["missing"]["fn"] += len(exp_missing - pred_missing)

        pred_invalid = {k for k, _ in result.invalid}
        exp_invalid = set(expect["invalid"])
        stats["invalid"]["tp"] += len(pred_invalid & exp_invalid)
        stats["invalid"]["fp"] += len(pred_invalid - exp_invalid)
        stats["invalid"]["fn"] += len(exp_invalid - pred_invalid)

        if gate.allowed == expect["allowed"]:
            stats["gate_correct"] += 1
        if gate.stage == expect["stage"]:
            stats["stage_correct"] += 1
        if expect["allowed"]:
            stats["expected_allowed"] += 1
            if not gate.allowed:
                stats["over_block"] += 1
        else:
            stats["expected_blocked"] += 1
            if gate.allowed:
                stats["under_block"] += 1

        for key in exp_missing:
            stats["follow_up_labels_total"] += 1
            if FIELD_LABELS[key] in gate.follow_up:
                stats["follow_up_labels_hit"] += 1

        if not exp_missing and not exp_invalid:
            stats["follow_up_should_be_empty"] += 1
            stats["follow_up_empty_ok"] += int(gate.follow_up == "")

        problems = []
        if pred_missing != exp_missing:
            problems.append(f"missing 期望 {sorted(exp_missing)} 实际 {sorted(pred_missing)}")
        if pred_invalid != exp_invalid:
            problems.append(f"invalid 期望 {sorted(exp_invalid)} 实际 {sorted(pred_invalid)}")
        if gate.allowed != expect["allowed"] or gate.stage != expect["stage"]:
            problems.append(f"gate 期望 {expect['stage']} 实际 {gate.stage}")
        if problems:
            stats["mismatches"].append({"id": case["id"], "problems": problems})
    stats["total"] = len(cases)
    return stats


def summarize(stats: dict) -> dict:
    out = {"total": stats["total"]}
    for name in ("missing", "invalid"):
        s = stats[name]
        p = ratio(s["tp"], s["tp"] + s["fp"])
        r = ratio(s["tp"], s["tp"] + s["fn"])
        f1 = None if (p is None or r is None or p + r == 0) else 2 * p * r / (p + r)
        out[name] = {**s, "precision": p, "recall": r, "f1": f1}
    out["gate_accuracy"] = ratio(stats["gate_correct"], stats["total"])
    out["stage_accuracy"] = ratio(stats["stage_correct"], stats["total"])
    out["over_block_rate"] = ratio(stats["over_block"], stats["expected_allowed"])
    out["under_block_rate"] = ratio(stats["under_block"], stats["expected_blocked"])
    out["follow_up_coverage"] = ratio(stats["follow_up_labels_hit"], stats["follow_up_labels_total"])
    out["follow_up_empty_rate"] = ratio(stats["follow_up_empty_ok"], stats["follow_up_should_be_empty"])
    out["mismatches"] = stats["mismatches"]
    return out


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="校验层离线评测")
    parser.add_argument("--json", dest="json_path", help="将结构化结果写入该文件")
    args = parser.parse_args(argv)

    cases = json.loads(CASES.read_text(encoding="utf-8"))
    stats = evaluate(cases)
    summary = summarize(stats)

    print(f"评测对象：规则校验 + 开票闸门层（合成用例 {summary['total']} 条，非 LLM 抽取准确率）")
    print("-" * 64)
    for name, label in (("missing", "缺失字段识别（字段级）"), ("invalid", "非法数值识别（字段级）")):
        m = summary[name]
        print(f"{label:<26} P={pct(m['precision']):>6}  R={pct(m['recall']):>6}  F1={pct(m['f1']):>6}  "
              f"(TP={m['tp']} FP={m['fp']} FN={m['fn']})")
    print(f"{'开票闸门判定准确率':<26} {pct(summary['gate_accuracy']):>6}  ({stats['gate_correct']}/{stats['total']})")
    print(f"{'闸门阶段准确率':<28} {pct(summary['stage_accuracy']):>6}  ({stats['stage_correct']}/{stats['total']})")
    print(f"{'误拦率（齐全样本被拦）':<24} {pct(summary['over_block_rate']):>6}  ({stats['over_block']}/{stats['expected_allowed']})")
    print(f"{'漏拦率（应拦样本被放行）':<22} {pct(summary['under_block_rate']):>6}  ({stats['under_block']}/{stats['expected_blocked']})")
    print(f"{'回问话术字段覆盖率':<26} {pct(summary['follow_up_coverage']):>6}  ({stats['follow_up_labels_hit']}/{stats['follow_up_labels_total']})")
    print(f"{'正常样本回问为空率':<26} {pct(summary['follow_up_empty_rate']):>6}  ({stats['follow_up_empty_ok']}/{stats['follow_up_should_be_empty']})")

    if summary["mismatches"]:
        print(f"\n不符用例 {len(summary['mismatches'])} 条：")
        for m in summary["mismatches"]:
            print(f"  - {m['id']}: {'; '.join(m['problems'])}")
    else:
        print("\n全部用例与期望标注一致。")

    if args.json_path:
        Path(args.json_path).write_text(
            json.dumps({"summary": summary, "cases": len(cases)}, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        print(f"已写入 {args.json_path}")

    return 1 if summary["mismatches"] else 0


if __name__ == "__main__":
    sys.exit(main())
