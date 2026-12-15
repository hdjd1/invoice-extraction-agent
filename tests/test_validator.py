import unittest

from src.validator import find_missing_fields, invoice_gate, validate_record


def complete_record():
    return {
        "invoice_title": "示例科技有限公司",
        "tax_id": "SYNTH-TAX-0001",
        "amount": 12800.0,
        "tax_rate": 0.06,
        "project_name": "示例项目-华东-2026",
    }


class ValidateRecordTests(unittest.TestCase):
    def test_complete_record_passes(self):
        result = validate_record(complete_record())
        self.assertTrue(result.ok)
        self.assertEqual(result.missing_fields, ())
        self.assertEqual(result.follow_up, "")

    def test_placeholder_is_missing(self):
        record = complete_record()
        record["invoice_title"] = "__MISSING__"
        result = validate_record(record)
        self.assertFalse(result.ok)
        self.assertIn("invoice_title", result.missing_fields)
        self.assertIn("发票抬头", result.follow_up)

    def test_none_and_blank_are_missing(self):
        record = complete_record()
        record["tax_id"] = None
        record["project_name"] = "   "
        result = validate_record(record)
        self.assertFalse(result.ok)
        self.assertEqual(set(result.missing_fields), {"tax_id", "project_name"})

    def test_missing_fields_helper(self):
        record = complete_record()
        record["amount"] = "__MISSING__"
        self.assertEqual(find_missing_fields(record), ["amount"])

    def test_invalid_numeric_blocks(self):
        record = complete_record()
        record["amount"] = "待定"
        record["tax_rate"] = 1.5
        result = validate_record(record)
        self.assertFalse(result.ok)
        self.assertEqual(len(result.invalid), 2)
        self.assertIn("请核对", result.follow_up)

    def test_numeric_boundaries(self):
        record = complete_record()
        record["tax_rate"] = 0
        self.assertTrue(validate_record(record).ok)

        record["amount"] = 0
        self.assertFalse(validate_record(record).ok)

    def test_non_finite_numbers_are_invalid(self):
        for value in ("NaN", "Infinity", float("nan"), float("inf")):
            record = complete_record()
            record["amount"] = value
            result = validate_record(record)
            self.assertFalse(result.ok, value)
            self.assertIn("amount", [k for k, _ in result.invalid])


class InvoiceGateTests(unittest.TestCase):
    def test_gate_blocks_missing_even_if_confirmed(self):
        record = complete_record()
        record["tax_id"] = "__MISSING__"
        decision = invoice_gate(record, confirmed=True)
        self.assertFalse(decision.allowed)
        self.assertEqual(decision.stage, "validation_blocked")
        self.assertIn("请补充", decision.follow_up)

    def test_gate_blocks_unconfirmed(self):
        decision = invoice_gate(complete_record(), confirmed=False)
        self.assertFalse(decision.allowed)
        self.assertEqual(decision.stage, "awaiting_human_confirmation")

    def test_gate_allows_complete_confirmed(self):
        decision = invoice_gate(complete_record(), confirmed=True)
        self.assertTrue(decision.allowed)
        self.assertEqual(decision.stage, "ready_to_hand_off")


if __name__ == "__main__":
    unittest.main()
