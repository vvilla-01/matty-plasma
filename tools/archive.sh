#!/bin/bash
set -euo pipefail
root=$(cd "$(dirname "$0")/.." && pwd)
name=matty-plasma-0.39.0
tar --exclude='__pycache__' --exclude='*.pyc' --exclude='.git' --exclude='.ruff_cache' \
    --exclude='runtime' --transform="s,^,$name/," \
    -C "$root" -czf "$root/../$name.tar.gz" \
    LICENSE README.md matty-plasma matty-plasma.spec install.sh pyproject.toml .gitignore data docs matty selinux tests tools
