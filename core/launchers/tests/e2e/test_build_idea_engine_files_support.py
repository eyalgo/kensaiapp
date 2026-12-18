"""The files a real-engine dry run of `build-idea` copies into its isolated host.

The tools are real files: a symlink would lead Python's `sys.path[0]` straight back to the whole
real tree. Each entry is one the engine imports when it starts, a top-level tool or a file of the
`kensai` package, so a module the engine starts importing is named here too.
"""

from __future__ import annotations

REAL_ENGINE_TOOLS = (
    "behave_run.py", "build_idea.py", "chain.py", "chain_development.py", "gate_suite.py", "empty_home.py",
    "journey_names.py", "journey_status.py", "reporters.py",
    "providers.py", "run_intelligence.py", "agent_run.py", "hook_wiring.py", "intelligence.py",
    "model_assignment.py", "task_context.py", "seat.py", "seed_route.py", "env_file.py", "completion_shim.py", "walk_stop.py",
    "pin.py", "pin_run.sh", "locked_python.sh", "pin_host_changed.py", "product_checkout.py",
    "development_path.py", "create_change_worktree.py", "record_declarations.py", "setup_seed.py",
    "kensai/__init__.py", "kensai/domain/__init__.py", "kensai/domain/language_registry.py", "kensai/domain/seed_items.py",
    "kensai/domain/seed_item_text.py", "kensai/domain/indented_block.py", "kensai/domain/labelled_line.py",
    "kensai/domain/gate_environment_decision.py", "kensai/domain/gate_environment_types.py", "kensai/domain/relabel.py",
    "kensai/ports/__init__.py", "kensai/ports/filesystem.py",
    "kensai/adapters/__init__.py", "kensai/adapters/filesystem.py",
    "kensai/entrypoints/__init__.py", "kensai/entrypoints/commit_builder/__init__.py",
    "kensai/entrypoints/commit_builder/program_path.py",
)
