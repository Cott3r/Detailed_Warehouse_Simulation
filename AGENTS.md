# Workspace Agent Rules

## Long-Running Background Tasks & Test Suites

- **Do NOT poll background tasks:** When a test suite or command runs in the background, **never** repeatedly call `manage_task(Action="status")` (e.g., `"Checked task Run ..."`). End your turn and wait for the system's automatic completion notification.
- **Full `pytest` suite runtime:** Running the full `warehouse_sim/.venv/bin/pytest` suite takes **more than 15 minutes**. Prefer targeted test files during iterative development, and when running the full suite in the background, wait for the completion notification without polling, timing out, or killing it prematurely.
