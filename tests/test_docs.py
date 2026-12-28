"""Run the Python code of the README and of the guides."""

import re
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).parents[1]
PAGES = [
    ROOT / "README.md",
    ROOT / "docs" / "index.md",
    *sorted((ROOT / "docs" / "guides").glob("*.md")),
]


@pytest.mark.parametrize("page", PAGES, ids=lambda p: p.stem)
def test_code(page, tmp_path):
    blocks = re.findall(r"```python\n(.*?)```", page.read_text(encoding="utf-8"), re.DOTALL)
    scripts = [b for b in blocks if b.startswith("# save as a script")]
    assert blocks
    for i, code in enumerate(["\n".join(b for b in blocks if b not in scripts), *scripts]):
        path = tmp_path / f"code_{i}.py"
        path.write_text(code, encoding="utf-8")
        env_args = [sys.executable, "-X", "utf8", str(path)]
        res = subprocess.run(env_args, capture_output=True, text=True, encoding="utf-8")
        assert res.returncode == 0, res.stderr
