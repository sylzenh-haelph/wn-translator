from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import ui.server as server


def test_scan_command_passes_selected_chapters():
    cmd = server.build_command(Path("input/novel.epub"), {2, 3}, "epub", "novel.txt", "scan", "20260101_0000")
    assert "--chapter 2,3" in cmd
    assert "--scan-glossary" in cmd


def test_scan_command_without_selection_has_no_chapter_flag():
    cmd = server.build_command(Path("input/novel.epub"), None, "epub", "novel.txt", "scan", "20260101_0000")
    assert "--chapter" not in cmd
