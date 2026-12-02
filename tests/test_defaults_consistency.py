"""Defaults repeated across config files must not drift apart.

The default model was spelled in five places that disagreed, and the platform's
image requirements silently lacked packages the RAG imports (so an image built
from them could not run the index stage). These checks read the files
themselves, so a new disagreement fails here instead of on a deployed machine.
"""
from __future__ import annotations

import os
import re
import tomllib
import unittest
from pathlib import Path

from scripts import rag_machine

ROOT = Path(__file__).resolve().parents[1]


def package_name(requirement: str) -> str:
    return re.split(r"[<>=!~\[; ]", requirement.strip(), maxsplit=1)[0].lower().replace("_", "-")


class DefaultModelTests(unittest.TestCase):
    def test_every_default_model_agrees(self):
        expected = rag_machine.DEFAULT_LLM_MODEL
        found = {
            "config/platform.toml": tomllib.loads((ROOT / "config/platform.toml").read_text())["rag"]["llm_model"],
            "config/container.toml": tomllib.loads((ROOT / "config/container.toml").read_text())["rag"]["llm_model"],
            ".env.example": re.search(r"^COBOL_RAG_LLM_MODEL=(\S+)", (ROOT / ".env.example").read_text(), re.M).group(1),
        }
        compose = (ROOT / "compose.yaml").read_text()
        for index, value in enumerate(re.findall(r"COBOL_RAG_LLM_MODEL:\s*\$\{COBOL_RAG_LLM_MODEL:-([^}]+)\}", compose)):
            found[f"compose.yaml #{index + 1}"] = value
        code = (ROOT / "src/cobol_rag_platform/config.py").read_text()
        found["config.py"] = re.search(r'rag\.get\("llm_model",\s*"([^"]+)"\)', code).group(1)
        self.assertGreaterEqual(len(found), 6, found)
        self.assertEqual({name: value for name, value in found.items() if value != expected}, {},
                         f"every default must equal rag_machine.DEFAULT_LLM_MODEL={expected!r}")

    def test_compose_starts_the_investigation_system_by_default(self):
        compose = (ROOT / "compose.yaml").read_text()
        defaults = re.findall(r"COBOL_RAG_INVESTIGATION:\s*\$\{COBOL_RAG_INVESTIGATION:-(\d)\}", compose)
        self.assertEqual(defaults, ["1", "1"], "pipeline and rag-api must both default to investigation on")


class ImageRequirementsTests(unittest.TestCase):
    def test_platform_requirements_cover_the_rag_dependencies(self):
        rag_repo = Path(os.environ.get("RAG_REPO", ROOT.parent / "cobol-rag-pipeline"))
        pyproject = rag_repo / "pyproject.toml"
        if not pyproject.is_file():
            self.skipTest(f"RAG checkout not found: {rag_repo}")
        declared = tomllib.loads(pyproject.read_text())["project"]["dependencies"]
        provided = {package_name(line) for line in (ROOT / "docker/requirements-rag.txt").read_text().splitlines()
                    if line.strip() and not line.startswith("#")}
        missing = sorted(package_name(item) for item in declared if package_name(item) not in provided)
        self.assertEqual(missing, [], f"{pyproject} requires packages the platform image does not install")


if __name__ == "__main__":
    unittest.main()
