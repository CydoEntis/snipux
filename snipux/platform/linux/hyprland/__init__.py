"""What Hyprland needs that portable Qt does not give it.

Every module here may assume the session is Hyprland's: `LinuxPlatform` asks
`session.py` first. Every failure degrades, and none raises.
"""
