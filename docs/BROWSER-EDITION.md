# Weaver · Browser edition / 浏览器版

## English

This preview runs Weaver on your computer and opens it in your default browser. Extract the whole archive. Run these commands in a terminal from its containing directory.

```sh
cd Weaver
./weaver
```

Use the package for your OS and CPU architecture. `x64` means 64-bit Intel or AMD. `arm64` means 64-bit ARM, including Apple Silicon on macOS. The Linux preview is built on Debian 12 (glibc 2.36). It uses the system’s OpenSSL 3, libffi, SQLite, zlib, bzip2, liblzma, libuuid and C/C++ runtime libraries. The default-browser launcher on Linux requires a desktop session and a browser registered with the system. For an unsigned macOS preview, follow your organisation's software policy and macOS verification prompts. Press Ctrl+C in the terminal to exit.

Start your own Magpie instance on the same machine or configure your own API provider. API secrets stay in memory and need re-entry after restarting. Chat history persists locally. To let Work mode read a folder for this session, launch with `./weaver --workspace /absolute/path/to/project`. Pass the canonical folder path. The browser preview supports read-only work and does not persist work threads or project choices across restarts. Direct ChatGPT account sign-in is available in the Windows desktop edition. Native folder dialogs are available in the desktop editions. [macOS and Linux desktop previews](DESKTOP-PREVIEW.md)

## 简体中文

此预览版在本机运行，用默认浏览器打开界面。完整解压后，在终端进入解压目录，运行 `cd Weaver`，再运行 `./weaver`。按 Ctrl+C 退出。

下载与你的操作系统和处理器相符的包。`x64` 适用于 64 位 Intel／AMD，`arm64` 适用于 64 位 ARM，包含 macOS 的 Apple Silicon 机型。Linux 预览版在 Debian 12（glibc 2.36）构建，并使用系统的 OpenSSL 3、libffi、SQLite、zlib、bzip2、liblzma、libuuid 和 C/C++ 运行库。自动打开浏览器需要桌面会话和已注册的默认浏览器。若 macOS 预览包没有签名，请按所在组织的软件政策和系统提示处理。

可连接本机 Magpie，也可配置自己的 API。API 密钥只在当次运行内保留，重启需重新输入。普通聊天历史保留在本机。工作模式可通过 `./weaver --workspace /项目的绝对路径` 授权一个已解析的本机目录，本次运行只读，重启后工作会话和项目选择不保留。ChatGPT 本机账号直登由 Windows 桌面版提供。桌面版可打开系统目录选择器。[macOS 和 Linux 桌面预览版](DESKTOP-PREVIEW.md)
