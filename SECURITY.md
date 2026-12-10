# Security

## Report a vulnerability

Use GitHub's private vulnerability reporting when the repository offers it. If it is unavailable, open an issue requesting a private channel and include only a brief description. Keep credentials, local paths, workspace contents, chat transcripts, and detailed reproduction material out of public issues.

## Data boundaries

- The Windows release contains the program and its runtime dependencies. You configure model access on your own computer.
- The local HTTP server binds to `127.0.0.1`. Keep this personal instance on your computer.
- The optional Magpie connection goes to the configured IPv4 loopback port. Each model receives only the context assembled for the action the user initiates. A cloud route may send that context to its provider.
- By default, Weaver does not send the project's relative filename list (`include_file_list: false`). Only automatically selected reference files and files you pin have their contents sent to participating models. On larger projects, automatic file selection sends only the task text and a bounded list of relative paths with byte sizes (not file contents) to the selection model; on small text-only projects, selection is skipped and those file contents are included directly. Work history is encrypted on Windows and can be reopened without initiating inference.
- External web services are contacted only when web research is turned on (or when you run the manual weather action). Depending on what you use, the following data is sent:

| Source | Data sent |
| --- | --- |
| Weather (Open-Meteo: `geocoding-api.open-meteo.com`, `api.open-meteo.com`, `archive-api.open-meteo.com`) | Place name or coordinates |
| Wikipedia (`zh.wikipedia.org`, `en.wikipedia.org`) | Search queries |
| HTTPS links pasted in your message | Only those pasted URLs are fetched |
| User-configured search provider (Brave, Tavily, or self-hosted SearXNG) | Search queries |

- When pre-send redaction is enabled, search queries also pass through the redaction rules before leaving your machine. Page fetches allow HTTPS on port 443 and public IP addresses only, re-check every redirect (up to 3 redirects), and enforce size (512 KiB) and content-type limits. Fetched web content is passed to models only as reference data and is not written to disk. Follow-up lookup markers from model replies can only trigger keyword searches, never arbitrary URL fetches. Search provider API keys are stored encrypted on Windows.
- Optional pre-send redaction is off by default; when enabled, it applies to text sent to model providers and search services before transmission.
- Work mode has four write permission tiers: **Read only**, **Confirm writes** (default), **Auto-write new files**, and **Auto-write all**. Automatic write tiers are off by default and require explicit user selection. File deletions, sensitive files (such as `.env`, private keys, and certificates), and files over 1 MB always require confirmation. Auto-applied writes can be undone. Browser preview workspaces are read-only. Keep important files backed up and inspect the diff before approving.
