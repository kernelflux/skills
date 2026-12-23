"""Check discovery, packaging and the offline remote handshake."""
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]


class Catalog(unittest.TestCase):
    def test_entries(self):
        skills = sorted((ROOT / "skills").glob("*/SKILL.md"))
        self.assertTrue(skills)
        for skill in skills:
            name = skill.parent.name
            frontmatter = skill.read_text(encoding="utf-8").split("---", 2)[1]
            self.assertRegex(name, r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
            self.assertLessEqual(len(name), 64)
            self.assertIn(f"name: {name}", frontmatter.splitlines())
            description = re.search(r"^description: (.+)$", frontmatter, re.M)
            self.assertIsNotNone(description)
            self.assertLessEqual(len(description[1]), 1024)
            for readme in ["README.md", "README.zh-CN.md"]:
                self.assertIn(f"(skills/{name}/SKILL.md)", (ROOT / readme).read_text(encoding="utf-8"))

    def test_references(self):
        for folder in [ROOT, ROOT / "docs", ROOT / "skills"]:
            for doc in folder.glob("*.md" if folder == ROOT else "**/*.md"):
                for link in re.findall(r"\]\(([^)]+)\)", doc.read_text(encoding="utf-8")):
                    if link.startswith(("https://", "#")):
                        continue
                    path = (doc.parent / link.split("#")[0]).resolve()
                    self.assertTrue(path.is_file() or (link.endswith("/") and path.is_dir()), f"Broken link in {doc.name}: {link}")
                    if folder == ROOT / "skills":
                        self.assertTrue(path.is_relative_to(folder / doc.relative_to(folder).parts[0]))

    def test_cli_utf8_in_legacy_console(self):
        cli = ROOT / "skills/figma-desktop/scripts/figma.py"
        result = subprocess.run([sys.executable, "-B", cli, "doctor", "--source", "remote"],
                                capture_output=True, env=dict(os.environ, PYTHONIOENCODING="ascii"), timeout=10)
        self.assertEqual(result.returncode, 2, result.stderr)
        plan = json.loads(result.stdout)
        self.assertEqual(plan["status"], "requires_host_mcp")
        self.assertTrue(plan["message"])
