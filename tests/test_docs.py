"""The documentation follows the project: its links work, and no web module is left out."""

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
DOCS = [ROOT / f"{name}.md" for name in ("README", "CONTRIBUTING", "CHANGELOG", "CLAUDE")]
DOCS += sorted((ROOT / "docs").glob("*.md"))


def anchors(path: Path) -> set[str]:
    """Anchors GitHub gives to the headings of a file."""
    headings = re.findall(r"^#+ (.+)$", path.read_text(encoding="utf-8"), re.M)
    return {re.sub(r"[^\w\- ]", "", h.lower()).replace(" ", "-") for h in headings}


@pytest.mark.parametrize("doc", DOCS, ids=lambda p: p.name)
def test_links_lead_somewhere(doc: Path) -> None:
    for link in re.findall(r"\]\(([^)\s]+)\)", doc.read_text(encoding="utf-8")):
        if link.startswith(("http:", "https:")):
            continue
        name, _, anchor = link.partition("#")
        target = doc.parent / name if name else doc
        assert target.exists(), f"{doc.name}: {link}"
        assert not anchor or anchor in anchors(target), f"{doc.name}: {link}"


def test_every_web_module_is_described() -> None:
    text = (ROOT / "docs" / "ARCHITECTURE.md").read_text(encoding="utf-8")
    missing = [js.name for js in (ROOT / "web" / "js").glob("*.js") if f"`{js.name}`" not in text]
    assert not missing
