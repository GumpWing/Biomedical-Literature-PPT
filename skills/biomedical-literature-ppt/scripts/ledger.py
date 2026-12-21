#!/usr/bin/env python3
"""Content-addressed biomedical presentation ledger. Python 3.10+, stdlib only.

This checks provenance/structure, never scientific truth or visual readability.
All command results (including argument failures) are one compact JSON object.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import os
from pathlib import Path
import posixpath
import re
import sys
import uuid
import xml.etree.ElementTree as ET
import zipfile
from collections import Counter

FIELDS = "panel_id figure_id label source_page caption_ref image_path result_ids chart_type axes_groups n statistics finding limitation source_bbox cleaning qa_status".split()
DAG = {"extract": [], "read": [], "plan": ["extract", "read"], "author": ["plan"], "qa": ["author"]}
ROLES = {"cover", "contents", "background", "framework", "result", "discussion", "protocol", "closing", "reference"}
REQUIRED_ROLES = {role: 1 for role in ("cover", "contents", "background", "framework", "discussion", "protocol")}
LIMITATION = "Structural/file/provenance checks only; original-paper verification, complete source-panel inventory confirmation, scientific review and rendered-slide visual inspection remain human responsibilities."


class LedgerError(Exception):
    pass


def integer(value):
    return isinstance(value, int) and not isinstance(value, bool)


def text(value):
    return isinstance(value, str) and bool(value.strip())


def inside(path, root):
    try:
        path.relative_to(root)
        return True
    except ValueError:
        return False


def load_json(path):
    try:
        with path.open("r", encoding="utf-8-sig") as handle:
            value = json.load(handle)
    except (OSError, ValueError) as exc:
        raise LedgerError(f"Cannot read JSON {path.name}: {exc}") from None
    if not isinstance(value, dict):
        raise LedgerError(f"{path.name} must contain a JSON object")
    return value


def project_dir(value, create=False):
    root = Path(value).expanduser().resolve()
    if create:
        root.mkdir(parents=True, exist_ok=True)
    if not root.is_dir():
        raise LedgerError("Project directory does not exist")
    return root


def source_path(root, value):
    if not text(value):
        raise LedgerError("Path must be a nonempty string")
    # Keep the referenced pathname (including symlinks) so retargeting is detectable.
    return Path(os.path.abspath(root / Path(value).expanduser()))


def relative_path(root, path):
    return Path(os.path.relpath(path, root)).as_posix()


def state_dir(root, create=False):
    state = root / ".state"
    if state.is_symlink() or not inside(state.resolve(), root) or (state.exists() and not state.is_dir()):
        raise LedgerError(".state must be a real directory inside the project")
    if create:
        state.mkdir(exist_ok=True)
    return state


def digest_bytes(value):
    return hashlib.sha256(value).hexdigest()


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")


def snapshot(path, excluded, ancestors=()):
    """Hash names, directory entries and file bytes; exclude only this project's receipts."""
    resolved = path.resolve()
    if inside(resolved, excluded):
        raise LedgerError("Receipt storage cannot be an input or artifact")
    if not path.exists():
        raise LedgerError(f"Missing path: {path}")
    if path.is_file():
        hasher = hashlib.sha256()
        size = 0
        with path.open("rb") as handle:
            for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                hasher.update(chunk)
                size += len(chunk)
        result = {"kind": "file", "sha256": hasher.hexdigest(), "bytes": size}
    elif path.is_dir():
        if resolved in ancestors:
            raise LedgerError(f"Directory symlink cycle: {path}")
        entries = []
        for child in sorted(path.iterdir(), key=lambda item: item.name):
            if inside(child.resolve(), excluded):
                continue
            entries.append({"name": child.name, "content": snapshot(child, excluded, ancestors + (resolved,))})
        result = {"kind": "directory", "sha256": digest_bytes(canonical(entries)), "entries": len(entries)}
    else:
        raise LedgerError(f"Unsupported file type: {path}")
    if path.is_symlink():
        result["link"] = os.readlink(path)
    return result


