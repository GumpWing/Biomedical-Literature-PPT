#!/usr/bin/env python3
"""Synthetic structure/CLI tests, not acceptance of any real scientific paper.

All fixtures live in a unique TemporaryDirectory under the explicit --workdir.
No source PDF/images are opened, modified, moved or deleted by these tests.
"""
from __future__ import annotations

import argparse
import base64
from contextlib import redirect_stdout
import csv
import io
import json
import os
from pathlib import Path
import struct
import sys
import tempfile
import unittest
from unittest import mock
import zipfile

sys.dont_write_bytecode = True
import ledger

WORKDIR = None
PNG = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jVxkAAAAASUVORK5CYII=")
PNS = "http://schemas.openxmlformats.org/presentationml/2006/main"
RNS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
PKG = "http://schemas.openxmlformats.org/package/2006/relationships"
CT = "http://schemas.openxmlformats.org/package/2006/content-types"


def put_json(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")


def run_cli(*arguments):
    output = io.StringIO()
    with redirect_stdout(output):
        code = ledger.main([str(arg) for arg in arguments])
    value = json.loads(output.getvalue())
    if "\n" in output.getvalue().rstrip("\n"):
        raise AssertionError("CLI must output exactly one compact JSON line")
    return code, value


def make_pptx(path, count, broken_xml=False):
    overrides = '<Override PartName="/ppt/presentation.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.presentation.main+xml"/>'
    overrides += "".join(f'<Override PartName="/ppt/slides/slide{i}.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.slide+xml"/>' for i in range(1, count + 1))
    slides = "".join(f'<p:sldId id="{255+i}" r:id="rId{i}"/>' for i in range(1, count + 1))
    rels = "".join(f'<Relationship Id="rId{i}" Type="{RNS}/slide" Target="slides/slide{i}.xml"/>' for i in range(1, count + 1))
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_STORED) as archive:
        archive.writestr("[Content_Types].xml", f'<Types xmlns="{CT}">{overrides}</Types>')
        archive.writestr("_rels/.rels", f'<Relationships xmlns="{PKG}"><Relationship Id="root" Type="{RNS}/officeDocument" Target="ppt/presentation.xml"/></Relationships>')
        archive.writestr("ppt/presentation.xml", f'<p:presentation xmlns:p="{PNS}" xmlns:r="{RNS}"><p:sldIdLst>{slides}</p:sldIdLst></p:presentation>')
        archive.writestr("ppt/_rels/presentation.xml.rels", f'<Relationships xmlns="{PKG}">{rels}</Relationships>')
        for i in range(1, count + 1):
            xml = f'<p:sld xmlns:p="{PNS}"><p:cSld><p:spTree/></p:cSld></p:sld>'
            archive.writestr(f"ppt/slides/slide{i}.xml", "<broken>" if broken_xml and i == 1 else xml)


class LedgerTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="ledger-selftest-", dir=WORKDIR)
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.project = self.root / "project"
        self.project.mkdir()
        self.fixture()

    def fixture(self):
        root = self.project
        (root / "synthetic.pdf").write_bytes(b"%PDF-1.4\n% SYNTHETIC EXISTENCE FIXTURE, NOT A PAPER\n")
        (root / "figures").mkdir()
        (root / "figures" / "whole.png").write_bytes(PNG)
        panel_ids = [f"F1p{i}" for i in range(1, 12)]
        results, rows = [], []
        for i, pid in enumerate(panel_ids, 1):
            (root / "figures" / f"{pid}.png").write_bytes(PNG)
            rid = f"R{i}"
            if i <= 10:
                results.append({"id": rid, "big_id": f"B{i}", "big_title": f"Synthetic big conclusion {i}", "title": f"Synthetic small conclusion {i}", "source_ref": f"Synthetic PDF p1, section {i}", "panel_ids": [pid], "no_figure_reason": ""})
            row = {key: "synthetic placeholder" for key in ledger.FIELDS}
            row.update({"panel_id": pid, "figure_id": "F1", "label": "", "source_page": "1", "caption_ref": "Synthetic figure legend p1", "image_path": f"figures/{pid}.png", "result_ids": rid if i <= 10 else "", "n": "Not specified in the synthetic fixture", "statistics": "Not specified in the synthetic fixture", "source_bbox": "0,0,1,1", "cleaning": "none; synthetic pixel coordinates; original=figures/whole.png", "qa_status": "pass"})
            rows.append(row)
        title = "Synthetic Complete English Paper Title for Structural Testing Only"
        slides = [{"id": i, "role": role, "title": title if role == "cover" else f"Synthetic {role}", "panel_ids": [], "takeaways": {}} for i, role in enumerate(("cover", "contents", "background", "framework"), 1)]
        for i, result in enumerate(results, 1):
            pid = result["panel_ids"][0]
            slides.append({"id": len(slides) + 1, "role": "result", "title": "", "big_title": result["big_title"], "small_title": result["title"], "result_ids": [result["id"]], "panel_ids": [pid], "takeaways": {pid: f"Synthetic per-panel statement {i}; no scientific assertion."}, "technique": "Synthetic method placeholder", "source_ref": f"Synthetic F1 panel {i}"})
        for role in ("discussion", "protocol"):
            slides.append({"id": len(slides) + 1, "role": role, "title": f"Synthetic {role}", "panel_ids": [], "takeaways": {}})
        self.data = {"schema_version": 1, "paper": {"id": "synthetic-only", "title": title, "source": "synthetic.pdf"}, "constraints": {"max_slides": 50, "result_fraction_min": 0.6}, "figures": [{"id": "F1", "kind": "main", "page": 1, "whole_path": "figures/whole.png", "panel_ids": panel_ids}], "results": results, "slides": slides, "omitted_panels": {"F1p11": "Synthetic backup panel not presented"}, "issues": []}
        self.rows = rows
        self.save()
        self.qa = {"scientific_review": True, "visual_review": True, "reviewed_slides": list(range(1, len(slides) + 1)), "scientific_notes": "Synthetic test of recording only; not paper verification", "visual_notes": "No real presentation acceptance"}
        put_json(root / "qa.json", self.qa)
        self.pptx = root / "synthetic.pptx"
        make_pptx(self.pptx, len(slides))

    def save(self):
        put_json(self.project / "project.json", self.data)
        with (self.project / "panel_evidence.csv").open("w", encoding="utf-8-sig", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=ledger.FIELDS)
            writer.writeheader()
            writer.writerows(self.rows)

    def check(self, final=False):
        args = ["check", self.project, "--stage", "final" if final else "plan"]
        if final:
            args.extend(["--pptx", self.pptx])
        return run_cli(*args)

    def fails(self, final=False, contains=None):
        self.save()
        code, result = self.check(final)
        self.assertEqual(code, 1, result)
        self.assertFalse(result["ok"])
        if contains:
            self.assertIn(contains, json.dumps(result))
        return result

    def test_valid_plan_and_final(self):
        for final in (False, True):
            code, result = self.check(final)
            self.assertEqual(code, 0, result)
            self.assertTrue(result["automated_checks_only"])
            self.assertTrue(result["manual_claims_not_independently_verified"])
            self.assertIn("human", result["limitation"])

    def test_init_idempotent_empty_not_paper_facts(self):
        root = self.root / "new"
        self.assertEqual(run_cli("init", root)[0], 0)
        project = json.loads((root / "project.json").read_text(encoding="utf-8"))
        self.assertEqual(project["paper"]["title"], "")
        self.assertEqual(project["figures"], [])
        with (root / "panel_evidence.csv").open(encoding="utf-8") as handle:
            self.assertEqual(len(list(csv.reader(handle))), 1)
        before = {path.name: path.read_bytes() for path in root.iterdir()}
        code, result = run_cli("init", root)
        self.assertEqual(code, 0)
        self.assertEqual(result["created"], [])
        self.assertEqual(before, {path.name: path.read_bytes() for path in root.iterdir()})
        (root / "project.json").write_text("user custom bytes", encoding="utf-8")
        run_cli("init", root)
        self.assertEqual((root / "project.json").read_text(), "user custom bytes")

    def test_empty_init_does_not_pass(self):
        root = self.root / "empty"
        run_cli("init", root)
        self.assertEqual(run_cli("check", root)[0], 1)

    def test_duplicate_panel(self):
        self.rows.append(dict(self.rows[0]))
        self.fails(contains="Duplicate CSV panel")

    def test_duplicate_inventory_panel(self):
        self.data["figures"][0]["panel_ids"].append("F1p1")
        self.fails(contains="duplicate IDs")

    def test_missing_panel_image(self):
        (self.project / "figures" / "F1p1.png").unlink()
        self.fails(contains="file does not exist")

    def test_missing_whole_image(self):
        self.data["figures"][0]["whole_path"] = "no-such-whole.png"
        self.fails(contains="whole_path")

    def test_no_figure_result_requires_explanation(self):
        result = self.data["results"][0]
        result["panel_ids"] = []
        result["no_figure_reason"] = "Synthetic textual-only result"
        self.rows[0]["result_ids"] = ""
        self.data["slides"][4]["panel_ids"] = []
        self.data["slides"][4]["takeaways"] = {}
        self.data["omitted_panels"]["F1p1"] = "Synthetic unused image"
        self.save()
        self.assertEqual(self.check()[0], 0)
        result["no_figure_reason"] = ""
        self.fails(contains="no_figure_reason")

    def test_slide_panel_limit(self):
        self.data["slides"][4]["panel_ids"] = [f"F1p{i}" for i in range(1, 8)]
        self.data["slides"][4]["takeaways"] = {pid: "Synthetic statement" for pid in self.data["slides"][4]["panel_ids"]}
        self.fails(contains="at most 6 panels")

    def test_double_titles_and_technique_required(self):
        for field in ("big_title", "small_title", "technique"):
            with self.subTest(field=field):
                value = self.data["slides"][4].pop(field)
                self.fails(contains=field)
                self.data["slides"][4][field] = value

    def test_missing_takeaway(self):
        self.data["slides"][4]["takeaways"] = {}
        self.fails(contains="per-panel takeaway")

    def test_takeaway_cannot_be_for_another_panel(self):
        self.data["slides"][4]["takeaways"] = {"F1p2": "Wrong panel"}
        self.fails(contains="explicitly map")

    def test_cover_title_omission(self):
        self.data["slides"][0]["title"] = "Synthetic shortened title"
        self.fails(contains="complete paper title")

    def test_page_limit(self):
        self.data["constraints"]["max_slides"] = 15
        self.fails(contains="Slide count exceeds")

    def test_results_must_be_majority_even_with_low_constraint(self):
        self.data["constraints"]["result_fraction_min"] = 0.1
        for slide in self.data["slides"][4:9]:
            slide["role"] = "background"
            slide["title"] = "Synthetic background"
        self.fails(contains="must exceed half")

    def test_required_fraction(self):
        self.data["constraints"]["result_fraction_min"] = 0.9
        self.fails(contains="below constraints")

    def test_missing_result_coverage(self):
        self.data["slides"][5]["result_ids"] = ["R1"]
        self.data["slides"][5]["panel_ids"] = ["F1p1"]
        self.data["slides"][5]["takeaways"] = {"F1p1": "Synthetic reused panel"}
        self.data["omitted_panels"]["F1p2"] = "Synthetic omission"
        self.fails(contains="do not cover every result")

    def test_result_order(self):
        a, b = self.data["slides"][4:6]
        self.data["slides"][4], self.data["slides"][5] = b, a
        b["id"], a["id"] = 5, 6
        self.fails(contains="original result order")

    def test_missing_required_sections(self):
        for role in ledger.REQUIRED_ROLES:
            with self.subTest(role=role):
                slide = next(slide for slide in self.data["slides"] if slide["role"] == role)
                slide["role"] = "closing"
                self.fails(contains=f"Missing required role {role}")
                slide["role"] = role

    def test_role_requirement_override(self):
        slide = next(slide for slide in self.data["slides"] if slide["role"] == "contents")
        slide["role"] = "closing"
        self.data["constraints"]["role_requirements"] = {"contents": 0}
        self.save()
        self.assertEqual(self.check()[0], 0)

    def test_unshown_panel_requires_reason(self):
        self.data["omitted_panels"] = {}
        self.fails(contains="requires omitted_panels reason")

    def test_mapping_cannot_cross_results(self):
        self.data["slides"][4]["panel_ids"] = ["F1p2"]
        self.data["slides"][4]["takeaways"] = {"F1p2": "Synthetic wrong-result panel"}
        self.fails(contains="not mapped to its cited result")

    def test_csv_fields_and_values(self):
        self.rows[0]["n"] = ""
        self.fails(contains="empty n")
        with (self.project / "panel_evidence.csv").open("w", encoding="utf-8") as handle:
            handle.write("panel_id\nF1p1\n")
        self.assertEqual(self.check()[0], 1)

    def test_physical_pages_and_bbox(self):
        self.rows[0]["source_page"] = "0"
        self.rows[0]["source_bbox"] = "0,NaN,1,1"
        self.data["figures"][0]["page"] = True
        result = self.fails(contains="source_bbox")
        self.assertIn("positive", json.dumps(result))

    def test_final_rejects_pending_and_needs_review(self):
        for status in ("pending", "needs_review"):
            with self.subTest(status=status):
                self.rows[0]["qa_status"] = status
                self.fails(final=True, contains="requires pass")
        self.rows[0]["qa_status"] = "pending"
        self.save()
        self.assertEqual(self.check()[0], 0)

    def test_final_missing_qa(self):
        (self.project / "qa.json").unlink()
        self.fails(final=True, contains="Human QA record required")

    def test_final_requires_real_boolean_and_all_ids(self):
        self.qa["scientific_review"] = "true"
        self.qa["reviewed_slides"] = [1]
        self.qa["all_slides_reviewed"] = True
        put_json(self.project / "qa.json", self.qa)
        self.fails(final=True, contains="every slide ID")

    def test_final_critical_issue(self):
        self.data["issues"] = [{"severity": "critical", "status": "open", "description": "Synthetic unresolved issue"}]
        self.fails(final=True, contains="Unresolved critical issue")

    def test_pptx_missing_or_not_zip(self):
        self.pptx.write_bytes(b"not a zip")
        self.fails(final=True, contains="not a ZIP")
        self.pptx.unlink()
        self.fails(final=True, contains="missing")

    def test_fake_zip_is_not_pptx(self):
        with zipfile.ZipFile(self.pptx, "w") as archive:
            archive.writestr("anything.txt", "not PowerPoint")
        self.fails(final=True, contains="required PPTX")

    def test_xml_wellformed(self):
        make_pptx(self.pptx, 16, broken_xml=True)
        self.fails(final=True, contains="PPTX validation failed")

    def test_pptx_slide_count(self):
        make_pptx(self.pptx, 15)
        self.fails(final=True, contains="does not match plan")

    def test_crc_corruption(self):
        with zipfile.ZipFile(self.pptx) as archive:
            info = archive.getinfo("ppt/slides/slide1.xml")
            header_offset = info.header_offset
        with self.pptx.open("r+b") as handle:
            handle.seek(header_offset)
            header = handle.read(30)
            name_len, extra_len = struct.unpack_from("<HH", header, 26)
            handle.seek(header_offset + 30 + name_len + extra_len)
            first = handle.read(1)
            handle.seek(-1, 1)
            handle.write(bytes([first[0] ^ 1]))
        self.fails(final=True, contains="CRC")

    def test_friendly_malformed_project_and_cli(self):
        for value in ([1, 2], {"paper": []}, {"slides": [None]}, {"paper": {"source": 42}}):
            put_json(self.project / "project.json", value)
            code, result = self.check()
            self.assertEqual(code, 1)
            self.assertNotIn("Traceback", json.dumps(result))
        for args in ([], ["unknown"], ["seal", self.project, "--stage", "extract"], ["check", self.project, "--stage", "unknown"]):
            self.assertEqual(run_cli(*args)[0], 1)

    def stage_files(self):
        self.stage_root = self.root / "stages"
        self.stage_root.mkdir()
        for stage in ledger.DAG:
            (self.stage_root / f"{stage}.in").write_text(f"synthetic {stage} input", encoding="utf-8")
            (self.stage_root / f"{stage}.out").write_text(f"synthetic {stage} output", encoding="utf-8")

    def stage_seal(self, stage):
        return run_cli("seal", self.stage_root, "--stage", stage, "--inputs", f"{stage}.in", "--artifacts", f"{stage}.out")

    def stage_status(self):
        code, value = run_cli("status", self.stage_root)
        self.assertEqual(code, 0, value)
        return {stage: entry["state"] for stage, entry in value["stages"].items()}

    def seal_all(self):
        self.stage_files()
        for stage in ledger.DAG:
            self.assertEqual(self.stage_seal(stage)[0], 0)

    def test_receipt_missing_and_dependency_gate(self):
        self.stage_files()
        self.assertTrue(all(value == "missing" for value in self.stage_status().values()))
        self.assertEqual(self.stage_seal("plan")[0], 1)
        self.assertEqual(self.stage_seal("extract")[0], 0)
        self.assertEqual(self.stage_seal("plan")[0], 1)

    def test_source_change_not_mtime_and_recursive_downstream(self):
        self.seal_all()
        path = self.stage_root / "extract.in"
        before = path.stat()
        content = path.read_text(encoding="utf-8")
        path.write_text(content.replace("input", "INPUT"), encoding="utf-8")
        os.utime(path, ns=(before.st_atime_ns, before.st_mtime_ns))
        states = self.stage_status()
        self.assertEqual(states["extract"], "stale")
        self.assertEqual(states["read"], "fresh")
        self.assertTrue(all(states[stage] == "stale" for stage in ("plan", "author", "qa")))
        self.assertEqual(self.stage_seal("author")[0], 1)

    def test_dependency_reseal_changes_receipt_only_downstream(self):
        self.seal_all()
        self.assertEqual(self.stage_seal("read")[0], 0)
        states = self.stage_status()
        self.assertEqual(states["extract"], "fresh")
        self.assertEqual(states["read"], "fresh")
        self.assertEqual(states["plan"], "stale")
        self.assertEqual(states["qa"], "stale")

    def test_deleted_artifact_stales(self):
        self.seal_all()
        (self.stage_root / "plan.out").unlink()
        states = self.stage_status()
        self.assertEqual(states["plan"], "stale")
        self.assertEqual(states["author"], "stale")
        self.assertEqual(states["extract"], "fresh")

    def test_directory_add_delete_and_empty_subdirectory(self):
        self.stage_files()
        tree = self.stage_root / "tree"
        tree.mkdir()
        (tree / "old.txt").write_text("synthetic", encoding="utf-8")
        args = ("seal", self.stage_root, "--stage", "extract", "--inputs", "tree", "--artifacts", "extract.out")
        self.assertEqual(run_cli(*args)[0], 0)
        (tree / "new.txt").write_text("new", encoding="utf-8")
        self.assertEqual(self.stage_status()["extract"], "stale")
        self.assertEqual(run_cli(*args)[0], 0)
        (tree / "old.txt").unlink()
        self.assertEqual(self.stage_status()["extract"], "stale")
        self.assertEqual(run_cli(*args)[0], 0)
        (tree / "empty").mkdir()
        self.assertEqual(self.stage_status()["extract"], "stale")

    def test_project_directory_hash_excludes_all_receipts(self):
        self.stage_files()
        args = ("seal", self.stage_root, "--stage", "extract", "--inputs", ".", "--artifacts", "extract.out")
        self.assertEqual(run_cli(*args)[0], 0)
        self.assertEqual(self.stage_status()["extract"], "fresh")
        self.assertEqual(self.stage_seal("read")[0], 0)
        (self.stage_root / ".state" / "unrelated.json").write_text("unrelated state", encoding="utf-8")
        self.assertEqual(self.stage_status()["extract"], "fresh")
        self.assertEqual(self.stage_status()["read"], "fresh")
        self.assertEqual(run_cli("seal", self.stage_root, "--stage", "extract", "--inputs", ".state", "--artifacts", "extract.out")[0], 1)

    def test_external_absolute_input_receipt_is_relative(self):
        self.stage_files()
        external = self.root / "external-source.txt"
        external.write_text("synthetic external input", encoding="utf-8")
        code, result = run_cli("seal", self.stage_root, "--stage", "extract", "--inputs", external, "--artifacts", "extract.out")
        self.assertEqual(code, 0, result)
        receipt = json.loads((self.stage_root / ".state" / "extract.json").read_text(encoding="utf-8"))
        self.assertEqual(receipt["inputs"][0]["path"], "../external-source.txt")
        external.write_text("changed", encoding="utf-8")
        self.assertEqual(self.stage_status()["extract"], "stale")
        self.assertEqual(run_cli("seal", self.stage_root, "--stage", "extract", "--inputs", "extract.in", "--artifacts", external)[0], 1)

    def test_cross_drive_input_explicit_absolute_exception(self):
        self.stage_files()
        external = self.root / "cross-drive-source.txt"
        external.write_text("synthetic cross-drive source", encoding="utf-8")
        original_relpath = os.path.relpath

        def cross_drive_relpath(path, start):
            if Path(path) == external:
                raise ValueError("path is on mount C:, start on mount D:")
            return original_relpath(path, start)

        with mock.patch.object(ledger.os.path, "relpath", side_effect=cross_drive_relpath):
            code, result = run_cli("seal", self.stage_root, "--stage", "extract", "--inputs", external, "--artifacts", "extract.out")
            self.assertEqual(code, 0, result)
            receipt = json.loads((self.stage_root / ".state" / "extract.json").read_text(encoding="utf-8"))
            self.assertEqual(receipt["inputs"][0]["path"], external.as_posix())
            self.assertIs(receipt["inputs"][0]["external_absolute"], True)
            self.assertEqual(receipt["artifacts"][0]["path"], "extract.out")
            self.assertNotIn("external_absolute", receipt["artifacts"][0])
            self.assertEqual(self.stage_status()["extract"], "fresh")
            external.write_text("changed synthetic cross-drive source", encoding="utf-8")
            self.assertEqual(self.stage_status()["extract"], "stale")

    def test_compare_no_data(self):
        code, value = run_cli("compare")
        self.assertEqual(code, 0)
        self.assertFalse(value["measured"])
        self.assertNotIn("saved_tokens", value)

    def compare_usage(self, before, after):
        baseline, current = self.root / "baseline.json", self.root / "current.json"
        put_json(baseline, before)
        put_json(current, after)
        return run_cli("compare", "--baseline", baseline, "--current", current)

    def test_compare_totals_and_cache_inclusive(self):
        code, value = self.compare_usage({"input_tokens": 1000, "output_tokens": 200, "cached_input_tokens": 800}, {"input_tokens": 700, "output_tokens": 140, "cached_input_tokens": 600})
        self.assertEqual(code, 0)
        self.assertEqual(value["baseline"]["total_tokens"], 1200)
        self.assertEqual(value["current"]["total_tokens"], 840)
        self.assertEqual(value["baseline"]["uncached_input_tokens"], 200)
        self.assertEqual(value["saved_tokens"], 360)
        self.assertAlmostEqual(value["saved_fraction"], .3)

    def test_compare_normal_and_zero_baseline(self):
        code, value = self.compare_usage({"input_tokens": 100, "output_tokens": 20}, {"input_tokens": 90, "output_tokens": 10})
        self.assertEqual(code, 0)
        self.assertEqual(value["saved_tokens"], 20)
        code, value = self.compare_usage({"input_tokens": 0, "output_tokens": 0}, {"input_tokens": 1, "output_tokens": 1})
        self.assertEqual(code, 0)
        self.assertNotIn("saved_fraction", value)

    def test_compare_invalid_tokens(self):
        valid = {"input_tokens": 100, "output_tokens": 20}
        for invalid in ({"input_tokens": True, "output_tokens": 0}, {"input_tokens": 5, "output_tokens": 0, "cached_input_tokens": 6}, {"input_tokens": -1, "output_tokens": 1}, {"input_tokens": 1.5, "output_tokens": 1}, {"output_tokens": 1}):
            self.assertEqual(self.compare_usage(invalid, valid)[0], 1)


def main(argv=None):
    global WORKDIR
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workdir", required=True, help="Parent directory for temporary synthetic fixtures")
    args = parser.parse_args(argv)
    WORKDIR = Path(args.workdir).expanduser().resolve()
    WORKDIR.mkdir(parents=True, exist_ok=True)
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(LedgerTests)
    stream = io.StringIO()
    result = unittest.TextTestRunner(stream=stream, verbosity=1).run(suite)
    failures = [{"test": str(test), "detail": detail} for test, detail in result.failures + result.errors]
    print(json.dumps({"ok": result.wasSuccessful(), "tests_run": result.testsRun, "failures": failures,
                      "synthetic_fixtures_only": True, "limitation": "Tests validate the tool's structure/provenance checks only, not any real paper, scientific claims, visual quality or genuine Office rendering."}, ensure_ascii=True, separators=(",", ":")))
    return 0 if result.wasSuccessful() else 1


if __name__ == "__main__":
    sys.exit(main())
