from fastapi import HTTPException
from backend.security import token_hash

COOKIE = "lifeos_session"

def session_token(request):
    token = request.cookies.get(COOKIE)
    return token if token and len(token)==43 else None


def authenticated(conn, request):
    conn.execute("SELECT pg_advisory_xact_lock_shared(75203403)")
    token = session_token(request)
    if not token:
        raise HTTPException(401,"Sign in required")
    owner = conn.execute(
        """SELECT a.id,a.email FROM sessions s JOIN owner_account a ON a.id=s.owner_id
           WHERE s.token_hash=%s AND s.expires_at>now() FOR SHARE OF s""",
        (token_hash(token),),
    ).fetchone()
    if not owner:
        raise HTTPException(401,"Session expired or revoked")
    return owner