def snapshots(root, paths, artifacts=False):
    records = []
    seen = set()
    for value in paths:
        path = source_path(root, value)
        if artifacts and not inside(path.resolve(), root):
            raise LedgerError("Artifacts must be inside the project; external absolute sources belong in inputs")
        external_absolute = False
        try:
            relative = relative_path(root, path)
        except ValueError:
            # Windows cannot express C: sources relative to a D: project.
            # Only read-only inputs get this explicit, auditable exception.
            if artifacts:
                raise LedgerError("Artifacts must use project-relative paths") from None
            relative = path.as_posix()
            external_absolute = True
        if relative in seen:
            raise LedgerError(f"Duplicate path: {relative}")
        seen.add(relative)
        record = {"path": relative, **snapshot(path, state_dir(root))}
        if external_absolute:
            record["external_absolute"] = True
        records.append(record)
    return records


def init_project(root):
    template = {"schema_version": 1, "paper": {"id": "", "title": "", "source": ""},
                "constraints": {"max_slides": 50, "result_fraction_min": 0.6},
                "figures": [], "results": [], "slides": [], "omitted_panels": {}, "issues": []}
    created, preserved = [], []
    for name in ("project.json", "panel_evidence.csv"):
        target = root / name
        if target.exists() or target.is_symlink():
            preserved.append(name)
            continue
        # Exclusive creation, including against concurrent init. No existing file is truncated.
        try:
            with target.open("x", encoding="utf-8", newline="") as handle:
                if name.endswith("json"):
                    json.dump(template, handle, ensure_ascii=False, indent=2)
                    handle.write("\n")
                else:
                    csv.writer(handle).writerow(FIELDS)
            created.append(name)
        except FileExistsError:
            preserved.append(name)
    return {"ok": True, "command": "init", "created": created, "preserved": preserved}


def statuses(root):
    state = state_dir(root)
    memo = {}

    def inspect(stage):
        if stage in memo:
            return memo[stage]
        path = state / f"{stage}.json"
        if not path.exists():
            memo[stage] = {"state": "missing", "reasons": ["No receipt"]}
            return memo[stage]
        reasons = []
        try:
            if path.is_symlink() or not inside(path.resolve(), root):
                raise LedgerError("Receipt must be a regular project file")
            raw = path.read_bytes()
            receipt = load_json(path)
            if not integer(receipt.get("schema_version")) or receipt["schema_version"] != 1 or receipt.get("stage") != stage or not text(receipt.get("seal_id")):
                raise LedgerError("Invalid receipt identity")
            if not isinstance(receipt.get("dependencies"), dict) or set(receipt["dependencies"]) != set(DAG[stage]):
                raise LedgerError("Invalid dependency receipt map")
            for group in ("inputs", "artifacts"):
                previous = receipt.get(group)
                if not isinstance(previous, list) or not previous or any(not isinstance(item, dict) or not text(item.get("path")) for item in previous):
                    raise LedgerError(f"Invalid or empty receipt {group}")
                current = snapshots(root, [item["path"] for item in previous], artifacts=(group == "artifacts"))
                if current != previous:
                    reasons.append(f"{group} content changed")
            for dep in DAG[stage]:
                result = inspect(dep)
                if result["state"] != "fresh":
                    reasons.append(f"Dependency {dep} is {result['state']}")
                if result.get("receipt_sha256") != receipt["dependencies"].get(dep):
                    reasons.append(f"Dependency {dep} receipt changed")
            result = {"state": "stale" if reasons else "fresh", "reasons": reasons, "receipt_sha256": digest_bytes(raw)}
        except (LedgerError, OSError, ValueError, RecursionError) as exc:
            result = {"state": "stale", "reasons": [str(exc)]}
        memo[stage] = result
        return result

    return {stage: inspect(stage) for stage in DAG}


def seal(root, stage, inputs, artifacts):
    if not inputs or not artifacts:
        raise LedgerError("seal requires at least one input and one artifact")
    states = statuses(root)
    for dep in DAG[stage]:
        if states[dep]["state"] != "fresh":
            raise LedgerError(f"Cannot seal {stage}: dependency {dep} is {states[dep]['state']}")
    receipt = {"schema_version": 1, "stage": stage, "seal_id": uuid.uuid4().hex,
               "dependencies": {dep: states[dep]["receipt_sha256"] for dep in DAG[stage]},
               "inputs": snapshots(root, inputs), "artifacts": snapshots(root, artifacts, artifacts=True)}
    state = state_dir(root, create=True)
    target = state / f"{stage}.json"
    if target.is_symlink():
        raise LedgerError("Refusing to replace symlink receipt")
    temporary = state / f".{stage}-{uuid.uuid4().hex}.tmp"
    try:
        with temporary.open("xb") as handle:
            handle.write(canonical(receipt) + b"\n")
        os.replace(temporary, target)
    finally:
        if temporary.exists():
            temporary.unlink()
    return {"ok": True, "command": "seal", "stage": stage, "state": "fresh",
            "receipt": relative_path(root, target), "limitation": LIMITATION}


