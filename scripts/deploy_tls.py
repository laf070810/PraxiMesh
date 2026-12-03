"""Verify a supplied certificate/key pair and the leaf served by the local listener."""

import ipaddress
import socket
import ssl


def verified_leaf(context, hostname, certificate, key):
    """Drive both sides of a TLS handshake in memory before altering the running proxy."""
    server_context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    server_context.load_cert_chain(certificate, key, password=b"")
    client_in, client_out = ssl.MemoryBIO(), ssl.MemoryBIO()
    server_in, server_out = ssl.MemoryBIO(), ssl.MemoryBIO()
    client = context.wrap_bio(client_in, client_out, server_hostname=hostname)
    server = server_context.wrap_bio(server_in, server_out, server_side=True)
    while True:
        try:
            client.do_handshake()
            return client.getpeercert(binary_form=True)
        except ssl.SSLWantReadError:
            server_in.write(client_out.read())
        try:
            server.do_handshake()
        except ssl.SSLWantReadError:
            pass
        packet = server_out.read()
        if not packet:
            raise ssl.SSLError("Candidate TLS handshake made no progress")
        client_in.write(packet)


def served_leaf(context, hostname, bind, port):
    address = ipaddress.ip_address(bind)
    if address.is_unspecified:
        bind = "127.0.0.1" if address.version == 4 else "::1"
    with (
        socket.create_connection((bind, port), timeout=10) as raw,
        context.wrap_socket(raw, server_hostname=hostname) as tls,
    ):
        return tls.getpeercert(binary_form=True), tls.getpeercert()["notAfter"]
