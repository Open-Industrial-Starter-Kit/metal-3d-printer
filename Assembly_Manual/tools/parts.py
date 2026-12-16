#!/usr/bin/env python3
"""Part names, shared by the content builder and the model builder.

content/assembly_steps.json writes a repeated part as 'LMH16UU bearing (2x)'.
The manual shows the count in its own column, and the 3D model names the node
after the part, so both builders have to agree on where the name stops and the
count begins.
"""

import re

QTY = re.compile(r"\s*\((\d+)\s*x\)\s*$", re.IGNORECASE)


def split_qty(name):
    """'LMH16UU bearing (2x)' -> ('LMH16UU bearing', 2)."""
    found = QTY.search(name)
    if not found:
        return name, 1
    return name[:found.start()].strip(), int(found.group(1))
