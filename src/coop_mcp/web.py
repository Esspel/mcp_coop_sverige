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
    revoke_user_api_key,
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
    response.headers["Content-Security-Policy"] = "default-src 'self'; style-src 'self' 'unsafe-inline'; script-src 'self' 'unsafe-inline'"
    return response


# ---------------------------------------------------------------------------
# CDS SVG icons (from @coop/cds-icons ID26 set)
# ---------------------------------------------------------------------------

_ICON_SVGS: dict[str, str] = {
    "User": '<svg viewBox="0 0 24 24" xmlns="http://www.w3.org/2000/svg" class="WcbqgG_Icon WcbqgG_IconId26 WcbqgG_StrokeBased WcbqgG_SizeMedium"><path d="M17 13C19.21 13 21 14.79 21 17V21H3V17C3 14.79 4.79 13 7 13H17Z" stroke-miterlimit="10"></path><path d="M12 13C14.7614 13 17 10.7614 17 8C17 5.23858 14.7614 3 12 3C9.23858 3 7 5.23858 7 8C7 10.7614 9.23858 13 12 13Z" stroke-miterlimit="10"></path></svg>',  # noqa: E501
    "Cookie": '<svg viewBox="0 0 24 24" xmlns="http://www.w3.org/2000/svg" class="WcbqgG_Icon WcbqgG_IconId26 WcbqgG_StrokeBased WcbqgG_SizeMedium"><path d="M8.5 8.5V8.51M16 15.5V15.51M12 12V12.01M11 17V17.01M7 14V14.01M12 2C10.0222 2 8.08879 2.58649 6.4443 3.6853C4.79981 4.78412 3.51809 6.3459 2.76121 8.17317C2.00433 10.0004 1.8063 12.0111 2.19215 13.9509C2.578 15.8907 3.53041 17.6725 4.92894 19.0711C6.32746 20.4696 8.10929 21.422 10.0491 21.8079C11.9889 22.1937 13.9996 21.9957 15.8268 21.2388C17.6541 20.4819 19.2159 19.2002 20.3147 17.5557C21.4135 15.9112 22 13.9778 22 12C21.305 12.214 20.5648 12.2345 19.8591 12.0593C19.1533 11.8841 18.5087 11.5198 17.9945 11.0056C17.4803 10.4913 17.116 9.8467 16.9407 9.14094C16.7655 8.43517 16.786 7.69499 17 7C16.305 7.214 15.5648 7.23449 14.8591 7.05927C14.1533 6.88405 13.5087 6.51975 12.9945 6.00555C12.4803 5.49135 12.116 4.8467 11.9407 4.14094C11.7655 3.43517 11.786 2.69499 12 2Z" stroke-linecap="square" stroke-linejoin="round"></path></svg>',  # noqa: E501
    "Check": '<svg viewBox="0 0 24 24" xmlns="http://www.w3.org/2000/svg" class="WcbqgG_Icon WcbqgG_IconId26 WcbqgG_StrokeBased WcbqgG_SizeMedium"><path d="M20 6L9 17L4 12" stroke-linecap="square" stroke-linejoin="round"></path></svg>',  # noqa: E501
    "ArrowLeft": '<svg viewBox="0 0 24 24" xmlns="http://www.w3.org/2000/svg" class="WcbqgG_Icon WcbqgG_IconId26 WcbqgG_StrokeBased WcbqgG_SizeMedium"><path d="M11.275 4L3.22498 12L11.275 20M3.77502 12H20.775"></path></svg>',  # noqa: E501
    "Lock": '<svg viewBox="0 0 24 24" xmlns="http://www.w3.org/2000/svg" class="WcbqgG_Icon WcbqgG_IconId26 WcbqgG_StrokeBased WcbqgG_SizeMedium"><path d="M7 11V7C7 5.67392 7.52678 4.40215 8.46447 3.46447C9.40215 2.52678 10.6739 2 12 2C13.3261 2 14.5979 2.52678 15.5355 3.46447C16.4732 4.40215 17 5.67392 17 7V11M5 11H19C20.1046 11 21 11.8954 21 13V20C21 21.1046 20.1046 22 19 22H5C3.89543 22 3 21.1046 3 20V13C3 11.8954 3.89543 11 5 11Z" stroke-linecap="square" stroke-linejoin="round"></path></svg>',  # noqa: E501
    "Key": '<svg viewBox="0 0 24 24" xmlns="http://www.w3.org/2000/svg" class="WcbqgG_Icon WcbqgG_IconId26 WcbqgG_StrokeBased WcbqgG_SizeMedium"><path d="M15.5 7.5L17.8 9.8C17.9869 9.98323 18.2382 10.0859 18.5 10.0859C18.7618 10.0859 19.0131 9.98323 19.2 9.8L21.3 7.7C21.4832 7.51307 21.5859 7.26175 21.5859 7C21.5859 6.73825 21.4832 6.48693 21.3 6.3L19 4M21 2L11.4 11.6M13 15.5C13 18.5376 10.5376 21 7.5 21C4.46243 21 2 18.5376 2 15.5C2 12.4624 4.46243 10 7.5 10C10.5376 10 13 12.4624 13 15.5Z" stroke-linecap="square" stroke-linejoin="round"></path></svg>',  # noqa: E501
    "Shield": '<svg viewBox="0 0 24 24" xmlns="http://www.w3.org/2000/svg" class="WcbqgG_Icon WcbqgG_IconId26 WcbqgG_StrokeBased WcbqgG_SizeMedium"><path d="M20 13C20 18 16.5 20.5 12.34 21.95C12.1222 22.0238 11.8855 22.0202 11.67 21.94C7.5 20.5 4 18 4 13V5.99996C4 5.73474 4.10536 5.48039 4.29289 5.29285C4.48043 5.10532 4.73478 4.99996 5 4.99996C7 4.99996 9.5 3.79996 11.24 2.27996C11.4519 2.09896 11.7214 1.99951 12 1.99951C12.2786 1.99951 12.5481 2.09896 12.76 2.27996C14.51 3.80996 17 4.99996 19 4.99996C19.2652 4.99996 19.5196 5.10532 19.7071 5.29285C19.8946 5.48039 20 5.73474 20 5.99996V13Z" stroke-linecap="square" stroke-linejoin="round"></path></svg>',  # noqa: E501
    "Sparkles": '<svg viewBox="0 0 24 24" xmlns="http://www.w3.org/2000/svg" class="WcbqgG_Icon WcbqgG_IconId26 WcbqgG_StrokeBased WcbqgG_SizeMedium"><g clip-path="url(#clip0_3764_1204)"><path d="M20 1.99995V5.99995M22 3.99995H18M11.017 2.81395C11.0598 2.58456 11.1815 2.37737 11.3611 2.22827C11.5406 2.07917 11.7666 1.99756 12 1.99756C12.2333 1.99756 12.4593 2.07917 12.6389 2.22827C12.8184 2.37737 12.9401 2.58456 12.983 2.81395L14.034 8.37195C14.1086 8.7671 14.3006 9.13057 14.585 9.41492C14.8693 9.69928 15.2328 9.89131 15.628 9.96595L21.186 11.017C21.4153 11.0598 21.6225 11.1815 21.7716 11.3611C21.9207 11.5406 22.0023 11.7666 22.0023 12C22.0023 12.2333 21.9207 12.4593 21.7716 12.6389C21.6225 12.8184 21.4153 12.9401 21.186 12.983L15.628 14.034C15.2328 14.1086 14.8693 14.3006 14.585 14.585C14.3006 14.8693 14.1086 15.2328 14.034 15.628L12.983 21.186C12.9401 21.4153 12.8184 21.6225 12.6389 21.7716C12.4593 21.9207 12.2333 22.0023 12 22.0023C11.7666 22.0023 11.5406 21.9207 11.3611 21.7716C11.1815 21.6225 11.0598 21.4153 11.017 21.186L9.96595 15.628C9.89131 15.2328 9.69928 14.8693 9.41492 14.585C9.13057 14.3006 8.7671 14.1086 8.37195 14.034L2.81395 12.983C2.58456 12.9401 2.37737 12.8184 2.22827 12.6389C2.07917 12.4593 1.99756 12.2333 1.99756 12C1.99756 11.7666 2.07917 11.5406 2.22827 11.3611C2.37737 11.1815 2.58456 11.0598 2.81395 11.017L8.37195 9.96595C8.7671 9.89131 9.13057 9.69928 9.41492 9.41492C9.69928 9.13057 9.89131 8.7671 9.96595 8.37195L11.017 2.81395ZM5.99995 20C5.99995 21.1045 5.10452 22 3.99995 22C2.89538 22 1.99995 21.1045 1.99995 20C1.99995 18.8954 2.89538 18 3.99995 18C5.10452 18 5.99995 18.8954 5.99995 20Z" stroke-linecap="square" stroke-linejoin="round"></path></g><defs><clipPath id="clip0_3764_1204"><rect width="24" height="24"></rect></clipPath></defs></svg>',  # noqa: E501
    "UserPlus": '<svg viewBox="0 0 24 24" xmlns="http://www.w3.org/2000/svg" class="WcbqgG_Icon WcbqgG_IconId26 WcbqgG_StrokeBased WcbqgG_SizeMedium"><path d="M16 21V19C16 17.9391 15.5786 16.9217 14.8284 16.1716C14.0783 15.4214 13.0609 15 12 15H6C4.93913 15 3.92172 15.4214 3.17157 16.1716C2.42143 16.9217 2 17.9391 2 19V21M19 8V14M22 11H16M13 7C13 9.20914 11.2091 11 9 11C6.79086 11 5 9.20914 5 7C5 4.79086 6.79086 3 9 3C11.2091 3 13 4.79086 13 7Z" stroke-linecap="square" stroke-linejoin="round"></path></svg>',  # noqa: E501
    "RefreshCw": '<svg viewBox="0 0 24 24" xmlns="http://www.w3.org/2000/svg" class="WcbqgG_Icon WcbqgG_IconId26 WcbqgG_StrokeBased WcbqgG_SizeMedium"><path d="M3 12C3 9.61305 3.94821 7.32387 5.63604 5.63604C7.32387 3.94821 9.61305 3 12 3C14.516 3.00947 16.931 3.99122 18.74 5.74L21 8M16 8H21V3M21 12C21 14.3869 20.0518 16.6761 18.364 18.364C16.6761 20.0518 14.3869 21 12 21C9.48395 20.9905 7.06897 20.0088 5.26 18.26L3 16M3 21V16H8" stroke-linecap="square" stroke-linejoin="round"></path></svg>',  # noqa: E501
    "Copy": '<svg viewBox="0 0 24 24" xmlns="http://www.w3.org/2000/svg" class="WcbqgG_Icon WcbqgG_IconId26 WcbqgG_StrokeBased WcbqgG_SizeMedium"><path d="M4 16C2.9 16 2 15.1 2 14V4C2 2.9 2.9 2 4 2H14C15.1 2 16 2.9 16 4M10 8H20C21.1046 8 22 8.89543 22 10V20C22 21.1046 21.1046 22 20 22H10C8.89543 22 8 21.1046 8 20V10C8 8.89543 8.89543 8 10 8Z" stroke-linecap="square" stroke-linejoin="round"></path></svg>',  # noqa: E501
    "ExternalLink": '<svg viewBox="0 0 24 24" xmlns="http://www.w3.org/2000/svg" class="WcbqgG_Icon WcbqgG_IconId26 WcbqgG_StrokeBased WcbqgG_SizeMedium"><path d="M19.215 15.115V19.115C19.215 20.215 18.315 21.115 17.215 21.115H5.21497C4.11497 21.115 3.21497 20.215 3.21497 19.115V9.11499C3.21497 8.01499 4.11497 7.11499 5.21497 7.11499H8.21497M20.715 7.11499H15.215C13.005 7.11499 11.215 8.90499 11.215 11.115V13.115M16.535 11.335L20.785 7.11501L16.535 2.88501"></path></svg>',  # noqa: E501
    "CircleUser": '<svg viewBox="0 0 24 24" xmlns="http://www.w3.org/2000/svg" class="WcbqgG_Icon WcbqgG_IconId26 WcbqgG_StrokeBased WcbqgG_SizeMedium"><path d="M7 20.662V19C7 18.4696 7.21071 17.9609 7.58579 17.5858C7.96086 17.2107 8.46957 17 9 17H15C15.5304 17 16.0391 17.2107 16.4142 17.5858C16.7893 17.9609 17 18.4696 17 19V20.662M22 12C22 17.5228 17.5228 22 12 22C6.47715 22 2 17.5228 2 12C2 6.47715 6.47715 2 12 2C17.5228 2 22 6.47715 22 12ZM15 10C15 11.6569 13.6569 13 12 13C10.3431 13 9 11.6569 9 10C9 8.34315 10.3431 7 12 7C13.6569 7 15 8.34315 15 10Z" stroke-linecap="square" stroke-linejoin="round"></path></svg>',  # noqa: E501
    "CircleCheck": '<svg viewBox="0 0 24 24" xmlns="http://www.w3.org/2000/svg" class="WcbqgG_Icon WcbqgG_IconId26 WcbqgG_StrokeBased WcbqgG_SizeMedium"><path d="M18 8L10 16L6 12M22 12C22 17.5228 17.5228 22 12 22C6.47715 22 2 17.5228 2 12C2 6.47715 6.47715 2 12 2C17.5228 2 22 6.47715 22 12Z"></path></svg>',  # noqa: E501
    "TriangleAlert": '<svg viewBox="0 0 24 24" xmlns="http://www.w3.org/2000/svg" class="WcbqgG_Icon WcbqgG_IconId26 WcbqgG_StrokeBased WcbqgG_SizeMedium"><path d="M12 8.99998V13M12 17H12.01M21.73 18L13.73 3.99998C13.5556 3.69218 13.3026 3.43617 12.9969 3.25805C12.6912 3.07993 12.3438 2.98608 11.99 2.98608C11.6362 2.98608 11.2887 3.07993 10.9831 3.25805C10.6774 3.43617 10.4244 3.69218 10.25 3.99998L2.24999 18C2.07367 18.3053 1.98122 18.6519 1.982 19.0045C1.98278 19.3571 2.07677 19.7032 2.25444 20.0078C2.43211 20.3124 2.68714 20.5646 2.99369 20.7388C3.30023 20.9131 3.6474 21.0032 3.99999 21H20C20.3509 20.9996 20.6955 20.9069 20.9993 20.7313C21.303 20.5556 21.5552 20.3031 21.7305 19.9991C21.9058 19.6951 21.998 19.3504 21.9979 18.9995C21.9978 18.6486 21.9054 18.3039 21.73 18Z" stroke-linecap="square" stroke-linejoin="round"></path></svg>',  # noqa: E501
    "CircleAlert": '<svg viewBox="0 0 24 24" xmlns="http://www.w3.org/2000/svg" class="WcbqgG_Icon WcbqgG_IconId26 WcbqgG_StrokeBased WcbqgG_SizeMedium"><path d="M12 8V12M12 16H12.01M22 12C22 17.5228 17.5228 22 12 22C6.47715 22 2 17.5228 2 12C2 6.47715 6.47715 2 12 2C17.5228 2 22 6.47715 22 12Z" stroke-linecap="square" stroke-linejoin="round"></path></svg>',  # noqa: E501
}