class Checker:
    def __init__(self, root):
        self.root = root
        self.errors = []

    def require(self, condition, message):
        if not condition:
            self.errors.append(message)
        return bool(condition)

    def obj(self, value, label):
        if not self.require(isinstance(value, dict), f"{label} must be an object"):
            return {}
        return value

    def array(self, value, label):
        if not self.require(isinstance(value, list), f"{label} must be an array"):
            return []
        return value

    def ids(self, value, label, nonempty=False):
        values = self.array(value, label)
        if not self.require(all(text(item) for item in values), f"{label} must contain nonempty string IDs"):
            return []
        self.require(len(values) == len(set(values)), f"{label} contains duplicate IDs")
        if nonempty:
            self.require(bool(values), f"{label} must not be empty")
        return values

    def strings(self, item, names, label):
        for name in names:
            self.require(text(item.get(name)), f"{label}.{name} must be nonempty")

    def file(self, value, label):
        try:
            path = source_path(self.root, value)
            self.require(path.is_file(), f"{label} file does not exist: {value}")
        except (LedgerError, OSError, ValueError) as exc:
            self.errors.append(f"{label}: {exc}")

    def unique(self, objects, label):
        mapped = {}
        for index, value in enumerate(objects):
            item = self.obj(value, f"{label}[{index}]")
            key = item.get("id")
            if not self.require(text(key), f"{label}[{index}].id must be nonempty"):
                continue
            self.require(key not in mapped, f"Duplicate {label} id: {key}")
            mapped[key] = item
        return mapped

    def csv_rows(self):
        try:
            with (self.root / "panel_evidence.csv").open("r", encoding="utf-8-sig", newline="") as handle:
                reader = csv.DictReader(handle, strict=True)
                names = reader.fieldnames or []
                self.require(len(names) == len(set(names)), "CSV has duplicate field names")
                self.require(set(FIELDS).issubset(names), "CSV missing fields: " + ",".join(sorted(set(FIELDS) - set(names))))
                rows = []
                for number, row in enumerate(reader, 2):
                    self.require(None not in row and all(value is not None for value in row.values()), f"CSV row {number} has wrong field count")
                    rows.append({name: (row.get(name) or "").strip() for name in FIELDS})
                return rows
        except (OSError, UnicodeError, csv.Error) as exc:
            self.errors.append(f"Cannot read panel_evidence.csv: {exc}")
            return []

    def check(self, stage, pptx):
        project = load_json(self.root / "project.json")
        self.require(integer(project.get("schema_version")) and project["schema_version"] == 1, "schema_version must be integer 1")
        paper = self.obj(project.get("paper"), "paper")
        self.strings(paper, ("id", "title", "source"), "paper")
        self.file(paper.get("source"), "paper.source")
        constraints = self.obj(project.get("constraints"), "constraints")
        maximum = constraints.get("max_slides")
        fraction = constraints.get("result_fraction_min")
        self.require(integer(maximum) and maximum > 0, "constraints.max_slides must be a positive integer")
        valid_fraction = isinstance(fraction, (int, float)) and not isinstance(fraction, bool) and math.isfinite(fraction) and 0 <= fraction <= 1
        self.require(valid_fraction, "constraints.result_fraction_min must be in [0,1]")
        figures = self.unique(self.array(project.get("figures"), "figures"), "figures")
        results = self.unique(self.array(project.get("results"), "results"), "results")
        self.require(bool(figures), "figures must not be empty")
        self.require(bool(results), "results must not be empty")
        panels = {}
        for fid, figure in figures.items():
            self.require(figure.get("kind") in ("main", "extended", "supplementary"), f"{fid}.kind is invalid")
            page = figure.get("page")
            self.require(integer(page) and page > 0, f"{fid}.page must be a positive physical PDF page")
            self.file(figure.get("whole_path"), f"{fid}.whole_path")
            for pid in self.ids(figure.get("panel_ids"), f"{fid}.panel_ids", True):
                self.require(pid not in panels, f"Panel {pid} declared in more than one figure")
                panels[pid] = fid
        rows = self.csv_rows()
        csv_panels = {}
        row_results = {}
        for row in rows:
            pid = row["panel_id"]
            self.require(bool(pid), "CSV panel_id is empty")
            self.require(pid not in csv_panels, f"Duplicate CSV panel: {pid}")
            csv_panels[pid] = row
            for field in FIELDS:
                if field not in ("label", "result_ids"):
                    self.require(text(row[field]), f"Panel {pid}: empty {field}")
            self.require(pid in panels, f"CSV panel {pid} is not in figure panel inventory")
            self.require(panels.get(pid) == row["figure_id"], f"Panel {pid} figure_id does not match inventory")
            self.require(bool(re.fullmatch(r"[1-9]\d*", row["source_page"])), f"Panel {pid}: source_page must be positive integer")
            self.file(row["image_path"], f"Panel {pid}.image_path")
            try:
                bbox = [float(part.strip()) for part in row["source_bbox"].split(",")]
                valid = len(bbox) == 4 and all(math.isfinite(v) for v in bbox) and 0 <= bbox[0] < bbox[2] and 0 <= bbox[1] < bbox[3]
            except ValueError:
                valid = False
            self.require(valid, f"Panel {pid}: source_bbox must be finite x0,y0,x1,y1 with x0<x1,y0<y1 and nonnegative origin")
            self.require(row["qa_status"] in ("pending", "pass", "needs_review"), f"Panel {pid}: invalid qa_status")
            if stage == "final":
                self.require(row["qa_status"] == "pass", f"Panel {pid}: final QA requires pass, not pending/needs_review")
            rids = [part.strip() for part in row["result_ids"].split(";") if part.strip()]
            self.require(len(rids) == len(set(rids)), f"Panel {pid}: duplicate result_ids")
            self.require(set(rids).issubset(results), f"Panel {pid}: unknown result_ids")
            row_results[pid] = set(rids)
        self.require(set(panels) == set(csv_panels), "Figure panel inventory and CSV panel set differ")
        result_panels = {}
        for rid, result in results.items():
            self.strings(result, ("big_id", "big_title", "title", "source_ref"), rid)
            pids = self.ids(result.get("panel_ids"), f"{rid}.panel_ids")
            result_panels[rid] = set(pids)
            if not pids:
                self.require(text(result.get("no_figure_reason")), f"{rid}: no_figure_reason required for a result without panels")
            for pid in pids:
                self.require(pid in panels, f"{rid}: unknown panel {pid}")
                self.require(rid in row_results.get(pid, set()), f"{rid}/{pid}: CSV result mapping missing")
        for pid, rids in row_results.items():
            for rid in rids:
                self.require(pid in result_panels.get(rid, set()), f"{pid}/{rid}: CSV and result panel mapping disagree")
        slides = self.array(project.get("slides"), "slides")
        self.require(bool(slides), "slides must not be empty")
        if integer(maximum):
            self.require(len(slides) <= maximum, "Slide count exceeds constraints.max_slides")
        counts = Counter()
        shown, covered, order = set(), set(), []
        slide_ids = []
        result_indices = {rid: index for index, rid in enumerate(results)}
        for index, value in enumerate(slides, 1):
            slide = self.obj(value, f"slide {index}")
            sid = slide.get("id")
            self.require(integer(sid) and sid == index, f"slide {index}: id must be consecutive integer in presentation order")
            if integer(sid):
                slide_ids.append(sid)
            role = slide.get("role")
            valid_role = isinstance(role, str) and role in ROLES
            self.require(valid_role, f"slide {index}: invalid role")
            if valid_role:
                counts[role] += 1
            if role != "result":
                self.strings(slide, ("title",), f"slide {index}")
            pids = self.ids(slide.get("panel_ids"), f"slide {index}.panel_ids")
            self.require(len(pids) <= 6, f"slide {index}: at most 6 panels allowed")
            self.require(set(pids).issubset(panels), f"slide {index}: unknown panel")
            shown.update(pids)
            takeaways = self.obj(slide.get("takeaways"), f"slide {index}.takeaways")
            self.require(set(takeaways) == set(pids), f"slide {index}: takeaways must explicitly map exactly each displayed panel ID")
            for pid in pids:
                self.require(text(takeaways.get(pid)), f"slide {index}/{pid}: missing per-panel takeaway")
            if role == "cover" and text(paper.get("title")):
                normalize = lambda value: " ".join(value.split()).casefold()
                self.require(text(slide.get("title")) and normalize(paper["title"]) in normalize(slide.get("title", "")), f"slide {index}: cover omits the complete paper title")
            if role == "result":
                self.strings(slide, ("big_title", "small_title", "technique", "source_ref"), f"slide {index}")
                rids = self.ids(slide.get("result_ids"), f"slide {index}.result_ids", True)
                self.require(set(rids).issubset(results), f"slide {index}: unknown result ID")
                allowed = set().union(*(result_panels.get(rid, set()) for rid in rids)) if rids else set()
                self.require(set(pids).issubset(allowed), f"slide {index}: displayed panel not mapped to its cited result(s)")
                self.require(bool(pids) or (bool(rids) and all(rid in results and not result_panels[rid] and text(results[rid].get("no_figure_reason")) for rid in rids)), f"slide {index}: result slide requires 1-6 panels, except documented no-figure results")
                for rid in rids:
                    if rid in results:
                        order.append(result_indices[rid])
                        covered.add(rid)
        self.require(order == sorted(order), "Result slides violate original result order")
        self.require(covered == set(results), "Result slides do not cover every result")
        self.require(counts["result"] > len(slides) / 2, "Result slides must exceed half of all slides")
        if valid_fraction and slides:
            self.require(counts["result"] / len(slides) >= fraction, "Result fraction is below constraints.result_fraction_min")
        requirements = dict(REQUIRED_ROLES)
        if "role_requirements" in constraints:
            overrides = self.obj(constraints["role_requirements"], "constraints.role_requirements")
            for role, minimum in overrides.items():
                if self.require(role in ROLES and integer(minimum) and minimum >= 0, f"role_requirements.{role} must be a nonnegative integer for a known role"):
                    requirements[role] = minimum
        requirements["cover"] = max(1, requirements.get("cover", 1))
        for role, minimum in requirements.items():
            self.require(counts[role] >= minimum, f"Missing required role {role}: need {minimum}")
        omitted = self.obj(project.get("omitted_panels"), "omitted_panels")
        self.require(set(omitted).issubset(panels), "omitted_panels contains unknown panel ID")
        self.require(not (set(omitted) & shown), "Displayed panels must not also be marked omitted")
        for pid in set(panels) - shown:
            self.require(text(omitted.get(pid)), f"Unshown panel {pid} requires omitted_panels reason")
        for pid, reason in omitted.items():
            self.require(text(reason), f"Omitted panel {pid} has no reason")
        issues = self.array(project.get("issues"), "issues")
        for index, value in enumerate(issues):
            issue = self.obj(value, f"issues[{index}]")
            if stage == "final" and issue.get("severity") == "critical":
                self.require(issue.get("resolved") is True or issue.get("status") in ("resolved", "closed", "fixed"), f"Unresolved critical issue {index}")
        if stage == "final":
            self.final_qa(slide_ids)
            if not pptx:
                self.errors.append("final requires --pptx")
            else:
                try:
                    check_pptx(source_path(self.root, pptx), len(slides))
                except (LedgerError, OSError, ValueError, zipfile.BadZipFile, ET.ParseError) as exc:
                    self.errors.append(f"PPTX validation failed: {exc}")
        return {"ok": not self.errors, "command": "check", "stage": stage, "errors": self.errors,
                "counts": {"figures": len(figures), "panels": len(csv_panels), "results": len(results), "slides": len(slides), "result_slides": counts["result"]}, "limitation": LIMITATION}

    def final_qa(self, slide_ids):
        try:
            qa = load_json(self.root / "qa.json")
        except LedgerError as exc:
            self.errors.append(f"Human QA record required: {exc}")
            return
        self.require(qa.get("scientific_review") is True, "qa.scientific_review must be true after human review")
        self.require(qa.get("visual_review") is True, "qa.visual_review must be true after human review")
        reviewed = qa.get("reviewed_slides")
        valid = isinstance(reviewed, list) and all(integer(sid) for sid in reviewed)
        self.require(valid and len(reviewed) == len(slide_ids) and set(reviewed) == set(slide_ids), "qa.reviewed_slides must explicitly contain every slide ID once")


