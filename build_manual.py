# SPDX-License-Identifier: AGPL-3.0-or-later
"""Build the manual Windows installer with the existing public update channel."""
from pathlib import Path
import argparse
import shutil
import sys
import tempfile

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "Folio" / "source"))
from release import RELEASE_PUBLIC_KEY, RELEASE_REPOSITORY, feed, installer


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    compiler = shutil.which("makensis")
    if not compiler or Path.cwd().resolve() != ROOT:
        parser.error("Run from the repository root with NSIS on PATH.")
    output = args.output.resolve()
    if output.exists() or output.is_relative_to(ROOT / "Folio"):
        parser.error("Use a new output filename outside the application folder.")
    channel = feed.Channel(RELEASE_REPOSITORY, RELEASE_PUBLIC_KEY, feed.SOURCE_VERSION)
    with tempfile.TemporaryDirectory(prefix="filer-manual-") as temp:
        installer.build(Path(temp) / "stage", signed=False, compiler=compiler,
                        output=output, channel=channel)
    print("Manual upgrade only. No signed release manifest was generated.")


if __name__ == "__main__":
    main()
