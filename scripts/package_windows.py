"""Build the portable Windows x64 ZIP with uv and an official Python embed ZIP."""
import argparse
from pathlib import Path
import subprocess
import tempfile
import zipfile
import shutil

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('embed_zip', type=Path, help='python-3.14.5-embed-amd64.zip from python.org')
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as directory:
        base = Path(directory)
        app = base / 'Roundtable'
        runtime = app / 'runtime'
        with zipfile.ZipFile(args.embed_zip) as archive:
            archive.extractall(runtime)
        exe = runtime / 'python.exe'
        subprocess.run([exe, '-c', 'import sys,struct;assert sys.version_info[:3]==(3,14,5) and struct.calcsize("P")==8'], check=True)
        wheels = base / 'wheels'
        subprocess.run(['uv', 'build', '--wheel', '--out-dir', str(wheels)], cwd=ROOT, check=True)
        (runtime / 'python314._pth').write_text('python314.zip\n.\npackages\n', encoding='ascii')
        subprocess.run(['uv', 'pip', 'install', '--python', str(exe), '--target', str(runtime/'packages'),
                        '--only-binary', ':all:', str(next(wheels.glob('*.whl')))], check=True)
        version = subprocess.check_output([exe, '-c', 'from agent_roundtable import __version__;print(__version__)'], text=True).strip()
        for record in (runtime / 'packages').glob('*.dist-info/direct_url.json'):
            record.unlink()
        shutil.rmtree(runtime / 'packages' / 'Scripts', ignore_errors=True)
        for name in ('LICENSE.md', 'NOTICE'):
            shutil.copyfile(ROOT / name, app / name)
        (app / 'Roundtable.cmd').write_bytes(b'@echo off\r\n"%~dp0runtime\\python.exe" -m server local %*\r\nif errorlevel 1 pause\r\n')
        (app / '使用说明.txt').write_text('织雀 Weaver · Windows 网页版\n\n完整解压 ZIP，双击 Roundtable.cmd。请保留启动窗口，结束时按 Ctrl+C。\n模型连接：打开「设置 → 供应商」，选择官方 API、第三方中转或支持直连的订阅套餐，再到「成员与路由」选择模型。已有 Magpie 的用户也可以使用本机网关。\n左侧「导入对话」可预览并导入文本聊天记录。在 AI 回复下点「保存为作品」即可从作品架打开、下载或查看历史版本。默认历史目录为用户目录下的 .agent-roundtable。\n更新时关闭旧版，解压新版到独立目录后启动。\n', encoding='utf-8-sig')
        dest = args.output / f'agent-roundtable-{version}-windows-x64.zip'
        with zipfile.ZipFile(dest, 'w', compression=zipfile.ZIP_DEFLATED) as archive:
            for path in sorted(app.rglob('*')):
                if path.is_file() and '__pycache__' not in path.parts:
                    archive.write(path, path.relative_to(base))
        print(dest)


if __name__ == '__main__':
    main()
