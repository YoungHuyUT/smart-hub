"""Entry point for the Smart E-Mobility Hub MVP (Unified Student Mobile UI + Operator Console UI)."""

from __future__ import annotations

from html import escape
import inspect
from urllib.parse import quote
import streamlit as st

from shared.auth import render_auth, sign_out
from shared.constants import ROLE_OPERATOR
from shared.state import ensure_demo_parking_capacity, get_state
from modules.sub01.ui import render as render_sub01
from modules.sub02.ui import render as render_sub02
from modules.sub03.service import expire_unused_parking_reservations
from modules.sub03.ui import render as render_sub03
from modules.sub04.service import expire_unused_schedules
from modules.sub04.ui import render as render_sub04
from modules.sub05.ui import render as render_sub05, start_sensor_refresh_scheduler
from modules.sub06.ui import clear_simulation_view, render as render_sub06

st.set_page_config(
    page_title="Smart E-Mobility Hub",
    page_icon="🔋",
    layout="wide",
)

_FULL = (
    {"width": "stretch"}
    if "width" in inspect.signature(st.button).parameters
    else {"use_container_width": True}
)


# ===========================================================================
# STUDENT MOBILE APP SHELL (390px, 4 Bottom Tabs — feature/student-ui)
# ===========================================================================
_STUDENT_MOBILE_CSS = """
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
    height: 720px !important;
    min-height: 720px !important;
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

/* Keep the content and navigation inside the same phone frame. */
[data-testid="stAppViewContainer"] [data-testid="stMain"] .block-container > div:first-child {
    flex: 1 1 0% !important;
    overflow-y: auto !important;
    overflow-x: hidden !important;
    padding: 34px var(--space-4) calc(88px + var(--safe-bottom)) !important;
    min-height: 0 !important;
    width: 100% !important;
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
[data-testid="stMain"] .stSlider { margin-bottom: var(--space-3) !important; }
[data-testid="stMain"] .stCheckbox { margin-bottom: var(--space-1) !important; }
[data-testid="stMain"] .stRadio { margin-bottom: var(--space-2) !important; }
[data-testid="stMain"] .stExpander { margin-bottom: var(--space-2) !important; }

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

/* ===== BOTTOM NAVIGATION (fixed to bottom of phone frame) =====
   - position:absolute + bottom:0 inside phone frame (flex column parent)
   - flex-shrink:0 prevents collapsing
   - z-index:1000 stays above content
   - 44pt minimum touch targets */
.st-key-student_bottom_nav {
    position: absolute !important;
    bottom: 6px !important;
    left: 6px !important;
    right: 6px !important;
    width: auto !important;
    max-width: none !important;
    margin: 0 auto !important;
    padding: var(--space-2) var(--space-3) calc(var(--space-2) + var(--safe-bottom)) !important;
    background: var(--color-surface) !important;
    border-top: 1px solid var(--color-border) !important;
    border-radius: 0 0 30px 30px !important;
    box-shadow: 0 -8px 20px rgba(15, 23, 42, 0.06) !important;
    z-index: var(--z-sticky) !important;
    display: flex !important;
    flex-shrink: 0 !important;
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
    .st-key-student_bottom_nav {
        bottom: 0 !important;
        left: 0 !important;
        right: 0 !important;
        border-radius: 0 !important;
        padding-bottom: calc(var(--space-2) + var(--safe-bottom)) !important;
    }
}

/* Bottom nav button grid - equal width, proper touch targets */
.st-key-student_bottom_nav [data-testid="stHorizontalBlock"] {
    width: 100% !important;
    gap: var(--space-1) !important;
}
.st-key-student_bottom_nav [data-testid="stColumn"] {
    flex: 1 1 0 !important;
    min-width: 0 !important;
    padding: 0 var(--space-1) !important;
}
div[class*="st-key-mob_nav_"] div[data-testid="stButton"] button {
    border-radius: var(--radius-pill) !important;
    padding: var(--space-2) var(--space-3) !important;
    min-height: var(--touch-target-comfy) !important; /* 48px minimum */
    box-shadow: none !important;
    width: 100% !important;
    justify-content: center !important;
    transition: background-color var(--transition-fast), color var(--transition-fast), border-color var(--transition-fast) !important;
}
div[class*="st-key-mob_nav_"] div[data-testid="stButton"] button:focus-visible {
    outline: 2px solid var(--color-primary) !important;
    outline-offset: 2px !important;
}
div[class*="st-key-mob_nav_"] div[data-testid="stButton"] button p {
    font-size: var(--text-xs) !important;
    font-weight: var(--font-bold) !important;
    line-height: var(--leading-tight) !important;
    white-space: pre-line !important;
    margin: 0 !important;
}

/* Active state indicator for bottom nav */
div[class*="st-key-mob_nav_"] div[data-testid="stButton"] button[kind="primary"] {
    background-color: var(--color-primary) !important;
    color: var(--color-on-primary) !important;
    box-shadow: 0 4px 12px rgba(140, 230, 0, 0.28) !important;
}
div[class*="st-key-mob_nav_"] div[data-testid="stButton"] button[kind="primary"]:active {
    transform: scale(0.98) !important;
}
div[class*="st-key-mob_nav_"] div[data-testid="stButton"] button[kind="secondary"] {
    background-color: transparent !important;
    color: var(--color-foreground-muted) !important;
    border: none !important;
}
div[class*="st-key-mob_nav_"] div[data-testid="stButton"] button[kind="secondary"]:hover {
    background-color: var(--color-background-subtle) !important;
    color: var(--color-foreground) !important;
}
div[class*="st-key-mob_nav_"] div[data-testid="stButton"] button[kind="secondary"]:active {
    background-color: var(--color-border) !important;
    transform: scale(0.98) !important;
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
    max-width: 100% !important;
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
    max-width: 100% !important;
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

/* ===== PROFILE CARD ===== */
.emob-profile-hero {
    background: linear-gradient(135deg, var(--color-foreground) 0%, #1E293B 100%);
    border-radius: var(--radius-xl) !important;
    padding: var(--space-5) !important;
    color: #FFFFFF;
    margin-bottom: var(--space-4) !important;
    box-shadow: var(--shadow-md) !important;
}
.emob-avatar {
    width: 56px; height: 56px; border-radius: var(--radius-pill);
    background: var(--color-primary); color: var(--color-on-primary);
    font-size: 1.375rem; font-weight: var(--font-black);
    display: inline-flex; align-items: center; justify-content: center;
    margin-bottom: var(--space-3);
    box-shadow: var(--shadow-sm);
}
.emob-stat-grid {
    display: grid; grid-template-columns: repeat(3, 1fr);
    gap: var(--space-2); margin-bottom: var(--space-4);
}
.emob-stat-box {
    background: var(--color-background); border: 1px solid var(--color-border);
    border-radius: var(--radius-lg); padding: var(--space-3) var(--space-2); text-align: center;
}
.emob-stat-num { font-size: var(--text-xl); font-weight: var(--font-extrabold); color: var(--color-foreground); line-height: var(--leading-tight); }
.emob-stat-lbl { font-size: var(--text-xs); color: var(--color-foreground-muted); font-weight: var(--font-semibold); text-transform: uppercase; letter-spacing: 0.02em; }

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
.emob-card-elevated {
    box-shadow: var(--shadow-lg);
    border: none;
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


def _initials(name: str) -> str:
    parts = [p for p in (name or "").strip().split() if p]
    if len(parts) >= 2:
        return (parts[-2][0] + parts[-1][0]).upper()
    if parts:
        return parts[0][:2].upper()
    return "SV"


def _render_student_profile(state: dict, current_user: dict) -> None:
    uid = current_user["user_id"]
    name = current_user.get("display_name", "Sinh viên")
    ini = _initials(name)

    my_res = [r for r in state.get("reservations", []) if r["student_id"] == uid]
    my_trips = [t for t in state.get("trips", []) if t["student_id"] == uid]
    my_parking = [p for p in state.get("parking_reservations", []) if p["student_id"] == uid]

    st.markdown(
        f"""
        <div style="font-size:1.45rem;font-weight:800;color:#0F172A;margin-bottom:12px;">Hồ sơ cá nhân</div>
        <div class="emob-profile-hero">
            <div class="emob-avatar">{escape(ini)}</div>
            <div style="font-size:1.15rem;font-weight:800;">{escape(name)}</div>
            <div style="font-size:0.8rem;color:#CBD5E1;margin-top:2px;">
                Mã SV: <b>{escape(uid)}</b> · {escape(current_user.get("username", ""))}
            </div>
            <div style="margin-top:10px;">
                <span style="background:rgba(140,230,0,0.2);color:#8CE600;padding:4px 12px;border-radius:999px;font-size:0.74rem;font-weight:700;">
                    ✓ Tài khoản Sinh viên VNU-HCM
                </span>
            </div>
        </div>
        <div class="emob-stat-grid" style="margin-top:4px;">
            <div class="emob-stat-box">
                <div class="emob-stat-num">{len(my_trips)}</div>
                <div class="emob-stat-lbl">Chuyến đi</div>
            </div>
            <div class="emob-stat-box">
                <div class="emob-stat-num">{len(my_res)}</div>
                <div class="emob-stat-lbl">Lượt đặt xe</div>
            </div>
            <div class="emob-stat-box">
                <div class="emob-stat-num">{len(my_parking)}</div>
                <div class="emob-stat-lbl">Đỗ &amp; Sạc</div>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    if st.button("🚪 Đăng xuất", type="primary", key="prof_signout", **_FULL):
        sign_out()
        st.session_state.pop("student_nav_tab", None)
        st.rerun()