def check_pptx(path, expected):
    if not path.is_file() or not zipfile.is_zipfile(path):
        raise LedgerError("File is missing or not a ZIP/PPTX package")
    p = "http://schemas.openxmlformats.org/presentationml/2006/main"
    r = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
    relns = "http://schemas.openxmlformats.org/package/2006/relationships"
    ctns = "http://schemas.openxmlformats.org/package/2006/content-types"
    with zipfile.ZipFile(path) as archive:
        names = archive.namelist()
        if len(names) != len(set(names)):
            raise LedgerError("Duplicate ZIP members")
        required = {"[Content_Types].xml", "_rels/.rels", "ppt/presentation.xml", "ppt/_rels/presentation.xml.rels"}
        if not required.issubset(names):
            raise LedgerError("Missing required PPTX package parts")
        if len(names) > 20000 or sum(info.file_size for info in archive.infolist()) > 512 * 1024 * 1024:
            raise LedgerError("PPTX exceeds safe validation size")
        bad = archive.testzip()
        if bad:
            raise LedgerError(f"ZIP CRC failure: {bad}")
        documents = {}
        for name in names:
            if name.endswith((".xml", ".rels")):
                info = archive.getinfo(name)
                if info.file_size > 16 * 1024 * 1024:
                    raise LedgerError(f"XML part too large: {name}")
                raw = archive.read(name)
                if b"<!DOCTYPE" in raw.upper() or b"<!ENTITY" in raw.upper():
                    raise LedgerError("DTD/entities are not allowed in PPTX XML")
                documents[name] = ET.fromstring(raw)
        types = documents["[Content_Types].xml"]
        if types.tag != f"{{{ctns}}}Types":
            raise LedgerError("Invalid content-types root")
        overrides = {item.get("PartName"): item.get("ContentType") for item in types.findall(f"{{{ctns}}}Override")}
        if overrides.get("/ppt/presentation.xml") != "application/vnd.openxmlformats-officedocument.presentationml.presentation.main+xml":
            raise LedgerError("Not a PowerPoint presentation content type")
        root_rels = documents["_rels/.rels"]
        if root_rels.tag != f"{{{relns}}}Relationships" or not any(item.get("Type") == r + "/officeDocument" and item.get("Target") in ("ppt/presentation.xml", "/ppt/presentation.xml") and item.get("TargetMode") != "External" for item in root_rels):
            raise LedgerError("Missing presentation officeDocument relationship")
        presentation = documents["ppt/presentation.xml"]
        if presentation.tag != f"{{{p}}}presentation":
            raise LedgerError("Invalid presentation XML root")
        slide_list = presentation.find(f"{{{p}}}sldIdLst")
        slides = [] if slide_list is None else slide_list.findall(f"{{{p}}}sldId")
        if len(slides) != expected:
            raise LedgerError(f"PPTX slide count {len(slides)} does not match plan {expected}")
        relationships = documents["ppt/_rels/presentation.xml.rels"]
        if relationships.tag != f"{{{relns}}}Relationships":
            raise LedgerError("Invalid presentation relationships root")
        rels = {}
        for item in relationships:
            if not item.get("Id") or item.get("Id") in rels:
                raise LedgerError("Missing/duplicate relationship ID")
            rels[item.get("Id")] = item
        used, ids, targets = set(), set(), set()
        for slide in slides:
            rid, sid = slide.get(f"{{{r}}}id"), slide.get("id")
            if not rid or rid in used or not sid or sid in ids or rid not in rels:
                raise LedgerError("Missing/duplicate slide identity or relationship")
            used.add(rid)
            ids.add(sid)
            rel = rels[rid]
            if rel.get("Type") != r + "/slide" or rel.get("TargetMode") == "External" or not rel.get("Target"):
                raise LedgerError("Invalid slide relationship")
            target = rel.get("Target").replace("\\", "/")
            target = posixpath.normpath(target.lstrip("/") if target.startswith("/") else posixpath.join("ppt", target))
            if not target.startswith("ppt/slides/") or target in targets or target not in documents or documents[target].tag != f"{{{p}}}sld":
                raise LedgerError("Missing/invalid/duplicate slide XML target")
            if overrides.get("/" + target) != "application/vnd.openxmlformats-officedocument.presentationml.slide+xml":
                raise LedgerError("Missing slide content type")
            targets.add(target)
        actual = {name for name in names if re.fullmatch(r"ppt/slides/slide\d+\.xml", name)}
        if targets != actual:
            raise LedgerError("Package slide parts and presentation references differ")


