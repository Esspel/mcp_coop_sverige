"""Web routes: account registration + cookie update.

Security measures:
- CSRF token on all forms (double-submit cookie + form field).
- Rate limiting per IP on registration/update endpoints.
- Secure HTTP headers (X-Frame-Options, CSP, X-Content-Type-Options).
- Input validation (username length, cookie non-empty).
- Cookie update requires a valid API key (re-authentication).
"""

from __future__ import annotations

import html
import secrets
import time

from starlette.requests import Request
from starlette.responses import HTMLResponse, JSONResponse, Response

from .auth import _get_db as _get_auth_db
from .auth import (
    create_user,
    encrypt_cookie,
    find_user_by_api_key,
)

# ---------------------------------------------------------------------------
# In-memory rate limiter (per IP, simple sliding window)
# ---------------------------------------------------------------------------

_RATE_LIMIT_WINDOW = 60  # seconds
_RATE_LIMIT_MAX = 5  # requests per window per IP
_rate_buckets: dict[str, list[float]] = {}


def _check_rate_limit(ip: str) -> bool:
    now = time.time()
    bucket = _rate_buckets.setdefault(ip, [])
    # Prune old entries
    bucket[:] = [t for t in bucket if now - t < _RATE_LIMIT_WINDOW]
    if len(bucket) >= _RATE_LIMIT_MAX:
        return False
    bucket.append(now)
    return True


# ---------------------------------------------------------------------------
# CSRF helpers (double-submit cookie)
# ---------------------------------------------------------------------------

_CSRF_COOKIE = "csrf_token"


def _get_csrf_token(request: Request) -> str:
    token = request.cookies.get(_CSRF_COOKIE)
    if not token:
        token = secrets.token_urlsafe(32)
    return token


def _set_csrf_cookie(request: Request, response: Response, token: str) -> Response:
    # Secure flag on when the request arrived over HTTPS. Behind nginx/Cloudflare
    # TLS termination, uvicorn must trust proxy headers (--proxy-headers) so the
    # scheme is correctly reported as https; otherwise the cookie stays non-secure
    # so local HTTP testing still works.
    secure = request.url.scheme == "https"
    response.set_cookie(
        _CSRF_COOKIE,
        token,
        httponly=True,
        secure=secure,
        samesite="strict",
        max_age=3600,
    )
    return response


def _validate_csrf(request: Request, form_token: str) -> bool:
    cookie_token = request.cookies.get(_CSRF_COOKIE)
    if not cookie_token or not form_token:
        return False
    return secrets.compare_digest(cookie_token, form_token)


# ---------------------------------------------------------------------------
# Secure response wrapper
# ---------------------------------------------------------------------------


def _secure_headers(response: Response) -> Response:
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; style-src 'self' 'unsafe-inline'; script-src 'self' 'unsafe-inline'"
    )
    return response


# ---------------------------------------------------------------------------
# HTML templates
# ---------------------------------------------------------------------------