def _icon(name: str) -> str:
    """Return inline SVG markup for a CDS icon by short name (e.g. 'Check')."""
    svg = _ICON_SVGS.get(name, "")
    if svg.startswith("<svg "):
        # Inline SVGs without width/height collapse to 300x150 in browsers.
        svg = svg.replace("<svg ", '<svg width="16" height="16" ', 1)
        # Drop the CDS web-component classes; they have no styling here.
        svg = svg.replace(' class="WcbqgG_Icon WcbqgG_IconId26 WcbqgG_StrokeBased WcbqgG_SizeMedium"', "")
    return svg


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
<link rel="stylesheet" href="/theme.css">
<style>
  body { font-family: var(--cds-semantic-typography-body-font-family);
         max-width: 480px; margin: 48px auto; padding: 0 16px; line-height: 1.5; }
  h1 { color: var(--cds-semantic-color-background-brand-primary); margin-bottom: 8px; }
  .lead { color: var(--cds-semantic-color-text-secondary); margin-bottom: 24px; }
  label { display: block; margin: 18px 0 6px; font-weight: 600; font-size: 14px; }
  input[type="text"], textarea { width: 100%; padding: 10px 12px; border: 1px solid var(--cds-semantic-color-interactive-control-stroke);
     border-radius: var(--cds-border-radius-xsm); font-size: 14px; box-sizing: border-box; }
  textarea { height: 110px; font-family: ui-monospace, SFMono-Regular, monospace; }
  button { margin-top: 26px; background: var(--cds-semantic-color-interactive-primary-background); color: var(--cds-semantic-color-interactive-primary-text); border: none;
     padding: 12px 24px; border-radius: var(--cds-border-radius-xsm); font-size: 16px; font-weight: 600;
     cursor: pointer; width: 100%; }
  button:hover { background: var(--cds-semantic-color-background-brand-secondary); }
  .key-box { background: var(--cds-semantic-color-background-subtle); border: 1px solid var(--cds-semantic-color-stroke-divider); padding: 16px;
     border-radius: var(--cds-border-radius-xsm); margin-top: 24px; word-break: break-all; }
  .key-box pre { margin: 8px 0 0; font-family: ui-monospace, SFMono-Regular, monospace;
     font-size: 13px; background: var(--cds-semantic-color-background-elevated); padding: 10px; border-radius: var(--cds-border-radius-xsm);
     border: 1px dashed var(--cds-semantic-color-stroke-strong); overflow-wrap: break-word; }
  .warning { color: var(--cds-semantic-color-text-feedback-error); font-size: 13px; margin-top: 8px; }
  .hint { font-size: 13px; color: var(--cds-semantic-color-text-secondary); margin-top: 4px; }
  .btn { display: inline-block; margin-top: 24px; background: var(--cds-semantic-color-interactive-primary-background); color: var(--cds-semantic-color-interactive-primary-text);
     border: none; padding: 12px 24px; border-radius: var(--cds-border-radius-xsm); font-size: 16px;
     font-weight: 600; text-decoration: none; margin-right: 12px; }
  .btn:hover { background: var(--cds-semantic-color-interactive-primary-background-hover); }
