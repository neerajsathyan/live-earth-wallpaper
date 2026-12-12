"""Tests for wallpaper output file rotation."""

from __future__ import annotations

import os

from PIL import Image

from live_earth_wallpaper import __main__ as app
from live_earth_wallpaper import config


def test_save_output_alternates_and_keeps_one_file(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "OUTPUT_DIR", tmp_path)
    monkeypatch.setattr(app, "OUTPUT_DIR", tmp_path)
    img = Image.new("RGB", (64, 32), (10, 20, 30))

    first = app.save_output(img)
    os.utime(first, (1, 1))  # make ordering independent of clock resolution
    second = app.save_output(img)
    third = app.save_output(img)

    assert first != second
    assert third == first
    assert first.suffix == ".jpg"
    assert sorted(p.name for p in tmp_path.iterdir()) == [third.name]
