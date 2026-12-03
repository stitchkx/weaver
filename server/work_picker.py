"""Select a workspace through the application's native window."""


def pick_directory() -> str | None:
    try:
        import webview
    except ImportError:
        raise ValueError('请在织雀桌面窗口中选择工作区。') from None
    if not webview.windows:
        raise ValueError('请在织雀桌面窗口中选择工作区。')
    selected = webview.windows[0].create_file_dialog(webview.FileDialog.FOLDER)
    return selected[0] if selected else None