</style>
</head>
<body>
<h1>Coop MCP – Skapa konto</h1>
<p class="lead">Skapa ditt personliga konto för att ansluta din AI till Coop MCP-servern.</p>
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

  <button type="submit" id="submitBtn">Skapa konto & få MCP-nyckel</button>
</form>
<a class="btn" href="/">{arrow_left} Tillbaka</a>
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
<link rel="stylesheet" href="/theme.css">
<style>
  body { font-family: var(--cds-semantic-typography-body-font-family);
         max-width: 480px; margin: 48px auto; padding: 0 16px; line-height: 1.5; }
  h1 { color: var(--cds-semantic-color-background-brand-primary); margin-bottom: 8px; }
  .lead { color: var(--cds-semantic-color-text-secondary); margin-bottom: 24px; }
  label { display: block; margin: 18px 0 6px; font-weight: 600; font-size: 14px; }
  input[type="text"], textarea { width: 100%; padding: 10px 12px; border: 1px solid var(--cds-semantic-color-interactive-control-stroke);
     border-radius: var(--cds-border-radius-xsm); font-size: 14px; box-sizing: border-box; }
  textarea { height: 110px; font-family: ui-monospace, SFMono-Regular, monospace; }
  button { margin-top: 26px; background: var(--cds-semantic-color-interactive-primary-background); color: var(--cds-semantic-color-interactive-primary-text); border: none;
     padding: 12px 24px; border-radius: var(--cds-border-radius-xsm); font-size: 16px; font-weight: 600;
     cursor: pointer; width: 100%; }
  button:hover { background: var(--cds-semantic-color-background-brand-secondary); }
  .warning { color: var(--cds-semantic-color-text-feedback-error); font-size: 13px; margin-top: 8px; }
  .hint { font-size: 13px; color: var(--cds-semantic-color-text-secondary); margin-top: 4px; }
  .btn { display: inline-block; margin-top: 24px; background: var(--cds-semantic-color-interactive-primary-background); color: var(--cds-semantic-color-interactive-primary-text);
     border: none; padding: 12px 24px; border-radius: var(--cds-border-radius-xsm); font-size: 16px;
     font-weight: 600; text-decoration: none; margin-right: 12px; }
  .btn:hover { background: var(--cds-semantic-color-interactive-primary-background-hover); }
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
<a class="btn" href="/">{arrow_left} Tillbaka</a>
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
<link rel="stylesheet" href="/theme.css">
<style>
  body { font-family: var(--cds-semantic-typography-body-font-family);
         max-width: 480px; margin: 48px auto; padding: 0 16px; line-height: 1.5; }
  h1 { color: var(--cds-semantic-color-background-brand-primary); }
  .key-box { background: var(--cds-semantic-color-background-subtle); border: 1px solid var(--cds-semantic-color-stroke-divider); padding: 16px;
     border-radius: var(--cds-border-radius-xsm); margin: 20px 0; word-break: break-all; }
  .key-box pre { margin: 8px 0 0; font-family: ui-monospace, SFMono-Regular, monospace;
     font-size: 13px; background: var(--cds-semantic-color-background-elevated); padding: 10px; border-radius: var(--cds-border-radius-xsm);
     border: 1px dashed var(--cds-semantic-color-stroke-strong); overflow-wrap: break-word; }
  .warning { color: var(--cds-semantic-color-text-feedback-error); font-size: 13px; margin-top: 10px; }
  .hint { font-size: 13px; color: var(--cds-semantic-color-text-secondary); margin-top: 6px; }
  code { background: var(--cds-semantic-color-background-subtle); padding: 1px 4px; border-radius: var(--cds-border-radius-2xsm); }
  .btn { display: inline-block; margin-top: 24px; background: var(--cds-semantic-color-interactive-primary-background); color: var(--cds-semantic-color-interactive-primary-text);
     border: none; padding: 12px 24px; border-radius: var(--cds-border-radius-xsm); font-size: 16px;
     font-weight: 600; text-decoration: none; margin-right: 12px; }
  .btn:hover { background: var(--cds-semantic-color-interactive-primary-background-hover); }
