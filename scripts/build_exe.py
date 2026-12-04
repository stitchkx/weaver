"""构建 Windows 桌面版：dist/Weaver/Weaver.exe，并打成 ZIP。

在一个干净的虚拟环境里运行：
  py -3.13 -m venv buildenv
  buildenv\\Scripts\\python -m pip install "pywebview>=6.2.1" python-pptx pypdf pywin32 pyinstaller "PyJWT[crypto]>=2.10.1,<3" "aiohttp>=3.14,<4"
  buildenv\\Scripts\\python -I scripts\\build_exe.py <输出目录>

ARM64 使用 .github/workflows/platform-candidates.yml 中固定的 pywebview 提交，
并安装 ARM64 版 Microsoft .NET Desktop Runtime 8.0 或更新版本。
"""
import argparse
import hashlib
import shutil
import subprocess
import sys
import sysconfig
import tempfile
import zipfile
from importlib.metadata import distribution
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
APP_NAME = 'Weaver'
README = """织雀 Weaver · Windows 桌面版

启动：完整解压后双击 Weaver.exe。程序在自己的窗口里运行，不会打开浏览器；关闭窗口即退出。
需要 Microsoft Edge WebView2 运行库（Windows 10/11 通常已自带）。

工作：在左栏「项目」添加本机目录，点标题旁的 ☆ 可置顶。输入框上方显示当前项目，底部左侧可附文件和查看待写入改动，右侧可选择模型。成员先各自提案，再按你选的轮数互相讨论，由一位汇总。你可以补充要求、回答问题，在共同结论下选择需要写入的文件版本。

连接模型：设置 → 供应商，选择官方 API、第三方中转或支持直连的订阅套餐，再到「成员与路由」选择模型。
已在本机运行 Magpie 的用户可以直接选用网关模型。默认端口是 3425，可在「设置 → 供应商 → Magpie 本机网关」修改。

导入对话：左侧「导入对话」。超过 500 条或 1 MiB 的记录会只导入最近的部分，并在记录开头写明截取范围。
作品：在 AI 回复下点「保存为作品」，可在作品架打开、下载、查看历史版本。

记录保存在用户目录下的 .agent-roundtable。同一时间只能打开一个织雀窗口。
更新：关闭旧版，把新版解压到新的目录后启动；记录目录不变，历史会自动沿用。

风险提示：经第三方网关使用各家订阅套餐，可能违反其服务条款，有用户被停号的报告。是否使用由你自行判断。
许可证：PolyForm Noncommercial 1.0.0，仅限非商业用途。见 LICENSE.md 和 NOTICE。
"""


