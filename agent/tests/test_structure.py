"""Guards on how the agent is organized, so a reviewer doesn't have to catch it."""

import re
from pathlib import Path

AGENT = Path(__file__).parent.parent
URL = re.compile(r"/api/|localhost")


def test_only_api_py_knows_the_backend_urls():
    for path in AGENT.glob("*.py"):
        if path.name != "api.py":
            assert not URL.search(path.read_text(encoding="utf-8")), path.name


def test_the_dependency_direction_is_main_harness_tools_api():
    allowed = {
        "api.py": set(),
        "tools.py": {"api"},
        "harness.py": {"api", "tools"},
        "__main__.py": {"harness"},
    }
    for name, imports in allowed.items():
        source = (AGENT / name).read_text(encoding="utf-8")
        found = set(
            re.findall(
                r"^from agent(?:\.(\w+))? import|^from agent\.(\w+)", source, re.M
            )
        )
        used = {part for pair in found for part in pair if part}
        assert used <= imports, name
