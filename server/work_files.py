"""Workspace capability. Supply the absolute canonical directory from the desktop picker.

Paths are slash-separated and relative. read and apply return path, text and the
SHA-256 of the on-disk bytes. Text edits preserve UTF-8 or BOM-marked UTF-16.
Office files are create-only:
DOCX takes one paragraph per line, XLSX takes CSV records (literal string cells),
and PPTX takes slides separated by a line containing --- (creation requires the
bundled python-pptx package). Office reads return a plain-text projection.
PDF text layers are read in a memory- and time-limited process. Windows updates require a
transaction-capable local volume. POSIX updates serialize participating writers
with a directory flock; unrelated writers must honor the same lock for CAS.
"""
import codecs
import contextlib
import csv
import hashlib
import io
import os
import re
import secrets
import stat
import threading
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET
from xml.sax.saxutils import escape

TEXT = set('.txt .md .markdown .csv .tsv .json .jsonl .yaml .yml .toml .ini .xml .html .css .js .mjs .cjs .jsx .ts .tsx .py .go .rs .java .c .cpp .h .hpp .cs .rb .php .sql .sh .ps1 .swift .kt .r .vue .svelte'.split())
OFFICE = {'.docx', '.xlsx', '.pptx'}
MAX_TEXT = 512 * 1024
MAX_FILE = 4 * 1024 * 1024
MAX_XML = 8 * 1024 * 1024
MAX_ENTRIES = 10000
MAX_DEPTH = 16
_LOCK = threading.RLock()
_SECRET = re.compile(r'credential|secret|password|passwd|token|api[-_]?key|private[-_]?key|service[-_]?account|^id_(rsa|ed25519|ecdsa)|^(?:auth|oauth|keys?|cookies?|sessions?)\.(?:json|txt|csv|ya?ml|toml|ini)$|^kubeconfig', re.I)


def _name(s):
    device = s.split('.')[0].rstrip().upper()
    return (0 < len(s) <= 255 and not s.startswith('.') and not s.endswith((' ', '.'))
            and not re.search(r'[<>:"/\\|?*~\x00-\x1f\x7f]', s) and not _SECRET.search(s)
            and device not in {'CON', 'PRN', 'AUX', 'NUL', 'CONIN$', 'CONOUT$', 'CLOCK$'}
            and not re.fullmatch(r'(COM|LPT)[0-9¹²³]', device))


def _parts(path):
    if not isinstance(path, str) or len(path) > 1024:
        raise ValueError('Invalid workspace path')
    parts = path.split('/')
    if len(parts) > MAX_DEPTH or not all(map(_name, parts)) or Path(path).suffix.lower() not in TEXT | OFFICE | {'.pdf'}:
        raise ValueError('Unsupported workspace path')
    return parts


def _safe(st):
    return not stat.S_ISLNK(st.st_mode) and not getattr(st, 'st_file_attributes', 0) & 1024


if os.name == 'nt':
    import ctypes
    import msvcrt
    from ctypes import wintypes as W

    _kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    _open = _kernel.CreateFileW
    _open.argtypes = [W.LPCWSTR, W.DWORD, W.DWORD, W.LPVOID, W.DWORD, W.DWORD, W.HANDLE]
    _open.restype = W.HANDLE

    def _win_fd(path, directory):
        # Pin each directory against rename/reparse mutation until the operation ends.
        handle = _open(str(path), 0x80 if directory else 0x80000000, 1, None, 3,
                       0x00200000 | (0x02000000 if directory else 0), None)
        if handle == W.HANDLE(-1).value:
            raise ctypes.WinError(ctypes.get_last_error())
        return msvcrt.open_osfhandle(handle, os.O_RDONLY | os.O_BINARY)


@contextlib.contextmanager
def _directory(parent, name):
    if os.name == 'nt':
        value = Path(name) if parent is None else parent / name
        fd = _win_fd(value, True)
    else:
        fd = os.open(name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=parent)
        value = fd
    try:
        st = os.fstat(fd)
        if not _safe(st) or not stat.S_ISDIR(st.st_mode):
            raise ValueError('Invalid workspace directory')
        yield value, st
    finally:
        os.close(fd)


def _at(parent, name):
    return (parent / name, {}) if os.name == 'nt' else (name, {'dir_fd': parent})


