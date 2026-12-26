import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from scripts.release_version import bump_version, determine_bump, update_readme


@pytest.mark.parametrize(
    ("messages", "expected"),
    [
        (["feat(ui): reorganiza a tela", "fix: corrige um erro"], "minor"),
        (["(feat): adiciona recurso"], "minor"),
        (["fix: corrige tradução"], "patch"),
        (["docs: atualiza instruções"], "patch"),
        (["feat(api(v2)): escopo com parêntese interno"], "patch"),
        (["feat(): escopo vazio"], "patch"),
        (["feat(scope)): escopo inválido"], "patch"),
        (["feat!: altera o formato de saída"], "major"),
        (["(fix)!: altera o formato de saída"], "major"),
        (["feat: altera o formato\n\nBREAKING CHANGE: requer nova configuração"], "major"),
    ],
)
def test_determine_bump(messages, expected):
    assert determine_bump(messages) == expected


@pytest.mark.parametrize(
    ("version", "bump", "expected"),
    [
        ("1.2.3", "major", "2.0.0"),
        ("1.2.3", "minor", "1.3.0"),
        ("1.2.3", "patch", "1.2.4"),
    ],
)
def test_bump_version(version, bump, expected):
    assert bump_version(version, bump) == expected


def test_update_readme_versions_and_prepends_changelog_entry():
    readme = """# Projeto
**Versão atual:** `1.0.0`

<!-- RELEASE_CHANGELOG:START -->

### 1.0.0 — Baseline
- Versão inicial.
<!-- RELEASE_CHANGELOG:END -->
"""

    result = update_readme(readme, "1.1.0", "2026-03-19", ["feat: adiciona função"])

    assert "**Versão atual:** `1.1.0`" in result
    assert result.index("### 1.1.0 — 2026-03-19") < result.index("### 1.0.0 — Baseline")
    assert "- feat: adiciona função" in result


def test_release_script_updates_version_and_readme_from_git_range(tmp_path):
    repo = tmp_path
    scripts_dir = repo / "scripts"
    scripts_dir.mkdir()
    shutil.copy(
        Path(__file__).parent / "scripts" / "release_version.py",
        scripts_dir / "release_version.py",
    )
    (repo / "version.py").write_text('__version__ = "1.0.0"\n', encoding="utf-8")
    (repo / "README.md").write_text(
        """# Projeto
**Versão atual:** `1.0.0`

<!-- RELEASE_CHANGELOG:START -->
### 1.0.0 — Baseline
- Versão inicial.
<!-- RELEASE_CHANGELOG:END -->
""",
        encoding="utf-8",
    )

    def git(*args):
        return subprocess.run(
            ["git", *args], cwd=repo, check=True, capture_output=True, text=True
        ).stdout.strip()

    git("init")
    git("config", "user.name", "Test")
    git("config", "user.email", "test@example.invalid")
    git("config", "commit.gpgsign", "false")
    git("add", "version.py", "README.md")
    git("commit", "-m", "chore: establish baseline")
    base = git("rev-parse", "HEAD")
    (repo / "README.md").write_text(
        (repo / "README.md").read_text(encoding="utf-8") + "\nFeature pushed.\n",
        encoding="utf-8",
    )
    git("add", "README.md")
    git("commit", "-m", "feat: add a feature")
    head = git("rev-parse", "HEAD")

    result = subprocess.run(
        [
            sys.executable,
            str(scripts_dir / "release_version.py"),
            "--base",
            base,
            "--head",
            head,
        ],
        cwd=repo,
        check=True,
        capture_output=True,
        text=True,
    )

    assert "version=1.1.0" in result.stdout
    assert '__version__ = "1.1.0"' in (repo / "version.py").read_text(encoding="utf-8")
    updated_readme = (repo / "README.md").read_text(encoding="utf-8")
    assert "**Versão atual:** `1.1.0`" in updated_readme
    assert "### 1.1.0 — " in updated_readme
