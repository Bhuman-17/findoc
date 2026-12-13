"""Invocation permissions are code-owned, never loaded from skill prose."""
from .schemas import SkillDefinition


def authorize(definition: SkillDefinition, *, workspace: str, role: str, tool_id: str):
    if workspace not in definition.workspaces or role not in definition.roles or tool_id not in definition.tool_ids:
        raise PermissionError('Skill is not authorized for this workspace, role or tool')
