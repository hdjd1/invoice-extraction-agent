import json
from pathlib import Path

from src.validator import invoice_gate, validate_record

SAMPLES = Path(__file__).parent / "data" / "samples" / "synthetic_invoices.json"


def main() -> None:
    records = json.loads(SAMPLES.read_text(encoding="utf-8"))
    for item in records:
        fields = item["fields"]
        confirmed = bool(item.get("confirmed", False))
        result = validate_record(fields)
        gate = invoice_gate(fields, confirmed=confirmed)
        print(f"[{item['id']}] validation_ok={result.ok} gate_allowed={gate.allowed} stage={gate.stage}")
        print(f"    note: {item['note']}")
        print(f"    reason: {gate.reason}")
        if result.follow_up:
            print(f"    follow_up: {result.follow_up}")
        print()


if __name__ == "__main__":
    main()
