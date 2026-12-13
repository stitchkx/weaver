"""Project-scoped command allowlists and managed subprocesses."""
from contextlib import contextmanager
from datetime import datetime, timezone
from functools import partial
import os
from pathlib import Path
import secrets
import shutil
import signal
import subprocess
import sys
import threading
import time

from .work_files import MAX_DEPTH, _name
from .work_history import _ProtectedRecords


# Allow local validation to run longer than a model preparation step. Keep each
# stream small enough to feed back to a model, even when a child writes endlessly.
COMMAND_TIMEOUT_S = 60.0
MAX_OUTPUT_BYTES = 16 * 1024
_POLL_INTERVAL_S = 0.01
_TERMINATE_GRACE_S = 0.25
_DRAIN_GRACE_S = 0.1
_PIPE_CHUNK = 64 * 1024
_UNSET = object()
_ENV_KEYS = ('PATH', 'SYSTEMROOT', 'WINDIR', 'TEMP', 'TMP', 'TMPDIR')


def _cwd_parts(cwd):
    if cwd == '':
        return []
    if isinstance(cwd, str) and len(cwd) <= 512 and cwd.isprintable():
        parts = cwd.split('/')
        if len(parts) <= MAX_DEPTH and all(map(_name, parts)):
            return parts
    raise ValueError('命令工作目录必须是项目内的相对路径。')


@contextmanager
def _command_directory(files, parts):
    with files._parent(parts) as (handle, info):
        yield files._root.joinpath(*parts), handle, info


def command_cwd(files, cwd):
    """Validate a command directory against the current workspace binding."""
    parts = _cwd_parts(cwd)
    with _command_directory(files, parts) as (path, _, info):
        files.verify_directory(parts, info)
        return path


@contextmanager
def _launch_directory(path, handle, info):
    if os.name == 'nt':
        yield path
    elif sys.platform.startswith('linux'):
        # CPython performs chdir before closing inherited descriptors. The
        # directory fd stays close-on-exec and is absent in the executable.
        pinned = Path('/proc/self/fd') / str(handle)
        if not os.path.samestat(info, pinned.stat()):
            raise ValueError('命令工作目录已更改。')
        yield pinned
    else:
        raise OSError('此平台不支持安全地启动工作区命令。')


def _command_fields(label, command, cwd):
    if (not isinstance(label, str) or any(c in label for c in '\r\n\x00') or
            not 1 <= len(label) <= 80 or not label.strip()):
        raise ValueError('命令标签无效（1–80 字符）。')
    if not isinstance(command, list) or not 1 <= len(command) <= 20 or any(
            not isinstance(arg, str) or not 1 <= len(arg) <= 200 or '\x00' in arg
            for arg in command):
        raise ValueError('命令须为包含 1–20 个非空字符串的参数列表，每个参数最多 200 字符。')
    _cwd_parts(cwd)
    return dict(label=label.strip(), command=list(command), cwd=cwd)


class WorkCommands(_ProtectedRecords):
    def __init__(self, directory):
        super().__init__(b'weaver/work-commands/v1')
        self.directory = Path(directory)
        self.file = self.directory / 'work-commands.dpapi'
        self._lock = threading.Lock()

    def _records(self):
        return self._read(self.file) or {}

    def records(self, project_id):
        with self._lock:
            return {cid: record for cid, record in self._records().items() if record['project_id'] == project_id}

    def register(self, project_id, label, command, cwd):
        record = dict(_command_fields(label, command, cwd), project_id=project_id,
                      created_at=datetime.now(timezone.utc).isoformat())
        cid = secrets.token_hex(16)
        with self._lock:
            records = self._records()
            records[cid] = record
            self._write(self.file, records)
        return cid, record

    def update(self, project_id, command_id, *, label=_UNSET, command=_UNSET, cwd=_UNSET):
        with self._lock:
            records = self._records()
            record = records[command_id]
            if record['project_id'] != project_id:
                raise KeyError(command_id)
            record.update(_command_fields(
                record['label'] if label is _UNSET else label,
                record['command'] if command is _UNSET else command,
                record['cwd'] if cwd is _UNSET else cwd,
            ))
            self._write(self.file, records)
        return record

    def remove(self, project_id, command_id):
        with self._lock:
            records = self._records()
            if records[command_id]['project_id'] != project_id:
                raise KeyError(command_id)
            removed = records.pop(command_id)
            self._write(self.file, records)
        return removed

    def remove_project(self, project_id):
        with self._lock:
            records = self._records()
            remaining = {cid: record for cid, record in records.items() if record['project_id'] != project_id}
            if len(remaining) != len(records):
                self._write(self.file, remaining)


def _command_env():
    env = {key: os.environ[key] for key in _ENV_KEYS if key in os.environ}
    entries = env.get('PATH', os.defpath).split(os.pathsep)
    env['PATH'] = os.pathsep.join(os.path.normpath(entry) for entry in entries if Path(entry).is_absolute())
    return env


