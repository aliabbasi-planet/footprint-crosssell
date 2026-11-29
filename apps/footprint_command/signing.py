"""
Footprint Command Center — PDF protection (real digital signature + encryption)
================================================================================
Exceeds the opt15 "SHA-256 block" with an actual cryptographic signature:

  * ensure_cert()  — generate / cache a self-signed PoC signing certificate
                     (cryptography, RSA-2048, nonRepudiation). Swap for an
                     organisational / CA / DocuSign cert in production.
  * sign_pdf()     — embed a PAdES (PKCS#7) digital signature via pyHanko.
  * encrypt_pdf()  — optional AES-256 password encryption via pypdf.
  * verify_pdf()   — read embedded signatures back (used by the smoke test).

Everything is defensive: a signing failure degrades to the unsigned PDF plus a
human-readable note, so the report button never crashes the app.
"""
from __future__ import annotations

import datetime as _dt
import hashlib
import io
import os
from pathlib import Path

CERT_DIR = Path(__file__).resolve().parent / ".certs"
KEY_PEM = CERT_DIR / "planet_ds_signing_key.pem"
CRT_PEM = CERT_DIR / "planet_ds_signing_cert.pem"

DEFAULT_SIGNER = "Planet Data Science & Analytics"
DEFAULT_ORG = "Planet (PoC)"
DEFAULT_OU = "Footprint Intelligence"


def ensure_cert(signer_name: str = DEFAULT_SIGNER) -> dict:
    """Load the cached self-signed signing cert, creating it on first use.

    Returns a dict with DER bytes + human-readable metadata (subject, SHA-256
    fingerprint, validity) for the visible signature block.
    """
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import rsa
    from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

    try:
        CERT_DIR.mkdir(parents=True, exist_ok=True)
        cache_writable = True
    except OSError:
        cache_writable = False  # read-only FS (e.g. Streamlit in Snowflake) -> in-memory cert

    if cache_writable and KEY_PEM.exists() and CRT_PEM.exists():
        key = serialization.load_pem_private_key(KEY_PEM.read_bytes(), password=None)
        cert = x509.load_pem_x509_certificate(CRT_PEM.read_bytes())
    else:
        key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        subject = issuer = x509.Name([
            x509.NameAttribute(NameOID.COMMON_NAME, signer_name),
            x509.NameAttribute(NameOID.ORGANIZATION_NAME, DEFAULT_ORG),
            x509.NameAttribute(NameOID.ORGANIZATIONAL_UNIT_NAME, DEFAULT_OU),
        ])
        now = _dt.datetime.now(_dt.timezone.utc)
        cert = (
            x509.CertificateBuilder()
            .subject_name(subject).issuer_name(issuer)
            .public_key(key.public_key())
            .serial_number(x509.random_serial_number())
            .not_valid_before(now - _dt.timedelta(days=1))
            .not_valid_after(now + _dt.timedelta(days=730))
            .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
            .add_extension(
                x509.KeyUsage(digital_signature=True, content_commitment=True,
                              key_encipherment=False, data_encipherment=False,
                              key_agreement=False, key_cert_sign=False, crl_sign=False,
                              encipher_only=False, decipher_only=False),
                critical=True)
            .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.CODE_SIGNING]), critical=False)
            .sign(key, hashes.SHA256())
        )
        if cache_writable:
            try:
                KEY_PEM.write_bytes(key.private_bytes(
                    serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                    serialization.NoEncryption()))
                CRT_PEM.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
                os.chmod(KEY_PEM, 0o600)
            except OSError:
                pass  # cert is still returned in-memory below

    cert_der = cert.public_bytes(serialization.Encoding.DER)
    key_der = key.private_bytes(serialization.Encoding.DER,
                                serialization.PrivateFormat.PKCS8,
                                serialization.NoEncryption())
    fp = hashlib.sha256(cert_der).hexdigest()
    return {
        "cert_der": cert_der,
        "key_der": key_der,
        "subject": signer_name,
        "org": DEFAULT_ORG,
        "fingerprint": fp,
        "fingerprint_pretty": ":".join(fp[i:i + 2] for i in range(0, 32, 2)).upper() + "...",
        "not_before": cert.not_valid_before_utc.strftime("%Y-%m-%d"),
        "not_after": cert.not_valid_after_utc.strftime("%Y-%m-%d"),
        "self_signed": True,
    }


def sign_pdf(pdf_bytes: bytes, cert: dict, *, reason: str, location: str = "Western Europe",
             name: str | None = None) -> tuple[bytes, dict]:
    """Embed a PAdES/PKCS#7 digital signature. Returns (bytes, status dict)."""
    status = {"signed": False, "algo": "PAdES (PKCS#7, SHA-256)", "note": ""}
    try:
        from asn1crypto import keys as asn1keys
        from asn1crypto import x509 as asn1x509
        from pyhanko.pdf_utils.incremental_writer import IncrementalPdfFileWriter
        from pyhanko.sign import signers
        try:
            from pyhanko_certvalidator.registry import SimpleCertificateStore
            registry = SimpleCertificateStore()
        except Exception:
            registry = None

        signer = signers.SimpleSigner(
            signing_cert=asn1x509.Certificate.load(cert["cert_der"]),
            signing_key=asn1keys.PrivateKeyInfo.load(cert["key_der"]),
            cert_registry=registry,
        )
        meta = signers.PdfSignatureMetadata(
            field_name="PlanetFootprintSignature",
            reason=reason, location=location,
            name=name or cert.get("subject", DEFAULT_SIGNER),
        )
        w = IncrementalPdfFileWriter(io.BytesIO(pdf_bytes))
        out = signers.sign_pdf(w, meta, signer=signer)
        signed = out.getvalue() if hasattr(out, "getvalue") else bytes(out)
        status.update(signed=True, note="Self-signed PoC certificate - not chained to a trusted CA.")
        return signed, status
    except Exception as exc:  # never break the report
        status["note"] = f"Signature skipped ({type(exc).__name__}: {exc}). Returned unsigned PDF."
        return pdf_bytes, status


def encrypt_pdf(pdf_bytes: bytes, password: str) -> tuple[bytes, dict]:
    """AES-256 password-encrypt. Returns (bytes, status dict)."""
    status = {"encrypted": False, "algo": "AES-256", "note": ""}
    try:
        from pypdf import PdfReader, PdfWriter
        r = PdfReader(io.BytesIO(pdf_bytes))
        w = PdfWriter()
        for p in r.pages:
            w.add_page(p)
        w.encrypt(user_password=password, owner_password=password + "_own", algorithm="AES-256")
        buf = io.BytesIO()
        w.write(buf)
        status["encrypted"] = True
        return buf.getvalue(), status
    except Exception as exc:
        status["note"] = f"Encryption skipped ({type(exc).__name__}: {exc})."
        return pdf_bytes, status


def verify_pdf(signed_bytes: bytes) -> dict:
    """Read embedded signatures back (self-signed: no trust chain expected)."""
    try:
        from pyhanko.pdf_utils.reader import PdfFileReader
        r = PdfFileReader(io.BytesIO(signed_bytes))
        sigs = list(r.embedded_signatures)
        if not sigs:
            return {"n_signatures": 0, "signers": []}
        out = []
        for s in sigs:
            try:
                subj = s.signer_cert.subject.human_friendly
            except Exception:
                subj = "unknown"
            out.append({"field": s.field_name, "subject": subj})
        return {"n_signatures": len(sigs), "signers": out}
    except Exception as exc:
        return {"n_signatures": 0, "error": f"{type(exc).__name__}: {exc}"}