_REGISTER_HTML = """\
<!DOCTYPE html>
<html lang="sv">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Coop MCP – Skapa konto</title>
<style>
  body { font-family: system-ui, -apple-system, Segoe UI, Roboto, sans-serif;
         max-width: 480px; margin: 48px auto; padding: 0 16px; line-height: 1.5; }
  h1 { color: #008A14; margin-bottom: 8px; }
  .lead { color: #4a4a4a; margin-bottom: 24px; }
  label { display: block; margin: 18px 0 6px; font-weight: 600; font-size: 14px; }
  input[type="text"], textarea { width: 100%; padding: 10px 12px; border: 1px solid #c9c9c9;
     border-radius: 8px; font-size: 14px; box-sizing: border-box; }
  textarea { height: 110px; font-family: ui-monospace, SFMono-Regular, monospace; }
  button { margin-top: 26px; background: #008A14; color: #fff; border: none;
     padding: 12px 24px; border-radius: 8px; font-size: 16px; font-weight: 600;
     cursor: pointer; width: 100%; }
  button:hover { background: #006b0a; }
  .key-box { background: #f3f4f6; border: 1px solid #d1d5db; padding: 16px;
     border-radius: 8px; margin-top: 24px; word-break: break-all; }
  .key-box pre { margin: 8px 0 0; font-family: ui-monospace, SFMono-Regular, monospace;
     font-size: 13px; background: #fff; padding: 10px; border-radius: 6px;
     border: 1px dashed #9ca3af; overflow-wrap: break-word; }
  .warning { color: #b3261e; font-size: 13px; margin-top: 8px; }
  .hint { font-size: 13px; color: #666; margin-top: 4px; }
  .back { display: inline-block; margin-top: 20px; color: #008A14; text-decoration: none; }
  .back:hover { text-decoration: underline; }
</style>
</head>
<body>
<h1>Coop MCP – Skapa konto</h1>
<p class="lead">Skapa ditt personliga konto för att ansluta din AI till Coop MCP-servern.
Din Coop-session cookie krypteras och lagras endast för <em>ditt</em> konto.</p>
<form method="post" id="regForm">
  <input type="hidden" name="csrf_token" value="{csrf_token}">
  <label for="username">Användarnamn</label>
  <input type="text" id="username" name="username" required maxlength="64"
         placeholder="t.ex. andersson" autocomplete="username">

  <label for="coop_cookie">Coop-session cookie (.AspNetCore.Cookies)</label>
  <textarea id="coop_cookie" name="coop_cookie" required
      placeholder="Klistra in värdet av .AspNetCore.Cookies från coop.se"></textarea>
  <p class="hint">Så här hämtar du cookien: logga in på coop.se i webbläsaren → DevTools
     → Application → Cookies → https://www.coop.se → kopiera värdet på <code>.AspNetCore.Cookies</code>.</p>
  <p class="warning">Cookien skickas över anslutningen — använd HTTPS i produktion (reverse proxy med TLS).</p>

  <button type="submit" id="submitBtn">Skapa konto & få MCP-nyckel</button>
</form>
</body>
</html>
"""

_UPDATE_HTML = """\
<!DOCTYPE html>
<html lang="sv">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Coop MCP – Uppdatera cookie</title>
<style>
  body { font-family: system-ui, -apple-system, Segoe UI, Roboto, sans-serif;
         max-width: 480px; margin: 48px auto; padding: 0 16px; line-height: 1.5; }
  h1 { color: #008A14; margin-bottom: 8px; }
  .lead { color: #4a4a4a; margin-bottom: 24px; }
  label { display: block; margin: 18px 0 6px; font-weight: 600; font-size: 14px; }
  input[type="text"], textarea { width: 100%; padding: 10px 12px; border: 1px solid #c9c9c9;
     border-radius: 8px; font-size: 14px; box-sizing: border-box; }
  textarea { height: 110px; font-family: ui-monospace, SFMono-Regular, monospace; }
  button { margin-top: 26px; background: #008A14; color: #fff; border: none;
     padding: 12px 24px; border-radius: 8px; font-size: 16px; font-weight: 600;
     cursor: pointer; width: 100%; }
  button:hover { background: #006b0a; }
  .warning { color: #b3261e; font-size: 13px; margin-top: 8px; }
  .hint { font-size: 13px; color: #666; margin-top: 4px; }
  .back { display: inline-block; margin-top: 20px; color: #008A14; text-decoration: none; }
  .back:hover { text-decoration: underline; }
  .success { color: #008A14; font-weight: 600; margin-top: 16px; }
</style>
</head>
<body>
<h1>Coop MCP – Uppdatera cookie</h1>
<p class="lead">Uppdatera din Coop-session cookie utan att skapa nytt konto.</p>
<form method="post" id="updForm">
  <input type="hidden" name="csrf_token" value="{csrf_token}">
  <label for="api_key">Din MCP-API-nyckel</label>
  <input type="text" id="api_key" name="api_key" required
         placeholder="sk_coop_..." autocomplete="off">

  <label for="coop_cookie">Ny Coop-session cookie (.AspNetCore.Cookies)</label>
  <textarea id="coop_cookie" name="coop_cookie" required
      placeholder="Klistra in det nya värdet"></textarea>
  <p class="hint">Hämta den nya cookien från coop.se (se registreringssidan).</p>

  <button type="submit" id="submitBtn">Uppdatera cookie</button>
</form>
<p class="back"><a href="/">Tillbaka</a></p>
</body>
</html>
"""

