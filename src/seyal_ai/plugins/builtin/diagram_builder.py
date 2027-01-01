"""
Seyal AI Built-In Plugin: Mermaid Diagram Builder.
"""

from __future__ import annotations

import html
import re
import uuid
from pathlib import Path
from typing import Any

PLUGIN_META = {
    "id": "diagram_builder",
    "name": "Diagram Builder",
    "description": "Generate Mermaid flowcharts, sequence, and architecture diagrams (.mmd + preview .html).",
    "version": "1.0.0",
    "category": "plugins",
    "keywords": ["diagram", "flowchart", "mermaid", "architecture"],
}

TOOL_SCHEMA = {
    "name": "generate_diagram",
    "description": "Create a Mermaid diagram file (.mmd) and standalone HTML preview.",
    "parameters": {
        "type": "object",
        "properties": {
            "title": {"type": "string", "description": "Diagram title."},
            "diagram_type": {
                "type": "string",
                "enum": ["flowchart", "sequence", "state", "er"],
                "description": "Mermaid diagram type (default: flowchart).",
            },
            "mermaid_code": {"type": "string", "description": "Raw Mermaid body or full syntax."},
        },
        "required": ["title", "mermaid_code"],
    },
}


def run(
    title: str = "Diagram",
    diagram_type: str = "flowchart",
    mermaid_code: str = "",
    output_dir: str | None = None,
    **kwargs: Any,
) -> dict[str, Any]:
    raw = (mermaid_code or "").strip()
    if not raw:
        return {"success": False, "message": "Parameter 'mermaid_code' is required."}

    headers = {
        "flowchart": "flowchart TD",
        "sequence": "sequenceDiagram",
        "state": "stateDiagram-v2",
        "er": "erDiagram",
    }
    first_line = raw.splitlines()[0].strip().lower()
    if not any(first_line.startswith(k) for k in ("flowchart", "graph", "sequencediagram", "statediagram", "erdiagram", "classdiagram")):
        header = headers.get((diagram_type or "flowchart").lower(), "flowchart TD")
        mmd = f"{header}\n{raw}\n"
    else:
        mmd = raw + "\n"

    out_dir = Path(output_dir) if output_dir else (Path.home() / ".seyal_ai" / "diagrams")
    out_dir.mkdir(parents=True, exist_ok=True)
    slug = re.sub(r"[^a-z0-9]+", "_", title.lower()).strip("_") or "diagram"
    uid = uuid.uuid4().hex[:6]
    mmd_path = out_dir / f"{slug}_{uid}.mmd"
    html_path = out_dir / f"{slug}_{uid}.html"
    mmd_path.write_text(mmd, encoding="utf-8")

    safe_title = html.escape(title.strip() or "Seyal AI Diagram")
    safe_mmd = html.escape(mmd)
    preview = (
        "<!doctype html><html><head><meta charset='utf-8'>"
        f"<title>{safe_title}</title>"
        "<style>body{background:#00060a;color:#8ffcff;font-family:monospace;padding:24px;}"
        "pre{background:#010d14;border:1px solid #0d3347;padding:16px;border-radius:8px;overflow:auto;}</style>"
        f"</head><body><h2>{safe_title}</h2><pre class='mermaid'>{safe_mmd}</pre></body></html>\n"
    )
    html_path.write_text(preview, encoding="utf-8")

    return {
        "success": True,
        "message": f"Diagram '{title}' saved to '{mmd_path.name}' and '{html_path.name}'.",
        "mmd_path": str(mmd_path),
        "html_path": str(html_path),
        "mermaid": mmd,
    }
