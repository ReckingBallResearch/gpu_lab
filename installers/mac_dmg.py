"""How the Mac's disk image looks when it opens. dmgbuild reads this and gives it `defines`."""

app = defines["app"]  # noqa: F821
files = [app]
symlinks = {"Applications": "/Applications"}
background = defines["here"] + "/mac_dmg.png"  # noqa: F821  # with mac_dmg@2x.png beside it, for a sharp screen
window_rect = ((200, 160), (640, 420))
icon_locations = {"GPU Lab.app": (170, 190), "Applications": (470, 190)}
icon_size = 112
text_size = 13
show_toolbar = show_sidebar = show_status_bar = show_pathbar = False
format = "ULFO"  # opens on macOS 10.11 and newer
filesystem = "HFS+"