_SUCCESS_HTML = """\
<!DOCTYPE html>
<html lang="sv">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Konto skapat – Coop MCP</title>
<style>
  body { font-family: system-ui, -apple-system, Segoe UI, Roboto, sans-serif;
         max-width: 480px; margin: 48px auto; padding: 0 16px; line-height: 1.5; }
  h1 { color: #008A14; }
  .key-box { background: #f3f4f6; border: 1px solid #d1d5db; padding: 16px;
     border-radius: 8px; margin: 20px 0; word-break: break-all; }
  .key-box pre { margin: 8px 0 0; font-family: ui-monospace, SFMono-Regular, monospace;
     font-size: 13px; background: #fff; padding: 10px; border-radius: 6px;
     border: 1px dashed #9ca3af; overflow-wrap: break-word; }
  .warning { color: #b3261e; font-size: 13px; margin-top: 10px; }
  .hint { font-size: 13px; color: #666; margin-top: 6px; }
  code { background: #f3f4f6; padding: 1px 4px; border-radius: 4px; }
</style>
</head>
<body>
<h1>Konto skapat ✅</h1>
<p>Användarnamn: <strong>{username}</strong></p>
<div class="key-box">
  <p style="margin:0 0 8px;font-size:13px;color:#4b5563">Din personliga MCP-API-nyckel — spara den, den visas endast nu:</p>
  <pre>{api_key}</pre>
</div>
<p class="warning">Nyckeln visas endast ett gång. Förlorar du den måste du skapa ett nytt konto.</p>
<p class="hint">Använd nyckeln i din MCP-klient som header: <code>MCP-API-Key: {api_key}</code></p>
<p><a class="back" href="/">Tillbaka</a></p>
</body>
</html>
"""

_LANDING_HTML = """\
<!DOCTYPE html>
<html lang="sv">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Coop MCP</title>
<style>
  body { font-family: system-ui, -apple-system, Segoe UI, Roboto, sans-serif;
         max-width: 640px; margin: 48px auto; padding: 0 16px; line-height: 1.6; }
  h1 { color: #008A14; }
  .btn { display: inline-block; margin-top: 24px; background: #008A14; color: #fff;
     border: none; padding: 12px 24px; border-radius: 8px; font-size: 16px;
     font-weight: 600; text-decoration: none; margin-right: 12px; }
  .btn:hover { background: #006b0a; }
  .hint { font-size: 13px; color: #666; margin-top: 16px; }
</style>
</head>
<body>
<h1>Coop MCP Server</h1>
<p>Välkommen. Skapa ett konto för att få din personliga MCP-API-nyckel, anslut sedan
din AI-klient till <code>/mcp</code> med header <code>MCP-API-Key: &lt;din-nyckel&gt;</code>.</p>
<a class="btn" href="/register">Skapa konto</a>
<a class="btn" href="/update-cookie" style="background:#555">Uppdatera cookie</a>
<p class="hint">Alla MCP-anrop kräver giltig <code>MCP-API-Key</code>. Din Coop-cookie lagras krypterad och används endast för dina anrop.</p>
</body>
</html>
"""


def _render_register(csrf_token: str) -> str:
    return _REGISTER_HTML.replace("{csrf_token}", csrf_token)


def _render_update(csrf_token: str) -> str:
    return _UPDATE_HTML.replace("{csrf_token}", csrf_token)


async def register_page(request: Request) -> Response:
    """GET /register — show the registration form."""
    token = _get_csrf_token(request)
    resp = HTMLResponse(_render_register(token))
    _set_csrf_cookie(request, resp, token)
    return _secure_headers(resp)


