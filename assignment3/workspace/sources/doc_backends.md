# DOC_BACKENDS: Deep Agents - Backends

Source: https://docs.langchain.com/oss/python/deepagents/backends
Checked: 2026-12-22. Verbatim excerpts; link and card markup removed.

> `FilesystemBackend` reads and writes real files under a configurable root directory.

> This backend grants agents direct filesystem read/write access.

> 4. **Always** use `virtual_mode=True` with `root_dir` to enable path-based access restrictions (blocks `..`, `~`, and absolute paths outside root).

> Note that the default (`virtual_mode=False`) provides no security even with `root_dir` set.

> Use permissions to declaratively control which files and directories the agent can read or write. Permissions apply to the built-in filesystem tools and are evaluated before the backend is called.
