from pathlib import Path
import re
from urllib.parse import unquote, urlsplit

import pytest
import yaml


ROOT = Path(__file__).resolve().parents[2]
DOCUMENTS = [
    ROOT / "README.md",
    *(ROOT / "docs").rglob("*.md"),
    *(ROOT / "specs").glob("*.md"),
    ROOT / "datasets" / "README.md",
]


def heading_anchors(document: Path) -> set[str]:
    headings = re.findall(
        r"^#{1,6}\s+(.+?)\s*#*\s*$", document.read_text(encoding="utf-8"), re.MULTILINE
    )
    return {
        re.sub(r"\s", "-", re.sub(r"[^\w\s-]", "", heading).lower())
        for heading in headings
    }


@pytest.mark.parametrize(
    "document", DOCUMENTS, ids=lambda path: str(path.relative_to(ROOT))
)
def test_public_documentation_links_resolve(document):
    content = document.read_text(encoding="utf-8")
    for link in re.findall(r"\[[^\]\n]+\]\(([^)\n]+)\)", content):
        target = urlsplit(link.strip("<>"))
        if target.scheme or target.netloc:
            continue
        path = (document.parent / unquote(target.path)).resolve() if target.path else document
        assert path.exists(), f"{document.relative_to(ROOT)}: broken link {link}"
        assert ROOT / ".dev-context" not in path.parents, (
            f"{document.relative_to(ROOT)}: public documentation depends on personal context"
        )
        if target.fragment and path.suffix == ".md":
            assert unquote(target.fragment) in heading_anchors(path), (
                f"{document.relative_to(ROOT)}: missing heading in {link}"
            )


def _diagram_with(diagrams: list[str], marker: str) -> str:
    matches = [diagram for diagram in diagrams if marker in diagram]
    assert len(matches) == 1, f"expected exactly one diagram containing {marker!r}"
    return matches[0]


def _linked(diagram: str, left: str, right: str) -> bool:
    return f"{left} --- {right}" in diagram or f"{right} --- {left}" in diagram


def test_architecture_diagrams_cover_deployed_services_zones_and_data_flow():
    architecture = (ROOT / "docs" / "architecture" / "overview.md").read_text(
        encoding="utf-8"
    )
    diagrams = re.findall(r"```mermaid\s*\n(.*?)```", architecture, re.DOTALL)
    # Network membership, ISA99 reference roles, and data flow are separate views.
    network = _diagram_with(diagrams, "pcn_net --- ")
    isa99 = _diagram_with(diagrams, "Layer 3.5")
    data_flow = _diagram_with(diagrams, "observations[")
    assert len({network, isa99, data_flow}) == 3
    compose = yaml.safe_load((ROOT / "docker-compose.yml").read_text(encoding="utf-8"))
    assert len(compose["services"]) == 10
    for service in compose["services"]:
        assert re.search(rf"^\s+{re.escape(service)}\[", network, re.MULTILINE)
        assert _linked(network, "pcn_net", service)
        assert _linked(network, "rio_net", service) == service.startswith("plc")
    assert _linked(network, "historian", "host_access")
    for label in ("Zone A", "Zone B", "Zone C", "Layer 0", "Layer 1"):
        assert label in isa99
    for node in ("physics", "plcs", "hmi", "historian", "api", "dashboard"):
        assert re.search(rf"^\s+{node}\[", data_flow, re.MULTILINE)
    # Shared-SQLite synchronization must not be drawn as network traffic.
    assert re.search(r"physical\s*<-\.->\s*plcs", data_flow)
    assert re.search(r"plcs\s*<==>.*hmi", data_flow)


def test_personal_context_and_private_inputs_have_explicit_ignore_rules():
    gitignore = (ROOT / ".gitignore").read_text(encoding="utf-8").splitlines()
    dockerignore = (ROOT / ".dockerignore").read_text(encoding="utf-8").splitlines()
    assert "/.dev-context/" in gitignore
    assert "/datasets/local/" in gitignore
    assert ".dev-context/" in dockerignore
    assert not (ROOT / "TODO.md").exists()
