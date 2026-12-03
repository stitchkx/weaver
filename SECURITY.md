# Security

## Report a vulnerability

Use GitHub's private vulnerability reporting when the repository offers it. If it is unavailable, open an issue requesting a private channel and include only a brief description. Keep credentials, local paths, workspace contents, chat transcripts, and detailed reproduction material out of public issues.

## Data boundaries

- The Windows release contains the program and its runtime dependencies. You configure model access on your own computer.
- The local HTTP server binds to `127.0.0.1`. Keep this personal instance on your computer.
- The optional Magpie connection goes to the configured IPv4 loopback port. Each model receives only the context assembled for the action the user initiates. A cloud route may send that context to its provider.
- With a project selected, you can disable sharing of relative filenames under **Reference files**. Attachment contents are shared by selection. Work history is encrypted on Windows and can be reopened without initiating inference.
- The public weather action sends the two coordinates you enter to Open-Meteo. The retrieved data is put into a draft for you to review.
- Model proposals write to the selected project only after you select and approve a version. Read-only tasks cannot apply proposals. Keep important files backed up and inspect the diff before approving.
