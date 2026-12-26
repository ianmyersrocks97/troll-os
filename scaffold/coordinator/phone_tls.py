"""TLS certificate pinning & validated socket binding for the dedicated phone companion listener.

All `cryptography` imports remain lazy inside functions so Coordinator startup stays fast and lazy.
"""
from __future__ import annotations

import datetime
import hashlib
import ipaddress
import os
import socket
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class CompanionListenerConfig:
    host: str
    port: int
    lan_enabled: bool
    cert_sha256: str
    cert_path: str
    key_path: str
    base_url: str
    loopback_only: bool


def _format_base_url(host: str, port: int) -> str:
    if ":" in host and not host.startswith("["):
        return f"https://[{host}]:{port}"
    return f"https://{host}:{port}"


def _validate_port(port: int, *, allow_zero: bool = False) -> int:
    from scaffold.v4_runtime.mesh_lan_gate import MODEL_SERVER_PORTS

    if isinstance(port, bool) or not isinstance(port, int):
        raise ValueError(f"companion port must be an integer (got {port!r})")
    if allow_zero and port == 0:
        return 0
    if port < 1024 or port > 65535:
        raise ValueError(f"companion port must be in 1024..65535 (got {port})")
    if port in MODEL_SERVER_PORTS:
        raise PermissionError(f"OD14: refusing model-server port {port} for companion listener")
    return port


def _cert_matches_host(cert_path: Path, bind_host: str) -> str | None:
    from cryptography import x509
    from cryptography.hazmat.primitives import serialization

    try:
        cert = x509.load_pem_x509_certificate(cert_path.read_bytes())
    except Exception:
        return None
    now = datetime.datetime.now(datetime.timezone.utc)
    if cert.not_valid_after_utc < now + datetime.timedelta(days=7):
        return None
    if cert.not_valid_before_utc > now:
        return None
    try:
        san = cert.extensions.get_extension_for_class(x509.SubjectAlternativeName).value
    except x509.ExtensionNotFound:
        return None
    if bind_host.lower() == "localhost":
        if "localhost" not in san.get_values_for_type(x509.DNSName):
            return None
    else:
        try:
            want_ip = ipaddress.ip_address(bind_host)
        except ValueError:
            return None
        if want_ip not in san.get_values_for_type(x509.IPAddress):
            return None
    return hashlib.sha256(cert.public_bytes(serialization.Encoding.DER)).hexdigest()


def ensure_companion_tls_cert(state_root: Path, bind_host: str) -> tuple[Path, Path, str]:
    """Create or reuse a self-signed ECDSA P-256 TLS cert bound to `bind_host` in `state_root`."""
    tls_dir = Path(state_root) / "phone_companion_tls"
    tls_dir.mkdir(parents=True, exist_ok=True)
    cert_path = tls_dir / "cert.pem"
    key_path = tls_dir / "key.pem"
    if cert_path.exists() and key_path.exists():
        existing_fp = _cert_matches_host(cert_path, bind_host)
        if existing_fp:
            return cert_path, key_path, existing_fp

    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

    key = ec.generate_private_key(ec.SECP256R1())
    now = datetime.datetime.now(datetime.timezone.utc)
    san_entry = (
        x509.DNSName("localhost")
        if bind_host.lower() == "localhost"
        else x509.IPAddress(ipaddress.ip_address(bind_host))
    )
    cn = "localhost" if bind_host.lower() == "localhost" else str(ipaddress.ip_address(bind_host))
    subject = issuer = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, cn)])
    cert = (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(issuer)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - datetime.timedelta(minutes=5))
        .not_valid_after(now + datetime.timedelta(days=365))
        .add_extension(x509.SubjectAlternativeName([san_entry]), critical=False)
        .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
        .add_extension(
            x509.KeyUsage(
                digital_signature=True,
                content_commitment=False,
                key_encipherment=False,
                data_encipherment=False,
                key_agreement=False,
                key_cert_sign=False,
                crl_sign=False,
                encipher_only=False,
                decipher_only=False,
            ),
            critical=True,
        )
        .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]), critical=False)
        .sign(key, hashes.SHA256())
    )
    cert_pem = cert.public_bytes(serialization.Encoding.PEM)
    key_pem = key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    )
    tmp_key = tls_dir / "key.pem.tmp"
    tmp_cert = tls_dir / "cert.pem.tmp"
    tmp_key.write_bytes(key_pem)
    tmp_cert.write_bytes(cert_pem)
    if os.name == "posix":
        os.chmod(tmp_key, 0o600)
        os.chmod(tmp_cert, 0o644)
    os.replace(tmp_key, key_path)
    os.replace(tmp_cert, cert_path)
    cert_sha256 = hashlib.sha256(cert.public_bytes(serialization.Encoding.DER)).hexdigest()
    return cert_path, key_path, cert_sha256


def resolve_companion_config(
    state_root: Path,
    *,
    host: str,
    port: int,
    lan_enabled: bool,
) -> CompanionListenerConfig:
    """Resolve and validate one immutable TLS companion listener configuration (fails closed)."""
    from scaffold.v4_runtime.mesh_lan_gate import _is_loopback_host, validate_mesh_bind_host

    valid_host = validate_mesh_bind_host(host, lan_enabled=lan_enabled)
    valid_port = _validate_port(port, allow_zero=False)
    cert_path, key_path, cert_sha256 = ensure_companion_tls_cert(state_root, valid_host)
    return CompanionListenerConfig(
        host=valid_host,
        port=valid_port,
        lan_enabled=bool(lan_enabled),
        cert_sha256=cert_sha256,
        cert_path=str(cert_path),
        key_path=str(key_path),
        base_url=_format_base_url(valid_host, valid_port),
        loopback_only=_is_loopback_host(valid_host),
    )


def bind_validated_socket(
    host: str,
    requested_port: int,
    *,
    lan_enabled: bool,
) -> tuple[socket.socket, str, int]:
    """Bind an IPv4/IPv6 TCP socket while refusing model-server ports even when requested_port=0."""
    from scaffold.v4_runtime.mesh_lan_gate import validate_mesh_bind_host

    valid_host = validate_mesh_bind_host(host, lan_enabled=lan_enabled)
    _validate_port(requested_port, allow_zero=True)
    family = socket.AF_INET6 if ":" in valid_host else socket.AF_INET
    last_err: Exception | None = None
    for _ in range(8):
        sock = socket.socket(family, socket.SOCK_STREAM)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            sock.bind((valid_host, requested_port))
            bound_port = int(sock.getsockname()[1])
            _validate_port(bound_port, allow_zero=False)
            sock.listen(128)
            return sock, valid_host, bound_port
        except (ValueError, PermissionError) as exc:
            sock.close()
            last_err = exc
            if requested_port != 0:
                raise
        except Exception:
            sock.close()
            raise
    raise PermissionError(f"OD14: unable to bind non-model port on {valid_host}: {last_err}")