def usage(path):
    item = load_json(Path(path).expanduser().resolve())
    values = {key: item.get(key, 0 if key == "cached_input_tokens" else None) for key in ("input_tokens", "output_tokens", "cached_input_tokens")}
    if not all(integer(value) and value >= 0 for value in values.values()):
        raise LedgerError("Usage tokens must be nonnegative integers (booleans are not accepted)")
    if values["cached_input_tokens"] > values["input_tokens"]:
        raise LedgerError("cached_input_tokens cannot exceed input_tokens")
    values["total_tokens"] = values["input_tokens"] + values["output_tokens"]
    values["uncached_input_tokens"] = values["input_tokens"] - values["cached_input_tokens"]
    return values


def compare(baseline, current):
    result = {"ok": True, "command": "compare", "measured": False,
              "limitation": "Only supplied measured tokens; input includes cached input. Quality/model/material comparability is a human prerequisite; uncached input is not total token usage."}
    if not baseline and not current:
        result["reason"] = "No measured baseline/current usage supplied; savings not calculated"
        return result
    if not baseline or not current:
        raise LedgerError("Provide both --baseline and --current, or neither")
    before, after = usage(baseline), usage(current)
    result.update({"measured": True, "baseline": before, "current": after})
    if before["total_tokens"] > 0:
        saved = before["total_tokens"] - after["total_tokens"]
        result.update({"saved_tokens": saved, "saved_fraction": saved / before["total_tokens"]})
    else:
        result["reason"] = "Baseline total is zero; savings not calculated"
    return result