</style>
</head>
<body>
<h1>Konto skapat {check_icon}</h1>
<p>Användarnamn: <strong>{username}</strong></p>
<div class="key-box">
  <p style="margin:0 0 8px;font-size:13px;color:var(--cds-semantic-color-text-secondary)">Din personliga MCP-API-nyckel — spara den, den visas endast nu:</p>
  <pre>{api_key}</pre>
</div>
<p class="warning">Nyckeln visas endast ett gång. Förlorar du den måste du skapa ett nytt konto.</p>
<p class="hint">Använd nyckeln i din MCP-klient som header: <code>MCP-API-Key: {api_key}</code></p>
<a class="btn" href="/">{arrow_left} Tillbaka</a>
</body>
</html>
"""

_COOKIE_UPDATE_SUCCESS_HTML = """\
<!DOCTYPE html>
<html lang="sv">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Cookie uppdaterad – Coop MCP</title>
<link rel="stylesheet" href="/theme.css">
<style>
  body { font-family: var(--cds-semantic-typography-body-font-family);
         max-width: 480px; margin: 48px auto; padding: 0 16px; line-height: 1.5; }
  h1 { color: var(--cds-semantic-color-background-brand-primary); }
  .btn { display: inline-block; margin-top: 24px; background: var(--cds-semantic-color-interactive-primary-background); color: var(--cds-semantic-color-interactive-primary-text);
     border: none; padding: 12px 24px; border-radius: var(--cds-border-radius-xsm); font-size: 16px;
     font-weight: 600; text-decoration: none; margin-right: 12px; }
  .btn:hover { background: var(--cds-semantic-color-interactive-primary-background-hover); }
