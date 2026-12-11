"""Stable diagnostic codes (spec §12): every finding of the validator has one, and the list in docs/ is current.
Run: python -m unittest discover tests"""
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import diagnostic_codes as dc  # noqa: E402
import stj_validate as validate  # noqa: E402


class Codes(unittest.TestCase):
    def test_every_call_has_a_well_formed_code(self):
        found = dc.findings()
        self.assertGreater(len(found), 500)
        for code, level, msg, line in found:
            self.assertIsNotNone(code, f"stj_validate.py:{line}: no code= on {level} {msg!r}")
            self.assertRegex(code.replace("{}", "x"), r"^[a-z0-9]+(-[a-z0-9]+)*$", f"stj_validate.py:{line}")

    def test_a_code_names_one_message(self):
        """Two different messages never share a code, except the ones that pass on another module's text."""
        shared = {"load-error", "uri-load-error", "file-load-error", "accumulation-load-error", "cannot-load"}
        by_code = {}
        for code, _level, msg, _line in dc.findings():
            if code in shared or code.startswith("schema-"):
                continue
            by_code.setdefault(code, set()).add(msg)
        clash = {c: m for c, m in by_code.items() if len(m) > 1}
        self.assertEqual(clash, {})

    def test_the_list_in_docs_is_current(self):
        self.assertEqual((ROOT / "docs" / "diagnostic_codes.md").read_text(encoding="utf-8"), dc.render(),
                         "run: python tools/diagnostic_codes.py --write")

    def test_a_report_keeps_the_code_with_each_item_and_through_a_prefix(self):
        rep = validate.Report()
        rep.error("a", "x", code="one")
        rep.warn("b", "y")
        self.assertEqual(rep.codes, ["one", None])
        outer = validate.Report()
        validate.PrefixReport(outer, "layouts[0]").note("c", "z", code="two")
        self.assertEqual(outer.codes, ["two"])
        self.assertEqual(validate.diagnostics(outer)[0]["code"], "two")
        self.assertIn(re.sub(r"\s", "", "layouts[0].c"), validate.diagnostics(outer)[0]["path"])

    def test_schema_findings_carry_the_keyword(self):
        rep = validate.Report()
        validate.schema_errors({"_metadata": 5}, validate.core.load_json(validate.SCHEMA), rep)
        self.assertTrue(rep.codes and all(c.startswith("schema-") for c in rep.codes))


if __name__ == "__main__":
    unittest.main()
