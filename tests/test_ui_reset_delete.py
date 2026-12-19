from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import ui.server as server


def test_foreword_is_hidden_from_chapter_list():
    assert server.is_matter("Foreword", "Re:Zero Web Novel: Volume 30")


def test_story_chapter_is_still_shown():
    assert not server.is_matter("Chapter 55:The Cacophony of the Demon City", "Re:Zero Web Novel: Volume 30")


def test_version_is_available():
    assert server.SERVER_BOOT
