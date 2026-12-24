"""The user's say over which documents are laid out alike.

Each function is called inside ``storage.editing``. Fields whose examples change
layout are taught again.
"""

from __future__ import annotations

from typing import Any

from core.documents import all_docs, drop_empty_layouts, find_file
from core.errors import NikkoParseError, NotFoundError
from core.fields import teach
from core.layouts import new_name
from core.storage import Project, clean_name


def find_layout(project: Project, layout_id: str) -> dict[str, str]:
    """A layout by its id."""
    for layout in project["layouts"]:
        if layout["id"] == layout_id:
            return layout
    raise NotFoundError("That layout does not exist.")


def rename(project: Project, layout_id: str, name: object) -> dict[str, str]:
    """Give a layout another name."""
    layout = find_layout(project, layout_id)
    layout["name"] = clean_name(name)[:80]
    return layout


def merge(project_id: str, project: Project, source: str, into: str) -> None:
    """Treat two layouts as one, under the name of ``into``."""
    find_layout(project, source)
    find_layout(project, into)
    if source == into:
        raise NikkoParseError("Choose another layout to merge into.")
    for f in project["files"]:
        if f["layout"] == source:
            f["layout"], f["layout_by_hand"] = into, True
    docs = all_docs(project_id, project)
    for field in project["schema"]:
        patterns = field["regex_patterns"]
        moving = [p for p in patterns if p.get("layout") == source]
        here = [p for p in patterns if p.get("layout") == into]
        # What the user wrote always comes along; the rest only fills a gap
        moving = [{**p, "layout": into} for p in moving if p["type"] == "custom" or not here]
        field["regex_patterns"] = [p for p in patterns if p.get("layout") != source]
        field["regex_patterns"] += [p for p in moving if p not in here]
        teach(field, docs, [into])
    drop_empty_layouts(project)


def move(project_id: str, project: Project, filename: str, target: str) -> dict[str, Any]:
    """Put a document in another layout, or in a ``"new"`` one.

    Returns:
        The document's entry.
    """
    entry = find_file(project, filename)
    if not entry["parsed"]:
        raise NikkoParseError("That document could not be read, so it has no layout.")
    old = entry["layout"]
    if target != "new":
        find_layout(project, target)
    entry["layout_by_hand"] = True
    alone = sum(f["layout"] == old for f in project["files"]) == 1
    if target == old or (alone and target == "new"):
        return entry
    docs = all_docs(project_id, project)
    if target == "new":
        taken = [one["id"] for one in project["layouts"]]
        target = f"l{max((int(i[1:]) for i in taken), default=0) + 1}"
        project["layouts"].append({"id": target, "name": new_name(target, [docs[filename].text], project["layouts"])})
    if alone and old:
        merge(project_id, project, old, target)  # nothing stays behind
        return entry
    entry["layout"] = target
    docs = all_docs(project_id, project)
    for field in project["schema"]:
        if not any(e["file"] == filename for e in field["examples"]):
            continue
        if not any(e["file"] in docs and docs[e["file"]].layout == old for e in field["examples"]):
            # What the old layout learned came from this document, which was never one of its own
            field["regex_patterns"] = [
                p for p in field["regex_patterns"] if p.get("layout") != old or p["type"] == "custom"
            ]
        teach(field, docs, [old, target])
    drop_empty_layouts(project)
    return entry
