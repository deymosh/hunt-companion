"""Pure window geometry in hunt_companion.app.winshell (no window is created)."""
from hunt_companion.app import winshell
from hunt_companion.app.winshell import centered_rect


def test_centered_rect_centres_in_the_work_area():
    assert centered_rect((0, 0, 1920, 1032), (1440, 900)) == (240, 66, 1440, 900)


def test_centered_rect_on_a_second_monitor_to_the_right():
    assert centered_rect((1920, 0, 3286, 720), (1000, 600)) == (2103, 60, 1000, 600)


def test_centered_rect_shrinks_to_a_smaller_work_area():
    assert centered_rect((1920, 0, 3286, 720), (1440, 900)) == (1920, 0, 1366, 720)


def test_drop_files_lists_the_paths_for_the_clipboard():
    from pathlib import Path
    data = winshell.drop_files([Path(r"C:\a b\one.mp4"), Path(r"C:\two.mp4")])
    offset = int.from_bytes(data[:4], "little")
    assert offset == 20  # the DROPFILES header
    assert int.from_bytes(data[16:20], "little") == 1  # wide characters
    assert data[offset:].decode("utf-16-le") == "C:\\a b\\one.mp4\0C:\\two.mp4\0\0"
