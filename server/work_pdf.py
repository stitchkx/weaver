"""Extract the text layer of a selected PDF in a disposable bounded process."""
import io
import multiprocessing
import os
import subprocess
import time
from contextlib import suppress


MAX_BYTES = 512 * 1024
MEMORY_LIMIT = 384 * 1024**2
TIMEOUT_SECONDS = 12


def _set_rlimit(resource_mod, kind, limit):
    _, hard = resource_mod.getrlimit(kind)
    bound = limit if hard == resource_mod.RLIM_INFINITY else min(limit, hard)
    resource_mod.setrlimit(kind, (bound, bound))


def _apply_posix_limit(resource_mod, limit=MEMORY_LIMIT, parent_monitored=False):
    try:
        _set_rlimit(resource_mod, resource_mod.RLIMIT_AS, limit)
        return 'rlimit_as'
    except (ValueError, OSError):
        try:
            _set_rlimit(resource_mod, resource_mod.RLIMIT_DATA, limit)
            return 'rlimit_data'
        except (ValueError, OSError):
            if parent_monitored:
                return 'parent_rss'
            raise


def _limit_memory(resource_mod=None, parent_monitored=False):
    limit = MEMORY_LIMIT
    if resource_mod is None and os.name == 'nt':
        import win32api
        import win32job
        job = win32job.CreateJobObject(None, '')
        kind = win32job.JobObjectExtendedLimitInformation
        info = win32job.QueryInformationJobObject(job, kind)
        info['BasicLimitInformation']['LimitFlags'] |= win32job.JOB_OBJECT_LIMIT_PROCESS_MEMORY
        info['ProcessMemoryLimit'] = limit
        win32job.SetInformationJobObject(job, kind, info)
        win32job.AssignProcessToJobObject(job, win32api.GetCurrentProcess())
        return job
    if resource_mod is None:
        import resource as resource_mod
    return _apply_posix_limit(resource_mod, limit, parent_monitored=parent_monitored)


def _child_rss_bytes(pid):
    if os.name == 'nt' or not pid:
        return None
    try:
        out = subprocess.check_output(
            ['ps', '-o', 'rss=', '-p', str(pid)],
            stderr=subprocess.DEVNULL,
            text=True,
            timeout=1,
        ).strip()
    except (OSError, subprocess.SubprocessError):
        return None
    return int(out) * 1024 if out.isdigit() else None


def _wait_for_result(reader, child, timeout=TIMEOUT_SECONDS, memory_limit=MEMORY_LIMIT, check_rss=False):
    deadline = time.monotonic() + timeout
    while True:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise ValueError('PDF 解析超时，请选择较小的文件。')
        if reader.poll(min(0.1, remaining)):
            return reader.recv_bytes(MAX_BYTES + 1)
        if check_rss and child.pid and child.is_alive():
            rss = _child_rss_bytes(child.pid)
            if rss is not None and rss > memory_limit:
                raise ValueError('PDF 解析超出内存限制。')


def _worker(data, channel, parent_monitored=False):
    try:
        handle = _limit_memory(parent_monitored=parent_monitored)  # Keep the job handle alive until extraction is done.
        from pypdf import PdfReader
        doc = PdfReader(io.BytesIO(data), strict=False)
        if doc.is_encrypted:
            raise ValueError('请先提供未加密的 PDF。')
        if len(doc.pages) > 120:
            raise ValueError('此 PDF 超过 120 页，请分段处理。')
        out = bytearray()
        for page in doc.pages:
            text = page.extract_text() or ''
            if out:
                out.extend(b'\n')
            out.extend(text.encode('utf-8'))
            if len(out) > MAX_BYTES:
                raise ValueError('PDF 提取的文字超过大小限制。')
        if not out.strip():
            raise ValueError('此 PDF 没有可读取的文字层。')
        channel.send_bytes(b'1' + out)
    except ValueError as err:
        messages = {'请先提供未加密的 PDF。', '此 PDF 超过 120 页，请分段处理。', 'PDF 提取的文字超过大小限制。', '此 PDF 没有可读取的文字层。'}
        msg = str(err) if str(err) in messages else '无法读取此 PDF。'
        channel.send_bytes(b'0' + msg.encode())
    except Exception:
        channel.send_bytes(b'0' + '无法读取此 PDF。'.encode())
    finally:
        channel.close()


def extract_text(data):
    ctx = multiprocessing.get_context('spawn')
    reader, writer = ctx.Pipe(duplex=False)
    check_rss = os.name != 'nt' and _child_rss_bytes(os.getpid()) is not None
    child = ctx.Process(target=_worker, args=(data, writer, check_rss), daemon=True)
    try:
        child.start()
        writer.close()
        response = _wait_for_result(reader, child, check_rss=check_rss)
        if response[:1] != b'1':
            raise ValueError(response[1:].decode() or '无法读取此 PDF。')
        return response[1:].decode()
    except (EOFError, OSError) as exc:
        raise ValueError('PDF 解析中断。') from exc
    finally:
        reader.close()
        writer.close()
        if child.pid:
            if child.is_alive():
                with suppress(OSError):
                    child.terminate()
            child.join(2)
