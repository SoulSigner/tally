"""Tests for the Markdown link checker used by OPT-32/CI."""

from __future__ import annotations

from pathlib import Path

import pytest

from app.scripts.check_doc_links import check_docs, check_links, main


def write(path: Path, text: str) -> Path:
    path.write_text(text, encoding="utf-8")
    return path


def test_an_existing_relative_link_passes(tmp_path: Path) -> None:
    (tmp_path / "target.md").write_text("# target", encoding="utf-8")
    readme = write(tmp_path / "README.md", "[target](target.md)\n![shot](shot.png)\n")
    (tmp_path / "shot.png").write_bytes(b"png")

    assert check_links(readme) == []


def test_a_missing_relative_link_is_reported(tmp_path: Path) -> None:
    readme = write(tmp_path / "README.md", "[missing](docs/nope.md)\n")

    failures = check_links(readme)

    assert len(failures) == 1
    assert "docs/nope.md" in failures[0]


def test_external_anchor_and_mailto_links_are_ignored(tmp_path: Path) -> None:
    readme = write(
        tmp_path / "README.md",
        "[web](https://example.com/x) [mail](mailto:a@b.test) [top](#section)\n",
    )

    assert check_links(readme) == []


def test_links_inside_code_fences_are_ignored(tmp_path: Path) -> None:
    readme = write(
        tmp_path / "README.md",
        "```\n[not-a-link](does-not-exist.md)\n```\n[real](missing.md)\n",
    )

    failures = check_links(readme)

    assert len(failures) == 1
    assert "missing.md" in failures[0]
    assert "does-not-exist.md" not in failures[0]


def test_an_anchor_on_an_existing_file_is_accepted(tmp_path: Path) -> None:
    (tmp_path / "guide.md").write_text("# Section", encoding="utf-8")
    readme = write(tmp_path / "README.md", "[guide](guide.md#section)\n")

    assert check_links(readme) == []


def test_check_docs_aggregates_files(tmp_path: Path) -> None:
    one = write(tmp_path / "one.md", "[a](missing-a.md)\n")
    two = write(tmp_path / "two.md", "[b](missing-b.md)\n")

    failures = check_docs([one, two])

    assert len(failures) == 2


def test_the_repository_docs_have_no_broken_local_links() -> None:
    root = Path(__file__).resolve().parents[3]
    paths = [root / "README.md", root / "agent.md", *sorted((root / "docs").glob("*.md"))]

    failures = check_docs(paths)

    assert failures == [], "\n".join(failures)


def test_the_cli_reports_success_and_failure(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    good = write(tmp_path / "good.md", "[x](ok.md)\n")
    write(tmp_path / "ok.md", "# ok")
    bad = write(tmp_path / "bad.md", "[x](missing.md)\n")

    assert main(["--path", str(good)]) == 0
    assert "doc links: PASS" in capsys.readouterr().out

    assert main(["--path", str(bad)]) == 1
    assert "doc links: FAIL" in capsys.readouterr().out