def _argv(command, cwd, env):
    program = Path(command[0])
    if program.is_absolute():
        return command
    if os.name != 'nt':
        if '/' in command[0]:
            return command
        executable = shutil.which(command[0], path=env['PATH'])
        if executable is not None:
            return [executable, *command[1:]]
    elif not program.anchor:
        explicit = program.name != command[0]
        folders = [cwd] if explicit else [Path(entry) for entry in env['PATH'].split(os.pathsep) if entry]
        suffixes = ('',) if program.suffix else ('.exe', '.com', '.bat', '.cmd', '')
        for folder in folders:
            for suffix in suffixes:
                executable = folder / (command[0] + suffix)
                if executable.is_file():
                    return [str(executable), *command[1:]]
    raise FileNotFoundError('未找到登记命令的可执行文件。')


if os.name == 'nt':
    import _winapi
    import ctypes
    import msvcrt
    from ctypes import wintypes

    _kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    _peek = _kernel.PeekNamedPipe
    _peek.argtypes = (wintypes.HANDLE, wintypes.LPVOID, wintypes.DWORD,
                      wintypes.LPDWORD, wintypes.LPDWORD, wintypes.LPDWORD)
    _peek.restype = wintypes.BOOL

    def _read_available(fd):
        available = wintypes.DWORD()
        if _peek(msvcrt.get_osfhandle(fd), None, 0, None, ctypes.byref(available), None):
            return os.read(fd, min(available.value, _PIPE_CHUNK)) if available.value else None
        error = ctypes.get_last_error()
        if error in (109, 232, 233):  # Broken or disconnected pipe.
            return b''
        raise ctypes.WinError(error)

    class _JobLimits(ctypes.Structure):
        _fields_ = [('process_time', ctypes.c_int64), ('job_time', ctypes.c_int64),
                    ('flags', wintypes.DWORD), ('min_working_set', ctypes.c_size_t),
                    ('max_working_set', ctypes.c_size_t), ('active_limit', wintypes.DWORD),
                    ('affinity', ctypes.c_size_t), ('priority', wintypes.DWORD),
                    ('scheduling', wintypes.DWORD)]

    class _ExtendedJobLimits(ctypes.Structure):
        _fields_ = [('basic', _JobLimits), ('io', ctypes.c_uint64 * 6), ('memory_limits', ctypes.c_size_t * 4)]

    class _JobAccounting(ctypes.Structure):
        _fields_ = [('times', ctypes.c_int64 * 4), ('page_faults', wintypes.DWORD),
                    ('total', wintypes.DWORD), ('active', wintypes.DWORD), ('terminated', wintypes.DWORD)]

    _create_job = _kernel.CreateJobObjectW
    _create_job.argtypes = (wintypes.LPVOID, wintypes.LPCWSTR)
    _create_job.restype = wintypes.HANDLE
    _set_job = _kernel.SetInformationJobObject
    _set_job.argtypes = (wintypes.HANDLE, ctypes.c_int, wintypes.LPVOID, wintypes.DWORD)
    _set_job.restype = wintypes.BOOL
    _assign_job = _kernel.AssignProcessToJobObject
    _assign_job.argtypes = (wintypes.HANDLE, wintypes.HANDLE)
    _assign_job.restype = wintypes.BOOL
    _terminate_job = _kernel.TerminateJobObject
    _terminate_job.argtypes = (wintypes.HANDLE, wintypes.UINT)
    _terminate_job.restype = wintypes.BOOL
    _query_job = _kernel.QueryInformationJobObject
    _query_job.argtypes = (wintypes.HANDLE, ctypes.c_int, wintypes.LPVOID, wintypes.DWORD, wintypes.LPDWORD)
    _query_job.restype = wintypes.BOOL
    _resume = ctypes.WinDLL('ntdll').NtResumeProcess
    _resume.argtypes = (wintypes.HANDLE,)
    _resume.restype = wintypes.LONG

    class _ProcessTree:
        options = dict(creationflags=subprocess.CREATE_NO_WINDOW | 0x4)  # CREATE_SUSPENDED

        def __init__(self):
            self.job = _create_job(None, None)
            if not self.job:
                raise ctypes.WinError(ctypes.get_last_error())
            limits = _ExtendedJobLimits()
            limits.basic.flags = 0x2000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
            if not _set_job(self.job, 9, ctypes.byref(limits), ctypes.sizeof(limits)):
                error = ctypes.WinError(ctypes.get_last_error())
                self.close()
                raise error

        def start(self, process, verify_cwd, stop):
            # Assign the suspended child first so even an immediate descendant
            # starts in the job. Popen has already closed the main thread handle.
            if not _assign_job(self.job, int(process._handle)):
                raise ctypes.WinError(ctypes.get_last_error())
            # CreateProcess takes a path. This detects a change still present
            # after creation. A swap restored before recheck can go undetected.
            verify_cwd()
            if stop.is_set():
                return False
            status = _resume(int(process._handle))
            if status < 0:
                raise OSError(f'NtResumeProcess failed (NTSTATUS {status & 0xffffffff:#010x})')
            return True

        def terminate(self, process):
            if not _terminate_job(self.job, 1):
                raise ctypes.WinError(ctypes.get_last_error())

        def finish(self, process):
            self.terminate(process)
            accounting = _JobAccounting()
            deadline = time.monotonic() + _TERMINATE_GRACE_S
            while _query_job(self.job, 1, ctypes.byref(accounting), ctypes.sizeof(accounting), None):
                if not accounting.active or time.monotonic() >= deadline:
                    break
                time.sleep(_POLL_INTERVAL_S)

        def close(self):
            _winapi.CloseHandle(self.job)

