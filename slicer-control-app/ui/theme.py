"""
ui/theme.py
Color palette and global stylesheet constants.
"""

# ── Palette ───────────────────────────────────────────────────────────────────

BG      = "#FFFFFF"
PANEL   = "#DCDCDC"
WHITE   = "#FFFFFF"
LIGHT   = "#F0F0F0"
BORDER  = "#C8C8C8"
DARK    = "#687080"        # dark bar
IDLE_C  = "#56C0D4"        # cyan-blue
RUN_C   = "#87BB44"        # lime green
WARN_C  = "#D69A2D"        # amber — caution, not a fault
ERR_C   = "#C84040"        # red
LIME    = "#B5CC2C"        # accent dot / progress
NAVY    = "#192540"        # INMACHINES logo bg
TXT     = "#1A1A1A"
TXT2    = "#555555"
TXT3    = "#AAAAAA"
WTXT    = "#FFFFFF"

# ── Global stylesheet ─────────────────────────────────────────────────────────


def combo_popup_ss(bg=None, fg=None, border=None, sel_bg=None, sel_fg=None) -> str:
    """Rules for a QComboBox's drop-down list.

    A combo's popup is a separate top-level QListView, and styling the combo
    does not reach it -- the same trap as a QSlider, where styling one
    sub-control leaves the others at their unstyled defaults. Left alone the
    popup falls back to its palette, and that palette here has **Base and Text
    both #000000**: black text on a black list, which is what the drop-down
    rendered as.

    Included in :func:`global_ss` so every combo under the main window is
    covered, and appended to the combos' own stylesheets as well, because a
    popup only inherits from an ancestor that has the rule -- a form built on
    its own, as the tests build it, has no main window above it.

    Defaults are the light theme; pass the five colours for a dark one.
    """
    from ui.scale import px
    bg = bg or WHITE
    fg = fg or TXT
    border = border or BORDER
    sel_bg = sel_bg or IDLE_C
    sel_fg = sel_fg or WTXT
    return f"""
QComboBox QAbstractItemView {{
    background: {bg};
    color: {fg};
    border: 1px solid {border};
    selection-background-color: {sel_bg};
    selection-color: {sel_fg};
    outline: none;
}}
QComboBox QAbstractItemView::item {{
    min-height: {px(20)}px;
    padding: {px(2)}px {px(6)}px;
    color: {fg};
}}
QComboBox QAbstractItemView::item:selected,
QComboBox QAbstractItemView::item:hover {{
    background: {sel_bg};
    color: {sel_fg};
}}
"""


def global_ss() -> str:
    """Application-wide base stylesheet, scaled to the current factor.

    Re-applied to the main window on every resize so the base font-size and
    scrollbar metrics track the responsive scale (conservative 14px base body
    text).  See ``ui/scale.py``."""
    from ui.scale import fs, px
    base = fs("body")
    sb = px(6)
    rad = px(3)
    minlen = px(20)
    return f"""
* {{
    font-family: 'Helvetica Neue', Arial;
    font-size: {base}px;
    color: {TXT};
}}
QScrollBar:vertical {{
    border: none; background: {LIGHT}; width: {sb}px; border-radius: {rad}px;
}}
QScrollBar::handle:vertical {{
    background: {BORDER}; border-radius: {rad}px; min-height: {minlen}px;
}}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}
QScrollBar:horizontal {{
    border: none; background: {LIGHT}; height: {sb}px; border-radius: {rad}px;
}}
QScrollBar::handle:horizontal {{
    background: {BORDER}; border-radius: {rad}px; min-width: {minlen}px;
}}
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{ width: 0; }}
""" + combo_popup_ss()


# Back-compat: a few call sites still import GLOBAL_SS. It reflects S = 1.0 at
# import time; live updates go through global_ss().
GLOBAL_SS = ""
