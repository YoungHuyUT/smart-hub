"""Authentication flows (Welcome / Sign Up / Sign In / Sign Out) owned by M2."""

from __future__ import annotations

import hashlib
import hmac
import inspect
import secrets
from typing import Any

from shared.constants import (
    ROLE_OPERATOR,
    ROLE_STUDENT,
)
from shared.state import atomic, get_state

AUTH_USER_KEY = "auth_current_user"
AUTH_VIEW_KEY = "auth_screen_view"  # "welcome" | "signin" | "signup"

VALID_ROLES = [ROLE_STUDENT]
MIN_PASSWORD_LENGTH = 8
PASSWORD_HASH_ITERATIONS = 310_000


def _hash_password(raw: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", raw.encode("utf-8"), salt, PASSWORD_HASH_ITERATIONS)
    return f"pbkdf2_sha256${PASSWORD_HASH_ITERATIONS}${salt.hex()}${digest.hex()}"


def _verify_password(stored: str, raw: str) -> bool:
    try:
        algorithm, iterations, salt_hex, digest_hex = stored.split("$")
        if algorithm != "pbkdf2_sha256":
            return False
        rounds = int(iterations)
        if not 1 <= rounds <= PASSWORD_HASH_ITERATIONS * 10:
            return False
        digest = hashlib.pbkdf2_hmac(
            "sha256", raw.encode("utf-8"), bytes.fromhex(salt_hex), rounds
        )
        return hmac.compare_digest(digest.hex(), digest_hex)
    except (ValueError, TypeError):
        if isinstance(stored, str) and stored.startswith("sha256$"):
            return hmac.compare_digest(stored, f"sha256${hashlib.sha256(raw.encode('utf-8')).hexdigest()}")
        return isinstance(stored, str) and hmac.compare_digest(stored, raw)


def _stretch_kw(st_mod: Any) -> dict[str, Any]:
    return (
        {"width": "stretch"}
        if "width" in inspect.signature(st_mod.button).parameters
        else {"use_container_width": True}
    )


_DEFAULT_USERS: list[dict[str, str]] = [
    {
        "user_id": "STU-001",
        "username": "student",
        "email": "student@vnu.edu.vn",
        "password": _hash_password("123"),
        "role": ROLE_STUDENT,
        "display_name": "Hồ Nguyễn Thùy Dung",
    },
    {
        "user_id": "OP-001",
        "username": "operator",
        "email": "operator@vnu.edu.vn",
        "password": _hash_password("123"),
        "role": ROLE_OPERATOR,
        "display_name": "Đạt (Operator)",
    },
]

_AUTH_CSS = """
<style>
/* ===== DESIGN TOKENS (Minimalism & Swiss Style) ===== */
:root {
  /* Colors - Brand Green as Primary */
  --color-primary: #8CE600;
  --color-primary-hover: #7ED100;
  --color-primary-soft: rgba(140, 230, 0, 0.12);
  --color-primary-strong: #365314;
  --color-on-primary: #0F172A;

  --color-surface: #FFFFFF;
  --color-surface-elevated: #FFFFFF;
  --color-background: #F8FAFC;
  --color-background-subtle: #F1F5F9;

  --color-foreground: #0F172A;
  --color-foreground-muted: #64748B;
  --color-foreground-subtle: #94A3B8;

  --color-border: #E2E8F0;
  --color-border-strong: #CBD5E1;

  --color-success: #16A34A;
  --color-success-soft: #DCFCE7;
  --color-warning: #F59E0B;
  --color-warning-soft: #FEF3C7;
  --color-error: #E11D48;
  --color-error-soft: #FFE4E6;

  /* Typography - Be Vietnam Pro for Vietnamese */
  --font-sans: 'Be Vietnam Pro', 'Noto Sans', -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif;
  --font-mono: 'JetBrains Mono', 'Fira Code', monospace;

  --text-xs: 0.65rem;    /* 10.4px */
  --text-sm: 0.75rem;    /* 12px */
  --text-base: 0.875rem; /* 14px */
  --text-lg: 1rem;       /* 16px */
  --text-xl: 1.125rem;   /* 18px */
  --text-2xl: 1.25rem;   /* 20px */
  --text-3xl: 1.5rem;    /* 24px */
  --text-4xl: 1.875rem;  /* 30px */

  --font-normal: 400;
  --font-medium: 500;
  --font-semibold: 600;
  --font-bold: 700;
  --font-extrabold: 800;
  --font-black: 900;

  --leading-tight: 1.2;
  --leading-snug: 1.375;
  --leading-normal: 1.5;
  --leading-relaxed: 1.625;

  /* Spacing - 8dp rhythm */
  --space-1: 0.25rem;  /* 4px */
  --space-2: 0.5rem;   /* 8px */
  --space-3: 0.75rem;  /* 12px */
  --space-4: 1rem;     /* 16px */
  --space-5: 1.25rem;  /* 20px */
  --space-6: 1.5rem;   /* 24px */
  --space-8: 2rem;     /* 32px */
  --space-10: 2.5rem;  /* 40px */
  --space-12: 3rem;    /* 48px */

  /* Border Radius */
  --radius-sm: 6px;
  --radius-md: 10px;
  --radius-lg: 14px;
  --radius-xl: 18px;
  --radius-2xl: 24px;
  --radius-pill: 999px;
  --radius-phone: 44px;

  /* Shadows */
  --shadow-sm: 0 1px 2px rgba(15, 23, 42, 0.04);
  --shadow-md: 0 4px 12px rgba(15, 23, 42, 0.06);
  --shadow-lg: 0 12px 28px rgba(15, 23, 42, 0.1);
  --shadow-xl: 0 20px 40px rgba(15, 23, 42, 0.14);
  --shadow-inner: inset 0 1px 2px rgba(15, 23, 42, 0.03);

  /* Touch Targets - 44pt minimum (iOS) / 48dp (Android) */
  --touch-target-min: 44px;
  --touch-target-comfy: 48px;

  /* Transitions */
  --transition-fast: 120ms ease-out;
  --transition-base: 200ms ease-out;
  --transition-slow: 300ms ease-out;

  /* Safe Areas */
  --safe-top: env(safe-area-inset-top, 0);
  --safe-bottom: env(safe-area-inset-bottom, 0);
  --safe-left: env(safe-area-inset-left, 0);
  --safe-right: env(safe-area-inset-right, 0);

  /* Z-index Scale */
  --z-base: 1;
  --z-dropdown: 100;
  --z-sticky: 200;
  --z-modal: 500;
  --z-toast: 1000;
  --z-tooltip: 1100;
}

/* ===== PAGE BACKGROUND ===== */
[data-testid="stAppViewContainer"] {
    background-color: var(--color-background);
    background-image:
        radial-gradient(circle at 20% 20%, var(--color-primary-soft) 0%, transparent 50%),
        radial-gradient(circle at 80% 80%, rgba(15, 23, 42, 0.03) 0%, transparent 50%);
    font-family: var(--font-sans) !important;
}
[data-testid="stHeader"] { display: none !important; }
[data-testid="stSidebar"] { display: none; }

/* ===== SHARED PHONE FRAME ===== */
[data-testid="stAppViewContainer"] [data-testid="stMain"] .block-container,
[data-testid="stAppViewContainer"] [data-testid="stMainBlockContainer"] {
    max-width: 390px !important;
    width: calc(100% - 32px) !important;
    height: min(900px, calc(100dvh - 32px)) !important;
    min-height: min(900px, calc(100dvh - 32px)) !important;
    background-color: var(--color-surface) !important;
    margin: 16px auto !important;
    box-sizing: border-box !important;
    padding: 0 !important;
    overflow: hidden !important;
    border: 7px solid #20232E !important;
    box-shadow: 0 0 0 1px #3A3E4B, 0 16px 40px rgba(15, 23, 42, 0.16) !important;
    border-radius: 36px !important;
    position: relative;
    display: flex !important;
    flex-direction: column !important;
    font-family: var(--font-sans) !important;
}

/* ===== SUBTLE CAMERA ISLAND ===== */
[data-testid="stAppViewContainer"] [data-testid="stMain"] .block-container::before,
[data-testid="stAppViewContainer"] [data-testid="stMainBlockContainer"]::before {
    content: "";
    position: absolute;
    top: 7px;
    left: 50%;
    transform: translateX(-50%);
    width: 104px;
    height: 18px;
    background: #11141B;
    border-radius: 999px;
    z-index: 10;
}
[data-testid="stAppViewContainer"] [data-testid="stMain"] .block-container::after,
[data-testid="stAppViewContainer"] [data-testid="stMainBlockContainer"]::after {
    content: "";
    position: absolute;
    top: 13px;
    left: 50%;
    transform: translateX(-50%) translateX(-26px);
    width: 6px;
    height: 6px;
    background: #080A10;
    border-radius: 50%;
    z-index: 11;
    box-shadow: 46px 0 0 #080A10;
}

/* ===== CONTENT AREA ===== */
[data-testid="stAppViewContainer"] [data-testid="stMain"] .block-container > div:first-child {
    flex: 1 1 0% !important;
    overflow-y: auto !important;
    overflow-x: hidden !important;
    padding: 34px var(--space-4) var(--space-4) !important;
    min-height: 0 !important;
    width: 100% !important;
    box-sizing: border-box !important;
    -webkit-overflow-scrolling: touch;
    scrollbar-width: thin;
    scrollbar-color: var(--color-border) transparent;
}
[data-testid="stAppViewContainer"] [data-testid="stMain"] .block-container > div:first-child::-webkit-scrollbar {
    width: 4px;
}
[data-testid="stAppViewContainer"] [data-testid="stMain"] .block-container > div:first-child::-webkit-scrollbar-track {
    background: transparent;
}
[data-testid="stAppViewContainer"] [data-testid="stMain"] .block-container > div:first-child::-webkit-scrollbar-thumb {
    background: var(--color-border);
    border-radius: 2px;
}

@media (max-width: 480px) {
    [data-testid="stAppViewContainer"] [data-testid="stMain"] .block-container,
    [data-testid="stAppViewContainer"] [data-testid="stMainBlockContainer"] {
        width: 100% !important;
        height: 100dvh !important;
        min-height: 100dvh !important;
        margin: 0 !important;
        border: 0 !important;
        border-radius: 0 !important;
        box-shadow: none !important;
    }
    [data-testid="stAppViewContainer"] [data-testid="stMain"] .block-container::before,
    [data-testid="stAppViewContainer"] [data-testid="stMain"] .block-container::after,
    [data-testid="stAppViewContainer"] [data-testid="stMainBlockContainer"]::before,
    [data-testid="stAppViewContainer"] [data-testid="stMainBlockContainer"]::after {
        display: none;
    }
    [data-testid="stAppViewContainer"] [data-testid="stMain"] .block-container > div:first-child {
        padding-top: calc(var(--space-4) + var(--safe-top)) !important;
    }
}

/* Ensure the vertical block inside content area can scroll */
[data-testid="stMain"] .block-container > div:first-child > [data-testid="stVerticalBlock"] {
    min-height: 0 !important;
    width: 100% !important;
}

[data-testid="stMain"] .block-container * { box-sizing: border-box !important; }

/* Layout helpers - tighter spacing for mobile */
[data-testid="stMain"] [data-testid="stHorizontalBlock"] {
    gap: var(--space-2) !important;
    width: 100% !important;
    max-width: 100% !important;
}
[data-testid="stMain"] [data-testid="stColumn"] {
    min-width: 0 !important;
    padding: 0 !important;
}
[data-testid="stMain"] [data-testid="stElementContainer"],
[data-testid="stMain"] [data-testid="stButton"] {
    width: 100% !important;
    max-width: 100% !important;
}

/* Reduce default streamlit vertical gaps - 8dp rhythm */
[data-testid="stMain"] [data-testid="stVerticalBlock"] > [data-testid="stVerticalBlockBorderWrapper"] {
    gap: var(--space-2) !important;
}
[data-testid="stMain"] .stMarkdown { margin-bottom: var(--space-1) !important; }
[data-testid="stMain"] .stTextInput { margin-bottom: var(--space-2) !important; }
[data-testid="stMain"] .stSelectbox { margin-bottom: var(--space-2) !important; }
[data-testid="stMain"] .stCheckbox { margin-bottom: var(--space-1) !important; }
[data-testid="stMain"] .stRadio { margin-bottom: var(--space-2) !important; }

/* Typography - Apply design tokens */
[data-testid="stMain"] h1 {
    font-size: var(--text-3xl) !important;
    font-weight: var(--font-extrabold) !important;
    line-height: var(--leading-tight) !important;
    color: var(--color-foreground) !important;
    letter-spacing: -0.02em !important;
}
[data-testid="stMain"] h2 {
    font-size: var(--text-2xl) !important;
    font-weight: var(--font-bold) !important;
    line-height: var(--leading-snug) !important;
    color: var(--color-foreground) !important;
}
[data-testid="stMain"] h3 {
    font-size: var(--text-xl) !important;
    font-weight: var(--font-semibold) !important;
    line-height: var(--leading-snug) !important;
    color: var(--color-foreground) !important;
}
[data-testid="stMain"] p,
[data-testid="stMain"] label,
[data-testid="stMain"] span,
[data-testid="stMain"] div[data-testid="stMarkdownContainer"] p {
    font-size: var(--text-base) !important;
    line-height: var(--leading-normal) !important;
    color: var(--color-foreground) !important;
}
[data-testid="stMain"] .stCaption,
[data-testid="stMain"] [data-testid="stCaptionContainer"] {
    font-size: var(--text-sm) !important;
    color: var(--color-foreground-muted) !important;
    line-height: var(--leading-normal) !important;
}

/* ===== BUTTON STYLES ===== */
/* Primary - Brand Green */
button[data-testid="stBaseButton-primary"],
button[data-testid="stBaseButton-primaryFormSubmit"],
div[data-testid="stButton"] button[kind="primary"],
div[data-testid="stFormSubmitButton"] button[kind="primary"] {
    background-color: var(--color-primary) !important;
    color: var(--color-on-primary) !important;
    border: none !important;
    border-radius: var(--radius-pill) !important;
    font-weight: var(--font-extrabold) !important;
    font-size: var(--text-base) !important;
    min-height: var(--touch-target-comfy) !important; /* 48px */
    box-shadow: 0 4px 12px rgba(140, 230, 0, 0.24) !important;
    transition: background-color var(--transition-fast), box-shadow var(--transition-fast), transform var(--transition-fast) !important;
}
button[data-testid="stBaseButton-primary"]:hover,
button[data-testid="stBaseButton-primaryFormSubmit"]:hover,
div[data-testid="stButton"] button[kind="primary"]:hover,
div[data-testid="stFormSubmitButton"] button[kind="primary"]:hover {
    background-color: var(--color-primary-hover) !important;
    box-shadow: 0 6px 16px rgba(140, 230, 0, 0.32) !important;
}
button[data-testid="stBaseButton-primary"]:active,
div[data-testid="stButton"] button[kind="primary"]:active {
    transform: scale(0.98) !important;
    box-shadow: 0 2px 8px rgba(140, 230, 0, 0.2) !important;
}
button[data-testid="stBaseButton-primary"]:focus-visible,
div[data-testid="stButton"] button[kind="primary"]:focus-visible {
    outline: 2px solid var(--color-primary) !important;
    outline-offset: 2px !important;
}

/* Secondary - Outline */
button[data-testid="stBaseButton-secondary"],
button[data-testid="stBaseButton-secondaryFormSubmit"],
div[data-testid="stButton"] button[kind="secondary"],
div[data-testid="stFormSubmitButton"] button[kind="secondary"] {
    background-color: var(--color-surface) !important;
    color: var(--color-foreground) !important;
    border: 1px solid var(--color-border) !important;
    border-radius: var(--radius-pill) !important;
    font-weight: var(--font-semibold) !important;
    font-size: var(--text-sm) !important;
    min-height: var(--touch-target-min) !important; /* 44px */
    transition: background-color var(--transition-fast), border-color var(--transition-fast), color var(--transition-fast) !important;
}
button[data-testid="stBaseButton-secondary"]:hover,
div[data-testid="stButton"] button[kind="secondary"]:hover {
    border-color: var(--color-primary) !important;
    background-color: var(--color-primary-soft) !important;
    color: var(--color-primary-strong) !important;
}
button[data-testid="stBaseButton-secondary"]:active,
div[data-testid="stButton"] button[kind="secondary"]:active {
    background-color: var(--color-border) !important;
    transform: scale(0.98) !important;
}
button[data-testid="stBaseButton-secondary"]:focus-visible,
div[data-testid="stButton"] button[kind="secondary"]:focus-visible {
    outline: 2px solid var(--color-primary) !important;
    outline-offset: 2px !important;
}

/* Text Inputs */
div[data-testid="stTextInput"] input,
div[data-testid="stTextArea"] textarea,
div[data-testid="stSelectbox"] [data-baseweb="select"] > div {
    border-radius: var(--radius-md) !important;
    border: 1px solid var(--color-border) !important;
    background-color: var(--color-background) !important;
    color: var(--color-foreground) !important;
    font-size: var(--text-base) !important;
    font-family: var(--font-sans) !important;
    min-height: var(--touch-target-min) !important;
    padding: var(--space-2) var(--space-3) !important;
    transition: border-color var(--transition-fast), box-shadow var(--transition-fast) !important;
}
div[data-testid="stTextInput"] input:focus,
div[data-testid="stTextArea"] textarea:focus,
div[data-testid="stSelectbox"] [data-baseweb="select"] > div:focus-within {
    border-color: var(--color-primary) !important;
    box-shadow: 0 0 0 3px var(--color-primary-soft) !important;
    outline: none !important;
}
div[data-testid="stTextInput"] input::placeholder {
    color: var(--color-foreground-subtle) !important;
}

/* ===== WELCOME BANNER ===== */
.emob-welcome-banner {
    position: relative;
    height: 260px;
    border-radius: var(--radius-xl) !important;
    overflow: hidden;
    background:
        linear-gradient(180deg, rgba(15, 23, 42, 0.2) 0%, rgba(15, 23, 42, 0.55) 55%, rgba(15, 23, 42, 0.85) 100%),
        url("https://images.unsplash.com/photo-1519501025264-65ba15a82390?auto=format&fit=crop&w=900&q=80") center/cover no-repeat,
        linear-gradient(135deg, #064E3B 0%, #0F172A 100%);
    display: flex;
    flex-direction: column;
    justify-content: center;
    padding: var(--space-5) !important;
    margin-bottom: var(--space-4) !important;
    box-shadow: var(--shadow-lg) !important;
}
.emob-welcome-sub {
    color: #FFFFFF;
    font-size: var(--text-2xl) !important;
    font-weight: var(--font-extrabold) !important;
    line-height: var(--leading-tight) !important;
    text-shadow: 0 2px 10px rgba(0, 0, 0, 0.45);
    margin-bottom: var(--space-1) !important;
}
.emob-welcome-brand {
    color: var(--color-primary) !important;
    font-size: var(--text-3xl) !important;
    font-weight: var(--font-black) !important;
    line-height: var(--leading-tight) !important;
    text-shadow: 0 2px 12px rgba(0, 0, 0, 0.55);
}
.emob-welcome-prompt {
    text-align: center;
    color: var(--color-foreground-muted) !important;
    font-size: var(--text-base) !important;
    font-weight: var(--font-medium) !important;
    margin: var(--space-2) 0 var(--space-4) 0 !important;
}
.emob-page-heading {
    font-size: var(--text-2xl) !important;
    font-weight: var(--font-extrabold) !important;
    color: var(--color-foreground) !important;
    margin: var(--space-2) 0 var(--space-4) 0 !important;
    letter-spacing: -0.02em !important;
    line-height: var(--leading-tight) !important;
}
.emob-demo-caption {
    text-align: center;
    font-size: var(--text-sm) !important;
    font-weight: var(--font-semibold) !important;
    color: var(--color-foreground-subtle) !important;
    margin: var(--space-4) 0 var(--space-2) 0 !important;
    text-transform: uppercase;
    letter-spacing: 0.04em !important;
}

/* ===== CARD COMPONENTS ===== */
.emob-card {
    background: var(--color-surface);
    border: 1px solid var(--color-border);
    border-radius: var(--radius-lg);
    padding: var(--space-4);
    box-shadow: var(--shadow-sm);
    transition: box-shadow var(--transition-base), border-color var(--transition-base);
}
.emob-card:hover {
    box-shadow: var(--shadow-md);
    border-color: var(--color-border-strong);
}

/* ===== BADGE / STATUS COMPONENTS ===== */
.emob-badge {
    display: inline-flex;
    align-items: center;
    padding: var(--space-1) var(--space-2);
    border-radius: var(--radius-pill);
    font-size: var(--text-xs);
    font-weight: var(--font-bold);
    line-height: var(--leading-tight);
    white-space: nowrap;
}
.emob-badge-success { background: var(--color-success-soft); color: var(--color-success); }
.emob-badge-warning { background: var(--color-warning-soft); color: var(--color-warning); }
.emob-badge-error { background: var(--color-error-soft); color: var(--color-error); }
.emob-badge-neutral { background: var(--color-background-subtle); color: var(--color-foreground-muted); }
.emob-badge-primary { background: var(--color-primary-soft); color: var(--color-primary-strong); }

/* ===== FOCUS VISIBLE GLOBAL ===== */
*:focus-visible {
    outline: 2px solid var(--color-primary) !important;
    outline-offset: 2px !important;
}

/* ===== REDUCED MOTION ===== */
@media (prefers-reduced-motion: reduce) {
    *,
    *::before,
    *::after {
        animation-duration: 0.01ms !important;
        animation-iteration-count: 1 !important;
        transition-duration: 0.01ms !important;
        scroll-behavior: auto !important;
    }
}

/* ===== HIGH CONTRAST MODE ===== */
@media (prefers-contrast: high) {
    :root {
        --color-border: #000;
        --color-foreground-muted: #333;
    }
}
</style>
"""


@atomic
def _ensure_users(state: dict[str, Any]) -> list[dict[str, str]]:
    if "users" not in state:
        state["users"] = [dict(u) for u in _DEFAULT_USERS]
    # Remove the retired demo identity from persisted SQLite state as well as new seeds.
    state["users"] = [
        user for user in state["users"]
        if user.get("role") != "Private EV Student"
        and user.get("username", "").lower() != "pstudent"
        and not user.get("user_id", "").startswith("PSTU-")
    ]
    return state["users"]


def _generate_user_id(users: list[dict[str, str]], role: str) -> str:
    prefix = {
        ROLE_STUDENT: "STU",
        ROLE_OPERATOR: "OP",
    }.get(role, "STU")
    count = sum(1 for u in users if u["user_id"].startswith(f"{prefix}-")) + 1
    return f"{prefix}-{count:03d}"


@atomic
def sign_in(state: dict[str, Any], username: str, password: str) -> tuple[bool, str, dict[str, str] | None]:
    identifier = (username or "").strip().lower()
    password = (password or "").strip()
    if not identifier or not password:
        return False, "Vui lòng nhập đầy đủ Email và mật khẩu.", None

    users = _ensure_users(state)
    user = next(
        (
            u
            for u in users
            if u["username"].lower() == identifier or u.get("email", "").lower() == identifier
        ),
        None,
    )
    if user is None or not _verify_password(user.get("password", ""), password):
        return False, "Sai email hoặc mật khẩu.", None
    if not user["password"].startswith("pbkdf2_sha256$"):
        user["password"] = _hash_password(password)

    session_user = {
        "user_id": user["user_id"],
        "username": user["username"],
        "email": user.get("email", f"{user['username']}@vnu.edu.vn"),
        "role": user["role"],
        "display_name": user["display_name"],
    }
    return True, f"Đăng nhập thành công ({user['display_name']}).", session_user


@atomic
def sign_up(
    state: dict[str, Any],
    username: str,
    password: str,
    confirm_password: str,
    display_name: str,
    role: str = ROLE_STUDENT,
    dob: str = "",
    accepted_terms: bool = True,
) -> tuple[bool, str, dict[str, str] | None]:
    identifier = (username or "").strip().lower()
    password = (password or "").strip()
    confirm_password = (confirm_password or "").strip()
    display_name = (display_name or "").strip()

    if not identifier or not password or not display_name:
        return False, "Vui lòng điền đầy đủ Họ và tên, Email và Mật khẩu.", None
    if len(password) < MIN_PASSWORD_LENGTH:
        return False, f"Mật khẩu phải có ít nhất {MIN_PASSWORD_LENGTH} ký tự.", None
    if password != confirm_password:
        return False, "Mật khẩu xác nhận không khớp.", None
    if role not in VALID_ROLES:
        return False, "Vai trò đăng ký không hợp lệ (chỉ hỗ trợ tài khoản sinh viên).", None
    if not accepted_terms:
        return False, "Vui lòng đồng ý với các Điều khoản & Quy định.", None

    users = _ensure_users(state)
    if any(
        u["username"].lower() == identifier or u.get("email", "").lower() == identifier
        for u in users
    ):
        return False, "Email này đã được đăng ký. Vui lòng dùng email khác.", None

    new_user = {
        "user_id": _generate_user_id(users, role),
        "username": identifier,
        "email": identifier if "@" in identifier else f"{identifier}@vnu.edu.vn",
        "dob": (dob or "").strip(),
        "password": _hash_password(password),
        "role": role,
        "display_name": display_name,
    }
    users.append(new_user)
    session_user = {
        "user_id": new_user["user_id"],
        "username": new_user["username"],
        "email": new_user["email"],
        "role": new_user["role"],
        "display_name": new_user["display_name"],
    }
    return True, f"Đăng ký thành công! Mã tài khoản: {new_user['user_id']}.", session_user


def sign_out() -> None:
    import streamlit as st

    st.session_state.pop(AUTH_USER_KEY, None)
    st.session_state[AUTH_VIEW_KEY] = "signin"


def _render_quick_demo_bar(app_state: dict[str, Any]) -> None:
    import streamlit as st

    kw = _stretch_kw(st)
    st.markdown('<div class="emob-demo-caption">⚡ Demo nhanh 1 chạm (Pass: 123)</div>', unsafe_allow_html=True)
    c1, c2 = st.columns(2)
    if c1.button("🎓 Sinh viên (Demo)", key="quick_demo_stu", **kw):
        _, _, user = sign_in(app_state, "student", "123")
        st.session_state[AUTH_USER_KEY] = user
        st.rerun()
    if c2.button("🛠️ Operator (Demo)", key="quick_demo_op", **kw):
        _, _, user = sign_in(app_state, "operator", "123")
        st.session_state[AUTH_USER_KEY] = user
        st.rerun()


def render_auth(
    state: dict[str, Any] | None = None, render_sidebar: bool = True
) -> dict[str, str] | None:
    """Render Welcome / Sign In / Sign Up / Sign Out UI."""
    import streamlit as st

    kw = _stretch_kw(st)
    app_state = state if state is not None else get_state()
    _ensure_users(app_state)

    current_user: dict[str, str] | None = st.session_state.get(AUTH_USER_KEY)
    if current_user is not None:
        stored_user = next(
            (user for user in app_state["users"] if user.get("user_id") == current_user.get("user_id")),
            None,
        )
        if stored_user is not None:
            current_user = {**current_user, "display_name": stored_user["display_name"]}
            st.session_state[AUTH_USER_KEY] = current_user
        else:
            # Invalidate any open session belonging to a removed legacy demo user.
            st.session_state.pop(AUTH_USER_KEY, None)
            current_user = None
        if current_user is not None:
            if render_sidebar and current_user.get("role") == ROLE_OPERATOR:
                with st.sidebar:
                    st.markdown("### Tài khoản")
                    st.info(
                        f"**{current_user['display_name']}**\n\n"
                        f"ID: `{current_user['user_id']}` · Role: `{current_user['role']}`"
                    )
                    if st.button("Sign Out", key="auth_sign_out_btn", **kw):
                        sign_out()
                        st.rerun()
            return current_user

    st.markdown(_AUTH_CSS, unsafe_allow_html=True)
    st.session_state.setdefault(AUTH_VIEW_KEY, "signin")
    view = st.session_state[AUTH_VIEW_KEY]

    # =========================================================================
    # MÀN HÌNH 1: WELCOME TO SMART E-MOBILITY HUB
    # =========================================================================
    if view == "welcome":
        st.markdown(
            """
            <div class="emob-welcome-banner">
                <div class="emob-welcome-sub">Welcome to</div>
                <div class="emob-welcome-brand">Smart E-mobility Hub</div>
            </div>
            <div class="emob-welcome-prompt">Đăng nhập hoặc đăng ký để tiếp tục</div>
            """,
            unsafe_allow_html=True,
        )
        if st.button("Tạo tài khoản mới", type="primary", key="welcome_goto_signup", **kw):
            st.session_state[AUTH_VIEW_KEY] = "signup"
            st.rerun()

        if st.button("Đã có tài khoản", type="secondary", key="welcome_goto_signin", **kw):
            st.session_state[AUTH_VIEW_KEY] = "signin"
            st.rerun()

        _render_quick_demo_bar(app_state)

    # =========================================================================
    # MÀN HÌNH 2: TẠO TÀI KHOẢN MỚI (ĐÚNG 5 TRƯỜNG NHƯ THIẾT KẾ)
    # =========================================================================
    elif view == "signup":
        back_col, _ = st.columns([1, 5])
        if back_col.button("‹", key="signup_back_btn", **kw):
            st.session_state[AUTH_VIEW_KEY] = "welcome"
            st.rerun()

        st.markdown('<div class="emob-page-heading">Tạo tài khoản mới</div>', unsafe_allow_html=True)

        new_display_name = st.text_input("Họ và tên", placeholder="Nguyễn Văn A", key="su_name")
        new_dob = st.text_input("Ngày sinh", placeholder="DD/MM/YYYY", key="su_dob")
        new_email = st.text_input("Email", placeholder="yourname@email.com", key="su_email")
        new_password = st.text_input("Mật khẩu", type="password", placeholder="Tối thiểu 8 ký tự", key="su_pass")
        confirm_password = st.text_input(
            "Xác nhận mật khẩu", type="password", placeholder="Nhập lại mật khẩu", key="su_confirm"
        )
        agreed = st.checkbox("Tôi đồng ý với các **Điều khoản & Quy định**", value=False, key="su_terms")

        if st.button("Tạo tài khoản", type="primary", key="su_submit_btn", **kw):
            ok, msg, user = sign_up(
                app_state,
                username=new_email,
                password=new_password,
                confirm_password=confirm_password,
                display_name=new_display_name,
                role=ROLE_STUDENT,
                dob=new_dob,
                accepted_terms=agreed,
            )
            if ok and user is not None:
                st.session_state[AUTH_USER_KEY] = user
                st.rerun()
            else:
                st.error(msg)

        f1, f2 = st.columns([1.4, 1])
        f1.markdown(
            '<div style="text-align:right;padding-top:4px;color:#64748B;font-size:0.82rem;">Đã có tài khoản?</div>',
            unsafe_allow_html=True,
        )
        if f2.button("Đăng nhập", type="secondary", key="su_switch_signin"):
            st.session_state[AUTH_VIEW_KEY] = "signin"
            st.rerun()

    # =========================================================================
    # MÀN HÌNH 3: ĐĂNG NHẬP
    # =========================================================================
    else:
        back_col, _ = st.columns([1, 5])
        if back_col.button("‹", key="signin_back_btn", **kw):
            st.session_state[AUTH_VIEW_KEY] = "welcome"
            st.rerun()

        st.markdown('<div class="emob-page-heading">Đăng nhập</div>', unsafe_allow_html=True)

        username = st.text_input(
            "Tài khoản",
            placeholder="Tên đăng nhập hoặc email",
            key="si_user",
        )
        password = st.text_input(
            "Mật khẩu",
            type="password",
            placeholder="Nhập mật khẩu của bạn",
            key="si_pass",
        )

        r1, r2 = st.columns([1.3, 1])
        r1.checkbox("Ghi nhớ đăng nhập", value=True, key="si_remember")
        if st.button("Đăng nhập", type="primary", key="si_submit_btn", **kw):
            ok, msg, user = sign_in(app_state, username, password)
            if ok and user is not None:
                st.session_state[AUTH_USER_KEY] = user
                st.rerun()
            else:
                st.error(msg)

        f1, f2 = st.columns([1.4, 1])
        f1.markdown(
            '<div style="text-align:right;padding-top:4px;color:#64748B;font-size:0.82rem;">Chưa có tài khoản?</div>',
            unsafe_allow_html=True,
        )
        if f2.button("Đăng ký", type="secondary", key="si_switch_signup"):
            st.session_state[AUTH_VIEW_KEY] = "signup"
            st.rerun()

        _render_quick_demo_bar(app_state)

    return None


def render_demo_role_selector() -> dict[str, str]:
    """Backward-compatible entry point for app.py."""
    import streamlit as st

    user = render_auth(get_state())
    if user is None:
        st.stop()
    return user