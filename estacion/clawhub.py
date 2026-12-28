"""R413: ClawHub — Skill Marketplace Backend.

This module serves the local `skills/` directory over the Estacion gateway,
allowing other agents (or the local CLI) to search and download skills.
"""

from __future__ import annotations

import logging
import os
import pathlib
from pathlib import Path

from .shared_types import JsonDict


def project_root() -> str:
    """Port shim: the port package root (holds port/skills/)."""
    return str(pathlib.Path(__file__).resolve().parent.parent)

logger = logging.getLogger(__name__)


def get_skills_dir() -> Path:
    """Get skills dir.

    Resolution order: ESTACION_SKILLS_DIR override > package-local skills/
    (present in an installed wheel) > repo-root skills/ (checkout runs — the
    layout the tests exercise).
    """
    override = os.environ.get("ESTACION_SKILLS_DIR")
    if override:
        return Path(override)
    package_local = Path(__file__).resolve().parent / "skills"
    if package_local.is_dir():
        return package_local
    return Path(project_root()) / "skills"


def list_skills() -> list[JsonDict]:
    """Scan the skills directory and return a list of available skills."""
    skills_dir = get_skills_dir()
    if not skills_dir.exists():
        return []

    skills = []
    for md_file in skills_dir.glob("*.md"):
        try:
            content = md_file.read_text(encoding="utf-8")
            # Extremely basic frontmatter parsing for metadata
            name = md_file.stem
            desc = ""
            if content.startswith("---"):
                parts = content.split("---", 2)
                if len(parts) >= 3:
                    frontmatter = parts[1]
                    for line in frontmatter.splitlines():
                        if line.startswith("description:"):
                            desc = line.split(":", 1)[1].strip()
                            # Remove quotes if present
                            if desc.startswith('"') and desc.endswith('"'):
                                desc = desc[1:-1]
                            break

            skills.append(
                {
                    "id": name,
                    "name": name,
                    "description": desc,
                    "size": len(content),
                }
            )
        except Exception as _err:
            # R2125600242 promote: an unreadable skill file silently vanishes
            # from the marketplace listing (skill/capability loss).
            logger.warning(  # R2125600242
                "clawhub: skill file %s unreadable; omitted from skill listing: %s",
                md_file.name,
                _err,
                exc_info=True,
            )
            continue

    return sorted(skills, key=lambda x: x["id"])


def get_skill_content(skill_id: str) -> str | None:
    """Retrieve the raw markdown content of a skill."""
    skills_dir = get_skills_dir()
    skill_file = skills_dir / f"{skill_id}.md"

    if not skill_file.exists() or not skill_file.is_file():
        return None

    try:
        return skill_file.read_text(encoding="utf-8")
    except Exception as _err:
        # R2125600242 promote: returning None conflates "no such skill" with
        # "skill unreadable" (skill/capability loss).
        logger.warning(  # R2125600242
            "clawhub: skill %s unreadable; content unavailable: %s",
            skill_id,
            _err,
            exc_info=True,
        )
        return None