# ===========================================================================
# OPERATOR DESKTOP CONSOLE SHELL (7-Item SVG Sidebar — feature/operator-ui)
# ===========================================================================
def _svg_mask(selector: str, svg: str) -> str:
    uri = "data:image/svg+xml;utf8," + quote(svg)
    return f"{selector}{{-webkit-mask-image:url('{uri}');mask-image:url('{uri}');}}"


_SIDEBAR_SVGS = {
    "network": "<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24' fill='none' stroke='black' stroke-width='2' stroke-linecap='round' stroke-linejoin='round'><rect x='3' y='3' width='7' height='7' rx='1.5'/><rect x='14' y='3' width='7' height='7' rx='1.5'/><rect x='3' y='14' width='7' height='7' rx='1.5'/><rect x='14' y='14' width='7' height='7' rx='1.5'/></svg>",
    "dispatch": "<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24' fill='none' stroke='black' stroke-width='2' stroke-linecap='round' stroke-linejoin='round'><path d='M8 3 4 7l4 4'/><path d='M4 7h16'/><path d='m16 21 4-4-4-4'/><path d='M20 17H4'/></svg>",
    "resources": "<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24' fill='none' stroke='black' stroke-width='2' stroke-linecap='round' stroke-linejoin='round'><polygon points='13 2 3 14 12 14 11 22 21 10 12 10 13 2'/></svg>",
    "priority": "<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24' fill='none' stroke='black' stroke-width='2' stroke-linecap='round' stroke-linejoin='round'><path d='M3 6h18'/><path d='M3 12h12'/><path d='M3 18h7'/></svg>",
    "schedule": "<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24' fill='none' stroke='black' stroke-width='2' stroke-linecap='round' stroke-linejoin='round'><rect x='3' y='4' width='18' height='18' rx='2'/><path d='M16 2v4'/><path d='M8 2v4'/><path d='M3 10h18'/></svg>",
    "incidents": "<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24' fill='none' stroke='black' stroke-width='2' stroke-linecap='round' stroke-linejoin='round'><path d='m21.73 18-8-14a2 2 0 0 0-3.48 0l-8 14A2 2 0 0 0 4 21h16a2 2 0 0 0 1.73-3Z'/><path d='M12 9v4'/><path d='M12 17h.01'/></svg>",
    "simulation": "<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24' fill='none' stroke='black' stroke-width='2' stroke-linecap='round' stroke-linejoin='round'><rect x='2' y='3' width='20' height='14' rx='2'/><path d='M8 21h8'/><path d='M12 17v4'/></svg>",
}
_LOGOUT_SVG = "<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24' fill='none' stroke='black' stroke-width='2' stroke-linecap='round' stroke-linejoin='round'><path d='M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4'/><polyline points='16 17 21 12 16 7'/><line x1='21' y1='12' x2='9' y2='12'/></svg>"