def copy_dependency_licenses(app):
    target = app / 'Third-party-licenses'
    target.mkdir()
    shutil.copyfile(Path(sys.base_prefix) / 'LICENSE.txt', target / 'Python-LICENSE.txt')
    packages = (
        'aiohappyeyeballs', 'aiohttp', 'aiosignal', 'attrs', 'bottle', 'cffi',
        'clr_loader', 'cryptography', 'frozenlist', 'idna', 'lxml', 'multidict',
        'packaging', 'Pillow', 'propcache', 'proxy_tools', 'PyJWT', 'pypdf',
        'python-pptx', 'pythonnet', 'pywebview', 'pywin32', 'typing_extensions',
        'xlsxwriter', 'yarl', 'pyinstaller',
    )
    for name in packages:
        package = distribution(name)
        for file in package.files or ():
            if not file.parts[0].endswith('.dist-info') or len(file.parts) < 2:
                continue
            if file.parts[1] != 'licenses' and not file.name.upper().startswith(('LICENSE', 'COPYING', 'NOTICE')):
                continue
            destination = target.joinpath(*file.parts)
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(package.locate_file(file), destination)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output', type=Path)
    parser.add_argument('--unpacked', action='store_true', help='仅生成可运行目录')
    args = parser.parse_args()
    platform = sysconfig.get_platform()
    arch = {'win-amd64': 'x64', 'win-arm64': 'arm64'}.get(platform)
    if arch is None:
        parser.error(f'Windows x64 or ARM64 Python is required (got {platform}).')
    if not sys.flags.isolated:
        parser.error('请使用 python -I 运行构建，避免加载虚拟环境之外的模块。')
    if sys.prefix == sys.base_prefix or 'include-system-site-packages = true' in (
        Path(sys.prefix, 'pyvenv.cfg').read_text(encoding='utf-8').lower()
    ):
        parser.error('请按脚本顶部的说明，在独立虚拟环境里运行构建。')
    args.output.mkdir(parents=True, exist_ok=True)
    sys.path.insert(0, str(ROOT))
    from agent_roundtable import __version__ as version

    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        entry = tmp / 'weaver_desktop.py'
        entry.write_text('from multiprocessing import freeze_support\nfreeze_support()\nfrom server.desktop import main\nraise SystemExit(main())\n', encoding='utf-8')
        version_file = tmp / 'version.txt'
        file_version = tuple(int(part) for part in version.split('.')) + (0,)
        version_file.write_text(f'''VSVersionInfo(
  ffi=FixedFileInfo(filevers={file_version}, prodvers={file_version}, fileType=1),
  kids=[StringFileInfo([StringTable('040904b0', [
    StringStruct('FileDescription', '{APP_NAME}'),
    StringStruct('FileVersion', '{version}.0'),
    StringStruct('InternalName', '{APP_NAME}'),
    StringStruct('OriginalFilename', '{APP_NAME}.exe'),
    StringStruct('ProductName', '{APP_NAME}'),
    StringStruct('ProductVersion', '{version}')
  ])]), VarFileInfo([VarStruct('Translation', [1033, 1200])])]
)
''', encoding='utf-8')
        sep = ';'
        data = [f'{ROOT / "web"}{sep}web', f'{ROOT / "server" / "CHATGPT-LOCAL.md"}{sep}server']
        command = [sys.executable, '-I', '-m', 'PyInstaller', '--noconfirm', '--clean', '--windowed', '--onedir',
                   '--name', APP_NAME, '--version-file', str(version_file),
                   '--icon', str(ROOT / 'web' / 'weaver.ico'), '--paths', str(ROOT),
                   '--distpath', str(tmp / 'dist'), '--workpath', str(tmp / 'build'), '--specpath', str(tmp),
                   '--hidden-import', 'server.local', '--hidden-import', 'webview.platforms.edgechromium',
                   '--collect-data', 'pptx', '--copy-metadata', 'python-pptx', '--exclude-module', 'tkinter', '--exclude-module', 'unittest', '--exclude-module', 'pydoc']
        for item in data:
            command += ['--add-data', item]
        subprocess.run(command + [str(entry)], check=True, cwd=ROOT)

        app = tmp / 'dist' / APP_NAME
        for cache in app.rglob('__pycache__'):
            shutil.rmtree(cache, ignore_errors=True)
        for name in ('LICENSE.md', 'NOTICE'):
            shutil.copyfile(ROOT / name, app / name)
        copy_dependency_licenses(app)
        readme = README
        if arch == 'arm64':
            readme += ('\nWindows ARM64 另需 ARM64 版 Microsoft .NET Desktop Runtime 8.0 或更新版本。\n'
                       '下载：https://dotnet.microsoft.com/download/dotnet\n')
        (app / '使用说明.txt').write_text(readme, encoding='utf-8-sig')

        if args.unpacked:
            dest = args.output / app.name
            shutil.copytree(app, dest)
            print(dest)
            return

        dest = args.output / f'{APP_NAME.lower()}-{version}-windows-{arch}-desktop.zip'
        with zipfile.ZipFile(dest, 'w', compression=zipfile.ZIP_DEFLATED) as archive:
            for path in sorted(app.rglob('*')):
                if path.is_file():
                    archive.write(path, path.relative_to(app.parent))
        digest = hashlib.sha256(dest.read_bytes()).hexdigest()
        print(dest)
        print('SHA-256', digest)


if __name__ == '__main__':
    main()
