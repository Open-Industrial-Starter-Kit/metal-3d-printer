"""
ui/pages/axis_gizmo.py
The little X/Y/Z orientation ball drawn in the corner of a 3-D view.

Painted with QPainter straight onto the widget, after the GL frame has been
blitted. Both canvases that use it already work that way -- they render
offscreen and draw the result as an image -- so there is no second context and
nothing to tear down. See ``mesh_canvas.py`` for why the GL stays offscreen.

**This machine is Z-up.** ``MeshCanvas`` and ``Gcode3DCanvas`` both call
``lookAt(eye, origin, up=(0, 0, 1))``, so the blue Z ball is the one that
points at the ceiling in the default view. OLOS's gizmo shows green on top
because OLOS is Y-up; copying that here would mean drawing an axis cross that
disagrees with the model it sits under, which is the one thing an orientation
indicator must never do. The colours are the usual CAD ones -- X red, Y green,
Z blue -- so only the *arrangement* differs from the OLOS screenshot.

The gizmo is decoration, not a control: it does not accept clicks. Click-to-
snap ("show me the top") is a reasonable thing to add later, and the hit test
would reuse :func:`_project` directly, but a view that jumps when an operator
meant to orbit is worse than one that does nothing.
"""

import math

from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QColor, QFont, QPen


#: X, Y, Z. Standard CAD colours, lifted a little for a near-black background.
AXIS_COLOURS = ("#E8453C", "#7DC242", "#2F7FE8")
AXIS_NAMES = ("X", "Y", "Z")

_LABEL_C = QColor("#FFFFFF")


def _basis(yaw, pitch):
    """The camera's right and up vectors, for ``lookAt(eye, 0, up=+Z)``.

    Mirrors ``MeshCanvas._eye`` / ``_mvp`` exactly: the eye sits at
    ``(cos p cos y, cos p sin y, sin p)`` looking at the origin. Deriving the
    basis here rather than reading the canvas's matrix keeps the gizmo
    independent of the projection -- it wants a direction, not a position, and
    must not pick up the perspective divide or the pan offset.
    """
    cy, sy = math.cos(yaw), math.sin(yaw)
    cp, sp = math.cos(pitch), math.sin(pitch)
    forward = (-cp * cy, -cp * sy, -sp)
    right = (-sy, cy, 0.0)
    up = (-cy * sp, -sy * sp, cp)
    return right, up, forward


def _project(v, right, up):
    """World direction *v* to screen offset, y already flipped for Qt."""
    x = v[0] * right[0] + v[1] * right[1] + v[2] * right[2]
    y = v[0] * up[0] + v[1] * up[1] + v[2] * up[2]
    return x, -y


def draw_axis_gizmo(p, rect, yaw, pitch, radius, margin):
    """Draw the gizmo into the bottom-right corner of *rect*.

    *p* is an active QPainter on the widget; *radius* is the length of one
    axis arm in pixels and *margin* the inset from the widget's edges.

    Bottom-RIGHT, since the Slice button took the bottom-left. The two cannot
    share a corner: the button would cover the one thing in the view that says
    which way up the part is.
    """
    cx = rect.right() - margin - radius
    cy = rect.bottom() - margin - radius
    centre = QPointF(cx, cy)

    right, up, forward = _basis(yaw, pitch)
    ball = max(3.0, radius * 0.26)

    # One entry per half-axis: the named, labelled positive end and a small
    # unlabelled dot for the negative one, which is what makes the thing
    # readable when an axis points nearly straight at the camera -- the arm
    # has no length to show then, and only the two dots say which way it runs.
    items = []
    for i in range(3):
        v = [0.0, 0.0, 0.0]
        v[i] = 1.0
        for sign in (1.0, -1.0):
            d = (v[0] * sign, v[1] * sign, v[2] * sign)
            sx, sy = _project(d, right, up)
            depth = d[0] * forward[0] + d[1] * forward[1] + d[2] * forward[2]
            items.append((depth, i, sign > 0, sx, sy))

    # Painter's algorithm: larger depth is further along the view direction,
    # so draw those first and let the near ends cover them.
    items.sort(key=lambda it: -it[0])

    font = QFont(p.font())
    font.setPixelSize(int(max(7.0, ball * 1.25)))
    font.setBold(True)

    p.save()
    p.setRenderHint(p.RenderHint.Antialiasing, True)

    for _depth, axis, positive, sx, sy in items:
        colour = QColor(AXIS_COLOURS[axis])
        tip = QPointF(cx + sx * radius, cy + sy * radius)

        if positive:
            pen = QPen(colour)
            pen.setWidthF(max(1.4, radius * 0.085))
            pen.setCapStyle(Qt.RoundCap)
            p.setPen(pen)
            p.drawLine(centre, tip)

            p.setPen(Qt.NoPen)
            p.setBrush(colour)
            p.drawEllipse(tip, ball, ball)

            p.setPen(QPen(_LABEL_C))
            p.setFont(font)
            box = ball * 3.0
            p.drawText(
                int(tip.x() - box / 2), int(tip.y() - box / 2),
                int(box), int(box), Qt.AlignCenter, AXIS_NAMES[axis])
        else:
            # Dimmed, no arm, no label: it marks the direction without
            # competing with the end an operator actually reads.
            faint = QColor(colour)
            faint.setAlpha(110)
            p.setPen(Qt.NoPen)
            p.setBrush(faint)
            p.drawEllipse(tip, ball * 0.52, ball * 0.52)

    p.restore()
