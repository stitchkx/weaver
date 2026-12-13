# Weaver

[![Latest release](https://img.shields.io/github/v/release/stitchkx/weaver)](https://github.com/stitchkx/weaver/releases/latest) [![Windows downloads](https://img.shields.io/badge/Windows-x64-2563eb)](https://github.com/stitchkx/weaver/releases/latest) [![License](https://img.shields.io/badge/License-PolyForm%20Noncommercial-5865f2)](LICENSE.md)

English · [简体中文](README.md) · [Security](SECURITY.md)

**A local Windows workspace for conversations with multiple AI models and file changes you can review before applying.**

| Mode | What you can do |
| --- | --- |
| **Chat** | Talk with 1–8 models across 1–5 discussion rounds per message, with Lead Writer summaries, mentions, muting, and resumable history. |
| **Work** | Group threads by local project, browse files in the right-hand Explorer (`Ctrl+Shift+E`), auto-select or pin references, and use 4 write tiers: Read only, Confirm writes (default), Auto-write new files, or Auto-write all (writes Windows only; browser preview is read-only). |
| **Multi-agent collaboration** | Save a model lineup as a reusable **group** across projects, let the coordinator auto-split a task across members, and ask members to peer-review and vote on each other's proposals once they finish (advisory only — you still decide). |
| **Project commands** | Register a per-project command allowlist (tests, formatters, etc.). Under an auto-write tier, a single-member task can run a registered command to verify what it just wrote — the model only picks from your labels and cannot compose its own command, arguments, or working directory. |
| **Web research (optional)** | Built-in weather, Wikipedia, and pasted HTTPS URLs; web search when configured with Brave, Tavily, or SearXNG. External services are contacted only when web research is enabled. |

## Get started

1. Download the Windows x64 or ARM64 desktop ZIP for your computer from [GitHub Releases](https://github.com/stitchkx/weaver/releases). Extract the whole folder and launch `Weaver.exe`. Weaver uses Microsoft Edge WebView2. The ARM64 build also needs Microsoft .NET Desktop Runtime 8.0 or later for ARM64.
2. From **Settings → Appearance**, choose **English** or **简体中文**. Some advanced panels and provider errors may still appear in Chinese. User content and model replies keep their original language.
3. Connect a model. Start [Magpie](https://github.com/yetone/magpie) on the same computer or configure a provider under **Settings → Providers**. By default, Weaver checks for a Magpie-compatible gateway at `127.0.0.1:3425`. If the gateway uses another port, set it in the Magpie settings panel. Installing Magpie and signing in are separate steps. Weaver does not import its account files.
4. To work with files, switch to **Work**, add a project folder, browse files in the right-hand **Explorer** (`Ctrl+Shift+E`), and pick one to five models. The menu above the composer can save that folder as the default. Permissions support four tiers: **Read only**, **Confirm writes** (default), **Auto-write new files**, and **Auto-write all**. Auto-write tiers are off by default; deletions, sensitive files (`.env`, keys, certificates), and files over 1 MB always require confirmation, and auto-applied writes can be undone (writes Windows only; browser preview is read-only).
5. Save a model lineup as a group ("Save current selection as a group") to reuse it from any project, or check **Automatically plan assignments** to let the coordinator split a task across members instead of writing the assignment yourself. Once members finish their proposals, **Ask members to peer-review** lets them vote on each other's work; the result is advisory, and you still choose what to apply. Under **Settings → Project commands** (accessible from the project menu), register an allowlist of commands a single-member task can run under an auto-write tier to verify a change it just wrote.

If you are upgrading from v0.1.0, close the old app, download the new ZIP from GitHub Releases, and extract it into a new folder. `Weaver.exe` opens with your existing local records.

Resume a conversation from **Recent chats** in the sidebar. Use the **⋯** menu next to a chat title to archive it, then go to **Settings → Archived chats** to restore it.

### Try a weather workbook

In a test project, choose **Reference files → Fetch weather to draft**, then enter a public location and coordinates, such as Berlin (`52.52`, `13.41`). Weaver queries the last three complete UTC dates and adds sourced historical data to a draft. Review and send the draft to your chosen model. After you approve `weather-report.xlsx`, use **Preview** or **Download** in the conversation. Weather data is supplied by [Open-Meteo](https://open-meteo.com/en/docs/historical-weather-api).

## Your data and model accounts

Weaver ships without API keys, subscription sessions, chat history, or workspace files. Your application records are stored on your computer. Model providers receive the messages and context you send them. By default, Weaver does not send the project's filename list; it automatically selects relevant reference files and includes any files you pin.

See [Model providers and subscriptions](docs/SUBSCRIPTIONS.en.md) for supported subscription keys, official API presets, and custom endpoints. The app is free to download. Providers bill under their own account terms.

## Other platforms

The Linux x64 and ARM64 browser previews run from a terminal. The platform workflow builds and tests macOS Intel and Apple Silicon candidates separately. See the [browser edition guide](docs/BROWSER-EDITION.md) for launch steps, dependencies, and feature coverage.

## Build from source

Use Python 3.13 on Windows and an isolated environment.

```bat
py -3.13 -m venv buildenv
buildenv\Scripts\python -m pip install "pywebview>=6.2.1" pyinstaller python-pptx pypdf pywin32 "PyJWT[crypto]>=2.10.1,<3" "aiohttp>=3.14,<4"
buildenv\Scripts\python -I scripts\build_exe.py dist
buildenv\Scripts\python -m unittest discover -s tests
```

Visit GitHub Issues to suggest a feature or report a reproducible problem. Use a test project and remove access tokens or personal data from logs and screenshots before sharing.

## Repository layout

- `agent_roundtable/` — conversation engine and CLI
- `server/` — local HTTP service, desktop entry point, and application data handling
- `web/` — browser interface and translations
- `scripts/` — build, packaging, and release smoke-test scripts
- `tests/`, `examples/`, `docs/` — tests, sample configurations, and documentation

## License

Weaver is free to use under the [PolyForm Noncommercial 1.0.0 license](LICENSE.md). See [NOTICE](NOTICE) for the required copyright notice. Built-in AI character avatars and provider brand icons are not covered by this license; see [NOTICE](NOTICE), [web/avatars/ai-girls/CREDITS.md](web/avatars/ai-girls/CREDITS.md), and [web/brands/CREDITS.md](web/brands/CREDITS.md).
