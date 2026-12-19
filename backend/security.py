"""Password and opaque session token primitives."""
import hashlib
import hmac
import secrets

ITERATIONS = 600_000
SESSION_SECONDS = 8*60*60


def hash_password(password):
    if not 12 <= len(password) <= 128:
        raise ValueError("Password must contain 12–128 characters")
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, ITERATIONS)
    return "$".join(("pbkdf2_sha256", str(ITERATIONS), salt.hex(), digest.hex()))


def verify_password(password, stored):
    try:
        algorithm, rounds, salt, digest = stored.split("$")
        if algorithm != "pbkdf2_sha256" or int(rounds) != ITERATIONS or not 1 <= len(password) <= 128:
            return False
        actual = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), ITERATIONS)
        return hmac.compare_digest(actual, bytes.fromhex(digest))
    except (ValueError, TypeError):
        return False


def token_hash(token):
    return hashlib.sha256(token.encode()).hexdigest()


def new_session_token():
    return secrets.token_urlsafe(32)


def normalize_email(email):
    email = email.strip().lower()
    parts = email.split("@")
    if len(parts)!=2 or not all(parts) or not 3<=len(email)<=254 or any(c.isspace() for c in email):
        raise ValueError("Enter a valid email address")
    return email
