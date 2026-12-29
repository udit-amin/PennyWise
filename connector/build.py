"""Build both packages into dist/:

    python connector/build.py

pennywise-plugin.zip  the Claude plugin, for any device including phones
pennywise.mcpb        the desktop extension, for Claude Desktop only

The plugin has to be self-contained, so this also refreshes its copy of
pennywise.analytics. Only files git tracks or would add are packed, so .env and
other ignored files can never end up in a package.
"""
import shutil
import subprocess
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ANALYTICS = ROOT / "pennywise" / "analytics"
PLUGIN_COPY = ROOT / "plugin/skills/portfolio/scripts/pennywise"


def sync_analytics() -> None:
    target = PLUGIN_COPY / "analytics"
    target.mkdir(parents=True, exist_ok=True)
    (PLUGIN_COPY / "__init__.py").touch()
    for old in target.glob("*.py"):
        old.unlink()
    for src in ANALYTICS.glob("*.py"):
        shutil.copyfile(src, target / src.name)
    shutil.copyfile(
        ROOT / "pennywise/data/nse500.csv", ROOT / "plugin/skills/portfolio/data/nse500.csv"
    )


def git_files(*paths: str) -> list[str]:
    out = subprocess.run(
        ["git", "ls-files", "--cached", "--others", "--exclude-standard", "--", *paths],
        cwd=ROOT, check=True, capture_output=True, text=True,
    ).stdout.splitlines()
    return sorted({f for f in out if (ROOT / f).is_file()})


def pack(name: str, files: dict[str, str]) -> None:
    out = ROOT / "dist" / name
    out.parent.mkdir(exist_ok=True)
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for arcname, src in files.items():
            z.write(ROOT / src, arcname)
    print(f"dist/{name}  {out.stat().st_size // 1024} KB, {len(files)} files")


if __name__ == "__main__":
    sync_analytics()
    pack("pennywise-plugin.zip", {f.removeprefix("plugin/"): f for f in git_files("plugin")})
    pack("pennywise.mcpb", {
        "manifest.json": "connector/manifest.json",
        **{f: f for f in git_files("pennywise", "pyproject.toml", "uv.lock", "LICENSE")},
    })
