"""Extract the text layer of a selected PDF in a disposable bounded process."""
import io
import multiprocessing
import os
from contextlib import suppress


MAX_BYTES = 512 * 1024


def _limit_memory():
    limit = 384 * 1024**2
    if os.name == 'nt':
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
    import resource
    resource.setrlimit(resource.RLIMIT_AS, (limit, limit))


def _worker(data, channel):
    try:
        handle = _limit_memory()  # Keep the job handle alive until extraction is done.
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
    child = ctx.Process(target=_worker, args=(data, writer), daemon=True)
    try:
        child.start()
        writer.close()
        if not reader.poll(12):
            raise ValueError('PDF 解析超时，请选择较小的文件。')
        response = reader.recv_bytes(MAX_BYTES + 1)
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
