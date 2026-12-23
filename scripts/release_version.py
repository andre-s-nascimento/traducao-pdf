import argparse
import re
import subprocess
from datetime import datetime, timezone
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
VERSION_FILE = ROOT / "version.py"
README_FILE = ROOT / "README.md"
VERSION_PATTERN = re.compile(r'^__version__ = "(?P<version>\d+\.\d+\.\d+)"$', re.MULTILINE)
CONVENTIONAL_COMMIT_PATTERN = re.compile(
    r"^(?:\((?P<legacy_type>[a-zA-Z]+)\)|(?P<type>[a-zA-Z]+)(?:\([^)]+\))?)(?P<breaking>!)?:\s+.+$"
)
CHANGELOG_START = "<!-- RELEASE_CHANGELOG:START -->"
CHANGELOG_END = "<!-- RELEASE_CHANGELOG:END -->"


def determine_bump(messages: list[str]) -> str:
    if not messages:
        raise ValueError("O push não contém commits para determinar a versão.")

    for message in messages:
        header = message.splitlines()[0]
        match = CONVENTIONAL_COMMIT_PATTERN.match(header)
        if (
            re.search(r"^BREAKING CHANGE:", message, re.MULTILINE | re.IGNORECASE)
            or (match and match.group("breaking"))
        ):
            return "major"

    for message in messages:
        match = CONVENTIONAL_COMMIT_PATTERN.match(message.splitlines()[0])
        commit_type = (match.group("type") or match.group("legacy_type")).lower() if match else ""
        if commit_type == "feat":
            return "minor"
    return "patch"


def bump_version(version: str, bump: str) -> str:
    match = re.fullmatch(r"(\d+)\.(\d+)\.(\d+)", version)
    if not match:
        raise ValueError(f"Versão SemVer inválida: {version}")
    major, minor, patch = (int(part) for part in match.groups())

    if bump == "major":
        return f"{major + 1}.0.0"
    if bump == "minor":
        return f"{major}.{minor + 1}.0"
    if bump == "patch":
        return f"{major}.{minor}.{patch + 1}"
    raise ValueError(f"Tipo de incremento inválido: {bump}")


def _read_current_version() -> str:
    contents = VERSION_FILE.read_text(encoding="utf-8")
    match = VERSION_PATTERN.search(contents)
    if not match:
        raise ValueError(f"Não foi possível encontrar __version__ em {VERSION_FILE}.")
    return match.group("version")


def _commit_messages(base: str, head: str) -> list[str]:
    result = subprocess.run(
        ["git", "log", "--format=%B%x00", f"{base}..{head}"],
        cwd=ROOT,
        check=True,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    return [message.strip() for message in result.stdout.split("\0") if message.strip()]


def _changelog_entry(version: str, date: str, messages: list[str]) -> str:
    subjects = []
    for message in messages:
        subject = message.splitlines()[0].strip().replace("`", "'")
        if subject and subject not in subjects:
            subjects.append(subject)
    shown_subjects = subjects[:5]
    if len(subjects) > len(shown_subjects):
        shown_subjects.append(f"... e mais {len(subjects) - len(shown_subjects)} commit(s)")
    return "\n".join(
        [f"### {version} — {date}", *(f"- {subject}" for subject in shown_subjects)]
    )


def update_readme(readme: str, version: str, date: str, messages: list[str]) -> str:
    version_line = re.compile(r"^\*\*Versão atual:\*\* `\d+\.\d+\.\d+`$", re.MULTILINE)
    readme, version_replacements = version_line.subn(
        f"**Versão atual:** `{version}`", readme, count=1
    )
    if version_replacements != 1:
        raise ValueError("Não foi encontrada a linha de versão atual no README.md.")

    block_pattern = re.compile(
        rf"({re.escape(CHANGELOG_START)})(.*?)({re.escape(CHANGELOG_END)})", re.DOTALL
    )
    match = block_pattern.search(readme)
    if not match:
        raise ValueError("Os marcadores de changelog não foram encontrados no README.md.")

    old_entries = re.findall(r"(?ms)^### .+?(?=^### |\Z)", match.group(2).strip())
    entries = [_changelog_entry(version, date, messages), *old_entries][:10]
    new_block = f"{match.group(1)}\n\n" + "\n\n".join(entry.strip() for entry in entries)
    new_block += f"\n\n{match.group(3)}"
    return readme[:match.start()] + new_block + readme[match.end():]


def create_release_version(base: str, head: str) -> tuple[str, str, list[str]]:
    messages = _commit_messages(base, head)
    bump = determine_bump(messages)
    version = bump_version(_read_current_version(), bump)

    version_contents = VERSION_FILE.read_text(encoding="utf-8")
    version_contents, replacements = VERSION_PATTERN.subn(
        f'__version__ = "{version}"', version_contents, count=1
    )
    if replacements != 1:
        raise ValueError(f"Não foi possível atualizar {VERSION_FILE}.")

    readme = README_FILE.read_text(encoding="utf-8")
    updated_readme = update_readme(
        readme, version, datetime.now(timezone.utc).date().isoformat(), messages
    )
    VERSION_FILE.write_text(version_contents, encoding="utf-8")
    README_FILE.write_text(updated_readme, encoding="utf-8")
    return version, bump, messages


def main() -> None:
    parser = argparse.ArgumentParser(description="Atualiza a versão e o changelog para um release.")
    parser.add_argument("--base", required=True, help="SHA anterior ao push")
    parser.add_argument("--head", required=True, help="SHA final do push")
    args = parser.parse_args()

    version, bump, _ = create_release_version(args.base, args.head)
    print(f"version={version}")
    print(f"bump={bump}")


if __name__ == "__main__":
    main()