_SIDEBAR_ICON_CSS = "\n".join(
    [
        _svg_mask(
            f"[data-testid='stSidebar'] .st-key-operator_nav_button_{k} button::before",
            svg,
        )
        for k, svg in _SIDEBAR_SVGS.items()
    ]
    + [
        _svg_mask(
            "[data-testid='stSidebar'] .st-key-operator_sign_out button::before",
            _LOGOUT_SVG,
        )
    ]
)

OPERATOR_CSS = f"""
<style>
:root {{ color-scheme: light; }}
html, body, .stApp,
[data-testid="stAppViewContainer"],
[data-testid="stMain"] {{
    background: #ffffff !important;
    color: #111827 !important;
}}
[data-testid="stHeader"] {{
    background: transparent !important;
    pointer-events: none !important;
}}
[data-testid="stToolbarActions"],
[data-testid="stMainMenu"],
[data-testid="stAppDeployButton"],
#MainMenu, footer {{
    display: none !important;
}}
[data-testid="stExpandSidebarButton"],
[data-testid="collapsedControl"],
[data-testid="stSidebarCollapseButton"],
[data-testid="stSidebarHeader"] * {{
    pointer-events: auto !important;
    font-size: 0 !important;
    line-height: 0 !important;
    color: transparent !important;
}}
[data-testid="stExpandSidebarButton"] [data-testid="stIconMaterial"],
[data-testid="collapsedControl"] [data-testid="stIconMaterial"],
[data-testid="stSidebarCollapseButton"] [data-testid="stIconMaterial"],
[data-testid="stSidebarHeader"] [data-testid="stIconMaterial"] {{
    font-size: 18px !important;
    line-height: 1 !important;
    color: #6b7280 !important;
}}
[data-testid="stExpandSidebarButton"],
[data-testid="collapsedControl"] {{
    visibility: visible !important;
    opacity: 1 !important;
    background: #ffffff !important;
    border: 1px solid #e5e7eb !important;
    border-radius: 10px !important;
}}
[data-testid="stSidebar"][aria-expanded="true"] ~ div [data-testid="stExpandSidebarButton"] {{
    display: none !important;
}}

/* Sidebar layout & clean default font */
[data-testid="stSidebar"] {{
    display: block !important;
    width: clamp(220px, 16.5vw, 248px) !important;
    min-width: 220px !important;
    max-width: 248px !important;
    background: #ffffff !important;
    border-right: 1px solid #eef2f6 !important;
}}
[data-testid="stSidebar"] > div {{
    width: clamp(220px, 16.5vw, 248px) !important;
    height: 100vh !important;
    display: flex !important;
    flex-direction: column !important;
    overflow: hidden !important;
}}
[data-testid="stSidebarHeader"] {{
    height: 16px !important;
    min-height: 16px !important;
    max-height: 16px !important;
    padding: 4px 14px 0 !important;
    margin: 0 !important;
    overflow: hidden !important;
    flex: 0 0 auto !important;
}}
[data-testid="stSidebarContent"] {{
    flex: 1 1 auto !important;
    padding: 0 14px 16px !important;
    display: flex !important;
    flex-direction: column !important;
    overflow-y: auto !important;
}}
[data-testid="stSidebarUserContent"] {{
    flex: 1 1 auto !important;
    padding: 4px 0 0 !important;
    display: flex !important;
    flex-direction: column !important;
}}
[data-testid="stSidebarUserContent"] > div,
[data-testid="stSidebarUserContent"] [data-testid="stVerticalBlock"]:has(.st-key-operator_footer):not(.st-key-operator_footer):not([data-testid="stColumn"] [data-testid="stVerticalBlock"]) {{
    flex: 1 1 auto !important;
    display: flex !important;
    flex-direction: column !important;
    gap: 6px !important;
}}

[data-testid="stMainBlockContainer"],
[data-testid="stMain"] .block-container {{
    width: 100% !important;
    max-width: 100% !important;
    box-sizing: border-box !important;
    padding: 24px 32px 44px !important;
    margin-left: 0 !important;
    margin-right: 0 !important;
}}
[data-testid="stMain"] h1 {{
    color: #101828 !important;
    font-size: clamp(1.6rem, 1.9vw, 2rem) !important;
    font-weight: 700 !important;
    letter-spacing: -0.025em !important;
    line-height: 1.15 !important;
    margin-bottom: 1rem !important;
}}
[data-testid="stMain"] h2, [data-testid="stMain"] h3,
[data-testid="stMain"] h4, [data-testid="stMain"] p,
[data-testid="stMain"] label, [data-testid="stMain"] span,
[data-testid="stMain"] div {{
    color: inherit;
}}
[data-testid="stMain"] [data-testid="stMarkdownContainer"] p,
[data-testid="stMain"] [data-testid="stCaptionContainer"] p {{
    color: #66758b;
}}

/* Sidebar branding and 7-item navigation */
.operator-brand {{ padding: 4px 12px 18px; }}
.operator-brand .eyebrow {{
    color: #789c28; font-size: .72rem; font-weight: 700;
    letter-spacing: .06em; margin-bottom: 3px; text-transform: uppercase;
}}
.operator-brand .brand-name {{
    color: #101828; font-size: 1.02rem; font-weight: 600; letter-spacing: -.02em;
}}
[data-testid="stSidebar"] .stButton > button {{
    width: 100% !important;
    min-height: 38px !important;
    height: 38px !important;
    display: flex !important;
    justify-content: flex-start !important;
    align-items: center !important;
    gap: 10px !important;
    text-align: left !important;
    padding: 6px 14px !important;
    margin: 0 !important;
    border: 1px solid transparent !important;
    border-radius: 999px !important;
    background: transparent !important;
    color: #4b5563 !important;
    font-size: .84rem !important;
    font-weight: 500 !important;
    box-shadow: none !important;
}}
[data-testid="stSidebar"] .stButton > button > div {{
    width: auto !important;
    flex: 0 1 auto !important;
    display: flex !important;
    justify-content: flex-start !important;
    text-align: left !important;
}}
[data-testid="stSidebar"] .stButton > button p {{
    text-align: left !important;
    font-size: .84rem !important;
    font-weight: 500 !important;
    line-height: 1.2 !important;
    white-space: nowrap !important;
}}
[data-testid="stSidebar"] [class*="st-key-operator_nav_button_"] button::before {{
    content: "";
    flex: 0 0 17px;
    width: 17px;
    height: 17px;
    background-color: #6b7280;
    -webkit-mask-repeat: no-repeat;
    mask-repeat: no-repeat;
    -webkit-mask-position: center;
    mask-position: center;
    -webkit-mask-size: contain;
    mask-size: contain;
}}
[data-testid="stSidebar"] .stButton > button:hover {{
    background: #f4f7ed !important;
    color: #536f27 !important;
}}
[data-testid="stSidebar"] [class*="st-key-operator_nav_button_"] button:hover::before {{
    background-color: #536f27 !important;
}}
[data-testid="stSidebar"] .stButton > button[kind="primary"] {{
    background: #789c28 !important;
    border-color: #789c28 !important;
    color: #ffffff !important;
}}
[data-testid="stSidebar"] .stButton > button[kind="primary"] *,
[data-testid="stSidebar"] .stButton > button[kind="primary"] p {{
    color: #ffffff !important;
    font-size: .84rem !important;
    font-weight: 600 !important;
}}
[data-testid="stSidebar"] [class*="st-key-operator_nav_button_"] button[kind="primary"]::before {{
    background-color: #ffffff !important;
}}

/* Sidebar footer pinned to bottom: profile + inline logout icon */
[data-testid="stSidebar"] .st-key-operator_footer,
[data-testid="stSidebar"] [data-testid="stSidebarUserContent"] [data-testid="stVerticalBlock"] > div:has(.st-key-operator_footer) {{
    margin-top: auto !important;
}}
[data-testid="stSidebar"] .st-key-operator_footer {{
    position: relative;
    z-index: 10;
    background: #ffffff;
    border-top: 1px solid #edf0f4;
    padding-top: 14px;
    padding-bottom: 2px;
}}
[data-testid="stSidebar"] .st-key-operator_footer [data-testid="stHorizontalBlock"] {{
    align-items: center !important;
    gap: 6px !important;
}}
.operator-profile {{
    display: flex; align-items: center; gap: 10px; min-width: 0;
}}
.operator-avatar {{
    width: 36px; height: 36px; border-radius: 50%; display: flex;
    align-items: center; justify-content: center; flex: 0 0 36px;
    background: #eef5db; color: #5b7c22; font-weight: 700; font-size: .8rem;
}}
.operator-profile-name {{
    color: #1f2937; font-size: .84rem; font-weight: 600;
    white-space: nowrap; overflow: hidden; text-overflow: ellipsis;
}}
.operator-profile-role {{
    color: #94a3b8; font-size: .72rem; font-weight: 400; margin-top: 1px;
    white-space: nowrap; overflow: hidden; text-overflow: ellipsis;
}}
[data-testid="stSidebar"] .st-key-operator_sign_out button {{
    width: 34px !important; min-width: 34px !important;
    height: 34px !important; min-height: 34px !important;
    padding: 0 !important; gap: 0 !important; justify-content: center !important;
    border-radius: 10px !important;
    background: transparent !important; border: 1px solid transparent !important;
}}
[data-testid="stSidebar"] .st-key-operator_sign_out button > div {{
    display: none !important;
}}
[data-testid="stSidebar"] .st-key-operator_sign_out button::before {{
    content: "";
    width: 17px;
    height: 17px;
    background-color: #e11d48;
    -webkit-mask-repeat: no-repeat;
    mask-repeat: no-repeat;
    -webkit-mask-position: center;
    mask-position: center;
    -webkit-mask-size: contain;
    mask-size: contain;
}}
[data-testid="stSidebar"] .st-key-operator_sign_out button:hover {{
    background: #fff1f2 !important; border-color: #fecdd3 !important;
}}
{_SIDEBAR_ICON_CSS}

/* Light, consistent controls for Operator only */
[data-testid="stMain"] input, [data-testid="stMain"] textarea,
[data-testid="stMain"] [data-baseweb="select"] > div,
[data-testid="stMain"] [data-baseweb="input"] > div,
[data-testid="stMain"] [data-baseweb="textarea"] > div {{
    background: #ffffff !important;
    color: #172033 !important;
    border-color: #dfe6ef !important;
    border-radius: 10px !important;
}}
[data-testid="stMain"] [data-baseweb="select"] *,
[data-testid="stMain"] [data-baseweb="menu"],
[data-testid="stMain"] [data-baseweb="popover"],
[data-testid="stMain"] input::placeholder,
[data-testid="stMain"] textarea::placeholder {{ color: #66758b !important; }}
[data-testid="stMain"] [data-baseweb="menu"] {{ background: #ffffff !important; }}
[data-testid="stMain"] [role="option"] {{ color: #34445c !important; background: #ffffff !important; }}
[data-testid="stMain"] [role="option"]:hover {{ background: #f4f7ed !important; }}
[data-testid="stMain"] .stButton > button,
[data-testid="stMain"] .stDownloadButton > button {{
    border-radius: 10px !important;
    border: 1px solid #e1e7ef !important;
    color: #34445c !important;
    background: #f7f9fc !important;
    font-weight: 600 !important;
    min-height: 38px;
    box-shadow: none !important;
}}
[data-testid="stMain"] .stButton > button[kind="primary"],
[data-testid="stMain"] .stDownloadButton > button[kind="primary"],
[data-testid="stMain"] button[kind="primary"] {{
    color: #ffffff !important;
    background: #789c28 !important;
    border-color: #789c28 !important;
}}
[data-testid="stMain"] .stButton > button:hover,
[data-testid="stMain"] .stDownloadButton > button:hover {{
    border-color: #789c28 !important;
    color: #607f28 !important;
}}
[data-testid="stMain"] .stButton > button[kind="primary"]:hover {{
    color: #ffffff !important; background: #658520 !important;
}}
[data-testid="stMain"] [data-testid="stAlert"] {{
    background: #f4f8ec !important;
    color: #456322 !important;
    border: 1px solid #dce9c8 !important;
    border-radius: 12px !important;
}}
[data-testid="stMain"] [data-testid="stMetric"] {{
    background: #ffffff; border: 1px solid #e6ebf2;
    border-radius: 15px; padding: 14px 16px;
}}
[data-testid="stMain"] [data-testid="stDataFrame"],
[data-testid="stMain"] [data-testid="stTable"] {{ border-radius: 12px; }}
[data-testid="stMain"] [data-testid="stMarkdown"],
[data-testid="stMain"] [data-testid="stMarkdownContainer"],
[data-testid="stMain"] [data-testid="stMarkdownContainer"] > p:last-child {{
    margin-bottom: 0 !important;
}}
[data-testid="stMain"] hr {{ border-color: #edf0f4 !important; }}

.s5-empty-alert {{ padding:13px 16px; border:1px solid #dbe9c7; border-radius:12px; background:#f5f9ed; color:#54742a; font-weight:600; }}

@media (max-width: 1180px) {{
    [data-testid="stSidebar"], [data-testid="stSidebar"] > div {{ width:215px !important; min-width:215px !important; }}
    [data-testid="stMainBlockContainer"], [data-testid="stMain"] .block-container {{ padding:20px 22px 36px !important; }}
}}
@media (max-width: 850px) {{
    [data-testid="stSidebar"], [data-testid="stSidebar"] > div {{ width:205px !important; min-width:205px !important; }}
    [data-testid="stMainBlockContainer"], [data-testid="stMain"] .block-container {{ padding:16px 16px 32px !important; }}
}}
@media (max-width: 640px) {{
    [data-testid="stMainBlockContainer"], [data-testid="stMain"] .block-container {{ padding:14px 12px 28px !important; }}
}}
</style>
"""