class JSONParser(argparse.ArgumentParser):
    def error(self, message):
        raise LedgerError(message)


def main(argv=None):
    parser = JSONParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True, parser_class=JSONParser)
    for name in ("init", "status", "check", "seal"):
        cmd = sub.add_parser(name)
        cmd.add_argument("project")
        if name == "check":
            cmd.add_argument("--stage", choices=("plan", "final"), default="plan")
            cmd.add_argument("--pptx")
        elif name == "seal":
            cmd.add_argument("--stage", choices=tuple(DAG), required=True)
            cmd.add_argument("--inputs", nargs="+", required=True)
            cmd.add_argument("--artifacts", nargs="+", required=True)
    cmd = sub.add_parser("compare")
    cmd.add_argument("--baseline")
    cmd.add_argument("--current")
    try:
        args = parser.parse_args(argv)
        if args.command == "compare":
            result = compare(args.baseline, args.current)
        else:
            root = project_dir(args.project, create=(args.command == "init"))
            if args.command == "init":
                result = init_project(root)
            elif args.command == "status":
                result = {"ok": True, "command": "status", "stages": statuses(root), "limitation": LIMITATION}
            elif args.command == "seal":
                result = seal(root, args.stage, args.inputs, args.artifacts)
            else:
                result = Checker(root).check(args.stage, args.pptx)
    except Exception as exc:
        # Malformed/unexpected inputs must not expose a traceback to a CLI user.
        result = {"ok": False, "error": f"{type(exc).__name__}: {exc}", "limitation": LIMITATION}
    result["automated_checks_only"] = True
    result["manual_claims_not_independently_verified"] = True
    print(json.dumps(result, ensure_ascii=True, separators=(",", ":"), allow_nan=False))
    return 0 if result.get("ok") else 1


if __name__ == "__main__":
    sys.exit(main())
