# Weaver desktop preview / 桌面预览版

## 简体中文

- **macOS**。按处理器选择 Apple Silicon (`arm64`) 或 Intel (`x64`) 包。完整解压后，在 Finder 打开 `Weaver.app`。预览包未取得 Developer ID 签名和 Apple 公证，请按操作系统提示和所在组织的软件政策使用。
- **Linux**。按处理器选择 `x64` 或 `arm64` 包。Debian 12 需要图形会话和系统包 `python3-gi`、`gir1.2-gtk-3.0`、`gir1.2-webkit2-4.1`。完整解压后运行 `Weaver/weaver-desktop`。GTK 和 WebKitGTK 由系统维护。

桌面窗口提供聊天、模型连接和只读工作区。在「工作」中点击「选择工作目录」，可用系统目录选择器授权目录。关闭窗口即退出。普通聊天历史保存在本机。API 密钥、工作草稿和项目选择只在本次运行期间保留。Windows 版使用的 ChatGPT 本机账号登录在此预览版中不可用。

## English

- **macOS.** Choose Apple Silicon (`arm64`) or Intel (`x64`) for your Mac. Extract the full archive and open `Weaver.app` in Finder. Preview bundles lack Developer ID signing and Apple notarization. Follow your system prompts and organization’s software policy.
- **Linux.** Choose the `x64` or `arm64` archive for your machine. On Debian 12, use a graphical session with the distribution packages `python3-gi`, `gir1.2-gtk-3.0`, and `gir1.2-webkit2-4.1`. Extract the full archive and run `Weaver/weaver-desktop`. Linux uses the distribution’s GTK and WebKitGTK runtime.

The desktop window includes Chat, model connections, and a read-only workspace. In Work, use **Choose workspace folder** to authorize a folder with the system picker. Close the window to exit. Ordinary chat history is saved locally. API keys, work drafts, and project selections are kept for the running session. The Windows ChatGPT account sign-in flow is unavailable in these previews.