def _bytes(parent, name):
    path, kwargs = _at(parent, name)
    fd = (_win_fd(path, False) if os.name == 'nt' else
          os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, **kwargs))
    with os.fdopen(fd, 'rb') as f:
        st = os.fstat(fd)
        bound = MAX_FILE if Path(name).suffix.lower() in OFFICE | {'.pdf'} else MAX_TEXT
        if not _safe(st) or not stat.S_ISREG(st.st_mode) or st.st_nlink != 1 or st.st_size > bound:
            raise ValueError('Unsupported file or file exceeds limit')
        data = f.read(bound + 1)
        if len(data) > bound:
            raise ValueError('File exceeds limit')
        return data, st


class WorkspaceFiles:
    def __init__(self, root):
        root = Path(root)
        if (not root.is_absolute() or '..' in root.parts or
                (os.name == 'nt' and not re.fullmatch(r'[A-Za-z]:', root.drive)) or
                root != root.resolve(strict=True)):
            raise ValueError('Select a canonical local directory')
        self._root = root
        with self._parent([]) as (_, st):
            self._identity = st

    @contextlib.contextmanager
    def _parent(self, parts):
        with contextlib.ExitStack() as stack:
            parent = None
            for part in self._root.parts:
                parent, st = stack.enter_context(_directory(parent, part))
            if hasattr(self, '_identity') and not os.path.samestat(st, self._identity):
                raise ValueError('Workspace directory changed')
            for part in parts:
                parent, st = stack.enter_context(_directory(parent, part))
            yield parent, st

    def verify_directory(self, parts, expected):
        """Reopen a previously checked directory and compare its current identity."""
        if len(parts) > MAX_DEPTH or not all(map(_name, parts)):
            raise ValueError('Invalid workspace directory')
        with self._parent(parts) as (handle, current):
            if os.name == 'nt':
                observed = handle.stat(follow_symlinks=False)
                if not _safe(observed) or not os.path.samestat(observed, current):
                    raise ValueError('Workspace directory changed')
            if not os.path.samestat(expected, current):
                raise ValueError('Workspace directory changed')

    def list_files(self):
        paths = []
        visited = 0

        def walk(parent, prefix):
            nonlocal visited
            with os.scandir(parent) as entries:
                for item in entries:
                    visited += 1
                    if visited > MAX_ENTRIES:
                        raise ValueError('Workspace listing limit exceeded')
                    if not _name(item.name):
                        continue
                    path = prefix + [item.name]
                    relative = '/'.join(path)
                    if len(relative) > 1024:
                        continue
                    try:
                        st = item.stat(follow_symlinks=False)
                        if not _safe(st):
                            continue
                        if stat.S_ISDIR(st.st_mode) and len(path) < MAX_DEPTH:
                            with _directory(parent, item.name) as (child, _):
                                walk(child, path)
                        elif stat.S_ISREG(st.st_mode) and Path(item.name).suffix.lower() in TEXT | OFFICE | {'.pdf'}:
                            target, kwargs = _at(parent, item.name)
                            info = os.stat(target, follow_symlinks=False, **kwargs)
                            bound = MAX_FILE if Path(item.name).suffix.lower() in OFFICE | {'.pdf'} else MAX_TEXT
                            if _safe(info) and info.st_nlink == 1 and info.st_size <= bound:
                                paths.append(relative)
                    except (FileNotFoundError, PermissionError, NotADirectoryError):
                        continue
        with self._parent([]) as (root, _):
            walk(root, [])
        return sorted(paths)

    def read_bytes(self, path):
        parts = _parts(path)
        with self._parent(parts[:-1]) as (parent, _):
            data, _ = _bytes(parent, parts[-1])
        return data

    def read(self, path):
        return _result(path, self.read_bytes(path))

    def apply(self, path, text, expected_sha256):
        parts = _parts(path)
        ext = Path(path).suffix.lower()
        if ext == '.pdf':
            raise ValueError('PDF 仅支持读取。')
        if expected_sha256 is not None and (not isinstance(expected_sha256, str) or
                not re.fullmatch('[0-9a-f]{64}', expected_sha256) or ext in OFFICE):
            raise ValueError('Expected a text file and its exact SHA-256')
        if not isinstance(text, str) or len(text) > MAX_TEXT or '\x00' in text:
            raise ValueError('Invalid text')
        data = text.encode('utf-8')
        if len(data) > MAX_TEXT:
            raise ValueError('Text exceeds limit')
        if ext in OFFICE:
            data = _create_office(ext, text)
        with _LOCK, self._parent(parts[:-1]) as (parent, _):
            name, kwargs = _at(parent, parts[-1])
            if os.name == 'nt' and expected_sha256 is not None:
                return _result(path, _windows_update(name, text, expected_sha256))
            if expected_sha256 is not None:
                old, _ = _bytes(parent, parts[-1])
                if hashlib.sha256(old).hexdigest() != expected_sha256:
                    raise ValueError('File changed since preview')
                data = _replacement_text(old, text)
            result = _result(path, data)
            tmp, _ = _at(parent, '.workspace-' + secrets.token_hex(16))
            fd = os.open(tmp, os.O_CREAT | os.O_EXCL | os.O_WRONLY | getattr(os, 'O_BINARY', 0), 0o600, **kwargs)
            try:
                with os.fdopen(fd, 'wb') as f:
                    f.write(data)
                    f.flush()
                    os.fsync(f.fileno())
                dirs = {} if os.name == 'nt' else {'src_dir_fd': parent, 'dst_dir_fd': parent}
                if expected_sha256 is None:
                    if os.name == 'nt':
                        os.rename(tmp, name)  # Win32 rename fails if the destination exists.
                    else:
                        os.link(tmp, name, **dirs, follow_symlinks=False)
                else:
                    import fcntl
                    fcntl.flock(parent, fcntl.LOCK_EX)
                    try:
                        old, st = _bytes(parent, parts[-1])
                        if hashlib.sha256(old).hexdigest() != expected_sha256:
                            raise ValueError('File changed since preview')
                        os.chmod(tmp, stat.S_IMODE(st.st_mode) & 0o777, **kwargs)
                        os.replace(tmp, name, **dirs)
                    finally:
                        fcntl.flock(parent, fcntl.LOCK_UN)
            finally:
                try:
                    os.unlink(tmp, **kwargs)
                except FileNotFoundError:
                    pass
        return result

    def list_dir(self, relative_dir='', *, skip_dirs=None, limit=2000):
        from collections.abc import Iterable
        default_skip = frozenset({'node_modules', '.git', '.venv', 'venv', '__pycache__', 'dist', 'build', '.next', 'target'})
        skip = default_skip if skip_dirs is None else frozenset(
            s for s in skip_dirs if isinstance(s, str) and s
        ) if isinstance(skip_dirs, Iterable) else default_skip
        if relative_dir in ('', None):
            parts = []
        else:
            if not isinstance(relative_dir, str) or len(relative_dir) > 1024:
                raise ValueError('Invalid workspace path')
            parts = relative_dir.split('/')
            if len(parts) > MAX_DEPTH or not all(map(_name, parts)):
                raise ValueError('Unsupported workspace path')
        cap = max(1, min(int(limit), 2000))
        entries = []
        truncated = False
        try:
            with self._parent(parts) as (parent, _):
                with os.scandir(parent) as items:
                    for item in items:
                        if not _name(item.name):
                            continue
                        rel = '/'.join(parts + [item.name])
                        if len(rel) > 1024:
                            continue
                        try:
                            st = item.stat(follow_symlinks=False)
                            if not _safe(st):
                                continue
                            if stat.S_ISDIR(st.st_mode):
                                if item.name in skip or len(parts) + 1 > MAX_DEPTH:
                                    continue
                                if len(entries) >= cap:
                                    truncated = True
                                    break
                                entries.append({'name': item.name, 'path': rel, 'is_dir': True, 'size': 0})
                            elif stat.S_ISREG(st.st_mode) and Path(item.name).suffix.lower() in TEXT | OFFICE | {'.pdf'}:
                                target, kwargs = _at(parent, item.name)
                                info = os.stat(target, follow_symlinks=False, **kwargs)
                                bound = MAX_FILE if Path(item.name).suffix.lower() in OFFICE | {'.pdf'} else MAX_TEXT
                                if _safe(info) and info.st_nlink == 1 and info.st_size <= bound:
                                    if len(entries) >= cap:
                                        truncated = True
                                        break
                                    entries.append({'name': item.name, 'path': rel, 'is_dir': False, 'size': info.st_size})
                        except (FileNotFoundError, PermissionError, NotADirectoryError):
                            continue
        except OSError:
            raise ValueError('Invalid workspace path') from None
        entries.sort(key=lambda e: (not e['is_dir'], e['name'].casefold()))
        return {'path': '/'.join(parts), 'entries': entries, 'truncated': truncated}

    def list_files_bounded(self, limit=MAX_ENTRIES, *, skip_dirs=None):
        from collections import deque
        from collections.abc import Iterable
        default_skip = frozenset({'node_modules', '.git', '.venv', 'venv', '__pycache__', 'dist', 'build', '.next', 'target'})
        skip = default_skip if skip_dirs is None else frozenset(
            s for s in skip_dirs if isinstance(s, str) and s
        ) if isinstance(skip_dirs, Iterable) else default_skip
        cap = max(1, min(int(limit), MAX_ENTRIES))
        paths = []
        visited = 0
        truncated = False
        queue = deque([[]])
        while queue and not truncated:
            prefix = queue.popleft()
            try:
                with self._parent(prefix) as (parent, _):
                    with os.scandir(parent) as items:
                        for item in items:
                            visited += 1
                            if visited > cap or len(paths) >= cap:
                                truncated = True
                                break
                            if not _name(item.name):
                                continue
                            rel_parts = prefix + [item.name]
                            relative = '/'.join(rel_parts)
                            if len(relative) > 1024:
                                continue
                            try:
                                st = item.stat(follow_symlinks=False)
                                if not _safe(st):
                                    continue
                                if stat.S_ISDIR(st.st_mode):
                                    if item.name not in skip and len(rel_parts) < MAX_DEPTH:
                                        queue.append(rel_parts)
                                elif stat.S_ISREG(st.st_mode) and Path(item.name).suffix.lower() in TEXT | OFFICE | {'.pdf'}:
                                    target, kwargs = _at(parent, item.name)
                                    info = os.stat(target, follow_symlinks=False, **kwargs)
                                    bound = MAX_FILE if Path(item.name).suffix.lower() in OFFICE | {'.pdf'} else MAX_TEXT
                                    if _safe(info) and info.st_nlink == 1 and info.st_size <= bound:
                                        paths.append(relative)
                            except (FileNotFoundError, PermissionError, NotADirectoryError):
                                continue
            except (FileNotFoundError, PermissionError, NotADirectoryError, ValueError):
                continue
        return {'files': sorted(paths), 'truncated': truncated}

    def remove_created(self, path, expected_sha256):
        parts = _parts(path)
        if not isinstance(expected_sha256, str) or not re.fullmatch('[0-9a-f]{64}', expected_sha256):
            raise ValueError('Expected a valid SHA-256')
        with _LOCK, self._parent(parts[:-1]) as (parent, _):
            name, kwargs = _at(parent, parts[-1])
            if os.name == 'nt':
                old, st = _bytes(parent, parts[-1])
                if hashlib.sha256(old).hexdigest() != expected_sha256:
                    raise ValueError('File changed since preview')
                st_now = os.stat(name, follow_symlinks=False)
                if not _safe(st_now) or not stat.S_ISREG(st_now.st_mode) or not os.path.samestat(st, st_now):
                    raise ValueError('File changed since preview')
                os.unlink(name)
            else:
                import fcntl
                fcntl.flock(parent, fcntl.LOCK_EX)
                try:
                    old, _ = _bytes(parent, parts[-1])
                    if hashlib.sha256(old).hexdigest() != expected_sha256:
                        raise ValueError('File changed since preview')
                    os.unlink(name, **kwargs)
                finally:
                    fcntl.flock(parent, fcntl.LOCK_UN)


    @contextlib.contextmanager
    def _mutation_parent(self, parts):
        if os.name != 'nt':
            with self._parent(parts) as parent:
                yield parent
            return
        with contextlib.ExitStack() as stack:
            directory = Path(self._root.anchor)
            st = stack.enter_context(_windows_pinned_directory(directory))
            for part in self._root.parts[1:]:
                directory /= part
                st = stack.enter_context(_windows_pinned_directory(directory))
            if not os.path.samestat(st, self._identity):
                raise ValueError('Workspace directory changed')
            for part in parts:
                directory /= part
                st = stack.enter_context(_windows_pinned_directory(directory))
            yield directory, st

    def preview_delete(self, path):
        """Read an undoable text file with a digest and its on-disk encoding tag."""
        parts = _manual_text_parts(path)
        with self._parent(parts[:-1]) as (parent, _):
            data, _ = _bytes(parent, parts[-1])
        result = _result(path, data)
        bom, encoding = _text_encoding(data)
        return {'text': result['text'], 'sha256': result['sha256'],
                'encoding': 'utf-8-sig' if bom == codecs.BOM_UTF8 else encoding}

    def delete_existing(self, path, expected_sha256):
        """Delete a regular text file after verifying its exact on-disk digest."""
        parts = _manual_text_parts(path)
        if not isinstance(expected_sha256, str) or not re.fullmatch('[0-9a-f]{64}', expected_sha256):
            raise ValueError('Expected a valid SHA-256')
        with _LOCK, self._mutation_parent(parts[:-1]) as (parent, parent_stat):
            name, kwargs = _at(parent, parts[-1])
            if os.name == 'nt':
                fd = _windows_open_delete(name)
            else:
                import fcntl
                # Closing the pinned parent also releases the writer lock.
                fcntl.flock(parent, fcntl.LOCK_EX)
                fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, **kwargs)
            with os.fdopen(fd, 'rb') as source:
                st = os.fstat(fd)
                if not _manual_file_stat(st):
                    raise ValueError('Unsupported file or file exceeds limit')
                data = source.read(MAX_TEXT + 1)
                if len(data) > MAX_TEXT or hashlib.sha256(data).hexdigest() != expected_sha256:
                    raise ValueError('File changed since preview')
                _result(path, data)  # Require a lossless, supported text preview even for direct callers.
                self.verify_directory(parts[:-1], parent_stat)
                if os.name == 'nt':
                    _windows_dispose_delete(fd)
                else:
                    current = os.stat(name, follow_symlinks=False, **kwargs)
                    if (not _manual_file_stat(current) or not os.path.samestat(st, current) or
                            (st.st_size, st.st_mtime_ns, st.st_ctime_ns) !=
                            (current.st_size, current.st_mtime_ns, current.st_ctime_ns)):
                        raise ValueError('File changed since preview')
                    os.unlink(name, **kwargs)

    def restore_deleted(self, path, original_text, original_encoding):
        """Restore a preview's exact bytes, exclusively creating the destination."""
        parts = _manual_text_parts(path)
        if (not isinstance(original_text, str) or len(original_text) > MAX_TEXT or '\x00' in original_text):
            raise ValueError('Invalid text')
        if not isinstance(original_encoding, str) or original_encoding not in _MANUAL_BOMS:
            raise ValueError('Invalid original encoding')
        bom = _MANUAL_BOMS[original_encoding]
        encoding = 'utf-8' if original_encoding == 'utf-8-sig' else original_encoding
        data = bom + original_text.encode(encoding)
        if len(data) > MAX_TEXT:
            raise ValueError('Text exceeds limit in the original encoding')
        if len(original_text.encode('utf-8')) > MAX_TEXT:
            raise ValueError('Invalid or oversized extracted text')
        with _LOCK, self._mutation_parent(parts[:-1]) as (parent, parent_stat):
            name, kwargs = _at(parent, parts[-1])
            tmp, _ = _at(parent, '.workspace-' + secrets.token_hex(16))
            fd = os.open(tmp, os.O_CREAT | os.O_EXCL | os.O_WRONLY | getattr(os, 'O_BINARY', 0), 0o600, **kwargs)
            try:
                with os.fdopen(fd, 'wb') as output:
                    output.write(data)
                    output.flush()
                    os.fsync(output.fileno())
                self.verify_directory(parts[:-1], parent_stat)
                if os.name == 'nt':
                    os.rename(tmp, name)  # Win32 rename fails if the destination exists.
                else:
                    os.link(tmp, name, src_dir_fd=parent, dst_dir_fd=parent, follow_symlinks=False)
            finally:
                try:
                    os.unlink(tmp, **kwargs)
                except FileNotFoundError:
                    pass


