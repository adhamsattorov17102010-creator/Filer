#!/bin/sh
# Explicit native build for development. Use installer.py for a full package.
set -eu
python -B source/installer.py --native-only
