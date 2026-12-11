import hashlib
import secrets
import hmac

from argon2 import PasswordHasher
from argon2.exceptions import VerificationError, InvalidHashError


password_hasher = PasswordHasher()


# Token authentication

def generate_token() -> str:
    return secrets.token_urlsafe(32)


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def verify_token(token: str, stored_hash: str) -> bool:
    return hmac.compare_digest(
        hash_token(token),
        stored_hash
    )


# Enrollment code

def generate_enrollment_code() -> str:
    return secrets.token_urlsafe(16)


# Password authentication

def hash_password(password: str) -> str:
    return password_hasher.hash(password)


def verify_password(password: str, stored_hash: str) -> bool:
    try:
        return password_hasher.verify(
            stored_hash,
            password
        )

    except (VerificationError, InvalidHashError):
        return False