async def register_submit(request: Request) -> Response:
    """POST /register — create account, return API key."""
    client_ip = request.client.host if request.client else "unknown"
    if not _check_rate_limit(client_ip):
        return _secure_headers(JSONResponse(status_code=429, content={"error": "För många förfrågningar — försök igen senare"}))

    form = await request.form()
    csrf_form = str(form.get("csrf_token", ""))
    if not _validate_csrf(request, csrf_form):
        return _secure_headers(JSONResponse(status_code=403, content={"error": "Ogiltig CSRF-token"}))

    username = str(form.get("username", "")).strip()
    coop_cookie = str(form.get("coop_cookie", "")).strip()

    if not username or not coop_cookie:
        return _secure_headers(JSONResponse(status_code=400, content={"error": "Användarnamn och Coop-cookie krävs"}))
    if len(username) > 64:
        return _secure_headers(JSONResponse(status_code=400, content={"error": "Användarnamn för långt (max 64 tecken)"}))
    if len(coop_cookie) < 10:
        return _secure_headers(JSONResponse(status_code=400, content={"error": "Cookie för kort — kontrollera värdet"}))

    try:
        user_id, api_key = create_user(username, coop_cookie)
    except Exception as exc:  # noqa: BLE001
        return _secure_headers(JSONResponse(status_code=500, content={"error": f"Kunde inte skapa konto: {exc}"}))

    safe_username = html.escape(username, quote=True)
    safe_api_key = html.escape(api_key, quote=True)
    resp = HTMLResponse(_SUCCESS_HTML.replace("{username}", safe_username).replace("{api_key}", safe_api_key))
    return _secure_headers(resp)


async def update_cookie_page(request: Request) -> Response:
    """GET /update-cookie — show the cookie update form."""
    token = _get_csrf_token(request)
    resp = HTMLResponse(_render_update(token))
    _set_csrf_cookie(request, resp, token)
    return _secure_headers(resp)


async def update_cookie_submit(request: Request) -> Response:
    """POST /update-cookie — update a user's cookie given their API key."""
    client_ip = request.client.host if request.client else "unknown"
    if not _check_rate_limit(client_ip):
        return _secure_headers(JSONResponse(status_code=429, content={"error": "För många förfrågningar — försök igen senare"}))

    form = await request.form()
    csrf_form = str(form.get("csrf_token", ""))
    if not _validate_csrf(request, csrf_form):
        return _secure_headers(JSONResponse(status_code=403, content={"error": "Ogiltig CSRF-token"}))

    api_key = str(form.get("api_key", "")).strip()
    new_cookie = str(form.get("coop_cookie", "")).strip()

    if not api_key or not new_cookie:
        return _secure_headers(JSONResponse(status_code=400, content={"error": "API-nyckel och ny cookie krävs"}))
    if len(new_cookie) < 10:
        return _secure_headers(JSONResponse(status_code=400, content={"error": "Cookie för kort — kontrollera värdet"}))

    user = find_user_by_api_key(api_key)
    if user is None:
        return _secure_headers(JSONResponse(status_code=401, content={"error": "Ogiltig API-nyckel"}))

    # Update the encrypted cookie in the DB.
    conn = _get_auth_db()
    try:
        conn.execute(
            "UPDATE users SET coop_cookie_encrypted = ? WHERE id = ?",
            (encrypt_cookie(new_cookie), user["id"]),
        )
        conn.commit()
    finally:
        conn.close()

    resp = HTMLResponse(
        "<!DOCTYPE html><html lang='sv'><head><meta charset='UTF-8'>"
        "<title>Cookie uppdaterad</title></head><body style='font-family:system-ui,sans-serif;max-width:480px;margin:48px auto;padding:0 16px'>"
        "<h1 style='color:#008A14'>Cookie uppdaterad ✅</h1>"
        "<p>Din Coop-session cookie har uppdaterats. Du kan nu använda din befintliga MCP-nyckel.</p>"
        "<p><a href='/'>Tillbaka</a></p></body></html>"
    )
    return _secure_headers(resp)


async def landing_page(request: Request) -> Response:
    """GET / — landing page."""
    resp = HTMLResponse(_LANDING_HTML)
    return _secure_headers(resp)
