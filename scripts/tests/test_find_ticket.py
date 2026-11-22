#!/usr/bin/env python3
"""find_ticket must match a ticket's own line, never a `deps:` mention.

E1b-T6's line listed E1b-T7 as a dependency and came first on the board, so
the T7 build dispatch moved T6 (the owner's deferred map check) to building —
one `built` away from marking the owner's check done.
"""
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import boards  # noqa: E402

BOARD = """### E9 — Fixture
- [ ] E9-T6 — owner check — deps: [E9-T0, E9-T7] — status: building
- [ ] E9-T7 — the fix — deps: [E9-T0] — status: planned
- [x] E9-T8 — done — deps: [] — status: built
"""

failed = 0


def check(name, ok):
    global failed
    print(f"  {'PASS' if ok else 'FAIL'}  {name}")
    failed += not ok


with tempfile.TemporaryDirectory() as tmp:
    os.makedirs(os.path.join(tmp, "planning", "boards"))
    with open(os.path.join(tmp, "planning", "boards", "09-fixture.md"), "w") as f:
        f.write(BOARD)
    _, _, m = boards.find_ticket("E9-T7", tmp)
    check("a ticket named in an earlier line's deps resolves to its own line",
          m is not None and m.group(1) == "planned" and "the fix" in m.group(0))
    _, _, m = boards.find_ticket("E9-T6", tmp)
    check("the earlier ticket still resolves to itself",
          m is not None and m.group(1) == "building")
    _, _, m = boards.find_ticket("E9-T8", tmp)
    check("a ticked checkbox line still resolves",
          m is not None and m.group(1) == "built")
    _, _, m = boards.find_ticket("E9-T0", tmp)
    check("an id only ever mentioned in deps resolves to nothing", m is None)

if failed:
    sys.exit(f"{failed} find_ticket fixture(s) failed")
print("all find_ticket fixtures pass")
