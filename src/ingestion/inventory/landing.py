"""Versioned, all-or-nothing supplier drops for one local WSL project."""

from contextlib import contextmanager
import fcntl
import json
from time import perf_counter

from ingestion.records import CheckFailed
from ingestion.snapshot import RAW, REPORTS, manifest_path, now, save
from .files import (MAX_SIZE, canonical, catalog, controls, digest, identify, parse,
                    reconcile, require)


@contextmanager
def exclusive(raw):
    directory = raw / "inventory"
    directory.mkdir(parents=True, exist_ok=True)
    with (directory / ".lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield


def quality(rows, output):
    import pandas as pd
    from validation.expectations.inventory import inventory_expectations
    from validation.runner import validate_dataframe

    checks = inventory_expectations()
    result, docs = validate_dataframe(
        pd.DataFrame.from_records(rows, coerce_float=False), dataset="raw_inventory",
        expectations=checks, output_dir=output,
    )
    require(result.success and result.statistics["successful_expectations"] == len(checks),
            "Inventory GX failure")
    return {"rows": len(rows), "passed": len(checks), "docs": docs.relative_to(output).as_posix()}


def read_payload(path):
    require(path.is_file() and not path.is_symlink(), "Expected a regular delivery file")
    with path.open("rb") as stream:
        data = stream.read(MAX_SIZE + 1)
    require(0 < len(data) <= MAX_SIZE, "Empty or oversized source")
    return data


def classify(versions, name, signature):
    supplier, day, version = identify(name)
    known = versions.get((supplier, day), {})
    if version in known:
        require(known[version]["content_sha256"] == signature,
                "Same supplier, day and version with different data")
        return "duplicate"
    require(version == len(known) + 1, "Missing earlier delivery version")
    if known:
        return "correction"
    if any(s == supplier and d > day for s, d in versions):
        return "late"
    return "new"


def remember(versions, entry):
    supplier, day, version = identify(entry["name"])
    versions.setdefault((supplier, day), {})[version] = entry


def artifacts(folder, name):
    return folder / name, folder / (name + ".jsonl")


def audit(raw, base, products):
    """Replay successful manifests. Recheck original bytes, rows, totals and versions."""
    versions = {}
    root = raw / "inventory" / base
    manifests = []
    for manifest in (raw / "_runs").glob("*/manifest.json"):
        report = json.loads(manifest.read_text(encoding="utf-8"))
        if (report.get("mode") == "inventory" and report.get("base_run_id") == base
                and report.get("status") == "PASS"):
            require(manifest_path(raw, report["run_id"]) == manifest, "Run ID mismatch")
            manifests.append(report)
    for number, report in enumerate(sorted(manifests, key=lambda item: item["sequence"]), 1):
        require(number == report["sequence"], "Inventory history gap")
        folder = root / report["run_id"]
        require(folder.is_dir() and report["deliveries"], "Missing delivery folder or metadata")
        require(report["version"] == 1 and report["boundary"] == "supplier_to_raw",
                "Unknown inventory report")
        total, units, files, seen = 0, 0, set(), set()
        for entry in report["deliveries"]:
            name = entry["name"]
            supplier, day, version = identify(name)
            require((entry["supplier"], entry["date"], entry["version"]) == (supplier, day, version)
                    and (supplier, day) not in seen, "Invalid delivery identity")
            seen.add((supplier, day))
            kind = classify(versions, name, entry["content_sha256"])
            require(kind == entry["kind"], "Version history mismatch")
            if kind == "duplicate":
                require(entry["source"] == versions[supplier, day][version]["source"],
                        "Duplicate controls changed")
                continue
            original, normalized = artifacts(folder, name)
            payload = read_payload(original)
            require(digest(payload) == entry["original_sha256"], "Original file changed")
            expected = parse(name, payload, products)
            require(digest(canonical(expected)) == entry["content_sha256"]
                    == digest(read_payload(normalized)), "Normalized file changed")
            actual = reconcile(expected, normalized)
            require(controls(expected) == entry["source"] == entry["raw"] == controls(actual),
                    "Manifest control mismatch")
            remember(versions, entry)
            total += len(actual)
            units += entry["raw"]["units"]
            files.update([original.name, normalized.name])
        require({p.name for p in folder.iterdir()} == files, "Unexpected artifacts")
        require(report["written"] == total and report["written_units"] == units,
                "Delivery totals mismatch")
        require((not total and report["gx"] is None) or (total and
                report["gx"]["rows"] == total and report["gx"]["passed"] == 9),
                "Incomplete GX evidence")
    # Fail closed if a run directory loses its manifest. A RUNNING or failed
    # attempt is retained for investigation and never enters the accepted set.
    if root.exists():
        for folder in root.iterdir():
            manifest = manifest_path(raw, folder.name)
            require(manifest.is_file(), "Missing inventory manifest")
            report = json.loads(manifest.read_text(encoding="utf-8"))
            require(report.get("base_run_id") == base and report.get("mode") == "inventory"
                    and report.get("status") in {"RUNNING", "ERROR", "FAIL", "PASS"},
                    "Inconsistent inventory manifest")
    return versions, len(manifests)


def verify(base, raw=RAW):
    products = catalog(raw, base)
    with exclusive(raw):
        versions, runs = audit(raw, base, products)
        require(runs > 0, "No committed inventory deliveries")
        current = [items[max(items)] for items in versions.values()]
        latest = max(d for _, d in versions)
        return {
            "runs": runs,
            "accepted_files": sum(map(len, versions.values())),
            "supplier_days": len(current),
            "current_rows": sum(entry["raw"]["rows"] for entry in current),
            "current_units_across_days": sum(entry["raw"]["units"] for entry in current),
            "latest_date": latest,
            "latest_day_units": sum(items[max(items)]["raw"]["units"]
                                    for (_, day), items in versions.items()
                                    if day == latest),
        }


def ingest(base, folder, run_id, *, raw=RAW, reports=REPORTS, validate=quality):
    path = manifest_path(raw, run_id)
    manifest_path(raw, base)
    start = perf_counter()
    with exclusive(raw):
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=False)
        report = {"version": 1, "mode": "inventory", "boundary": "supplier_to_raw",
                  "run_id": run_id, "base_run_id": base, "started_at": now(),
                  "status": "RUNNING", "stage": "catalog", "deliveries": []}
        save(path, report)
        try:
            products = catalog(raw, base)
            report["stage"] = "history"
            versions, count = audit(raw, base, products)
            report["sequence"] = count + 1
            report["stage"] = "delivery"
            files = sorted(f for f in folder.iterdir() if not f.name.endswith(":Zone.Identifier"))
            require(0 < len(files) <= 64, "Expected 1 to 64 supplier files")
            schedule = json.loads((folder.parent / "deliveries.json").read_text(encoding="utf-8"))
            require([f.name for f in files] == schedule.get(folder.name),
                    "Missing or unexpected delivery file")
            target = raw / "inventory" / base / run_id
            target.mkdir(mode=0o700, parents=True, exist_ok=False)
            seen, accepted = set(), []
            for source in files:
                name = source.name
                supplier, day, version = identify(name)
                require((supplier, day) not in seen, "Send one version per supplier-day per run")
                seen.add((supplier, day))
                report["stage"] = f"validate {name}"
                payload = read_payload(source)
                expected = parse(name, payload, products)
                content = canonical(expected)
                kind = classify(versions, name, digest(content))
                entry = {"name": name, "supplier": supplier, "date": day, "version": version,
                         "kind": kind, "original_sha256": digest(payload),
                         "content_sha256": digest(content), "source": controls(expected)}
                report["deliveries"].append(entry)
                if kind == "duplicate":
                    continue
                original, normalized = artifacts(target, name)
                with original.open("xb") as out:
                    out.write(payload)
                with normalized.open("xb") as out:
                    out.write(content)
                require(original.read_bytes() == payload and normalized.read_bytes() == content,
                        "File copy mismatch")
                actual = reconcile(expected, normalized)
                entry["raw"] = controls(actual)
                accepted.extend(actual)
                remember(versions, entry)
            report["stage"] = "quality"
            report["written"] = len(accepted)
            report["written_units"] = controls(accepted)["units"]
            report["gx"] = validate(accepted, reports / f"inventory-{run_id}") if accepted else None
            if accepted:
                require(report["gx"]["rows"] == len(accepted) and report["gx"]["passed"] == 9,
                        "Missing inventory quality results")
            report.update(status="PASS", stage="complete", finished_at=now(),
                          duration_seconds=round(perf_counter() - start, 4))
            save(path, report)
            return report
        except Exception as exc:
            report.update(status="FAIL" if isinstance(exc, CheckFailed) else "ERROR",
                          error_type=type(exc).__name__, finished_at=now(),
                          duration_seconds=round(perf_counter() - start, 4))
            save(path, report)
            raise
