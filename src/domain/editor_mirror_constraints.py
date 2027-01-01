"""Translate explicit browser-editor mirror records into Shape Document v0.2.0.

The editor addresses anchors by stable IDs. Shape Documents use adapter-generated
anchor IDs, so references are translated explicitly, never by array position.
"""
from __future__ import annotations

import copy
import uuid
from typing import Any

from src.domain.shape_document import validate_shape_document


def apply_editor_mirror_constraints(
    document: dict[str, Any],
    editor_constraints: Any,
    anchor_id_map: dict[str, str],
    outline_curve_id: str,
) -> dict[str, Any]:
    """Apply editor-owned IDs and translate editor anchor references."""
    if not isinstance(document, dict) or document.get("schema_version") != "0.2.0":
        raise ValueError("editor mirror constraints require a Shape Document 0.2.0")
    if not isinstance(editor_constraints, list):
        raise ValueError("editor mirror_constraints must be an array")
    if not isinstance(anchor_id_map, dict) or any(
        not isinstance(source, str) or not source
        or not isinstance(target, str) or not target
        for source, target in anchor_id_map.items()
    ):
        raise ValueError("anchor_id_map must map non-empty string IDs")
    if not isinstance(outline_curve_id, str) or not outline_curve_id:
        raise ValueError("outline_curve_id must be a non-empty string")

    result = copy.deepcopy(document)
    translated = []
    seen_constraint_ids: set[str] = set()
    seen_pair_ids: set[str] = set()

    def map_anchor_id(value: Any, label: str) -> str:
        if not isinstance(value, str) or not value:
            raise ValueError(f"{label} must be a non-empty editor anchor ID")
        try:
            return anchor_id_map[value]
        except KeyError as exc:
            raise ValueError(f"{label} references unknown editor anchor {value!r}") from exc

    for index, raw in enumerate(editor_constraints):
        if not isinstance(raw, dict):
            raise ValueError(f"editor mirror constraint {index} must be an object")
        constraint_id = raw.get("id")
        if not isinstance(constraint_id, str) or not constraint_id.strip():
            raise ValueError(f"editor mirror constraint {index} requires a non-empty string id")
        if constraint_id in seen_constraint_ids:
            raise ValueError(f"duplicate editor mirror constraint id {constraint_id!r}")
        seen_constraint_ids.add(constraint_id)

        if raw.get("axis") != {"type": "board_centerline_y0"}:
            raise ValueError(f"editor mirror constraint {constraint_id}: axis must be board_centerline_y0 (Y=0)")
        enabled = raw.get("enabled")
        if not isinstance(enabled, bool):
            raise ValueError(f"editor mirror constraint {constraint_id}: enabled must be boolean")
        revision = raw.get("revision")
        if isinstance(revision, bool) or not isinstance(revision, int) or revision < 0:
            raise ValueError(f"editor mirror constraint {constraint_id}: revision must be a non-negative integer")

        centerline = raw.get("centerline_anchor_ids")
        pairs = raw.get("anchor_pairs")
        if not isinstance(centerline, list):
            raise ValueError(f"editor mirror constraint {constraint_id}: centerline_anchor_ids must be an array")
        if not isinstance(pairs, list):
            raise ValueError(f"editor mirror constraint {constraint_id}: anchor_pairs must be an array")

        mapped_pairs = []
        for pair_index, pair in enumerate(pairs):
            if not isinstance(pair, dict):
                raise ValueError(f"editor mirror constraint {constraint_id}: pair {pair_index} must be an object")
            pair_id = pair.get("id")
            if not isinstance(pair_id, str) or not pair_id.strip():
                raise ValueError(f"editor mirror constraint {constraint_id}: pair {pair_index} requires a non-empty string id")
            if pair_id in seen_pair_ids or pair_id in seen_constraint_ids:
                raise ValueError(f"duplicate editor mirror ID {pair_id!r}")
            seen_pair_ids.add(pair_id)
            mapped_pairs.append({
                "id": pair_id,
                "left_anchor_id": map_anchor_id(pair.get("left_anchor_id"), f"mirror pair {pair_id} left_anchor_id"),
                "right_anchor_id": map_anchor_id(pair.get("right_anchor_id"), f"mirror pair {pair_id} right_anchor_id"),
            })

        translated.append({
            "id": constraint_id,
            "curve_id": outline_curve_id,
            "enabled": enabled,
            "revision": revision,
            "axis": {"type": "board_centerline_y0"},
            "centerline_anchor_ids": [
                map_anchor_id(value, f"mirror constraint {constraint_id} centreline reference")
                for value in centerline
            ],
            "anchor_pairs": mapped_pairs,
        })

    result["mirror_constraints"] = translated
    validate_shape_document(result)
    return result



def merge_outline_with_editor_mirror_constraints(
    outline_document: dict[str, Any],
    template_document: dict[str, Any],
) -> dict[str, Any]:
    """Import an outline and preserve explicit editor mirror records when present.

    Older editor exports without mirror_constraints keep conservative migration.
    Explicit records take precedence over inferred records and are translated
    through the adapter's deterministic anchor-ID mapping.
    """
    from src.domain.outline_editor_adapter import merge_outline_into_shape_document

    result = merge_outline_into_shape_document(outline_document, template_document)
    if "mirror_constraints" not in outline_document:
        return result

    raw_anchors = outline_document.get("anchors")
    if not isinstance(raw_anchors, list):
        raise ValueError("outline anchors must be an array")
    anchor_id_map: dict[str, str] = {}
    for index, anchor in enumerate(raw_anchors):
        if not isinstance(anchor, dict):
            raise ValueError(f"outline anchor {index} must be an object")
        source_id = anchor.get("id")
        if not isinstance(source_id, str) or not source_id.strip():
            raise ValueError(f"outline anchor {index} requires a non-empty string id")
        if source_id in anchor_id_map:
            raise ValueError(f"duplicate outline anchor id {source_id!r}")
        anchor_id_map[source_id] = "outline-anchor-" + str(
            uuid.uuid5(uuid.NAMESPACE_URL, "surfwing-outline:" + source_id)
        )

    outline_curve_id = result.get("board", {}).get("outline_curve_id")
    return apply_editor_mirror_constraints(
        result,
        outline_document["mirror_constraints"],
        anchor_id_map,
        outline_curve_id,
    )
