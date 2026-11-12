# Handle password security and login tokens.
import base64
from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import os

import jwt
from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from . import models
from .config import SECRET_KEY, TOKEN_MINUTES
from .database import get_db

BEARER = HTTPBearer(auto_error=False)
ITERATIONS = 600_000


# Converts a password into a secure hash
def hash_password(password: str) -> str:
    salt = os.urandom(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, ITERATIONS)
    return f"pbkdf2_sha256${ITERATIONS}${base64.b64encode(salt).decode()}${base64.b64encode(digest).decode()}"


# Checks a typed password with the saved hash
def verify_password(password: str, stored: str) -> bool:
    try:
        scheme, iteration_str, salt_str, digest_str = stored.split("$")
        if scheme != "pbkdf2_sha256":
            return False
        salt = base64.b64decode(salt_str)
        digest = base64.b64decode(digest_str)
        actual = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, int(iteration_str))
        return hmac.compare_digest(actual, digest)
    except (ValueError, TypeError):
        return False


# Creates a signed token for authenticated requests
def create_token(user_id: int) -> str:
    expiry = datetime.now(timezone.utc) + timedelta(minutes=TOKEN_MINUTES)
    return jwt.encode({"sub": str(user_id), "exp": expiry}, SECRET_KEY, algorithm="HS256")


# Checks the login token and finds the signed-in account
def current_user(
    auth: HTTPAuthorizationCredentials | None = Depends(BEARER),
    db: Session = Depends(get_db),
) -> models.User:
    if auth is None:
        raise HTTPException(status_code=401, detail="Missing Bearer token")
    try:
        payload = jwt.decode(auth.credentials, SECRET_KEY, algorithms=["HS256"])
        user_id = int(payload["sub"])
    except (jwt.PyJWTError, ValueError, KeyError):
        raise HTTPException(status_code=401, detail="Invalid or expired token")
    user = db.get(models.User, user_id)
    if user is None:
        raise HTTPException(status_code=401, detail="User not found")
    return user