_MANUAL_BOMS = {'utf-8': b'', 'utf-8-sig': codecs.BOM_UTF8,
                'utf-16-le': codecs.BOM_UTF16_LE, 'utf-16-be': codecs.BOM_UTF16_BE}


def _manual_text_parts(path):
    parts = _parts(path)
    if Path(parts[-1]).suffix.lower() not in TEXT:
        raise ValueError('Expected a text file')
    return parts


def _manual_file_stat(st):
    return _safe(st) and stat.S_ISREG(st.st_mode) and st.st_nlink == 1 and st.st_size <= MAX_TEXT


def _windows_manual_fd(path, access, share, flags):
    handle = _open(str(path), access, share, None, 3, flags, None)
    if handle == W.HANDLE(-1).value:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        return msvcrt.open_osfhandle(handle, os.O_RDONLY | os.O_BINARY)
    except OSError:
        _kernel.CloseHandle(W.HANDLE(handle))
        raise


@contextlib.contextmanager
def _windows_pinned_directory(path):
    # FILE_LIST_DIRECTORY participates in sharing checks. Share read/write, omit delete.
    # OPEN_REPARSE_POINT makes us inspect the directory entry itself.
    fd = _windows_manual_fd(path, 0x81, 0x3, 0x00200000 | 0x02000000)
    try:
        st = os.fstat(fd)
        current = path.stat(follow_symlinks=False)
        if (not _safe(st) or not stat.S_ISDIR(st.st_mode) or not _safe(current) or
                not os.path.samestat(st, current)):
            raise ValueError('Invalid workspace directory')
        yield st
    finally:
        os.close(fd)


