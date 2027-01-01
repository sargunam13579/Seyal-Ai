"""
Seyal AI Built-In Plugin: Tabular Data Analyst (CSV / TSV / JSON).
"""

from __future__ import annotations

import csv
import json
import statistics
from collections import Counter
from pathlib import Path
from typing import Any

PLUGIN_META = {
    "id": "data_analyst",
    "name": "Data Analyst",
    "description": "Compute quick stats (rows, columns, missing values, mean/median, top values) on CSV/TSV/JSON files.",
    "version": "1.0.0",
    "category": "plugins",
    "keywords": ["analyze csv", "data analysis", "csv stats", "json analysis"],
}

TOOL_SCHEMA = {
    "name": "analyze_tabular_data",
    "description": "Analyze a local CSV, TSV, or JSON file and return summary statistics.",
    "parameters": {
        "type": "object",
        "properties": {
            "file_path": {"type": "string", "description": "Path to a CSV, TSV, or JSON file."},
            "max_cols": {"type": "integer", "description": "Maximum columns to profile (default: 15)."},
        },
        "required": ["file_path"],
    },
}


def _load_rows(path: Path) -> list[dict[str, Any]]:
    suffix = path.suffix.lower()
    if suffix == ".json":
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, list):
            return [r for r in data if isinstance(r, dict)]
        if isinstance(data, dict):
            for val in data.values():
                if isinstance(val, list) and val and isinstance(val[0], dict):
                    return val
            return [data]
        return []
    delim = "\t" if suffix == ".tsv" else ","
    with open(path, encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f, delimiter=delim))


def run(file_path: str = "", max_cols: int = 15, **kwargs: Any) -> dict[str, Any]:
    path = Path(file_path)
    if not file_path or not path.exists() or not path.is_file():
        return {"success": False, "message": f"Data file not found: '{file_path}'."}

    try:
        rows = _load_rows(path)
    except Exception as exc:
        return {"success": False, "message": f"Could not parse '{path.name}': {exc}"}

    if not rows:
        return {"success": True, "message": f"'{path.name}' has 0 rows.", "row_count": 0, "columns": []}

    cols = list(rows[0].keys())[: max(1, int(max_cols or 15))]
    profile: dict[str, dict[str, Any]] = {}
    for col in cols:
        values = [r.get(col) for r in rows]
        non_empty = [v for v in values if v is not None and str(v).strip() != ""]
        missing = len(values) - len(non_empty)
        nums: list[float] = []
        for v in non_empty:
            try:
                nums.append(float(str(v).replace(",", "").strip()))
            except ValueError:
                pass
        if non_empty and len(nums) == len(non_empty):
            profile[col] = {
                "type": "numeric",
                "missing": missing,
                "min": round(min(nums), 3),
                "max": round(max(nums), 3),
                "mean": round(statistics.fmean(nums), 3),
                "median": round(statistics.median(nums), 3),
            }
        else:
            top = Counter(str(v).strip() for v in non_empty).most_common(3)
            profile[col] = {
                "type": "categorical",
                "missing": missing,
                "unique": len({str(v).strip() for v in non_empty}),
                "top": [{"value": k, "count": c} for k, c in top],
            }

    return {
        "success": True,
        "message": f"Analyzed '{path.name}': {len(rows)} row(s), {len(cols)} column(s).",
        "file": str(path),
        "row_count": len(rows),
        "columns": cols,
        "profile": profile,
    }