@st.fragment
def _render_live_operator_page(current_user, page):
    state = get_state()
    expire_unused_parking_reservations(state)
    if page == "network":
        render_sub05(state, current_user, page="overview")
        same_page = "Tổng quan mạng lưới"
    else:
        expire_unused_schedules(state)
        render_sub04(state, current_user, page=page)
        same_page = {
            "resources": "Giám sát tài nguyên sạc",
            "priority": "Ưu tiên yêu cầu sạc",
            "schedule": "Lập lịch sạc",
        }[page]

    destination = st.session_state.get("sub05_nav_request")
    if destination and destination != same_page:
        st.rerun()


def _set_student_nav_tab(tab_key: str) -> None:
    st.session_state["student_nav_tab"] = tab_key


@st.fragment
def _render_live_student_app(current_user):
    """Keep Student navigation and page updates inside one lightweight fragment."""
    state = get_state()
    expire_unused_schedules(state)
    expire_unused_parking_reservations(state)
    st.session_state.setdefault("student_nav_tab", "explore")
    active_tab = st.session_state["student_nav_tab"]

    if active_tab == "explore":
        render_sub01(state, current_user)
    elif active_tab == "mine":
        render_sub02(state, current_user)
    elif active_tab == "parking":
        render_sub03(state, current_user)
    else:
        _render_student_profile(state, current_user)

    nav_items = [
        ("explore", "📍\nKhám phá"),
        ("mine", "🔖\nCủa tôi"),
        ("parking", "⚡\nĐỗ & Sạc"),
        ("profile", "👤\nHồ sơ"),
    ]
    with st.container(key="student_bottom_nav"):
        nav_cols = st.columns(4)
        for col, (tab_key, tab_label) in zip(nav_cols, nav_items):
            col.button(
                tab_label,
                key=f"mob_nav_{tab_key}",
                type="primary" if active_tab == tab_key else "secondary",
                on_click=_set_student_nav_tab,
                args=(tab_key,),
                **_FULL,
            )