def _windows_open_delete(name):
    # Deny competing I/O and rename while checking and deleting this exact handle.
    return _windows_manual_fd(name, 0x80000000 | 0x00010000, 0, 0x00200000)


def _windows_dispose_delete(fd):
    dispose = _kernel.SetFileInformationByHandle
    dispose.argtypes = [W.HANDLE, ctypes.c_int, W.LPVOID, W.DWORD]
    dispose.restype = W.BOOL
    delete_file = ctypes.c_ubyte(1)  # FILE_DISPOSITION_INFO.DeleteFile (BOOLEAN)
    if not dispose(msvcrt.get_osfhandle(fd), 4, ctypes.byref(delete_file), ctypes.sizeof(delete_file)):
        raise ctypes.WinError(ctypes.get_last_error())


def _windows_update(name, text, digest):
    # TxF detects competing filesystem writes, including from other applications.
    # Unsupported volumes fail closed.
    ktm = ctypes.WinDLL('ktmw32', use_last_error=True)
    create = ktm.CreateTransaction
    create.argtypes = [W.LPVOID, W.LPVOID, W.DWORD, W.DWORD, W.DWORD, W.DWORD, W.LPWSTR]
    create.restype = W.HANDLE
    handle = create(None, None, 0, 0, 0, 0, None)
    if handle == W.HANDLE(-1).value:
        raise ctypes.WinError(ctypes.get_last_error())
    tx = W.HANDLE(handle)
    try:
        op = _kernel.CreateFileTransactedW
        op.argtypes = _open.argtypes + [W.HANDLE, W.LPVOID, W.LPVOID]
        op.restype = W.HANDLE
        h = op(str(name), 0xC0000000, 1, None, 3, 0x00200000, None, tx, None, None)
        if h == W.HANDLE(-1).value:
            raise ctypes.WinError(ctypes.get_last_error())
        with os.fdopen(msvcrt.open_osfhandle(h, os.O_BINARY | os.O_RDWR), 'r+b') as f:
            st = os.fstat(f.fileno())
            if (not _safe(st) or not stat.S_ISREG(st.st_mode) or st.st_nlink != 1 or
                    st.st_size > MAX_TEXT):
                raise ValueError('File changed since preview')
            old = f.read(MAX_TEXT + 1)
            if hashlib.sha256(old).hexdigest() != digest:
                raise ValueError('File changed since preview')
            data = _replacement_text(old, text)
            f.seek(0)
            f.write(data)
            f.truncate()
        if not ktm.CommitTransaction(tx):
            raise ctypes.WinError(ctypes.get_last_error())
        return data
    finally:
        _kernel.CloseHandle(tx)


