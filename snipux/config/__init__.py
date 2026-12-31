"""Settings: `config.json`, and the few files kept beside it.

One `load_<key>` / `save_<key>` pair for each thing remembered, grouped by what
it is about; `store` is the file itself. Every one takes `config_dir=None` for
the real location. Nothing here builds a window or knows which desktop this is.
"""

from .backdrop import (
    load_backdrop,
    load_backdrop_always,
    save_backdrop,
    save_backdrop_always,
)
from .camera import (
    load_camera_bubble_shape,
    load_camera_bubble_size,
    save_camera_bubble_shape,
    load_camera_mirror,
    load_recording_camera,
    save_camera_bubble_size,
    save_camera_mirror,
    save_recording_camera,
)
from .captures import CaptureDetail, load_capture_details, save_capture_detail
from .capture import (
    load_after_capture,
    load_capture_delay,
    load_copy_on_save,
    load_instant_saves,
    load_shutter_sound,
    load_last_region,
    load_reuse_last_region,
    load_review_window,
    save_after_capture,
    save_capture_delay,
    save_copy_on_save,
    save_instant_saves,
    save_shutter_sound,
    save_last_region,
    save_reuse_last_region,
    save_review_window,
)
from .colour import (
    hex_or_none,
)
from .editing import (
    AFTER_EXPORT,
    EXPORT_FORMATS,
    EXPORT_QUALITIES,
    TOAST_PLACES,
    load_after_export,
    load_ask_where_to_export,
    load_export_ending,
    load_export_folder,
    load_export_format,
    load_export_quality,
    load_toast_place,
    save_after_export,
    save_ask_where_to_export,
    save_export_ending,
    save_export_folder,
    save_export_format,
    save_export_quality,
    save_toast_place,
)
from .filename import (
    preview_filename,
)
from .hidelist import (
    HIDE_LIST_SECTIONS,
    hide_list_path,
    load_hide_list,
    load_hide_sensitive,
    save_hide_list,
    save_hide_sensitive,
    validate_hide_list,
)
from .history_shortcut import (
    DEFAULT_HISTORY_SHORTCUT,
    load_history_shortcut,
    save_history_shortcut,
)
from .interface import (
    BAR_ON_OTHER_MONITOR,
    BAR_ON_OWN_MONITOR,
    BarPosition,
    CARD_CORNERS,
    bar_pictures_folder,
    load_accent,
    load_bar_position,
    load_card_corner,
    load_confirmations,
    load_editor_grid,
    load_editor_timeline_height,
    load_hints_enabled,
    load_mode_badge,
    load_recents_style,
    save_accent,
    save_bar_position,
    save_card_corner,
    save_confirmations,
    save_editor_grid,
    save_editor_timeline_height,
    save_hints_enabled,
    save_mode_badge,
    save_recents_style,
)
from .language import load_language, save_language
from .optional_shortcut import is_shortcut_off
from .record_shortcut import (
    DEFAULT_RECORD_SHORTCUT,
    load_record_shortcut,
    save_record_shortcut,
)
from .recording import (
    load_recording_after,
    load_recording_audio,
    load_recording_clicks,
    click_ring_colours,
    load_click_ring_colour,
    save_click_ring_colour,
    load_click_ring_size,
    save_click_ring_size,
    load_recording_draw_cursor,
    load_recording_frame_rate,
    load_recording_keys,
    save_recording_after,
    save_recording_audio,
    save_recording_clicks,
    save_recording_draw_cursor,
    save_recording_frame_rate,
    save_recording_keys,
)
from .removal import (
    forget_shortcut,
    remove_own_files,
)
from .saving import (
    RECENT_CAPTURES_MAX,
    add_recent_capture,
    default_recording_folder,
    default_save_folder,
    load_filename_pattern,
    load_recent_captures,
    load_recording_filename_pattern,
    load_recording_folder,
    load_jpeg_quality,
    load_save_folder,
    load_screenshot_format,
    save_filename_pattern,
    save_recent_captures,
    save_recording_filename_pattern,
    save_recording_folder,
    save_jpeg_quality,
    save_save_folder,
    save_screenshot_format,
)
from .replay import (
    default_replay_folder,
    load_replay_after,
    load_replay_cleanup,
    load_replay_cleanup_days,
    load_replay_enabled,
    load_replay_folder,
    load_replay_frame_rate,
    load_replay_keep,
    load_replay_monitor,
    load_replay_quality,
    load_replay_resolution,
    load_replay_sound,
    load_saved_replays,
    save_replay_after,
    save_replay_cleanup,
    save_replay_cleanup_days,
    save_replay_enabled,
    save_replay_folder,
    save_replay_frame_rate,
    save_replay_keep,
    save_replay_monitor,
    save_replay_quality,
    save_replay_resolution,
    save_replay_sound,
    save_saved_replays,
)
from .shortcut import (
    DEFAULT_SHORTCUT,
    human_shortcut,
    load_shortcut,
    normalise_shortcut,
    same_shortcut,
    save_shortcut,
    validate_shortcut,
)
from .startup import (
    INTEGRATION_REVISION,
    load_check_updates,
    load_integration_revision,
    load_integration_target,
    load_pip_notice_shown,
    load_setup_complete,
    load_tray_toggles,
    load_update_channel,
    load_update_checked_on,
    load_updating_to,
    save_check_updates,
    save_integration_revision,
    save_integration_target,
    save_pip_notice_shown,
    save_setup_complete,
    save_tray_toggles,
    save_update_channel,
    save_update_checked_on,
    save_updating_to,
)
from .store import (
    config_path,
)
from .tool_shortcuts import (
    load_draw_shortcut,
    load_measure_shortcut,
    load_replay_shortcut,
    load_steps_shortcut,
    load_text_shortcut,
    save_draw_shortcut,
    save_measure_shortcut,
    save_replay_shortcut,
    save_steps_shortcut,
    save_text_shortcut,
)
from .tools import (
    clean_tool_defaults,
    load_default_ink,
    load_default_tool,
    load_last_stamp,
    load_opening_tool,
    load_remember_tool,
    load_style_defaults,
    load_tool_defaults,
    save_default_ink,
    save_default_tool,
    save_last_stamp,
    save_last_tool,
    save_remember_tool,
    save_tool_defaults,
)
from .watermark import (
    clear_watermark_image,
    load_watermark_backing,
    load_watermark_color,
    load_watermark_font,
    load_watermark_image,
    load_watermark_image_name,
    load_watermark_kind,
    load_watermark_text,
    save_watermark_backing,
    save_watermark_color,
    save_watermark_font,
    save_watermark_image,
    save_watermark_kind,
    save_watermark_text,
    watermark_folder,
)
from .pro import (
    forget_pro_licence,
    load_pro_licence,
    save_pro_licence,
)
from .usage import (
    load_count_usage,
    load_usage_counted_on,
    save_count_usage,
    save_usage_counted_on,
)