</style>
</head>
<body>
<h1>Cookie uppdaterad {check_icon}</h1>
<p>Din Coop-session cookie har uppdaterats. Du kan nu använda din befintliga MCP-nyckel.</p>
<a class="btn" href="/">{arrow_left} Tillbaka</a>
</body>
</html>
"""

_REVOKE_KEY_HTML = """\
<!DOCTYPE html>
<html lang="sv">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Återkalla API-nyckel – Coop MCP</title>
<link rel="stylesheet" href="/theme.css">
<style>
  body { font-family: var(--cds-semantic-typography-body-font-family);
         max-width: 480px; margin: 48px auto; padding: 0 16px; line-height: 1.5; }
  h1 { color: var(--cds-semantic-color-background-brand-primary); margin-bottom: 8px; }
  .lead { color: var(--cds-semantic-color-text-secondary); margin-bottom: 24px; }
  label { display: block; margin: 18px 0 6px; font-weight: 600; font-size: 14px; }
  input[type="text"] { width: 100%; padding: 10px 12px; border: 1px solid var(--cds-semantic-color-interactive-control-stroke);
     border-radius: var(--cds-border-radius-xsm); font-size: 14px; box-sizing: border-box; }
  button { margin-top: 26px; background: var(--cds-semantic-color-interactive-primary-background); color: var(--cds-semantic-color-interactive-primary-text); border: none;
     padding: 12px 24px; border-radius: var(--cds-border-radius-xsm); font-size: 16px; font-weight: 600;
     cursor: pointer; width: 100%; }
  button:hover { background: var(--cds-semantic-color-background-brand-secondary); }
  .warning { color: var(--cds-semantic-color-text-feedback-error); font-size: 13px; margin-top: 8px; }
  .hint { font-size: 13px; color: var(--cds-semantic-color-text-secondary); margin-top: 4px; }
  .btn { display: inline-block; margin-top: 24px; background: var(--cds-semantic-color-interactive-primary-background); color: var(--cds-semantic-color-interactive-primary-text);
     border: none; padding: 12px 24px; border-radius: var(--cds-border-radius-xsm); font-size: 16px;
     font-weight: 600; text-decoration: none; margin-right: 12px; }
  .btn:hover { background: var(--cds-semantic-color-interactive-primary-background-hover); }
  .btn-outline { background: transparent; color: var(--cds-semantic-color-text-feedback-error); border: 1px solid var(--cds-semantic-color-stroke-divider); }
  .btn-outline:hover { background: var(--cds-semantic-color-background-subtle); }
</style>
</head>
<body>
<h1>Återkalla MCP-API-nyckel</h1>
<p class="lead">Återkallar din personliga MCP-API-nyckel så den inte längre kan användas för autentisering.</p>
<form method="post" id="revokeForm">
  <input type="hidden" name="csrf_token" value="{csrf_token}">
  <label for="api_key">Din MCP-API-nyckel</label>
  <input type="text" id="api_key" name="api_key" required
         placeholder="sk_coop_..." autocomplete="off">
  <p class="warning">När nyckeln är återkallad kan den inte användas igen. Du måste skapa ett nytt konto för att få en ny nyckel.</p>
  <button type="submit" id="submitBtn">Återkalla nyckel</button>
</form>
<a class="btn btn-outline" href="/">{arrow_left} Avbryt</a>
</body>
</html>
"""

_REVOKE_KEY_SUCCESS_HTML = """\
<!DOCTYPE html>
<html lang="sv">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Nyckel återkallad – Coop MCP</title>
<link rel="stylesheet" href="/theme.css">
<style>
  body { font-family: var(--cds-semantic-typography-body-font-family);
         max-width: 480px; margin: 48px auto; padding: 0 16px; line-height: 1.5; }
  h1 { color: var(--cds-semantic-color-background-brand-primary); }
  .btn { display: inline-block; margin-top: 24px; background: var(--cds-semantic-color-interactive-primary-background); color: var(--cds-semantic-color-interactive-primary-text);
     border: none; padding: 12px 24px; border-radius: var(--cds-border-radius-xsm); font-size: 16px;
     font-weight: 600; text-decoration: none; margin-right: 12px; }
  .btn:hover { background: var(--cds-semantic-color-interactive-primary-background-hover); }
  .hint { font-size: 13px; color: var(--cds-semantic-color-text-secondary); margin-top: 16px; }
</style>
</head>
<body>
<h1>API-nyckel återkallad {check_icon}</h1>
<p>Din MCP-API-nyckel har återkallats och kan inte längre användas för autentisering.</p>
<p class="hint">Skapa ett nytt konto på <a href="/register">/register</a> om du behöver en ny nyckel.</p>
<a class="btn" href="/">{arrow_left} Tillbaka</a>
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
<link rel="stylesheet" href="/theme.css">
<style>
  body { font-family: var(--cds-semantic-typography-body-font-family);
         max-width: 640px; margin: 48px auto; padding: 0 16px; line-height: 1.6; }
  h1 { color: var(--cds-semantic-color-background-brand-primary); }
  .btn { display: inline-block; margin-top: 24px; background: var(--cds-semantic-color-interactive-primary-background); color: var(--cds-semantic-color-interactive-primary-text);
     border: none; padding: 12px 24px; border-radius: var(--cds-border-radius-xsm); font-size: 16px;
     font-weight: 600; text-decoration: none; margin-right: 12px; }
  .btn:hover { background: var(--cds-semantic-color-interactive-primary-background-hover); }
  .hint { font-size: 13px; color: var(--cds-semantic-color-text-secondary); margin-top: 16px; }
  .auth-box { background: var(--cds-semantic-color-background-subtle); border: 1px solid var(--cds-semantic-color-stroke-divider);
     padding: 16px; border-radius: var(--cds-border-radius-xsm); margin-top: 24px; }
  .auth-box h2 { margin-top: 0; font-size: 16px; color: var(--cds-semantic-color-text-primary); }
  .auth-box ul { margin: 8px 0 0; padding-left: 20px; font-size: 13px; }
  .auth-box li { margin-bottom: 6px; }
