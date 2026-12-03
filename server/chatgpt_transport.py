"""Use Windows' configured HTTP CONNECT proxy for HTTPS to OpenAI."""
import http.client
from urllib.parse import urlsplit
from urllib.request import getproxies, proxy_bypass


def connection(host, timeout):
    proxy = getproxies().get('https')
    if not proxy or proxy_bypass(host):
        return http.client.HTTPSConnection(host, timeout=timeout)
    route = urlsplit(proxy if '://' in proxy else 'http://' + proxy)
    if route.scheme != 'http' or not route.hostname or route.username or route.password:
        raise OSError('当前 ChatGPT 连接支持系统 HTTP CONNECT 代理。')
    # TLS certificate and SNI identify the destination after CONNECT succeeds.
    conn = http.client.HTTPSConnection(route.hostname, route.port or 80, timeout=timeout)
    conn.set_tunnel(host, 443)
    return conn
