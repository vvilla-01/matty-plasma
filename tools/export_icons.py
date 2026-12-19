#!/usr/bin/env python3
"""Regenerate hicolor pixmaps from the shared Matty launcher asset."""

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QImage, QPainter
from PySide6.QtSvg import QSvgRenderer

root = Path(__file__).resolve().parents[1]
svg = QSvgRenderer(str(root / "matty/matty.svg"))
if not svg.isValid():
    raise RuntimeError("Cannot load Matty's launcher SVG")
folder = root / "data/icons"
folder.mkdir(exist_ok=True)
for size in (16, 22, 24, 32, 48, 64, 96, 128, 256, 512):
    icon = QImage(size, size, QImage.Format_ARGB32_Premultiplied)
    icon.fill(Qt.transparent)
    with QPainter(icon) as painter:
        svg.render(painter)
    if not icon.save(str(folder / f"{size}.png")):
        raise RuntimeError(f"Could not export {size}px icon")