</style>
</head>
<body>
<h1>Coop MCP Server</h1>
<p>Välkommen. Skapa ett konto för att få din personliga MCP-API-nyckel, anslut sedan
din AI-klient till <code>/mcp</code>.</p>
<a class="btn" href="/register">Skapa konto</a>
<a class="btn" href="/update-cookie">Uppdatera cookie</a>
<a class="btn" href="/revoke-key">Återkalla API-nyckel</a>
<div class="auth-box">
  <h2>Autentisering</h2>
  <ul>
    <li><strong>MCP-API-Key-header:</strong> Skicka <code>MCP-API-Key: sk_coop_...</code> som header på varje MCP-anrop.</li>
    <li><strong>OAuth 2.0 Bearer:</strong> Använd <code>Authorization: Bearer sk_coop_...</code> — samma nyckel fungerar både som header och som Bearer-token.</li>
    <li><strong>OAuth auktoriseringsserver:</strong> Registrera en klient på <code>/oauth/register</code> och kör auktoriseringskod-flödet på <code>/oauth/authorize</code>.</li>
  </ul>
  <p class="hint">Din Coop-cookie lagras krypterad och används endast för dina anrop. Alla MCP-anrop kräver giltig autentisering.</p>
</div>
</body>
</html>
"""


def _render_template(tpl: str) -> str:
    """Substitute icon placeholders ({check_icon}, {arrow_left}) in an HTML template."""
    return tpl.replace("{check_icon}", _icon("Check")).replace("{arrow_left}", _icon("ArrowLeft"))


def _render_register(csrf_token: str) -> str:
    return _render_template(_REGISTER_HTML).replace("{csrf_token}", csrf_token)


def _render_update(csrf_token: str) -> str:
    return _render_template(_UPDATE_HTML).replace("{csrf_token}", csrf_token)


def _render_revoke_key(csrf_token: str) -> str:
    return _render_template(_REVOKE_KEY_HTML).replace("{csrf_token}", csrf_token)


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
    resp = HTMLResponse(_render_template(_SUCCESS_HTML).replace("{username}", safe_username).replace("{api_key}", safe_api_key))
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

    resp = HTMLResponse(_render_template(_COOKIE_UPDATE_SUCCESS_HTML))
    return _secure_headers(resp)


async def revoke_key_page(request: Request) -> Response:
    """GET /revoke-key — show the API key revocation form."""
    token = _get_csrf_token(request)
    resp = HTMLResponse(_render_revoke_key(token))
    _set_csrf_cookie(request, resp, token)
    return _secure_headers(resp)


async def revoke_key_submit(request: Request) -> Response:
    """POST /revoke-key — revoke the user's API key."""
    client_ip = request.client.host if request.client else "unknown"
    if not _check_rate_limit(client_ip):
        return _secure_headers(JSONResponse(status_code=429, content={"error": "För många förfrågningar — försök igen senare"}))

    form = await request.form()
    csrf_form = str(form.get("csrf_token", ""))
    if not _validate_csrf(request, csrf_form):
        return _secure_headers(JSONResponse(status_code=403, content={"error": "Ogiltig CSRF-token"}))

    api_key = str(form.get("api_key", "")).strip()
    if not api_key:
        return _secure_headers(JSONResponse(status_code=400, content={"error": "API-nyckel krävs"}))

    user = find_user_by_api_key(api_key)
    if user is None:
        return _secure_headers(JSONResponse(status_code=401, content={"error": "Ogiltig API-nyckel"}))

    if not revoke_user_api_key(user["id"]):
        return _secure_headers(JSONResponse(status_code=400, content={"error": "Nyckeln är redan återkallad"}))

    resp = HTMLResponse(_render_template(_REVOKE_KEY_SUCCESS_HTML))
    return _secure_headers(resp)


async def landing_page(request: Request) -> Response:
    resp = HTMLResponse(_render_template(_LANDING_HTML))
    return _secure_headers(resp)


# ---------------------------------------------------------------------------
# Hidden admin page (easter egg)
# ---------------------------------------------------------------------------

