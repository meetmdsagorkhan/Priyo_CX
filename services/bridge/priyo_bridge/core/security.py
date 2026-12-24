"""Passwords, tokens, two-step codes and secrets at rest for the local core.

* Passwords: scrypt from Python's standard library (memory-hard, like
  argon2id; no extra dependency). Stored as
  ``scrypt$<n>$<r>$<p>$<salt b64>$<hash b64>`` so the cost can be raised
  later and old hashes upgraded at the next sign-in.
* Session, reset and API tokens: 32 random bytes; only their SHA-256 is
  stored, so a database copy cannot be used to sign in.
* Two-step sign-in: TOTP (RFC 6238, 30-second steps, 6 digits), the
  format every authenticator app reads.
* Secrets at rest (TOTP secrets, later mail passwords): AES-256-GCM with
  a key derived from ``BRIDGE_CORE_SECRET_KEY``.
"""
import base64
import hashlib
import hmac
import os
import secrets
import struct
import time

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

SCRYPT_N, SCRYPT_R, SCRYPT_P = 2 ** 15, 8, 1
_MAXMEM = 64 * 1024 * 1024
MIN_PASSWORD_LENGTH = 10
MAX_PASSWORD_LENGTH = 256


def _b64(data):
    return base64.b64encode(data).decode('ascii')


def hash_password(password: str) -> str:
    salt = os.urandom(16)
    digest = hashlib.scrypt(password.encode('utf-8'), salt=salt, n=SCRYPT_N, r=SCRYPT_R, p=SCRYPT_P, maxmem=_MAXMEM, dklen=32)
    return f'scrypt${SCRYPT_N}${SCRYPT_R}${SCRYPT_P}${_b64(salt)}${_b64(digest)}'


# Compared against when the account does not exist, so a wrong email and a
# wrong password take the same time.
_DUMMY_HASH = None


def verify_password(password: str, stored: str | None) -> bool:
    global _DUMMY_HASH
    if not stored:
        _DUMMY_HASH = _DUMMY_HASH or hash_password(secrets.token_hex(16))
        stored, result = _DUMMY_HASH, False
    else:
        result = True
    try:
        scheme, n, r, p, salt, digest = stored.split('$')
        if scheme != 'scrypt':
            return False
        actual = hashlib.scrypt(password.encode('utf-8'), salt=base64.b64decode(salt), n=int(n), r=int(r), p=int(p),
                                maxmem=_MAXMEM, dklen=len(base64.b64decode(digest)))
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(actual, base64.b64decode(digest)) and result


def needs_rehash(stored: str) -> bool:
    try:
        _, n, r, p, _, _ = stored.split('$')
        return (int(n), int(r), int(p)) != (SCRYPT_N, SCRYPT_R, SCRYPT_P)
    except ValueError:
        return True


_COMMON_PASSWORDS = {
    'password123', 'password1234', '1234567890', '12345678901', 'qwerty12345', 'qwertyuiop1',
    'letmein1234', 'admin123456', 'welcome1234', 'iloveyou123', 'priyo123456', 'bangladesh1',
    'dhaka123456', 'changeme123', 'secret12345', 'football123', 'baseball123', 'sunshine123',
}


def password_problem(password: str, email: str = '') -> str | None:
    """A plain-language reason the password is not acceptable, or None."""
    if len(password) < MIN_PASSWORD_LENGTH:
        return f'Use at least {MIN_PASSWORD_LENGTH} characters.'
    if len(password) > MAX_PASSWORD_LENGTH:
        return f'Use at most {MAX_PASSWORD_LENGTH} characters.'
    if len(set(password)) < 4:
        return 'Use a less repetitive password.'
    lowered = password.casefold()
    if lowered in _COMMON_PASSWORDS or lowered.rstrip('0123456789!@#') in {'password', 'qwerty', 'letmein', 'welcome', 'admin'}:
        return 'That password is too common. Choose something less guessable.'
    if lowered in 'abcdefghijklmnopqrstuvwxyz0123456789' or lowered in '9876543210zyxwvutsrqponmlkjihgfedcba':
        return 'Do not use a straight sequence as your password.'
    local = email.split('@', 1)[0].casefold()
    if local and len(local) >= 4 and local in password.casefold():
        return 'Do not include your email name in the password.'
    return None


def new_token() -> str:
    return secrets.token_urlsafe(32)


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode('utf-8')).hexdigest()


# ------------------------------------------------------------------ TOTP

def new_totp_secret() -> str:
    return base64.b32encode(os.urandom(20)).decode('ascii').rstrip('=')


def _totp_at(secret: str, counter: int) -> str:
    key = base64.b32decode(secret + '=' * (-len(secret) % 8))
    digest = hmac.new(key, struct.pack('>Q', counter), hashlib.sha1).digest()
    offset = digest[-1] & 0x0F
    code = (struct.unpack('>I', digest[offset:offset + 4])[0] & 0x7FFFFFFF) % 1_000_000
    return f'{code:06d}'


def totp_now(secret: str, at: float | None = None) -> str:
    return _totp_at(secret, int((at or time.time()) // 30))


def verify_totp(secret: str, code: str, at: float | None = None, last_counter: int | None = None) -> int | None:
    """The matching time step (one step of clock drift allowed), or None.

    A step at or before ``last_counter`` is refused, so one code cannot
    be used twice.
    """
    code = (code or '').strip().replace(' ', '')
    if len(code) != 6 or not code.isdigit():
        return None
    now = int((at or time.time()) // 30)
    for counter in (now - 1, now, now + 1):
        if last_counter is not None and counter <= last_counter:
            continue
        if hmac.compare_digest(_totp_at(secret, counter), code):
            return counter
    return None


def totp_uri(secret: str, email: str, issuer: str = 'Priyo Helpdesk') -> str:
    from urllib.parse import quote
    return f'otpauth://totp/{quote(issuer)}:{quote(email)}?secret={secret}&issuer={quote(issuer)}&digits=6&period=30'


# ---------------------------------------------------------- secrets at rest

def _key(master: str) -> bytes:
    return hashlib.sha256(b'priyo-core-secrets-v1:' + master.encode('utf-8')).digest()


def encrypt(master: str, plaintext: str, purpose: str) -> bytes:
    """AES-256-GCM; `purpose` is bound to the ciphertext so a value cannot be moved to another field."""
    nonce = os.urandom(12)
    return b'v1' + nonce + AESGCM(_key(master)).encrypt(nonce, plaintext.encode('utf-8'), purpose.encode('utf-8'))


class SecretUnreadable(ValueError):
    """A stored secret cannot be decrypted (no key, or a different key)."""


def decrypt(master: str, blob: bytes, purpose: str) -> str:
    if not blob or blob[:2] != b'v1':
        raise ValueError('Unknown secret format.')
    if not master:
        raise SecretUnreadable('No encryption key is set (BRIDGE_CORE_SECRET_KEY).')
    try:
        return AESGCM(_key(master)).decrypt(blob[2:14], blob[14:], purpose.encode('utf-8')).decode('utf-8')
    except InvalidTag:
        # Written with another key (BRIDGE_CORE_SECRET_KEY changed or lost): unreadable, not a crash.
        raise SecretUnreadable('A stored secret cannot be read with the current encryption key.') from None