else:
    def _read_available(fd):
        try:
            return os.read(fd, _PIPE_CHUNK)
        except BlockingIOError:
            return None

    class _ProcessTree:
        options = dict(start_new_session=True)

        def start(self, process, verify_cwd, stop):
            return True

        def terminate(self, process):
            self._signal(process, signal.SIGTERM)

        def finish(self, process):
            self._signal(process, signal.SIGKILL)

        @staticmethod
        def _signal(process, sig):
            try:
                os.killpg(process.pid, sig)
            except ProcessLookupError:
                pass

        def close(self):
            pass


def _signal(process):
    if process.poll() is None:
        try:
            process.terminate()
        except ProcessLookupError:
            pass


def _reap(process):
    _signal(process)
    try:
        process.wait(timeout=_TERMINATE_GRACE_S)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait()


def _cancelled_before_launch():
    return dict(returncode=None, stdout='', stderr='', truncated=False, timed_out=False, cancelled=True)


def _collect(process, tree, stop, deadline):
    buffers = {'stdout': bytearray(), 'stderr': bytearray()}
    pipes = {name: getattr(process, name).fileno() for name in buffers}
    if os.name != 'nt':
        for fd in pipes.values():
            os.set_blocking(fd, False)
    truncated = timed_out = cancelled = False
    drain_deadline = None
    while True:
        remaining = deadline - time.monotonic()
        if drain_deadline is None:
            exited = process.poll() is not None
            cancelled = stop.is_set()
            timed_out = not (cancelled or exited) and remaining <= 0
            if (cancelled or timed_out) and not exited:
                tree.terminate(process)
                try:
                    process.wait(timeout=_TERMINATE_GRACE_S)
                except subprocess.TimeoutExpired:
                    tree.finish(process)
                    process.wait()
            if cancelled or timed_out or exited:
                drain_deadline = time.monotonic() + _DRAIN_GRACE_S

        received = False
        for name, fd in tuple(pipes.items()):
            data = _read_available(fd)
            if data == b'':
                del pipes[name]
            elif data:
                received = True
                room = MAX_OUTPUT_BYTES - len(buffers[name])
                buffers[name].extend(data[:room])
                truncated |= len(data) > room

        if drain_deadline is not None:
            # A descendant can keep an inherited pipe open after the command
            # exits. Take buffered bytes, without waiting for descendant EOF.
            if not received:
                break
            if time.monotonic() >= drain_deadline:
                truncated = True
                break
        elif not received:
            try:
                process.wait(timeout=min(_POLL_INTERVAL_S, max(0, remaining)))
            except subprocess.TimeoutExpired:
                pass

    return dict(returncode=process.returncode, truncated=truncated, timed_out=timed_out, cancelled=cancelled,
                **{name: data.decode('utf-8', errors='replace') for name, data in buffers.items()})


class CommandProcesses:
    def __init__(self):
        self._lock = threading.Lock()
        self._running = {}

    def terminate(self, job_id=None):
        """Signal processes immediately. Their executor threads reap them."""
        with self._lock:
            for process, (owner, tree) in self._running.items():
                if job_id is None or job_id == owner:
                    tree.terminate(process)

    def run(self, job_id, files, record, stop):
        if stop.is_set():
            return _cancelled_before_launch()
        deadline = time.monotonic() + COMMAND_TIMEOUT_S
        env = _command_env()
        tree = _ProcessTree()
        process = None
        try:
            parts = _cwd_parts(record['cwd'])
            with _command_directory(files, parts) as (cwd, handle, info):
                argv = _argv(record['command'], cwd, env)
                verify_cwd = partial(files.verify_directory, parts, info)
                with _launch_directory(cwd, handle, info) as launch_cwd:
                    verify_cwd()
                    if stop.is_set():
                        return _cancelled_before_launch()
                    process = subprocess.Popen(argv, cwd=launch_cwd, env=env, shell=False,
                                               stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                               stderr=subprocess.PIPE, **tree.options)
                if tree.start(process, verify_cwd, stop):
                    with self._lock:
                        self._running[process] = (job_id, tree)
            # Collection checks stop on its first pass, including cancellation
            # that happened during launch before the process was registered.
            return _collect(process, tree, stop, deadline)
        finally:
            try:
                if process is not None:
                    with self._lock:
                        self._running.pop(process, None)
                    try:
                        tree.finish(process)
                    finally:
                        _reap(process)
            finally:
                tree.close()
                if process is not None:
                    process.stdout.close()
                    process.stderr.close()