_ADMIN_HTML = """\
<!DOCTYPE html>
<html lang="sv">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Coop MCP – Admin</title>
<link rel="stylesheet" href="/theme.css">
<style>
  body { font-family: var(--cds-semantic-typography-body-font-family);
         max-width: 700px; margin: 48px auto; padding: 0 16px; line-height: 1.5; }
  h1 { color: var(--cds-semantic-color-background-brand-primary); margin-bottom: 8px; }
  .lead { color: var(--cds-semantic-color-text-secondary); margin-bottom: 24px; }
  .hidden { display: none !important; }
  @keyframes pulse { 0% { box-shadow: 0 0 0 0 rgba(230,81,0,0.7); } 70% { box-shadow: 0 0 0 12px rgba(230,81,0,0); } 100% { box-shadow: 0 0 0 0 rgba(230,81,0,0); } }
  .click-spot { position: fixed; top: 0; right: 0; width: 80px; height: 80px;
                cursor: pointer; z-index: 9999;
                background: #ff9800;
                border: 4px solid #e65100;
                border-radius: 0 0 0 10px;
                opacity: 1;
                animation: pulse 2s infinite;
                box-shadow: 0 4px 12px rgba(0,0,0,0.3); }
  .click-spot:hover { background: #fb8c00; opacity: 1; animation-play-state: paused; }
  .click-spot::after { content: "🔧"; position: absolute; top: 50%; left: 50%;
                       transform: translate(-50%, -50%); font-size: 32px;
                       pointer-events: none; }
  .click-count { position: fixed; top: 10px; right: 10px; font-size: 11px;
                 color: #e65100; z-index: 9998;
                 background: rgba(255,152,0,0.15); padding: 4px 8px;
                 border-radius: 4px; border: 1px solid #ff9800; }
  .modal { position: fixed; inset: 0; background: rgba(0,0,0,0.5);
           display: flex; align-items: center; justify-content: center;
           z-index: 10000; }
  .modal-content { background: var(--cds-semantic-color-background-elevated);
                   padding: 32px; border-radius: var(--cds-border-radius-xsm);
                   min-width: 320px; }
  .modal-content h2 { margin-top: 0; }
  .form-group { margin-bottom: 16px; }
  label { display: block; margin-bottom: 6px; font-weight: 600; font-size: 14px; }
  input[type="text"] { width: 100%; padding: 10px 12px; border: 1px solid var(--cds-semantic-color-interactive-control-stroke);
     border-radius: var(--cds-border-radius-xsm); font-size: 14px; box-sizing: border-box; }
  button { margin-top: 16px; background: var(--cds-semantic-color-interactive-primary-background);
     color: var(--cds-semantic-color-interactive-primary-text); border: none;
     padding: 10px 20px; border-radius: var(--cds-border-radius-xsm); font-size: 14px;
     font-weight: 600; cursor: pointer; }
  button:hover { background: var(--cds-semantic-color-background-brand-secondary); }
  button.secondary { background: var(--cds-semantic-color-background-subtle);
     color: var(--cds-semantic-color-text-primary); margin-left: 8px; }
  button.secondary:hover { background: var(--cds-semantic-color-stroke-divider); }
  button.danger { background: var(--cds-semantic-color-text-feedback-error); }
  button.danger:hover { opacity: 0.9; }
  button:disabled { opacity: 0.5; cursor: not-allowed; }
  table { width: 100%; border-collapse: collapse; margin-top: 20px; }
  th, td { text-align: left; padding: 10px; border-bottom: 1px solid var(--cds-semantic-color-stroke-divider); }
  th { font-size: 12px; text-transform: uppercase; color: var(--cds-semantic-color-text-secondary); }
  tr:last-child td { border-bottom: none; }
  .actions { display: flex; gap: 6px; }
  .actions button { font-size: 12px; padding: 6px 12px; }
  .key-box { background: var(--cds-semantic-color-background-subtle); border: 1px solid var(--cds-semantic-color-stroke-divider);
     padding: 12px; border-radius: var(--cds-border-radius-xsm); margin-top: 8px; word-break: break-all; }
  .key-box pre { margin: 4px 0 0; font-family: ui-monospace, SFMono-Regular, monospace;
     font-size: 12px; background: var(--cds-semantic-color-background-elevated); padding: 8px;
     border-radius: var(--cds-border-radius-xsm); border: 1px dashed var(--cds-semantic-color-stroke-strong);
     overflow-wrap: break-word; }
  .warning { color: var(--cds-semantic-color-text-feedback-error); font-size: 13px; margin-top: 8px; }
  .success { color: var(--cds-semantic-color-text-feedback-success); font-size: 13px; margin-top: 8px; }
  .empty { color: var(--cds-semantic-color-text-secondary); font-style: italic; }
  .btn { display: inline-block; margin-top: 24px; background: var(--cds-semantic-color-interactive-primary-background);
     color: var(--cds-semantic-color-interactive-primary-text); border: none;
     padding: 12px 24px; border-radius: var(--cds-border-radius-xsm); font-size: 16px;
     font-weight: 600; text-decoration: none; margin-right: 12px; }
  .btn:hover { background: var(--cds-semantic-color-interactive-primary-background-hover); }
</style>
</head>
<body>
<h1>Coop MCP – Admin</h1>
<p class="lead">Hantera användarkonton. Denna sida är dold tills koden från dockerloggen anges.</p>

<div class="click-spot" id="clickSpot" title="Klicka 5 gånger för att låsa upp admin-läget"></div>
<div class="click-count" id="clickCount">Klick: 0 / 5</div>

<!-- Code entry modal -->
<div class="modal hidden" id="codeModal">
  <div class="modal-content">
    <h2>Ange admin-kod</h2>
    <p>Koden finns i dockerloggen (sök efter "generated hidden admin code").</p>
    <div class="form-group">
      <label for="adminCode">Admin-kod</label>
      <input type="text" id="adminCode" placeholder="t.ex. abc123def456">
    </div>
    <div class="actions">
      <button id="unlockBtn">Lås upp</button>
      <button class="secondary" id="cancelBtn">Avbryt</button>
    </div>
    <div id="codeError" class="warning hidden">Felaktig kod, försök igen.</div>
  </div>
</div>

<!-- Admin panel -->
<div class="hidden" id="adminPanel">
  <div class="actions" style="margin-bottom: 16px;">
    <button class="secondary" id="refreshBtn">Uppdatera</button>
    <a class="btn" href="/">Tillbaka till startsidan</a>
  </div>
  <table id="usersTable">
    <thead>
      <tr><th>Användarnamn</th><th>Skapad</th><th>Status</th><th>Åtgärder</th></tr>
    </thead>
    <tbody></tbody>
  </table>
  <p id="noUsers" class="empty hidden">Inga användare hittades.</p>
</div>

<a class="btn" href="/">{arrow_left} Tillbaka</a>

<script>
(function() {
  var clickCount = 0;
  var clickSpot = document.getElementById('clickSpot');
  var clickCountEl = document.getElementById('clickCount');
  var codeModal = document.getElementById('codeModal');
  var adminPanel = document.getElementById('adminPanel');
  var adminCode = null;

  clickSpot.addEventListener('click', function(e) {
    e.preventDefault();
    clickCount++;
    clickCountEl.textContent = 'Klick: ' + clickCount + ' / 5';
    if (clickCount >= 5) {
      clickSpot.style.display = 'none';
      clickCountEl.style.display = 'none';
      codeModal.classList.remove('hidden');
    }
  });

  document.getElementById('cancelBtn').addEventListener('click', function() {
    codeModal.classList.add('hidden');
    clickSpot.style.display = '';
    clickCountEl.style.display = '';
    clickCount = 0;
    clickCountEl.textContent = 'Klick: 0 / 5';
  });

  document.getElementById('unlockBtn').addEventListener('click', async function() {
    var code = document.getElementById('adminCode').value.trim();
    if (!code) return;
    var btn = document.getElementById('unlockBtn');
    btn.disabled = true;
    btn.textContent = 'Verifierar...';
    try {
      var resp = await fetch('/admin/verify', {
        method: 'POST',
        headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({code: code})
      });
      if (resp.ok) {
        adminCode = code;
        codeModal.classList.add('hidden');
        adminPanel.classList.remove('hidden');
        loadUsers();
      } else {
        document.getElementById('codeError').classList.remove('hidden');
      }
    } catch (err) {
      document.getElementById('codeError').classList.remove('hidden');
    } finally {
      btn.disabled = false;
      btn.textContent = 'Lås upp';
    }
  });

  document.getElementById('refreshBtn').addEventListener('click', loadUsers);

  async function loadUsers() {
    var tbody = document.querySelector('#usersTable tbody');
    tbody.innerHTML = '';
    document.getElementById('noUsers').classList.add('hidden');
    try {
      var resp = await fetch('/admin/api/users', {
        headers: {'X-Admin-Code': adminCode}
      });
      if (!resp.ok) throw new Error('Kunde inte hämta användare');
      var users = await resp.json();
      if (!users || users.length === 0) {
        document.getElementById('noUsers').classList.remove('hidden');
        return;
      }
      users.forEach(function(user) {
        var tr = document.createElement('tr');
        var revoked = user.revoked_at ? 'Återkallad' : 'Aktiv';
        var revokedClass = user.revoked_at ? ' style="color:var(--cds-semantic-color-text-feedback-error)"' : '';
        tr.innerHTML =
          '<td>' + escapeHtml(user.username) + '</td>' +
          '<td>' + escapeHtml(user.created_at) + '</td>' +
          '<td' + revokedClass + '>' + revoked + '</td>' +
          '<td><div class="actions">' +
          '<button class="danger" onclick="revokeKey(\'' + escapeHtml(user.id) + '\')">Återkalla nyckel</button> ' +
          '<button onclick="createKey(\'' + escapeHtml(user.id) + '\')">Ny nyckel</button> ' +
          '<button class="danger" onclick="removeUser(\'' + escapeHtml(user.id) + '\', \'' + escapeHtml(user.username) + '\')">Ta bort användare</button>' +
          '</div></td>';
        tbody.appendChild(tr);
      });
    } catch (err) {
      tbody.innerHTML = '<tr><td colspan="4" class="warning">Fel: ' + escapeHtml(err.message) + '</td></tr>';
    }
  }

  async function revokeKey(userId) {
    if (!confirm('Återkalla API-nyckeln för denna användare?')) return;
    try {
      var resp = await fetch('/admin/api/revoke-key/' + encodeURIComponent(userId), {
        method: 'POST',
        headers: {'X-Admin-Code': adminCode}
      });
      if (resp.ok) {
        showMessage('Nyckel återkallad.', 'success');
        loadUsers();
      } else {
        showMessage('Kunde inte återkalla nyckeln.', 'warning');
      }
    } catch (err) {
      showMessage('Fel: ' + escapeHtml(err.message), 'warning');
    }
  }

  async function createKey(userId) {
    if (!confirm('Skapa en ny API-nyckel för denna användare? Den gamla ogiltigförklaras.')) return;
    try {
      var resp = await fetch('/admin/api/create-key/' + encodeURIComponent(userId), {
        method: 'POST',
        headers: {'X-Admin-Code': adminCode}
      });
      if (resp.ok) {
        var data = await resp.json();
        showMessage('Ny nyckel skapad: ' + data.api_key, 'success');
        loadUsers();
      } else {
        showMessage('Kunde inte skapa ny nyckel.', 'warning');
      }
    } catch (err) {
      showMessage('Fel: ' + escapeHtml(err.message), 'warning');
    }
  }

  async function removeUser(userId, userName) {
    if (!confirm('Ta bort användare "' + userName + '" permanent? Detta kan inte ångras.')) return;
    try {
      var resp = await fetch('/admin/api/remove-user/' + encodeURIComponent(userId), {
        method: 'POST',
        headers: {'X-Admin-Code': adminCode}
      });
      if (resp.ok) {
        showMessage('Användare borttagen.', 'success');
        loadUsers();
      } else {
        showMessage('Kunde inte ta bort användare.', 'warning');
      }
    } catch (err) {
      showMessage('Fel: ' + escapeHtml(err.message), 'warning');
    }
  }

  function showMessage(msg, type) {
    var existing = document.getElementById('adminMsg');
    if (existing) existing.remove();
    var div = document.createElement('div');
    div.id = 'adminMsg';
    div.className = type === 'success' ? 'success' : 'warning';
    div.textContent = msg;
    var panel = document.getElementById('adminPanel');
    panel.insertBefore(div, panel.firstChild);
    setTimeout(function() { div.remove(); }, 5000);
  }

  function escapeHtml(text) {
    var div = document.createElement('div');
    div.textContent = text;
    return div.innerHTML;
  }
})();
</script>
</body>
</html>
"""


async def admin_page(request: Request) -> Response:
    """GET /admin — hidden admin page (easter egg).

    The page is self-contained: click the top-right corner 5 times to reveal
    a code entry modal. The admin code is logged to stdout at startup
    (look for "generated hidden admin code" in docker logs). After entering
    the correct code, the admin panel shows all users with options to revoke
    keys, create new keys, or remove users.
    """
    resp = HTMLResponse(_render_template(_ADMIN_HTML).replace("{arrow_left}", _icon("ArrowLeft")))
    return _secure_headers(resp)
