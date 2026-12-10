from snipux import setup_desktop


def test_off_auto_sized_and_mirrored_until_chosen(tmp_path):
    assert setup_desktop.load_recording_camera(tmp_path) == ""
    assert setup_desktop.load_camera_bubble_size(tmp_path) == "auto"
    assert setup_desktop.load_camera_mirror(tmp_path) is True


def test_what_is_chosen_is_remembered(tmp_path):
    setup_desktop.save_recording_camera("/dev/video2", tmp_path)
    setup_desktop.save_camera_bubble_size("large", tmp_path)
    setup_desktop.save_camera_mirror(False, tmp_path)

    assert setup_desktop.load_recording_camera(tmp_path) == "/dev/video2"
    assert setup_desktop.load_camera_bubble_size(tmp_path) == "large"
    assert setup_desktop.load_camera_mirror(tmp_path) is False


def test_values_of_the_wrong_kind_are_the_defaults(tmp_path):
    (tmp_path / "config.json").write_text(
        '{"recording_camera": 3, "camera_bubble_size": "huge", "camera_mirror": "no"}'
    )

    assert setup_desktop.load_recording_camera(tmp_path) == ""
    assert setup_desktop.load_camera_bubble_size(tmp_path) == "auto"
    assert setup_desktop.load_camera_mirror(tmp_path) is True