def _text_encoding(data):
    for bom, encoding in ((codecs.BOM_UTF8, 'utf-8'), (codecs.BOM_UTF16_LE, 'utf-16-le'),
                          (codecs.BOM_UTF16_BE, 'utf-16-be')):
        if data.startswith(bom):
            return bom, encoding
    return b'', 'utf-8'


def _replacement_text(original, text):
    bom, encoding = _text_encoding(original)
    data = bom + text.encode(encoding)
    if len(data) > MAX_TEXT:
        raise ValueError('Text exceeds limit in the original encoding')
    return data


def _result(path, data):
    ext = Path(path).suffix.lower()
    if ext == '.pdf':
        from .work_pdf import extract_text
        text = extract_text(data)
    elif ext in OFFICE:
        try:
            text = _read_office(ext, data)
        except (zipfile.BadZipFile, KeyError, ET.ParseError, IndexError) as exc:
            raise ValueError('Invalid Office document') from exc
    else:
        bom, encoding = _text_encoding(data)
        text = data[len(bom):].decode(encoding)
    if '\x00' in text or len(text.encode('utf-8')) > MAX_TEXT:
        raise ValueError('Invalid or oversized extracted text')
    return {'path': path, 'text': text, 'sha256': hashlib.sha256(data).hexdigest()}