# ===========================================================================
# MAIN ENTRY ROUTER
# ===========================================================================
state = get_state()
if state.get("_parking_capacity_migration") != 2:
    ensure_demo_parking_capacity()
    state = get_state()
current_user = render_auth(state, render_sidebar=False)
if current_user is None:
    st.stop()

if st.session_state.get("mobility_ui_owner") != current_user["user_id"]:
    for key in list(st.session_state):
        if key.startswith(("s1_", "s2_", "s3_", "s5_", "sub04_", "sub05_", "sub06_")) or key in (
            "student_nav_tab", "preferred_vehicle_type", "operator_nav"
        ):
            del st.session_state[key]
    st.session_state["mobility_ui_owner"] = current_user["user_id"]

expire_unused_schedules(state)
expire_unused_parking_reservations(state)
start_sensor_refresh_scheduler()
role = current_user["role"]

if role == ROLE_OPERATOR:
    requested_page = st.session_state.pop("sub05_nav_request", None)
    request_map = {
        "Tổng quan mạng lưới": "network",
        "network": "network",
        "Điều chuyển xe": "dispatch",
        "dispatch": "dispatch",
        "Giám sát tài nguyên sạc": "resources",
        "resources": "resources",
        "Ưu tiên yêu cầu sạc": "priority",
        "priority": "priority",
        "Lập lịch sạc": "schedule",
        "schedule": "schedule",
        "Sự cố": "incidents",
        "Quản lý sự cố": "incidents",
        "incidents": "incidents",
        "What-if Simulation": "simulation",
        "simulation": "simulation",
    }
    if requested_page in request_map:
        st.session_state["operator_nav"] = request_map[requested_page]

    st.markdown(OPERATOR_CSS, unsafe_allow_html=True)

    open_incidents = sum(
        1 for inc in state.get("incidents", []) if inc.get("status") == "OPEN"
    )
    if open_incidents > 0:
        st.markdown(
            "<style>"
            "[data-testid='stSidebar'] .st-key-operator_nav_button_incidents button::after{"
            f"content:'{open_incidents}';margin-left:auto;padding:1px 8px;border-radius:999px;"
            "background:#ffe4e6;color:#e11d48;font-size:11px;font-weight:700;line-height:1.4;"
            "}"
            "[data-testid='stSidebar'] .st-key-operator_nav_button_incidents button[kind='primary']::after{"
            "background:#ffffff;color:#658520;"
            "}"
            "</style>",
            unsafe_allow_html=True,
        )

    operator_pages = {
        "network": "Tổng quan mạng lưới",
        "dispatch": "Điều chuyển xe",
        "resources": "Giám sát tài nguyên sạc",
        "priority": "Ưu tiên yêu cầu sạc",
        "schedule": "Lập lịch sạc",
        "incidents": "Sự cố",
        "simulation": "What-if Simulation",
    }
    st.session_state.setdefault("operator_nav", "network")

    with st.sidebar:
        st.markdown(
            '<div class="operator-brand">'
            '<div class="eyebrow">OPERATOR CONSOLE</div>'
            '<div class="brand-name">Smart E-Mobility Hub</div>'
            "</div>",
            unsafe_allow_html=True,
        )

        def _choose_operator_page(page_key: str) -> None:
            st.session_state["operator_nav"] = page_key
            if page_key == "network":
                st.session_state["sub05_page"] = "overview"

        for page_key, page_label in operator_pages.items():
            active = st.session_state.get("operator_nav") == page_key
            st.button(
                page_label,
                key=f"operator_nav_button_{page_key}",
                type="primary" if active else "secondary",
                on_click=_choose_operator_page,
                args=(page_key,),
                **_FULL,
            )
        selected_page = st.session_state.get("operator_nav", "network")
        name = current_user.get("display_name", "Operator")
        subtitle = current_user.get("email") or current_user.get("username") or "Operator"
        initials = "".join(part[0] for part in name.split()[:2]).upper() or "OP"
        with st.container(key="operator_footer"):
            p_col, out_col = st.columns([4.2, 1.0])
            p_col.markdown(
                '<div class="operator-profile">'
                f'<div class="operator-avatar">{escape(initials)}</div>'
                '<div style="min-width:0"><div class="operator-profile-name">'
                f"{escape(name)}</div><div class='operator-profile-role'>{escape(subtitle)}</div></div></div>",
                unsafe_allow_html=True,
            )
            with out_col:
                if st.button("​", key="operator_sign_out", help="Đăng xuất"):
                    clear_simulation_view()
                    sign_out()
                    st.rerun()

    if selected_page in ("network", "resources", "priority", "schedule"):
        _render_live_operator_page(current_user, selected_page)
    elif selected_page == "dispatch":
        render_sub05(state, current_user, page="dispatch")
    elif selected_page == "incidents":
        render_sub05(state, current_user, page="incidents")
    elif selected_page == "simulation":
        render_sub06(state, current_user)

else:
    st.markdown(_STUDENT_MOBILE_CSS, unsafe_allow_html=True)
    _render_live_student_app(current_user)
