import base64
import hashlib
import hmac
import json
import os
import secrets
import time


JWT_SECRET = os.getenv("FLOWPILOT_JWT_SECRET") or secrets.token_urlsafe(48)
if not os.getenv("FLOWPILOT_JWT_SECRET"):
    print("FLOWPILOT_JWT_SECRET is unset; this process is using a temporary signing key.")


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, 310_000)
    return f"{base64.urlsafe_b64encode(salt).decode()}${base64.urlsafe_b64encode(digest).decode()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        salt_text, digest_text = stored.split("$", 1)
        salt = base64.urlsafe_b64decode(salt_text.encode())
        expected = base64.urlsafe_b64decode(digest_text.encode())
    except (ValueError, TypeError):
        return False
    actual = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, 310_000)
    return hmac.compare_digest(actual, expected)


def create_token(user_id: int, role: str, token_type: str, lifetime_seconds: int) -> str:
    header = {"alg": "HS256", "typ": "JWT"}
    payload = {
        "sub": str(user_id),
        "role": role,
        "type": token_type,
        "exp": int(time.time()) + lifetime_seconds,
    }
    encoded_header = _encode(json.dumps(header, separators=(",", ":")).encode())
    encoded_payload = _encode(json.dumps(payload, separators=(",", ":")).encode())
    message = f"{encoded_header}.{encoded_payload}"
    signature = _encode(hmac.new(JWT_SECRET.encode(), message.encode(), hashlib.sha256).digest())
    return f"{message}.{signature}"


def decode_token(token: str, expected_type: str = "access") -> dict:
    try:
        header, payload, signature = token.split(".")
        message = f"{header}.{payload}"
        expected = _encode(hmac.new(JWT_SECRET.encode(), message.encode(), hashlib.sha256).digest())
        if not hmac.compare_digest(signature, expected):
            raise ValueError("Invalid token signature")
        decoded_header = json.loads(_decode(header))
        claims = json.loads(_decode(payload))
        if decoded_header.get("alg") != "HS256" or claims.get("type") != expected_type:
            raise ValueError("Invalid token type")
        if claims.get("exp", 0) <= int(time.time()):
            raise ValueError("Token expired")
        return claims
    except (ValueError, KeyError, json.JSONDecodeError) as exc:
        raise ValueError("Invalid or expired token") from exc


def _encode(value: bytes) -> str:
    return base64.urlsafe_b64encode(value).rstrip(b"=").decode()


def _decode(value: str) -> bytes:
    return base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))