def _read_office(ext, data):
    budget = 0
    lines = []
    def emit(text):
        nonlocal budget
        budget += len(text.encode('utf-8')) + 1
        if budget > MAX_TEXT + 1:
            raise ValueError('Extracted text exceeds limit')
        lines.append(text)

    with zipfile.ZipFile(io.BytesIO(data)) as z:
        members = z.infolist()
        if (len(members) > 512 or len(set(z.namelist())) != len(members) or
            sum(i.file_size for i in members) > MAX_XML or any(i.flag_bits & 1 or
            i.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED) for i in members)):
            raise ValueError('Unsupported Office package')
        def xml(name):
            if z.getinfo(name).file_size > 2 * 1024 * 1024:
                raise ValueError('Office XML part exceeds limit')
            with z.open(name) as stream:
                raw = stream.read(2 * 1024 * 1024 + 1)
            if b'<!' in raw or b'\0' in raw or raw.count(b'<') > 100000:
                raise ValueError('Unsupported Office XML')
            root = ET.fromstring(raw.decode('utf-8-sig'))
            stack = [(root, 1)]
            while stack:
                node, depth = stack.pop()
                if depth > 64:
                    raise ValueError('Office XML nesting exceeds limit')
                stack.extend((child, depth + 1) for child in node)
            return root
        if ext == '.docx':
            for p in xml('word/document.xml').findall('.//{*}p'):
                emit(_paragraph_text(p))
        else:
            presentation = ext == '.pptx'
            folder, main, item, part_type = (('ppt', 'presentation', 'sldId', 'slide') if presentation else
                                              ('xl', 'workbook', 'sheet', 'worksheet'))
            manifest = xml(f'{folder}/{main}.xml')
            relationships = xml(f'{folder}/_rels/{main}.xml.rels')
            targets = {r.get('Id'): r.get('Target', '') for r in relationships
                       if r.get('TargetMode', 'Internal') == 'Internal' and
                       r.get('Type', '').rsplit('/', 1)[-1] == part_type}
            parts = []
            for entry in manifest.findall('.//{*}' + item):
                target = targets.get(entry.get('{' + _REL + '}id'))
                if (not target or target.lstrip('/').startswith('../') or len(parts) >= 512):
                    raise ValueError('Unsupported Office document relationship')
                part = target[1:] if target.startswith('/') else folder + '/' + target
                prefix = folder + ('/slides/' if presentation else '/worksheets/')
                if not part.startswith(prefix) or not re.fullmatch(r'[\w.-]+\.xml', part[len(prefix):]) or part in parts:
                    raise ValueError('Unsupported Office part')
                parts.append(part)
            if not parts:
                raise ValueError('Missing slide or worksheet')
            shared = []
            if ext == '.xlsx' and 'xl/sharedStrings.xml' in z.namelist():
                shared = [''.join(t.text or '' for t in si.findall('.//{*}t')) for si in xml('xl/sharedStrings.xml').findall('{*}si')]
            for idx, n in enumerate(parts):
                if idx:
                    emit('---')
                root = xml(n)
                if ext == '.pptx':
                    for p in root.findall('.//{*}p'):
                        emit(_paragraph_text(p))
                else:
                    last_row = 0
                    for row in root.findall('.//{*}row'):
                        coordinate = row.get('r', str(last_row + 1))
                        if not re.fullmatch(r'[1-9]\d{0,4}', coordinate) or not last_row < int(coordinate) <= 10000:
                            raise ValueError('Unsupported worksheet row')
                        for _ in range(last_row + 1, int(coordinate)):
                            emit('')
                        last_row = int(coordinate)
                        cells = []
                        row_chars = 0
                        for c in row.findall('{*}c'):
                            if 'r' in c.attrib:
                                ref = re.fullmatch(r'([A-Z]{1,3})([1-9]\d{0,4})', c.attrib['r'])
                                if not ref or int(ref[2]) != last_row:
                                    raise ValueError('Invalid cell reference')
                                column = 0
                                for letter in ref[1]:
                                    column = column * 26 + ord(letter) - 64
                                if not len(cells) < column <= 16384:
                                    raise ValueError('Invalid worksheet column')
                                cells.extend([''] * (column - 1 - len(cells)))
                            value = c.findtext('{*}v', '')
                            if c.get('t') == 's':
                                if not re.fullmatch(r'\d{1,6}', value):
                                    raise ValueError('Invalid shared string')
                                value = shared[int(value)]
                            elif c.get('t') == 'inlineStr':
                                value = ''.join(t.text or '' for t in c.findall('.//{*}t'))
                            formula = c.find('{*}f')
                            if formula is not None:
                                expression = '=' + formula.text if formula.text else ''
                                if formula.get('t') == 'shared':
                                    expression = f'{expression} [shared formula {formula.get("si", "")}]'.lstrip()
                                if not expression:
                                    expression = f'[{formula.get("t", "normal")} formula]'
                                if value or (c.get('t') == 'str' and c.find('{*}v') is not None):
                                    expression += f' [cached: {value}]'
                                value = expression
                            row_chars += len(value) + 1
                            if row_chars > MAX_TEXT:
                                raise ValueError('Worksheet row exceeds limit')
                            cells.append(value)
                        out = io.StringIO(newline='')
                        csv.writer(out).writerow(cells)
                        emit(out.getvalue()[:-2])
    return '\n'.join(lines)


