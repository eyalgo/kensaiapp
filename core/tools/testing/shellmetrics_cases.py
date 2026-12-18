"""Shared Bash inputs for analyzer and persistence contracts."""
from __future__ import annotations

PHANTOM_FIXTURE = (
    b"{\n"
    b'"$CORE_DIR/tools/locked_python.sh" - "$INSTANCE_ROOT" <<\'PYEOF\'\n'
    b"PYEOF\n"
    b"} | {\n"
    b"paths=()\n"
    b'[ ${#paths[@]} -gt 0 ] || exit 0\n'
    b'if ! "$GIT" -C "$product_path" rev-parse --git-dir >/dev/null 2>&1; then\n'
    b'  directional="x"\n'
    b"fi\n"
    b"}\n"
)


