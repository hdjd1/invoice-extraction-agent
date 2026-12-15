"""开票要素校验层（脱敏复刻版）。

职责：
1. 识别大模型抽取结果中的缺失字段（None / 空串 / 占位符）；
2. 生成补录回问话术；
3. 在字段不完整、数值非法或未经人工确认时，阻断开票动作。

设计原则：不信任模型自报“已经完整”，由确定性代码做最终判定。
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Mapping, Sequence

PLACEHOLDER = "__MISSING__"

FIELD_LABELS: dict[str, str] = {
    "invoice_title": "发票抬头",
    "tax_id": "税号",
    "amount": "开票金额",
    "tax_rate": "开票费率",
    "project_name": "项目名称",
}

NUMERIC_FIELDS = ("amount", "tax_rate")


def is_missing(value: Any, placeholder: str = PLACEHOLDER) -> bool:
    """None、空串、纯空白或包含占位符，均视为缺失。"""
    if value is None:
        return True
    text = str(value).strip()
    return text == "" or placeholder in text


def find_missing_fields(
    record: Mapping[str, Any], placeholder: str = PLACEHOLDER
) -> list[str]:
    return [key for key in FIELD_LABELS if is_missing(record.get(key), placeholder)]


def find_invalid_numeric(record: Mapping[str, Any]) -> list[tuple[str, str]]:
    problems: list[tuple[str, str]] = []
    for key in NUMERIC_FIELDS:
        value = record.get(key)
        if is_missing(value):
            continue
        try:
            number = float(value)
        except (TypeError, ValueError):
            problems.append((key, f"{FIELD_LABELS[key]}不是有效数值：{value!r}"))
            continue
        if not math.isfinite(number):
            # NaN / Infinity 能通过 float() 转换，但比较运算恒为 False，会绕过范围校验
            problems.append((key, f"{FIELD_LABELS[key]}不是有效数值：{value!r}"))
            continue
        if key == "amount" and number <= 0:
            problems.append((key, "开票金额必须大于 0"))
        if key == "tax_rate" and not (0 <= number <= 1):
            problems.append((key, "开票费率应为 0–1 之间的小数"))
    return problems


def build_follow_up(
    missing: Sequence[str], invalid: Sequence[tuple[str, str]] = ()
) -> str:
    parts: list[str] = []
    labels = [FIELD_LABELS[k] for k in missing if k in FIELD_LABELS]
    if labels:
        parts.append("请补充：" + "、".join(labels))
    if invalid:
        parts.append("请核对：" + "；".join(message for _, message in invalid))
    return "；".join(parts) + ("。" if parts else "")


@dataclass(frozen=True)
class ValidationResult:
    ok: bool
    missing_fields: tuple[str, ...] = ()
    invalid: tuple[tuple[str, str], ...] = ()
    follow_up: str = ""

    @property
    def missing_labels(self) -> list[str]:
        return [FIELD_LABELS[k] for k in self.missing_fields]


def validate_record(record: Mapping[str, Any]) -> ValidationResult:
    missing = find_missing_fields(record)
    invalid = find_invalid_numeric(record)
    if missing or invalid:
        return ValidationResult(
            ok=False,
            missing_fields=tuple(missing),
            invalid=tuple(invalid),
            follow_up=build_follow_up(missing, invalid),
        )
    return ValidationResult(ok=True)


@dataclass(frozen=True)
class GateDecision:
    allowed: bool
    stage: str
    reason: str
    follow_up: str = ""


def invoice_gate(record: Mapping[str, Any], *, confirmed: bool) -> GateDecision:
    """开票前闸门：字段校验 → 人工确认，两级都通过才允许写入 Excel 并触发 RPA。"""
    result = validate_record(record)
    if not result.ok:
        return GateDecision(
            allowed=False,
            stage="validation_blocked",
            reason="存在缺失或非法字段，已中断开票流程。",
            follow_up=result.follow_up,
        )
    if not confirmed:
        return GateDecision(
            allowed=False,
            stage="awaiting_human_confirmation",
            reason="字段校验通过，等待人工在交互表单中确认后才允许写入 Excel 并触发开票。",
        )
    return GateDecision(
        allowed=True,
        stage="ready_to_hand_off",
        reason="校验通过且已人工确认，可写入 Excel 交付下游 RPA 执行。",
    )