def _paragraph_text(paragraph):
    namespace = paragraph.tag.removesuffix('p')
    fragments = []

    def collect(parent):
        for child in parent:
            if child.tag == namespace + 't':
                fragments.append(child.text or '')
            elif child.tag in (namespace + 'br', namespace + 'cr'):
                fragments.append('\n')
            elif parent.tag == namespace + 'r' and child.tag in (namespace + 'tab', namespace + 'ptab'):
                fragments.append('\t')
            elif child.tag.rsplit('}', 1)[-1] not in ('p', 'pPr', 'rPr'):
                collect(child)

    collect(paragraph)
    return ''.join(fragments)


_SCHEMA = 'http://schemas.openxmlformats.org/'
_REL = _SCHEMA + 'officeDocument/2006/relationships'


def _rels(items):
    body = ''.join(f'<Relationship Id="rId{i}" Type="{_REL}/{kind}" Target="{target}"/>'
                   for i, (kind, target) in enumerate(items, 1))
    return f'<Relationships xmlns="{_SCHEMA}package/2006/relationships">{body}</Relationships>'


def _create_office(ext, text):
    # Bound element count before constructing XML or a presentation object graph.
    if re.search(r'[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]', text) or text.count('\n') > 5000:
        raise ValueError('Unsupported document text')
    out = io.BytesIO()
    if ext == '.pptx':
        # Only a bundled blank template and caller-supplied literal text go to this writer.
        try:
            from pptx import Presentation
            from pptx.util import Inches
        except ImportError as exc:
            raise ValueError('PPTX creation requires python-pptx') from exc
        pages = re.split(r'(?m)^---\r?$(?:\n)?', text)
        if len(pages) > 100:
            raise ValueError('Slide limit exceeded')
        deck = Presentation()
        for index, page in enumerate(pages):
            slide = deck.slides.add_slide(deck.slide_layouts[6])
            box = slide.shapes.add_textbox(Inches(.6), Inches(.6), Inches(8.8), Inches(6.3))
            box.text = page.removesuffix('\n') if index + 1 < len(pages) else page
        deck.save(out)
        return out.getvalue()
    parts = {}
    if ext == '.docx':
        main = 'word/document.xml'
        body = ''.join(f'<w:p><w:r><w:t xml:space="preserve">{escape(line)}</w:t></w:r></w:p>' for line in text.split('\n'))
        parts[main] = f'<w:document xmlns:w="{_SCHEMA}wordprocessingml/2006/main"><w:body>{body}</w:body></w:document>'
        types = {main: 'wordprocessingml.document.main'}
    else:
        main = 'xl/workbook.xml'
        sheet = 'xl/worksheets/sheet1.xml'
        ns = _SCHEMA + 'spreadsheetml/2006/main'
        parts[main] = f'<workbook xmlns="{ns}" xmlns:r="{_REL}"><sheets><sheet name="Sheet1" sheetId="1" r:id="rId1"/></sheets></workbook>'
        parts['xl/_rels/workbook.xml.rels'] = _rels([('worksheet', 'worksheets/sheet1.xml')])
        rows = []
        count = 0
        for row in csv.reader(io.StringIO(text, newline=''), strict=True):
            count += len(row)
            if count > 12000 or len(row) > 1024 or any(len(v) > 32767 for v in row):
                raise ValueError('Worksheet exceeds limit')
            cells = ''.join(f'<c t="inlineStr"><is><t xml:space="preserve">{escape(v)}</t></is></c>' for v in row)
            rows.append(f'<row>{cells}</row>')
        parts[sheet] = f'<worksheet xmlns="{ns}"><sheetData>{"".join(rows)}</sheetData></worksheet>'
        types = {main: 'spreadsheetml.sheet.main', sheet: 'spreadsheetml.worksheet'}
    parts['_rels/.rels'] = _rels([('officeDocument', main)])
    overrides = ''.join(f'<Override PartName="/{n}" ContentType="application/vnd.openxmlformats-officedocument.{t}+xml"/>' for n, t in types.items())
    parts['[Content_Types].xml'] = (f'<Types xmlns="{_SCHEMA}package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        f'<Default Extension="xml" ContentType="application/xml"/>{overrides}</Types>')
    with zipfile.ZipFile(out, 'w', zipfile.ZIP_DEFLATED) as z:
        for name, body in parts.items():
            z.writestr(name, body.encode('utf-8'))
    return out.getvalue()
