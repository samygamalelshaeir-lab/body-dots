"""Write the Windows version resource that travels inside BodyDots.exe.

PyInstaller takes a VSVersionInfo text file with --version-file and embeds it as
the exe's RT_VERSION resource, which is what Windows shows in the file's
Properties dialog. Two reasons this exists:

  * Without it the exe has no product name and no version at all, so the file
    properties are empty and nobody can tell two builds apart.
  * SignPath requires every binary it signs to carry the product name and a
    product version, so the build has to produce them, not a person.

The version comes from the git tag on a tagged build (v3.0.1 -> 3.0.1) and from
the newest tag otherwise, so a manual run still stamps something true.

Usage:
    python scripts/make_version_info.py --out build/version_info.txt
    python scripts/make_version_info.py --ref v3.0.1 --out build/version_info.txt
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
from pathlib import Path

PRODUCT_NAME = "Body Dots"
FILE_DESCRIPTION = "Body Dots: body tracking, measurements and a PDF report, in Arabic"
COMPANY_NAME = "Samy Gamal"
LEGAL_COPYRIGHT = "MIT License"
INTERNAL_NAME = "BodyDots"
ORIGINAL_FILENAME = "BodyDots.exe"

_VERSION_RE = re.compile(r"^\d+(?:\.\d+){1,3}$")


def normalize(ref: str) -> str:
    """Turn a tag or a version string into a dotted version, or raise."""
    text = (ref or "").strip()
    if text.lower().startswith("refs/tags/"):
        text = text[len("refs/tags/"):]
    if text[:1] in ("v", "V"):
        text = text[1:]
    if not _VERSION_RE.match(text):
        raise ValueError(f"not a version: {ref!r}")
    return text


def newest_tag() -> str | None:
    try:
        out = subprocess.run(
            ["git", "describe", "--tags", "--abbrev=0"],
            capture_output=True, text=True, check=True,
        ).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return None
    return out or None


def resolve_version(ref: str | None) -> str:
    """The tag if we are building one, otherwise the newest tag in the repo."""
    if ref:
        try:
            return normalize(ref)
        except ValueError:
            pass
    tag = newest_tag()
    if tag:
        try:
            return normalize(tag)
        except ValueError:
            pass
    raise SystemExit("no usable version: pass --ref vX.Y.Z or build from a tag")


def as_tuple(version: str) -> tuple[int, int, int, int]:
    parts = [int(p) for p in version.split(".")]
    parts += [0] * (4 - len(parts))
    return tuple(parts[:4])  # type: ignore[return-value]


def render(version: str) -> str:
    filevers = as_tuple(version)
    strings = [
        ("CompanyName", COMPANY_NAME),
        ("FileDescription", FILE_DESCRIPTION),
        ("FileVersion", version),
        ("InternalName", INTERNAL_NAME),
        ("LegalCopyright", LEGAL_COPYRIGHT),
        ("OriginalFilename", ORIGINAL_FILENAME),
        ("ProductName", PRODUCT_NAME),
        ("ProductVersion", version),
    ]
    table = ",\n".join(
        f"        StringStruct({name!r}, {value!r})" for name, value in strings
    )
    return f"""VSVersionInfo(
  ffi=FixedFileInfo(
    filevers={filevers},
    prodvers={filevers},
    mask=0x3f,
    flags=0x0,
    OS=0x40004,
    fileType=0x1,
    subtype=0x0,
    date=(0, 0)
  ),
  kids=[
    StringFileInfo([
      StringTable(
        '040904B0',
        [
{table}
        ])
    ]),
    VarFileInfo([VarStruct('Translation', [1033, 1200])])
  ]
)
"""


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ref", default=None,
                        help="tag or version to stamp, e.g. v3.0.1")
    parser.add_argument("--out", required=True, help="where to write the file")
    args = parser.parse_args(argv)

    version = resolve_version(args.ref)
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(render(version), encoding="utf-8")
    print(f"{out}: {PRODUCT_NAME} {version}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
