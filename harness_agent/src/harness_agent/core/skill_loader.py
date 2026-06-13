"""
Skill 加载系统
基于 learn-claude-code s05_skill_loading 设计

Skill = 专业知识包，存储在 skills/{name}/SKILL.md 中
格式：YAML frontmatter + Markdown body
"""

import re
from pathlib import Path
from dataclasses import dataclass
from typing import Dict, Optional


@dataclass
class Skill:
    """Skill 数据对象"""
    name: str
    description: str
    triggers: list[str]
    body: str
    meta: dict


class SkillLoader:
    """
    Skill 加载器
    扫描 skills/ 目录下的所有 SKILL.md 文件
    """

    def __init__(self, skills_dir: Path):
        self.skills_dir = skills_dir
        self.skills: Dict[str, Skill] = {}
        self._scan()

    def _scan(self) -> None:
        """扫描 skills 目录"""
        if not self.skills_dir.exists():
            return

        for skill_file in sorted(self.skills_dir.rglob("SKILL.md")):
            skill = self._parse(skill_file)
            if skill:
                self.skills[skill.name] = skill

    def _parse(self, path: Path) -> Optional[Skill]:
        """解析单个 SKILL.md 文件"""
        text = path.read_text()

        # 解析 YAML frontmatter
        match = re.match(r"^---\n(.*?)\n---\n(.*)", text, re.DOTALL)
        meta = {}
        body = text

        if match:
            frontmatter = match.group(1).strip()
            body = match.group(2).strip()
            for line in frontmatter.splitlines():
                if ":" in line:
                    k, v = line.split(":", 1)
                    meta[k.strip()] = v.strip()

        name = meta.get("name", path.parent.name)
        description = meta.get("description", "No description")
        triggers = [t.strip() for t in meta.get("triggers", "").split(",") if t.strip()]

        return Skill(
            name=name,
            description=description,
            triggers=triggers,
            body=body,
            meta=meta,
        )

    def get(self, name: str) -> Optional[Skill]:
        """按名称获取 Skill"""
        return self.skills.get(name)

    def list_skills(self) -> list[str]:
        """列出所有可用 Skill"""
        return list(self.skills.keys())

    def descriptions(self) -> str:
        """生成 Skill 描述文本"""
        if not self.skills:
            return "(no skills loaded)"
        lines = []
        for name, skill in self.skills.items():
            lines.append(f"  - {name}: {skill.description}")
            if skill.triggers:
                lines.append(f"    triggers: {', '.join(skill.triggers)}")
        return "\n".join(lines)

    def format_for_prompt(self, name: str) -> str:
        """格式化 Skill 为提示词注入格式"""
        skill = self.skills.get(name)
        if not skill:
            return f"<skill_error>Unknown skill: {name}</skill_error>"
        return f"""<skill name="{skill.name}">
{skill.body}
</skill>"""
