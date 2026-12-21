"""pytest collection rules for scaffold/runner.

These files are launcher-only: each one rebinds its module aliases (stage, files, data, ...)
only inside `if __name__ == "__main__"`, and then re-runs itself as a `--child` under the
pinned interpreter, in an isolated packet directory. Collected by pytest they only fail with
NameError/PermissionError, so they are not collected here. They are NOT deleted or weakened:
run each with the command given for it. test_launcher_only_guard.py keeps this list honest.
"""

# file -> the launcher command that really runs it (group = test | contract | security)
LAUNCHER_ONLY = {
    "test_stage_receipt.py": "python -IB scaffold/runner/test_stage_receipt.py <group>",
    "test_tool_primitives.py": "python -IB scaffold/runner/test_tool_primitives.py <group>",
    "test_file_primitives.py": "python -IB scaffold/runner/test_file_primitives.py <group>",
    "test_data_primitives.py": "python -IB scaffold/runner/test_data_primitives.py <group>",
    "test_media_primitives.py": "python -IB scaffold/runner/test_media_primitives.py <group>",
    "test_pdf_primitives.py": "python -IB scaffold/runner/test_pdf_primitives.py <group>",
    "test_native_workflow.py": "python -IB scaffold/runner/test_native_workflow.py <group>",
    "test_resource_window.py": "python -IB scaffold/runner/test_resource_window.py <group>",
}

collect_ignore = sorted(LAUNCHER_ONLY)
