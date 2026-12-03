"""Turn a templated ``.sql`` file into executable statements.

Two small, dependency-free functions:

  * ``render`` substitutes ``${FOOTPRINT_*}`` placeholders from the resolved
    environment, so the native scripts carry no hard-coded database or schema.
  * ``split_statements`` splits a script into individual statements on top-level
    ``;`` only -- never inside a ``$$ ... $$`` procedure body, a ``'...'`` string
    literal, or a ``--`` line comment -- so the Cortex procedures stay intact.
"""
from __future__ import annotations

import re

_PLACEHOLDER = re.compile(r"\$\{([A-Z0-9_]+)\}")


def render(sql_text: str, variables: dict[str, str]) -> str:
    """Replace ${VAR} with its value; leave unknown placeholders untouched."""
    return _PLACEHOLDER.sub(lambda m: variables.get(m.group(1), m.group(0)), sql_text)


def split_statements(sql_text: str) -> list[str]:
    """Split a SQL script into executable statements (see module docstring)."""
    stmts: list[str] = []
    buf: list[str] = []
    i, n = 0, len(sql_text)
    in_dollar = in_str = False
    while i < n:
        two = sql_text[i:i + 2]
        if not in_str and two == "$$":
            in_dollar = not in_dollar
            buf.append("$$")
            i += 2
            continue
        if in_dollar:
            buf.append(sql_text[i])
            i += 1
            continue
        ch = sql_text[i]
        if in_str:
            buf.append(ch)
            if ch == "'":
                if sql_text[i + 1:i + 2] == "'":   # escaped '' inside a string
                    buf.append("'")
                    i += 2
                    continue
                in_str = False
            i += 1
            continue
        if ch == "'":
            in_str = True
            buf.append(ch)
            i += 1
            continue
        if two == "--":                            # line comment -> skip to end of line
            j = sql_text.find("\n", i)
            i = n if j == -1 else j
            continue
        if ch == ";":
            s = "".join(buf).strip()
            if s:
                stmts.append(s)
            buf = []
            i += 1
            continue
        buf.append(ch)
        i += 1
    tail = "".join(buf).strip()
    if tail:
        stmts.append(tail)
    return stmts
