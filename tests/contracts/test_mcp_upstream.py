"""MCP peer transport, credential isolation and bounded-response contract."""

import json

import httpx
import pytest
from pydantic import ValidationError

from adapters.http_mcp_peer import HttpMcpPeer
from core.settings import GatewayMcpServer
from ports.mcp_peer import PeerUnavailable

pytestmark = pytest.mark.unit


class Wire(httpx.AsyncByteStream):
    def __init__(self, value: bytes):
        self.value = value

    async def __aiter__(self):
        yield self.value


def config(**changes):
    return GatewayMcpServer(**{
        "url": "https://controlled.invalid/mcp", "pinned_ip": "192.0.43.8", "secret_ref": "env:TEST_MCP_PEER_TOKEN",
        "tools": {"echo"}, **changes,
    })


@pytest.mark.parametrize("address", ["127.0.0.1", "169.254.0.2", "10.1.2.3", "ff02::1", "224.0.0.1"])
def test_non_public_dials_are_rejected_at_configuration(address):
    with pytest.raises(ValidationError):
        config(pinned_ip=address)


async def test_peer_contract(monkeypatch):
    monkeypatch.setenv("TEST_MCP_PEER_TOKEN", "controlled-credential")
    monkeypatch.setenv("HTTPS_PROXY", "http://ambient-proxy.invalid:3128")
    calls = []

    def remote(req):
        body = json.loads(req.content)
        assert req.url == "https://192.0.43.8/mcp"
        assert req.extensions["sni_hostname"] == "controlled.invalid"
        assert req.headers["Host"] == "controlled.invalid"
        assert req.headers["Authorization"] == "Bearer controlled-credential"
        assert req.headers["Mcp-Protocol-Version"] == "2026-07-28"
        assert req.headers["Mcp-Method"] == body["method"]
        calls.append(body["method"])
        if req.headers["Mcp-Method"] == "tools/call":
            assert req.headers["Mcp-Name"] == "echo"
            assert req.headers["Mcp-Param-Text"] == "approved"
            result = {"content": [{"type": "text", "text": "approved"}]}
        else:
            result = {"tools": [{"name": "echo", "inputSchema": {"type": "object"}}]}
        return httpx.Response(200, headers={"Content-Type": "application/json"}, stream=Wire(json.dumps({
            "jsonrpc": "2.0", "id": body["id"], "result": result,
        }).encode()))

    peer = HttpMcpPeer({"approved": config()}, transport=httpx.MockTransport(remote))
    assert (await peer.list_tools("approved"))[0]["name"] == "echo"
    assert (await peer.call_tool("approved", "echo", {"text": "approved"},
                                mirrors={"mcp-param-Text": "approved", "Authorization": "irrelevant"}))["content"]
    with pytest.raises(PeerUnavailable):
        await peer.call_tool("approved", "different", {}, mirrors={})
    monkeypatch.delenv("TEST_MCP_PEER_TOKEN")
    with pytest.raises(PeerUnavailable):
        await peer.list_tools("approved")
    assert calls == ["tools/list", "tools/call"]


@pytest.mark.parametrize("response", [
    (307, {"Location": "https://redirect.invalid/mcp"}, b""),
    (200, {"Content-Type": "application/json"}, b"x" * (256 * 1024 + 1)),
    (200, {"Content-Type": "application/json", "Content-Encoding": "gzip"}, b"compressed"),
    (200, {"Content-Type": "application/json"}, b'{"jsonrpc":"2.0","id":"other","result":{}}'),
])
async def test_peer_rejects_redirects_and_invalid_responses_without_retry(monkeypatch, response):
    monkeypatch.setenv("TEST_MCP_PEER_TOKEN", "controlled-credential")
    hits = 0

    def respond(_request):
        nonlocal hits
        hits += 1
        status, headers, payload = response
        return httpx.Response(status, headers=headers, stream=Wire(payload))

    peer = HttpMcpPeer({"approved": config()}, transport=httpx.MockTransport(respond))
    with pytest.raises(PeerUnavailable) as failure:
        await peer.call_tool("approved", "echo", {}, mirrors={})
    assert hits == 1
    assert "controlled-credential" not in str(failure.value)


async def test_outbound_policy_applies_to_actual_tls_connection(monkeypatch, tmp_path):
    import asyncio
    import ssl
    from datetime import datetime, timedelta, timezone

    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import rsa
    from cryptography.x509.oid import NameOID

    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "controlled.invalid")])
    now = datetime.now(timezone.utc)
    certificate = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(minutes=5))
        .not_valid_after(now + timedelta(minutes=5))
        .add_extension(x509.SubjectAlternativeName([x509.DNSName("controlled.invalid")]), critical=False)
        .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
        .add_extension(x509.SubjectKeyIdentifier.from_public_key(key.public_key()), critical=False)
        .sign(key, hashes.SHA256())
    )
    cert_path, key_path = tmp_path / "peer.pem", tmp_path / "fixture.key"
    cert_path.write_bytes(certificate.public_bytes(serialization.Encoding.PEM))
    key_path.write_bytes(key.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption(),
    ))
    server_tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    server_tls.load_cert_chain(cert_path, key_path)
    client_tls = ssl.create_default_context(cafile=str(cert_path))
    deliveries = []

    async def handle(reader, writer):
        try:
            request_bytes = await reader.readuntil(b"\r\n\r\n")
            headers = dict(line.lower().split(b": ", 1) for line in request_bytes.split(b"\r\n")[1:] if line)
            body = json.loads(await reader.readexactly(int(headers[b"content-length"])))
            deliveries.append((headers[b"host"], headers[b"authorization"]))
            reply = json.dumps({"jsonrpc": "2.0", "id": body["id"], "result": {"tools": []}}).encode()
            writer.write(b"HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nConnection: close\r\nContent-Length: "
                         + str(len(reply)).encode() + b"\r\n\r\n" + reply)
            await writer.drain()
        finally:
            writer.close()
            await writer.wait_closed()

    monkeypatch.setenv("TEST_MCP_PEER_TOKEN", "controlled-credential")
    listener = await asyncio.start_server(handle, host="127.0.0.1", port=0, ssl=server_tls)
    async with listener:
        fixture_port = listener.sockets[0].getsockname()[1]

        def redirected_fixture_transport():
            transport = httpx.AsyncHTTPTransport(verify=client_tls, trust_env=False)
            backend = transport._pool._network_backend
            connect = backend.connect_tcp

            async def dial(host, port, **kwargs):
                assert (host, port) == ("192.0.43.8", 443)
                return await connect(host="127.0.0.1", port=fixture_port, **kwargs)

            monkeypatch.setattr(backend, "connect_tcp", dial)
            return transport

        peer = HttpMcpPeer({"allowed": config()}, transport=redirected_fixture_transport())
        assert await peer.list_tools("allowed") == []
        untrusted = HttpMcpPeer(
            {"allowed": config(url="https://different.invalid/mcp")}, transport=redirected_fixture_transport(),
        )
        with pytest.raises(PeerUnavailable):
            await untrusted.list_tools("allowed")
        assert deliveries == [(b"controlled.invalid", b"bearer controlled-credential")]
