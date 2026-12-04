"""SUB-05 UI: Network Operation & Dispatch, following the team's Figma design."""

from __future__ import annotations

from datetime import datetime
from html import escape
import inspect
import os

import streamlit as st

from modules.sub05 import service
from modules.sensors import service as sensor_service

_FULL = (
    {"width": "stretch"}
    if "width" in inspect.signature(st.button).parameters
    else {"use_container_width": True}
)

PAGE_KEY = "sub05_page"
PENDING_PAGE_KEY = "sub05_pending_page"
HUB_KEY = "sub05_hub"
NAV_KEY = "sub05_nav"
EXT_PAGE_KEY = "sub05_ext_page"
FLASH_KEY = "sub05_flash"
SHOW_FORM_KEY = "sub05_show_incident_form"
PREFILL_KEY = "sub05_prefill_resource"
NAV_REQUEST_KEY = "sub05_nav_request"

PAGES = {
    "overview": "Tổng quan mạng lưới",
    "dispatch": "Điều chuyển xe",
    "incidents": "Sự cố",
}


def _sensor_settings() -> dict:
    """Read provider settings without displaying or logging credentials."""
    try:
        settings = st.secrets.get("sensors", {})
    except Exception:
        settings = {}
    return {
        "gbfs_feed_url": settings.get("gbfs_feed_url") or os.getenv("GBFS_FEED_URL"),
        "plug_api_key": settings.get("plug_api_key") or os.getenv("PLUG_API_KEY"),
        "gbfs_station_map": dict(settings.get("gbfs_station_map", {})),
        "plug_location_map": dict(settings.get("plug_location_map", {})),
    }


def schedule_sensor_refresh(force: bool = False) -> bool:
    """Schedule a due API refresh without blocking Operator page rendering."""
    settings = _sensor_settings()
    return sensor_service.schedule_live_refresh(
        force=force,
        gbfs_url=settings.get("gbfs_feed_url"),
        plug_api_key=settings.get("plug_api_key"),
        gbfs_station_map=settings.get("gbfs_station_map", {}),
        plug_location_map=settings.get("plug_location_map", {}),
    )


def start_sensor_refresh_scheduler() -> bool:
    """Start one background refresh loop for all authenticated app sessions."""
    settings = _sensor_settings()
    return sensor_service.start_live_refresh_scheduler(
        gbfs_url=settings.get("gbfs_feed_url"),
        plug_api_key=settings.get("plug_api_key"),
        gbfs_station_map=settings.get("gbfs_station_map", {}),
        plug_location_map=settings.get("plug_location_map", {}),
    )

STATUS_TONE = {
    "AVAILABLE": "green",
    "IN_USE": "blue",
    "CHARGING": "amber",
    "UNAVAILABLE": "red",
    "RESERVED": "blue",
    "TRANSITING": "purple",
    "DELAYED": "amber",
    "COMPLETED": "green",
    "CANCELLED": "gray",
    "STALE": "amber",
    "DISCONNECTED": "red",
}

SEVERITY_TEXT = {"HIGH": "NGHIÊM TRỌNG", "MEDIUM": "TRUNG BÌNH", "LOW": "NHẸ"}
SEVERITY_TONE = {"HIGH": "red", "MEDIUM": "amber", "LOW": "blue"}
POINT_TEXT = {
    "IN_USE": ("Đang sạc", "blue"),
    "RESERVED": ("Đã hẹn", "amber"),
    "AVAILABLE": ("Trống", "green"),
    "UNAVAILABLE": ("Hỏng", "red"),
    "STALE": ("Dữ liệu trễ", "amber"),
    "DISCONNECTED": ("Mất kết nối", "red"),
}
ORDER_TEXT = {
    "PREPARING": ("CHỜ XUẤT PHÁT", "amber"),
    "TRANSITING": ("TRANSITING", "purple"),
    "COMPLETED": ("HOÀN THÀNH", "green"),
    "CANCELLED": ("ĐÃ HỦY", "gray"),
}
FLAG_TEXT = {"vehicles": "Xe", "parking": "Chỗ đỗ", "charging": "Cổng sạc"}

_CSS = """
<style>
/* Scoped strictly to SUB-05 root so other SUBs are never affected */
.st-key-sub05_root [data-testid="stVerticalBlock"]{
  gap:0.7rem !important
}
.st-key-sub05_root .s5-eyebrow{
  font-size:.8rem;color:#6b7280;margin:0 0 2px 0;line-height:1.3
}
.st-key-sub05_root [data-testid="stHeaderActionElements"]{display:none !important}
.st-key-sub05_root h1,
.st-key-sub05_root .s5-page-title{
  padding:0 !important;margin:0 !important;
  font-weight:700 !important;font-size:1.85rem !important;
  letter-spacing:-.02em !important;line-height:1.18 !important;color:#111827 !important
}
.st-key-sub05_root b,
.st-key-sub05_root strong{font-weight:600}

/* Full-width markdown containers & prevent negative bottom-margin overflow */
.st-key-sub05_root [data-testid="stMarkdown"],
.st-key-sub05_root [data-testid="stMarkdownContainer"]{
  width:100% !important;margin-bottom:0 !important
}
.st-key-sub05_root [data-testid="stMarkdownContainer"] > p:last-child{
  margin-bottom:0 !important
}

/* Outer panel cards (st.container border=True with key="s5_panel_*") */
.st-key-sub05_root [class*="st-key-s5_panel_"]{
  border-radius:18px !important;border-color:#e5e7eb !important;
  padding:18px 20px !important;background:#ffffff !important
}
.st-key-sub05_root .st-key-s5_panel_dispatch_table{
  border-radius:14px !important;padding:12px 16px !important
}

.st-key-sub05_root .s5-card{box-sizing:border-box;background:#fff;border:1px solid #e5e7eb;border-radius:18px;padding:16px 20px;color:#111827;margin:0}
.st-key-sub05_root .s5-card *{color:inherit}
.st-key-sub05_root .s5-h{font-size:.84rem;font-weight:700;letter-spacing:.03em;text-transform:uppercase;color:#111827;margin:0 0 8px 0}
.st-key-sub05_root .s5-sub{font-size:.8rem;color:#6b7280}
.st-key-sub05_root .s5-strong{font-weight:600;color:#111827}
.st-key-sub05_root .s5-dim{font-size:.8rem;color:#6b7280}
.st-key-sub05_root .s5-m-t{font-size:.74rem;font-weight:600;letter-spacing:.05em;text-transform:uppercase;color:#9ca3af}
.st-key-sub05_root .s5-m-n{font-size:2.2rem;font-weight:700;line-height:1.15;color:#111827;margin:4px 0}
.st-key-sub05_root .s5-m-s{font-size:.72rem;font-weight:500;letter-spacing:.03em;text-transform:uppercase;color:#9ca3af}
.st-key-sub05_root .s5-m-lime{background:#d9ec9f;border-color:#c5de7e}
.st-key-sub05_root .s5-m-lime .s5-m-t,.st-key-sub05_root .s5-m-lime .s5-m-s{color:#2f4411}
.st-key-sub05_root .s5-m-blue .s5-m-t{color:#2563eb}
.st-key-sub05_root .s5-m-red .s5-m-t{color:#e11d48}
.st-key-sub05_root .s5-m-green .s5-m-t{color:#6b8e23}

/* Incident KPI cards */
.st-key-sub05_root .s5-inc-card{box-sizing:border-box;background:#fff;border:1px solid #e5e7eb;border-radius:16px;padding:16px 20px;margin:0}
.st-key-sub05_root .s5-inc-head{display:flex;justify-content:space-between;align-items:center;margin-bottom:6px}
.st-key-sub05_root .s5-dot{width:8px;height:8px;border-radius:999px;display:inline-block}
.st-key-sub05_root .s5-inc-n{font-size:2.15rem;font-weight:700;line-height:1.1}

/* Light theme overrides for Streamlit input widgets inside SUB-05 */
[data-testid="stMain"] .st-key-sub05_root [data-testid="stForm"]{
  border-radius:16px !important;border-color:#e5e7eb !important;
  background:#ffffff !important;padding:16px 20px !important
}

/* Unified pure-white 42px Selectbox (no inner gray split or double border) */
[data-testid="stMain"] .st-key-sub05_root [data-baseweb="select"],
[data-testid="stMain"] .st-key-sub05_root [data-baseweb="select"] > div,
[data-testid="stMain"] .st-key-sub05_root [data-baseweb="select"] > div div,
[data-testid="stMain"] .st-key-sub05_root [data-baseweb="select"] > div div::before,
[data-testid="stMain"] .st-key-sub05_root [data-baseweb="select"] > div div::after{
  background:#ffffff !important;background-color:#ffffff !important;
  border:none !important;box-shadow:none !important;outline:none !important;border-radius:0 !important
}
[data-testid="stMain"] .st-key-sub05_root [data-baseweb="select"] > div{
  border:1px solid #e5e7eb !important;border-radius:12px !important;
  min-height:42px !important;height:42px !important;padding:0 14px !important;
  display:flex !important;align-items:center !important
}
[data-testid="stMain"] .st-key-sub05_root [data-baseweb="select"] > div:hover{
  border-color:#cbd5e1 !important
}
[data-testid="stMain"] .st-key-sub05_root [data-baseweb="select"] span,
[data-testid="stMain"] .st-key-sub05_root [data-baseweb="select"] input{
  color:#111827 !important;font-weight:500 !important;font-size:.9rem !important
}
[data-testid="stMain"] .st-key-sub05_root [data-baseweb="select"] svg{
  fill:#6b7280 !important;color:#6b7280 !important;width:16px !important;height:16px !important
}

/* Unified pure-white 42px NumberInput (no inner border or gray box on -/+) */
[data-testid="stMain"] .st-key-sub05_root [data-testid="stNumberInputContainer"],
[data-testid="stMain"] .st-key-sub05_root [data-testid="stNumberInputContainer"] > div,
[data-testid="stMain"] .st-key-sub05_root [data-testid="stNumberInputContainer"] [data-baseweb="input"],
[data-testid="stMain"] .st-key-sub05_root [data-testid="stNumberInputContainer"] [data-baseweb="input"] > div,
[data-testid="stMain"] .st-key-sub05_root [data-testid="stNumberInputContainer"] input,
[data-testid="stMain"] .st-key-sub05_root [data-testid="stNumberInputStepDown"],
[data-testid="stMain"] .st-key-sub05_root [data-testid="stNumberInputStepUp"]{
  background:#ffffff !important;background-color:#ffffff !important;
  border:none !important;box-shadow:none !important;outline:none !important;border-radius:0 !important
}
[data-testid="stMain"] .st-key-sub05_root [data-testid="stNumberInputContainer"]{
  border:1px solid #e5e7eb !important;border-radius:12px !important;
  height:42px !important;min-height:42px !important;overflow:hidden !important;
  display:flex !important;align-items:center !important
}
[data-testid="stMain"] .st-key-sub05_root [data-testid="stNumberInputContainer"]:hover{
  border-color:#cbd5e1 !important
}
[data-testid="stMain"] .st-key-sub05_root [data-testid="stNumberInputContainer"] input{
  color:#111827 !important;font-weight:600 !important;font-size:.92rem !important;
  padding:0 10px !important;height:40px !important
}
[data-testid="stMain"] .st-key-sub05_root [data-testid="stNumberInputStepDown"],
[data-testid="stMain"] .st-key-sub05_root [data-testid="stNumberInputStepUp"]{
  border-left:1px solid #f1f5f9 !important;
  width:28px !important;min-width:28px !important;height:40px !important;
  display:flex !important;align-items:center !important;justify-content:center !important
}
[data-testid="stMain"] .st-key-sub05_root [data-testid="stNumberInputStepDown"]:hover,
[data-testid="stMain"] .st-key-sub05_root [data-testid="stNumberInputStepUp"]:hover{
  background:#f8fafc !important
}
[data-testid="stMain"] .st-key-sub05_root [data-testid="stNumberInputStepDown"] svg,
[data-testid="stMain"] .st-key-sub05_root [data-testid="stNumberInputStepUp"] svg{
  fill:#6b7280 !important;color:#6b7280 !important;width:12px !important;height:12px !important
}

/* Dispatch form exact vertical alignment */
.st-key-sub05_root .st-key-s5_panel_dispatch_form [data-testid="stVerticalBlock"]{
  gap:0 !important
}
.st-key-sub05_root .st-key-s5_panel_dispatch_form .s5-h{
  margin-bottom:14px !important
}
.st-key-sub05_root .s5-field-lbl{
  font-size:.72rem;font-weight:600;letter-spacing:.04em;text-transform:uppercase;
  color:#6b7280;line-height:1.2;margin:0;height:22px;display:flex;align-items:flex-start
}
.st-key-sub05_root .s5-field-sub{
  font-size:.78rem;color:#6b7280;margin-top:6px;line-height:1.35
}
.st-key-sub05_root .s5-field-sub b{color:#374151;font-weight:600}

.st-key-sub05_root [data-baseweb="checkbox"]:has(input:not(:checked)) > span:first-child{
  background:#ffffff !important;background-color:#ffffff !important;
  border:1.5px solid #cbd5e1 !important;border-radius:5px !important
}
.st-key-sub05_root [data-baseweb="checkbox"]:has(input:checked) > span:first-child{
  background:#789c28 !important;background-color:#789c28 !important;
  border-color:#789c28 !important;border-radius:5px !important
}
.st-key-sub05_root [data-testid="stTextArea"] textarea{
  background:#ffffff !important;color:#111827 !important;
  border:1px solid #e5e7eb !important;border-radius:10px !important
}

/* Pills */
.st-key-sub05_root .s5-pill{display:inline-block;padding:3px 12px;border-radius:999px;font-size:.75rem;font-weight:600;border:1px solid;white-space:nowrap}
.st-key-sub05_root .s5-red{color:#be123c;background:#ffe4e6;border-color:#fecdd3}
.st-key-sub05_root .s5-amber{color:#92400e;background:#fef3c7;border-color:#fde68a}
.st-key-sub05_root .s5-green{color:#166534;background:#dcfce7;border-color:#bbf7d0}
.st-key-sub05_root .s5-blue{color:#1d4ed8;background:#dbeafe;border-color:#bfdbfe}
.st-key-sub05_root .s5-purple{color:#6b21a8;background:#f3e8ff;border-color:#e9d5ff}
.st-key-sub05_root .s5-gray{color:#4b5563;background:#f3f4f6;border-color:#e5e7eb}

/* Primary & action buttons inside SUB-05 */
[data-testid="stMain"] .st-key-sub05_root button[kind="primary"],
[data-testid="stMain"] .st-key-sub05_root button[data-testid="stBaseButton-primary"],
[data-testid="stMain"] .st-key-sub05_root button[kind="primaryFormSubmit"],
[data-testid="stMain"] .st-key-sub05_root button[data-testid="stBaseButton-primaryFormSubmit"]{
  background:#789c28 !important;background-color:#789c28 !important;
  border:1px solid #789c28 !important;color:#ffffff !important;
  border-radius:12px !important;font-weight:600 !important
}
[data-testid="stMain"] .st-key-sub05_root button[kind="primary"] *,
[data-testid="stMain"] .st-key-sub05_root button[data-testid="stBaseButton-primary"] *,
[data-testid="stMain"] .st-key-sub05_root button[kind="primaryFormSubmit"] *,
[data-testid="stMain"] .st-key-sub05_root button[data-testid="stBaseButton-primaryFormSubmit"] *{
  color:#ffffff !important;font-weight:600 !important
}
[data-testid="stMain"] .st-key-sub05_root button[kind="primary"]:hover,
[data-testid="stMain"] .st-key-sub05_root button[data-testid="stBaseButton-primary"]:hover,
[data-testid="stMain"] .st-key-sub05_root button[kind="primaryFormSubmit"]:hover,
[data-testid="stMain"] .st-key-sub05_root button[data-testid="stBaseButton-primaryFormSubmit"]:hover{
  background:#658520 !important;background-color:#658520 !important;
  border-color:#658520 !important
}
[data-testid="stMain"] .st-key-sub05_root button[kind="primary"]:disabled,
[data-testid="stMain"] .st-key-sub05_root button[data-testid="stBaseButton-primary"]:disabled,
[data-testid="stMain"] .st-key-sub05_root button[kind="primaryFormSubmit"]:disabled,
[data-testid="stMain"] .st-key-sub05_root button[data-testid="stBaseButton-primaryFormSubmit"]:disabled{
  background:#e5e7eb !important;background-color:#e5e7eb !important;
  border-color:#e5e7eb !important;opacity:1 !important
}
[data-testid="stMain"] .st-key-sub05_root button[kind="primary"]:disabled *,
[data-testid="stMain"] .st-key-sub05_root button[data-testid="stBaseButton-primary"]:disabled *{
  color:#9ca3af !important
}
[data-testid="stMain"] .st-key-sub05_root .st-key-sub05_confirm,
[data-testid="stMain"] .st-key-sub05_root .st-key-sub05_confirm [data-testid="stButton"]{
  display:flex !important;justify-content:flex-end !important;width:100% !important
}
[data-testid="stMain"] .st-key-sub05_root .st-key-sub05_confirm button{
  width:auto !important;height:42px !important;min-height:42px !important;
  padding:0 24px !important;border-radius:12px !important;white-space:nowrap !important
}

/* Header toolbars: badges & checkbox aligned flush right next to primary pill button */
.st-key-sub05_root .st-key-s5_ov_bar,
.st-key-sub05_root .st-key-s5_ov_bar [data-testid="stHorizontalBlock"]{
  width:100% !important;display:flex !important;justify-content:flex-end !important;
  align-items:center !important;gap:10px !important;flex-wrap:nowrap !important
}
.st-key-sub05_root .st-key-s5_ov_bar [data-testid="stColumn"]{
  width:auto !important;flex:0 0 auto !important;min-width:0 !important
}
.st-key-sub05_root .s5-overview-badges{
  display:inline-flex;align-items:center;gap:8px;flex-wrap:nowrap
}
.st-key-sub05_root .st-key-sub05_show_resolved,
.st-key-sub05_root .st-key-sub05_show_resolved [data-testid="stCheckbox"]{
  display:flex !important;justify-content:flex-end !important;width:100% !important
}
.st-key-sub05_root .st-key-sub05_show_resolved label{
  width:auto !important;margin:0 !important;padding:0 !important;
  display:inline-flex !important;align-items:center !important;white-space:nowrap !important
}
.st-key-sub05_root .st-key-sub05_show_resolved p{
  font-size:.84rem !important;color:#4b5563 !important;font-weight:500 !important;
  line-height:1.2 !important;white-space:nowrap !important
}
.st-key-sub05_root .st-key-sub05_whatif,
.st-key-sub05_root .st-key-sub05_whatif [data-testid="stButton"],
.st-key-sub05_root .st-key-sub05_new_incident,
.st-key-sub05_root .st-key-sub05_new_incident [data-testid="stButton"]{
  display:flex !important;justify-content:flex-end !important;width:auto !important
}
.st-key-sub05_root .st-key-sub05_whatif button,
.st-key-sub05_root .st-key-sub05_new_incident button{
  width:auto !important;border-radius:999px !important;padding:8px 20px !important;white-space:nowrap !important
}
.st-key-sub05_root [class*="st-key-sub05_back"] button{
  border-radius:12px !important;border:1px solid #e5e7eb !important;
  background:#fff !important;min-height:38px !important;height:38px !important;
  width:38px !important;padding:0 !important
}
.st-key-sub05_root [class*="st-key-sub05_back"] button *{
  color:#111827 !important;font-weight:600 !important;font-size:1.15rem !important;line-height:1 !important
}
.st-key-sub05_root [class*="st-key-sub05_back"] button:hover{
  background:#f8fafc !important;border-color:#cbd5e1 !important
}

/* Overview Hub rows */
.st-key-sub05_root [class*="st-key-s5_hubcard_"]{
  box-sizing:border-box !important;border-radius:16px !important;
  padding:12px 18px !important;margin:0 !important;width:auto !important
}
.st-key-sub05_root [class*="st-key-s5_hubcard_normal_"]{
  background:#f8fafc !important;border:1px solid #f1f5f9 !important
}
.st-key-sub05_root [class*="st-key-s5_hubcard_near_"]{
  background:#fff5f6 !important;border:1px solid #fecdd3 !important
}
.st-key-sub05_root [class*="st-key-s5_hubcard_stale_"]{
  background:#fffbeb !important;border:2px dashed #e6c34a !important
}
.st-key-sub05_root [class*="st-key-s5_hubcard_"] [data-testid="stHorizontalBlock"]{
  align-items:center !important;width:100% !important
}
.st-key-sub05_root [class*="st-key-s5_hubcard_"] [data-testid="stColumn"] > div,
.st-key-sub05_root [class*="st-key-s5_hubcard_"] [data-testid="stVerticalBlock"],
.st-key-sub05_root [class*="st-key-s5_hubcard_"] [data-testid="stElementContainer"],
.st-key-sub05_root [class*="st-key-s5_hubcard_"] [data-testid="stMarkdownContainer"]{
  width:100% !important;max-width:100% !important
}
.st-key-sub05_root .s5-idx{
  box-sizing:border-box;display:inline-flex;flex:0 0 32px;width:32px;height:32px;min-width:32px;
  border-radius:8px;align-items:center;justify-content:center;background:#e5e7eb;
  font-size:.78rem;font-weight:700;color:#374151
}
.st-key-sub05_root [class*="st-key-s5_hubcard_near_"] .s5-idx{background:#e11d48;color:#fff}
.st-key-sub05_root [class*="st-key-s5_hubcard_stale_"] .s5-idx{background:#fef3c7;color:#92400e}

/* Hub name button aligned flush left right next to the index badge */
.st-key-sub05_root [class*="st-key-sub05_open_"],
.st-key-sub05_root [class*="st-key-sub05_open_"] [data-testid="stButton"]{
  display:flex !important;justify-content:flex-start !important;width:100% !important
}
.st-key-sub05_root [class*="st-key-sub05_open_"] button,
.st-key-sub05_root [class*="st-key-sub05_open_"] button[data-testid="stBaseButton-secondary"]{
  background:transparent !important;background-color:transparent !important;
  border:none !important;box-shadow:none !important;padding:2px 0 !important;
  display:flex !important;justify-content:flex-start !important;text-align:left !important;
  min-height:0 !important;width:100% !important
}
.st-key-sub05_root [class*="st-key-sub05_open_"] button > div{
  width:100% !important;justify-content:flex-start !important;text-align:left !important
}
.st-key-sub05_root [class*="st-key-sub05_open_"] button *,
.st-key-sub05_root [class*="st-key-sub05_open_"] button p{
  font-weight:600 !important;color:#111827 !important;font-size:.94rem !important;
  text-align:left !important;white-space:normal !important;overflow-wrap:anywhere
}
.st-key-sub05_root [class*="st-key-sub05_open_"] button:hover *{
  color:#658520 !important;text-decoration:underline !important
}

/* Pure CSS grid for the 3 progress bars + badge inside each Hub row */
.st-key-sub05_root .s5-bars-grid{
  box-sizing:border-box;display:grid;grid-template-columns:1fr 1fr 1fr 114px;
  gap:18px;align-items:start;width:100%
}
.st-key-sub05_root .s5-bars-badge{
  align-self:center;text-align:right
}
.st-key-sub05_root .s5-bar-head{
  display:flex;justify-content:space-between;align-items:baseline;
  font-size:.78rem;color:#6b7280;margin-bottom:5px;gap:8px;white-space:nowrap
}
.st-key-sub05_root .s5-bar-head b{color:#111827;font-weight:600}
.st-key-sub05_root .s5-bar{height:8px;border-radius:6px;background:#e2e8f0;overflow:hidden;width:100%}
.st-key-sub05_root .s5-bar span{display:block;height:100%;border-radius:6px}
.st-key-sub05_root .s5-ok{background:#7ba03b}.st-key-sub05_root .s5-bad{background:#e11d48}.st-key-sub05_root .s5-old{background:#d4a017}
.st-key-sub05_root .s5-note{font-size:.72rem;font-weight:500;margin-top:4px;white-space:nowrap}
.st-key-sub05_root .s5-note-bad{color:#e11d48}.st-key-sub05_root .s5-note-old{color:#92400e}

/* Overview alert bars & empty states */
.st-key-sub05_root [class*="st-key-s5_alert_warn_"]{
  box-sizing:border-box;background:#fffbeb;border:1px solid #fde68a;border-radius:12px;padding:8px 16px;margin:0
}
.st-key-sub05_root [class*="st-key-s5_alert_bad_"]{
  box-sizing:border-box;background:#fff1f2;border:1px solid #fecdd3;border-radius:12px;padding:8px 16px;margin:0
}
.st-key-sub05_root [class*="st-key-s5_alert_"] [data-testid="stVerticalBlock"],
.st-key-sub05_root [class*="st-key-s5_alert_"] [data-testid="stElementContainer"],
.st-key-sub05_root [class*="st-key-s5_alert_"] [data-testid="stMarkdownContainer"]{
  width:100% !important
}
.st-key-sub05_root .s5-alert-txt{font-size:.9rem;color:#111827;line-height:1.4}
.st-key-sub05_root [class*="st-key-sub05_alert_warn_"] button,
.st-key-sub05_root [class*="st-key-sub05_alert_bad_"] button{
  background:transparent !important;background-color:transparent !important;
  border:none !important;box-shadow:none !important;padding:0 !important;
  min-height:0 !important;justify-content:flex-end !important
}
.st-key-sub05_root [class*="st-key-sub05_alert_warn_"] button *{
  color:#d97706 !important;font-weight:600 !important;font-size:.88rem !important
}
.st-key-sub05_root [class*="st-key-sub05_alert_warn_"] button:hover *{
  color:#b45309 !important;text-decoration:underline !important
}
.st-key-sub05_root [class*="st-key-sub05_alert_bad_"] button *{
  color:#e11d48 !important;font-weight:600 !important;font-size:.88rem !important
}
.st-key-sub05_root [class*="st-key-sub05_alert_bad_"] button:hover *{
  color:#be123c !important;text-decoration:underline !important
}
.st-key-sub05_root .s5-empty-alert,
.st-key-sub05_root .s5-empty-box{
  display:block !important;box-sizing:border-box !important;width:auto !important;
  background:#f8fafc !important;border:1px solid #e5e7eb !important;
  border-radius:12px !important;padding:12px 16px !important;margin:0 !important;
  font-size:.88rem !important;color:#6b7280 !important
}

/* Hub detail: unified 3-stat banner, vehicle rows, charging chips, incident card */
.st-key-sub05_root .s5-hub-stats{box-sizing:border-box;display:grid;grid-template-columns:repeat(3,1fr);background:#fff;border:1px solid #e5e7eb;border-radius:18px;padding:16px 0;margin:0}
.st-key-sub05_root .s5-hub-stat{text-align:center;padding:0 16px;border-right:1px solid #e5e7eb}
.st-key-sub05_root .s5-hub-stat:last-child{border-right:none}
.st-key-sub05_root .s5-stat-n{font-size:2.05rem;font-weight:700;line-height:1.1;color:#111827}
.st-key-sub05_root .s5-bad-text{color:#e11d48}
.st-key-sub05_root .s5-chips{
  box-sizing:border-box;width:100%;display:grid;
  grid-template-columns:repeat(auto-fill,minmax(74px,1fr));gap:8px;padding-bottom:4px
}
.st-key-sub05_root .s5-chip{display:block;border:1px solid;border-radius:12px;padding:8px 6px;font-size:.74rem;text-align:center;line-height:1.35}
.st-key-sub05_root .s5-chip b{display:block;font-size:.82rem;font-weight:600;margin-top:2px}
.st-key-sub05_root .s5-box{box-sizing:border-box;border:1px solid #e5e7eb;border-radius:14px;padding:12px 14px;background:#f8fafc;font-size:.88rem;color:#111827;margin:0}
.st-key-sub05_root .st-key-s5_veh_head,
.st-key-sub05_root [class*="st-key-s5_veh_ok_"]{
  box-sizing:border-box;padding:0 10px;margin:0
}
.st-key-sub05_root [class*="st-key-s5_veh_bad_"]{
  box-sizing:border-box;background:#fff5f6;border-radius:12px;padding:6px 10px;margin:0
}
.st-key-sub05_root [class*="st-key-sub05_fix_"] button{
  background:#fff !important;border:1px solid #fecdd3 !important;border-radius:10px !important;
  padding:2px 10px !important;min-height:30px !important;height:30px !important
}
.st-key-sub05_root [class*="st-key-sub05_fix_"] button *{color:#be123c !important;font-size:.78rem !important;font-weight:600 !important}
.st-key-sub05_root [class*="st-key-sub05_fix_"] button:hover{background:#ffe4e6 !important}
.st-key-sub05_root [class*="st-key-s5_hub_inc_"]{
  box-sizing:border-box;background:#fff1f2;border:1px solid #fecdd3;border-radius:12px;padding:10px 14px;margin:0
}
.st-key-sub05_root [class*="st-key-sub05_hubinc_"] button{
  background:#e11d48 !important;border:1px solid #e11d48 !important;border-radius:10px !important;padding:5px 10px !important;min-height:0 !important
}
.st-key-sub05_root [class*="st-key-sub05_hubinc_"] button *{color:#fff !important;font-size:.8rem !important;font-weight:600 !important}
.st-key-sub05_root [class*="st-key-sub05_hubinc_"] button:hover{background:#be123c !important;border-color:#be123c !important}

/* Tables & Incident action buttons */
.st-key-sub05_root .s5-thead{
  display:block;width:100%;font-size:.72rem;font-weight:600;letter-spacing:.04em;
  text-transform:uppercase;color:#6b7280;padding:4px 0
}
.st-key-sub05_root .s5-thead-center{text-align:center !important}
.st-key-sub05_root .s5-thead-line{border:none;border-top:1px solid #e5e7eb;margin:-2px 0 2px 0}
.st-key-sub05_root .s5-cell{font-size:.88rem;padding:4px 0;color:#111827}
.st-key-sub05_root .s5-sep{border:none;border-top:1px solid #f1f5f9;margin:-2px 0}
.st-key-sub05_root [class*="st-key-sub05_act_"] button{
  background:#fff !important;border:1px solid #e5e7eb !important;border-radius:10px !important;
  padding:5px 12px !important;min-height:34px !important;height:34px !important;
  display:flex !important;justify-content:center !important;align-items:center !important
}
.st-key-sub05_root [class*="st-key-sub05_act_"] button *{
  color:#111827 !important;font-size:.8rem !important;font-weight:600 !important;white-space:nowrap !important
}
.st-key-sub05_root [class*="st-key-sub05_act_"] button:hover{background:#f8fafc !important;border-color:#d1d5db !important}
.st-key-sub05_root [class*="st-key-sub05_res_"] button{
  background:#eef7e6 !important;border:1px solid #cde4b4 !important;border-radius:10px !important;
  padding:5px 12px !important;min-height:34px !important;height:34px !important;
  display:flex !important;justify-content:center !important;align-items:center !important
}
.st-key-sub05_root [class*="st-key-sub05_res_"] button *{
  color:#3f6212 !important;font-size:.8rem !important;font-weight:600 !important;white-space:nowrap !important
}
.st-key-sub05_root [class*="st-key-sub05_res_"] button:hover{background:#dcfce7 !important}
.st-key-sub05_root [class*="st-key-sub05_done_"] button{
  background:#eef7e6 !important;border:1px solid #cde4b4 !important;border-radius:8px !important;padding:4px 8px !important;min-height:0 !important
}
.st-key-sub05_root [class*="st-key-sub05_done_"] button *{color:#3f6212 !important;font-size:.78rem !important;font-weight:600 !important}
.st-key-sub05_root [class*="st-key-sub05_cancel_"] button{
  background:#fff !important;border:1px solid #fecdd3 !important;border-radius:8px !important;padding:4px 8px !important;min-height:0 !important
}
.st-key-sub05_root [class*="st-key-sub05_cancel_"] button *{color:#be123c !important;font-size:.78rem !important;font-weight:600 !important}

/* Responsive adjustments */
@media(max-width:1100px){
  .st-key-sub05_root .s5-bars-grid{grid-template-columns:1fr 1fr;gap:12px}
}
@media(max-width:760px){
  .st-key-sub05_root .s5-m-n{font-size:1.8rem}
  .st-key-sub05_root .s5-bars-grid{grid-template-columns:1fr;gap:10px}
  .st-key-sub05_root .s5-hub-stats{grid-template-columns:1fr}
  .st-key-sub05_root .s5-hub-stat{border-right:none;border-bottom:1px solid #e5e7eb;padding:10px 0}
  .st-key-sub05_root .s5-hub-stat:last-child{border-bottom:none}
}
</style>
"""

# ---------------------------------------------------------------------------
# Small helpers
# ---------------------------------------------------------------------------

def esc(value) -> str:
    return escape(str(value))


def _pill(text: str, tone: str) -> str:
    return f'<span class="s5-pill s5-{tone}">{esc(text)}</span>'


def _fmt_dt(iso: str | None, sep: str = " - ") -> str:
    try:
        return datetime.fromisoformat(str(iso)).strftime(f"%d/%m/%Y{sep}%H:%M:%S")
    except (TypeError, ValueError):
        return "-"


def _type_label(vtype: str) -> str:
    return service.VEHICLE_TYPE_LABELS.get(vtype, vtype)


def _qty_text(quantities: dict[str, int]) -> str:
    return " · ".join(f"{n} {_type_label(t)}" for t, n in quantities.items() if n)


def _hub_label(hub: dict) -> str:
    return str(hub.get("name") or hub.get("address") or hub.get("hub_id", ""))


def _cols(spec, **kwargs):
    try:
        return st.columns(spec, **kwargs)
    except TypeError:
        kwargs.pop("vertical_alignment", None)
        return st.columns(spec, **kwargs)


def _user_name(current_user: dict) -> str:
    for key in ("display_name", "name", "full_name", "username", "user_id"):
        if current_user.get(key):
            return str(current_user[key])
    return "Operator"


def _flash(kind: str, message: str) -> None:
    st.session_state[FLASH_KEY] = (kind, message)


def _show_flash() -> None:
    flash = st.session_state.pop(FLASH_KEY, None)
    if flash:
        {"success": st.success, "error": st.error, "info": st.info, "warning": st.warning}.get(
            flash[0], st.info
        )(flash[1])


# ---------------------------------------------------------------------------
# Navigation
# ---------------------------------------------------------------------------

def _go(page: str, hub_id: str | None = None, **extra) -> None:
    st.session_state[PAGE_KEY] = page
    st.session_state[PENDING_PAGE_KEY] = page
    if page == "dispatch":
        st.session_state[NAV_REQUEST_KEY] = "Điều chuyển xe"
    elif page == "incidents":
        st.session_state[NAV_REQUEST_KEY] = "Sự cố"
    elif page in ("overview", "hub"):
        st.session_state[NAV_REQUEST_KEY] = "Tổng quan mạng lưới"
    if hub_id is not None:
        st.session_state[HUB_KEY] = hub_id
    st.session_state[NAV_KEY] = PAGES.get(page, PAGES["overview"])
    for key, value in extra.items():
        st.session_state[key] = value


def _on_nav_change() -> None:
    label = st.session_state.get(NAV_KEY)
    st.session_state[PAGE_KEY] = next(
        (k for k, v in PAGES.items() if v == label), "overview"
    )


def _go_other(label: str, hub_id: str | None = None) -> None:
    if hub_id:
        st.session_state["sub04_selected_hub"] = hub_id
    st.session_state[NAV_REQUEST_KEY] = label


def _follow(target: str, hub_id: str | None = None) -> None:
    if target.startswith("other:"):
        _go_other(target.split(":", 1)[1], hub_id=hub_id)
    elif target == "dispatch":
        _go(target, sub05_tgt=hub_id)
    else:
        _go(target, hub_id)


# ---------------------------------------------------------------------------
# Reusable HTML pieces
# ---------------------------------------------------------------------------

def _metric_card(title: str, value, sub: str, tone: str = "plain") -> str:
    return (
        f'<div class="s5-card s5-m-{tone}"><div class="s5-m-t">{esc(title)}</div>'
        f'<div class="s5-m-n">{esc(value)}</div><div class="s5-m-s">{esc(sub)}</div></div>'
    )


def _incident_metric_card(
    title: str, value, border: str, num_color: str, title_color: str, dot_color: str
) -> str:
    return (
        f'<div class="s5-inc-card" style="border-color:{border}">'
        f'<div class="s5-inc-head">'
        f'<span class="s5-m-t" style="color:{title_color}">{esc(title)}</span>'
        f'<span class="s5-dot" style="background:{dot_color}"></span>'
        f"</div>"
        f'<div class="s5-inc-n" style="color:{num_color}">{esc(value)}</div>'
        f"</div>"
    )


def _bar(label: str, m: dict, near_text: str, stale: bool) -> str:
    cls = "s5-old" if stale else ("s5-bad" if m["near"] else "s5-ok")
    note = ""
    if stale:
        note = '<div class="s5-note s5-note-old">Dữ liệu có thể cũ</div>'
    elif m["near"] and m.get("unassigned") == 0:
        cls = "s5-old"
        text = "Lệnh bổ sung cần đối soát" if m["uncovered"] else "Đã có lệnh bổ sung"
        note = f'<div class="s5-note s5-note-old">{text}</div>'
    elif m["near"]:
        note = f'<div class="s5-note s5-note-bad">Near Capacity · {esc(near_text)}</div>'
    return (
        f'<div><div class="s5-bar-head"><span>{esc(label)}</span>'
        f'<b>{m["free"]}/{m["total"]} · {m["pct"]}%</b></div>'
        f'<div class="s5-bar"><span class="{cls}" style="width:{m["pct"]}%"></span></div>{note}</div>'
    )


def _sensor_metric(free: int, total: int) -> dict:
    pct = round(free / total * 100) if total else 0
    return {
        "free": free,
        "total": total,
        "pct": pct,
        "near": total > 0 and free / total <= service.NEAR_CAPACITY_FREE_RATIO,
    }


# ---------------------------------------------------------------------------
# Page: Tổng quan mạng lưới
# ---------------------------------------------------------------------------

def _page_overview(data: dict, user: str) -> None:
    totals = data["totals"]
    sync = sensor_service.get_refresh_status()
    sensor_summaries = sensor_service.get_hub_summaries()
    vehicle_metrics = sensor_service.get_operational_vehicle_metrics()
    charger_metrics = sensor_service.get_operational_charger_metrics()
    api_vehicle_total = sum(
        metric["vehicle_total"] for metric in vehicle_metrics.values() if metric["source"] == "GBFS"
    )
    api_vehicle_available = sum(
        metric["available_vehicles"] for metric in vehicle_metrics.values() if metric["source"] == "GBFS"
    )
    api_vehicle_reserved = sum(
        metric["reserved_vehicles"] for metric in vehicle_metrics.values() if metric["source"] == "GBFS"
    )
    api_connector_total = sum(
        metric["connector_total"] for metric in charger_metrics.values()
        if metric["source"] == "Plug Charging"
    )
    api_connector_available = sum(
        metric["available_connectors"] for metric in charger_metrics.values()
        if metric["source"] == "Plug Charging"
    )
    has_api_snapshot = bool(api_vehicle_total or api_connector_total)
    if has_api_snapshot:
        display_near_count = sum(
            1 for hub in data["hubs"]
            if (
                hub["parking"]["near"]
                or sensor_summaries.get(hub["hub_id"], {}).get("vehicles_near", False)
                or sensor_summaries.get(hub["hub_id"], {}).get("connectors_near", False)
            )
        )
        display_stale_count = sum(
            not sensor_summaries.get(hub["hub_id"], {}).get("fresh", False)
            for hub in data["hubs"]
        )
    else:
        display_near_count = data["near_capacity_count"]
        display_stale_count = data["stale_count"]

    title_col, right_col = _cols([4.6, 5.4], vertical_alignment="center")
    with title_col:
        st.markdown(
            f'<div class="s5-eyebrow">Xin chào, {esc(user)}</div>'
            '<div class="s5-page-title">Tổng quan mạng lưới</div>',
            unsafe_allow_html=True,
        )
        _render_api_status_caption()
    with right_col:
        badges = []
        if display_near_count:
            badges.append(_pill(f"{display_near_count} Hub gần đầy", "red"))
        if display_stale_count:
            badges.append(_pill(f"{display_stale_count} Hub dữ liệu trễ", "amber"))
        with st.container(key="s5_ov_bar"):
            b_col, btn_col = _cols([0.8, 1.2], vertical_alignment="center", gap="small")
            with b_col:
                if badges:
                    st.markdown(
                        '<div class="s5-overview-badges">' + "".join(badges) + "</div>",
                        unsafe_allow_html=True,
                    )
            with btn_col:
                refresh_col, whatif_col = _cols([1.25, 1], vertical_alignment="center", gap="small")
                with refresh_col:
                    if st.button(
                        "↻ Cập nhật API",
                        key="s5_refresh_api_header",
                        disabled=sync.get("last_result") == "running",
                        help="Lấy ngay snapshot GBFS và Plug Charging",
                        **_FULL,
                    ):
                        started = schedule_sensor_refresh(force=True)
                        st.session_state["s5_sensor_api_flash"] = {"started": started}
                with whatif_col:
                    st.button(
                        "Chạy What-if →",
                        type="primary",
                        key="sub05_whatif",
                        on_click=_go_other,
                        args=("What-if Simulation",),
                        **_FULL,
                    )

    _render_live_operator_inventory(user)

    with st.container(border=True, key="s5_panel_alerts"):
        st.markdown('<div class="s5-h">Cảnh báo &amp; theo dõi</div>', unsafe_allow_html=True)
        if not data["alerts"]:
            st.markdown(
                '<div class="s5-empty-alert">Hiện không có cảnh báo nào cần xử lý.</div>',
                unsafe_allow_html=True,
            )
        for index, alert in enumerate(data["alerts"]):
            tone = "bad" if alert["kind"] == "incident" else "warn"
            with st.container(key=f"s5_alert_{tone}_{index}"):
                text_col, action_col = _cols([7.8, 2.2], vertical_alignment="center")
                label, target = {
                    "dispatch": ("Điều chuyển xe →", "dispatch"),
                    "track_dispatch": ("Theo dõi xe đến →", "hub"),
                    "review_dispatch": ("Kiểm tra lệnh →", "hub"),
                    "hub": ("Xem trạm →", "hub"),
                    "charging": ("Xem trụ sạc →", "other:Giám sát tài nguyên sạc"),
                    "incidents": ("Xử lý sự cố →", "incidents"),
                }[alert["action"]]
                body = esc(alert["detail"])
                if alert["kind"] != "incident":
                    body = f'<b>{esc(alert["hub_name"])}</b> {body}'
                text_col.markdown(f'<div class="s5-alert-txt">{body}</div>', unsafe_allow_html=True)
                action_col.button(
                    label,
                    key=f"sub05_alert_{tone}_{index}",
                    on_click=_follow,
                    args=(target, alert["hub_id"]),
                    **_FULL,
                )

    with st.expander("Dữ liệu sensor · luồng thu thập", expanded=False):
        feed = sensor_service.get_feed()
        st.caption("GBFS + Plug Charging → mẫu ngẫu nhiên 5% gán vào Hub Việt Nam → Telemetry → CSV · tự làm mới mỗi 3 phút, giãn nhịp khi API lỗi")
        sync = sensor_service.get_refresh_status()
        if sync.get("last_result") == "failure":
            st.warning(
                f"Lần gọi API gần nhất thất bại lúc {sync.get('last_attempt_at') or '—'}; "
                f"dự kiến thử lại {sync.get('next_attempt_at') or '—'}."
            )
        elif sync.get("last_success_at"):
            st.success(f"Lần lấy snapshot API thành công gần nhất: {sync['last_success_at']}.")
        elif sync.get("last_result") == "running":
            st.info("Đang chờ các API trả dữ liệu; giao diện không bị khóa.")
        for provider, message in sync.get("last_sources", {}).items():
            st.caption(f"{provider}: {message}")
        if sync.get("last_received") is not None:
            st.caption(
                f"Lượt gần nhất: nhận {sync['last_received']} · "
                f"đã chuẩn hóa {sync.get('last_accepted', 0)} bản tin."
            )
        left, _ = st.columns([2, 5], vertical_alignment="center")
        left.metric("Bản tin đã nhận", feed["total"])
        st.caption("Snapshot API được ghi tự động sau mỗi lần cập nhật; không dùng 50 xe seed làm snapshot GBFS.")
        api_result = st.session_state.pop("s5_sensor_api_flash", None)
        if api_result:
            if api_result["started"]:
                st.info("Đang lấy dữ liệu API ở nền; giao diện sẽ tiếp tục hiển thị snapshot gần nhất.")
            else:
                st.info("Một lượt làm mới khác đang chạy; sẽ dùng chung kết quả khi hoàn tất.")
        st.caption(f"Hub nội bộ giữ nguyên: {feed['hubs']} · bản tin đã ánh xạ: {feed['mapped_events']} · nhận gần nhất: {feed['latest_at'] or 'chưa thu thập'} · CSV: data/sensor_telemetry_log.csv")
        st.download_button(
            "Tải CSV telemetry",
            data=sensor_service.get_csv_content(),
            file_name="sensor_telemetry_log.csv",
            mime="text/csv",
            disabled=feed["total"] == 0,
            key="s5_download_sensor_csv",
        )
        if feed["events"]:
            import pandas as pd

            rows = [{
                "Hệ thống nhận lúc": event["received_at"],
                "Sensor ghi nhận lúc": event["observed_at"],
                "Sensor": event["sensor_id"],
                "Hub nội bộ": event.get("hub_id") or "Chưa ánh xạ",
                "Hub nguồn": event.get("source_hub_id") or "—",
                "Đối tượng": event["entity_id"],
                "Chỉ số": event["metric"],
                "Giá trị": f"{event['value']} {event['unit']}",
                "Chất lượng": event["quality"],
                "Nguồn": event["source"],
            } for event in feed["events"]]
            st.dataframe(pd.DataFrame(rows), hide_index=True, use_container_width=True)
        else:
            st.info("Chưa có bản tin. Cấu hình nguồn API trong .streamlit/secrets.toml rồi bấm Làm mới dữ liệu API.")

# ---------------------------------------------------------------------------
@st.fragment(run_every=2.0)
def _render_live_operator_inventory(user: str) -> None:
    """Refresh only live fleet and charger counts, leaving the Operator page shell stable."""
    data = service.get_network_dashboard()
    totals = data["totals"]
    sensor_summaries = sensor_service.get_hub_summaries()
    vehicle_metrics = sensor_service.get_operational_vehicle_metrics()
    charger_metrics = sensor_service.get_operational_charger_metrics()
    api_vehicle_total = sum(
        item["vehicle_total"] for item in vehicle_metrics.values() if item["source"] == "GBFS"
    )
    api_vehicle_available = sum(
        item["available_vehicles"] for item in vehicle_metrics.values() if item["source"] == "GBFS"
    )
    api_vehicle_reserved = sum(
        item["reserved_vehicles"] for item in vehicle_metrics.values() if item["source"] == "GBFS"
    )
    api_connector_total = sum(
        item["connector_total"] for item in charger_metrics.values() if item["source"] == "Plug Charging"
    )
    api_connector_available = sum(
        item["available_connectors"] for item in charger_metrics.values()
        if item["source"] == "Plug Charging"
    )

    if api_vehicle_total or api_connector_total:
        cards = [
            ("Xe API khả dụng", api_vehicle_available, f"GBFS · tổng {api_vehicle_total} xe", "lime"),
            ("Xe API đặt trước", api_vehicle_reserved, "GBFS + lượt đặt trong hệ thống", "blue"),
            ("Trụ sạc rảnh", api_connector_available, f"Plug Charging · tổng {api_connector_total} trụ", "green"),
            ("Trụ sạc bận / lỗi", api_connector_total - api_connector_available, "Plug Charging · trạng thái khác rảnh", "red"),
            ("Điều chuyển", totals["transiting"], "TRANSITING · vận hành nội bộ", "plain"),
        ]
    else:
        local_total = sum(item["vehicle_total"] for item in vehicle_metrics.values())
        local_available = sum(item["available_vehicles"] for item in vehicle_metrics.values())
        local_reserved = sum(item["reserved_vehicles"] for item in vehicle_metrics.values())
        cards = [
            ("Khả dụng", local_available, f"AVAILABLE · trên tổng {local_total} xe", "lime"),
            ("Đang dùng", totals["in_use"], "IN_USE", "plain"),
            ("Đã đặt", local_reserved, "Trong số xe khả dụng", "blue"),
            ("Sự cố", totals["unavailable"], "UNAVAILABLE", "red"),
            ("Điều chuyển", totals["transiting"], "TRANSITING", "green"),
        ]
    columns = st.columns(5)
    for column, (label, value, foot, tone) in zip(columns, cards):
        column.markdown(_metric_card(label, value, foot, tone), unsafe_allow_html=True)

    with st.container(border=True, key="s5_panel_hubs"):
        head_left, head_right = st.columns([3, 2])
        head_left.markdown('<div class="s5-h">Trạng thái từng Hub</div>', unsafe_allow_html=True)
        head_right.markdown(
            f'<div class="s5-sub" style="text-align:right">Near Capacity: ≤ '
            f'{round(service.NEAR_CAPACITY_FREE_RATIO * 100)}% khả dụng</div>',
            unsafe_allow_html=True,
        )
        for index, hub in enumerate(data["hubs"], start=1):
            sample = sensor_summaries.get(hub["hub_id"])
            vehicle = vehicle_metrics[hub["hub_id"]]
            charger = charger_metrics[hub["hub_id"]]
            vehicle_metric = _sensor_metric(vehicle["available_vehicles"], vehicle["vehicle_total"])
            charger_metric = _sensor_metric(charger["available_connectors"], charger["connector_total"])
            near = bool(hub["parking"]["near"] or vehicle_metric["near"] or charger_metric["near"])
            vehicle_stale = (
                not vehicle["fresh"] if vehicle["source"] == "GBFS" else hub["stale"]
            )
            charger_stale = (
                not charger["fresh"]
                if charger["source"] == "Plug Charging"
                else not hub["charging"]["reliable"]
            )
            stale = bool(hub["stale"] or (sample and not sample["fresh"]))
            state_class = "stale" if stale else "near" if near else "normal"
            safe_id = "".join(ch if ch.isalnum() else "_" for ch in hub["hub_id"])
            with st.container(key=f"s5_hubcard_{state_class}_{safe_id}"):
                left_col, right_col = st.columns([0.95, 4.35], gap="small")
                c_idx, c_name = left_col.columns([0.4, 1.2], gap="small")
                c_idx.markdown(f'<span class="s5-idx">{index}</span>', unsafe_allow_html=True)
                if c_name.button(_hub_label(hub), key=f"sub05_open_{hub['hub_id']}", **_FULL):
                    _go("hub", hub["hub_id"])
                    st.rerun()
                if sample and not sample["fresh"]:
                    badge = _pill("API snapshot cũ", "amber")
                elif hub["stale"]:
                    badge = (
                        _pill("Disconnected", "red")
                        if hub.get("data_validity") == "DISCONNECTED"
                        else _pill("Dữ liệu trễ", "amber")
                    )
                else:
                    badge = _pill("Near Capacity", "red") if near else ""
                right_col.markdown(
                    '<div class="s5-bars-grid">'
                    + _bar("Xe GBFS khả dụng" if vehicle["source"] == "GBFS" else "Xe khả dụng", vehicle_metric, "sắp hết xe", vehicle_stale)
                    + _bar("Chỗ đỗ trống", hub["parking"], "sắp hết chỗ đỗ", hub["stale"])
                    + _bar("Trụ sạc rảnh", charger_metric, "sắp hết trụ sạc", charger_stale)
                    + f'<div class="s5-bars-badge">{badge}</div></div>',
                    unsafe_allow_html=True,
                )
                if sample:
                    details = []
                    if sample["vehicle_total"]:
                        details.append(f"xe API {vehicle['available_vehicles']}/{vehicle['vehicle_total']} khả dụng")
                        if vehicle["local_reserved_vehicles"]:
                            details.append(f"{vehicle['local_reserved_vehicles']} lượt đặt đang giữ xe")
                    if sample["battery_average"] is not None:
                        details.append(f"pin TB {sample['battery_average']}%")
                    if charger["connector_total"]:
                        details.append(f"trụ sạc {charger['available_connectors']}/{charger['connector_total']} rảnh")
                    if sample.get("latest_at"):
                        details.append(f"cập nhật {sample['latest_at']}")
                    freshness_label = "API mới" if sample["fresh"] else "API mẫu đã cũ"
                    freshness_color = "#527A18" if sample["fresh"] else "#9A6700"
                    right_col.markdown(
                        '<div style="margin-top:8px;padding:6px 10px;border:1px solid #DDE9C5;'
                        'border-radius:8px;background:#F7FAF0;color:#334155;font-size:.78rem;">'
                        f'<b style="color:{freshness_color}">● {freshness_label}</b>'
                        f' &nbsp;·&nbsp; {esc(" · ".join(details))}</div>',
                        unsafe_allow_html=True,
                    )


@st.fragment(run_every=2.0)
def _render_api_status_caption() -> None:
    sync = sensor_service.get_refresh_status()
    if sync.get("last_result") == "running":
        finished = list(sync.get("last_sources", {}))
        progress = f" · xong {', '.join(finished)}" if finished else ""
        st.caption(f"Đang lấy snapshot GBFS + Plug Charging…{progress}")
    elif sync.get("last_success_at"):
        received = sync.get("last_received")
        accepted = sync.get("last_accepted")
        counts = f" · nhận {received}, chuẩn hóa {accepted} bản tin" if received is not None else ""
        st.caption(f"API cập nhật gần nhất: {sync['last_success_at']}{counts}")
    elif sync.get("last_result") == "failure":
        st.caption("Lần cập nhật API gần nhất thất bại; xem chi tiết trong Dữ liệu sensor.")
    else:
        st.caption("Chưa có snapshot API thành công.")


# Page: chi tiết Hub
# ---------------------------------------------------------------------------

def _page_hub(hub_id: str) -> None:
    d = service.get_hub_detail(hub_id)
    if d is None:
        st.error("Không tìm thấy Hub.")
        st.button("← Quay lại", on_click=_go, args=("overview",), key="sub05_back_missing")
        return
    s = d["summary"]

    c_back, c_title, c_pill = _cols([0.45, 8.55, 5.5], vertical_alignment="center")
    c_back.button("‹", key="sub05_back", on_click=_go, args=("overview",))
    with c_title:
        st.markdown(
            '<div class="s5-eyebrow">Tổng quan mạng lưới</div>'
            f'<div class="s5-page-title">{esc(_hub_label(s))}</div>',
            unsafe_allow_html=True,
        )
    with c_pill:
        if s["stale"]:
            lbl = "Disconnected" if s.get("data_validity") == "DISCONNECTED" else "Dữ liệu trễ"
            st.markdown(f'<div style="text-align:right">{_pill(lbl, "amber")}</div>', unsafe_allow_html=True)
        elif s["near"]:
            parts = " & ".join(f"{FLAG_TEXT[f]} ({s[f]['pct']}%)" for f in s["near_flags"])
            st.markdown(
                f'<div style="text-align:right">{_pill("Near Capacity: " + parts, "red")}</div>',
                unsafe_allow_html=True,
            )

    v, p, c = s["vehicles"], s["parking"], s["charging"]
    stats = [
        ("Xe khả dụng", v, f"/ {v['total']} xe ({v['pct']}%)"),
        ("Chỗ đỗ xe còn trống", p, f"/ {p['total']} chỗ ({d['parking_occupied_pct']}% đã dùng, giữ hoặc khóa)"),
        ("Cổng sạc sẵn sàng", c, f"/ {c['total']} cổng ({c['pct']}%)"),
    ]
    stat_html = '<div class="s5-hub-stats">'
    for title, m, tail in stats:
        num_cls = "s5-bad-text" if m["near"] else ""
        stat_html += (
            f'<div class="s5-hub-stat">'
            f'<div class="s5-m-t" style="margin-bottom:6px">{esc(title)}</div>'
            f'<div><span class="s5-stat-n {num_cls}">{m["free"]}</span> '
            f'<span class="s5-sub">{esc(tail)}</span></div></div>'
        )
    stat_html += "</div>"
    st.markdown(stat_html, unsafe_allow_html=True)

    left, right = st.columns([6, 4])
    with left:
        with st.container(border=True, key="s5_panel_vehicles"):
            st.markdown('<div class="s5-h">Danh sách phương tiện tại Hub</div>', unsafe_allow_html=True)
            if any(vehicle.get("sensor_sample") for vehicle in d["vehicles"]):
                st.caption(
                    f"{len(d['vehicles'])} xe được chọn ngẫu nhiên (xấp xỉ 5%) từ snapshot GBFS · "
                    "số lượng sẽ đổi theo API · Hub Việt Nam được giữ nguyên."
                )
            widths = [1.5, 1.9, 1.7, 1.3, 1.8, 1.7]
            with st.container(key="s5_veh_head"):
                head = st.columns(widths)
                for col, text in zip(head, ["MÃ XE", "LOẠI XE", "VỊ TRÍ ĐỖ", "PIN / TẦM HOẠT ĐỘNG", "TRẠNG THÁI", ""]):
                    col.markdown(f'<div class="s5-thead">{text}</div>', unsafe_allow_html=True)
            st.markdown('<hr class="s5-thead-line">', unsafe_allow_html=True)
            if not d["vehicles"]:
                st.caption("Hub chưa có xe.")
            vehicles = d["vehicles"]
            for idx, veh in enumerate(vehicles):
                bad = veh["status"] == "UNAVAILABLE"
                row_key = f"s5_veh_bad_{veh['vehicle_id']}" if bad else f"s5_veh_ok_{veh['vehicle_id']}"
                with st.container(key=row_key):
                    row = _cols(widths, vertical_alignment="center")
                    color = "#be123c" if bad else "#111827"
                    row[0].markdown(
                        f'<div class="s5-cell" style="font-weight:600;color:{color}">{esc(veh["vehicle_id"])}</div>',
                        unsafe_allow_html=True,
                    )
                    row[1].markdown(
                        f'<div class="s5-cell">{esc(_type_label(veh["vehicle_type"]))}</div>',
                        unsafe_allow_html=True,
                    )
                    row[2].markdown(
                        f'<div class="s5-cell">{esc(veh["location"])}</div>',
                        unsafe_allow_html=True,
                    )
                    battery_display = (
                        f"{veh['battery_level']}%"
                        if veh.get("battery_level") is not None else "—"
                    )
                    if veh.get("sensor_range_meters") is not None:
                        battery_display += f" · {veh['sensor_range_meters'] / 1000:.1f} km"
                    row[3].markdown(
                        f'<div class="s5-cell" style="font-weight:600">'
                        f'{battery_display}</div>',
                        unsafe_allow_html=True,
                    )
                    row[4].markdown(
                        f'<div class="s5-cell">{_pill(veh["status"], STATUS_TONE.get(veh["status"], "gray"))}</div>',
                        unsafe_allow_html=True,
                    )
                    if bad and not veh.get("sensor_sample"):
                        row[5].button(
                            "Xử lý sự cố",
                            key=f"sub05_fix_{veh['vehicle_id']}",
                            on_click=_go,
                            args=("incidents",),
                            kwargs={PREFILL_KEY: veh["vehicle_id"], SHOW_FORM_KEY: True},
                            **_FULL,
                        )
                next_is_bad = idx + 1 < len(vehicles) and vehicles[idx + 1]["status"] == "UNAVAILABLE"
                if idx < len(vehicles) - 1 and not bad and not next_is_bad:
                    st.markdown('<hr class="s5-sep">', unsafe_allow_html=True)

    with right:
        with st.container(border=True, key="s5_panel_points"):
            st.markdown('<div class="s5-h">Trạng thái các cổng sạc</div>', unsafe_allow_html=True)
            if any(point.get("sensor_sample") for point in d["charging_points"]):
                st.caption(
                    f"{len(d['charging_points'])} EVSE mẫu ngẫu nhiên từ Plug Charging · "
                    "đã quy đổi theo cùng tỷ lệ với đội xe GBFS."
                )
            if d["charging_points"]:
                chips = '<div class="s5-chips">'
                for pt in d["charging_points"]:
                    text, tone = POINT_TEXT.get(pt["status"], (pt["status"], "gray"))
                    chips += f'<span class="s5-chip s5-{tone}">{esc(pt["label"])}<b>{esc(text)}</b></span>'
                chips += "</div>"
                st.markdown(chips, unsafe_allow_html=True)
            else:
                st.markdown('<div class="s5-sub">Hub chưa có cổng sạc.</div>', unsafe_allow_html=True)

        with st.container(border=True, key="s5_panel_incoming"):
            st.markdown('<div class="s5-h">Lệnh điều chuyển đang đến</div>', unsafe_allow_html=True)
            if not d["incoming_orders"]:
                st.caption("Không có lệnh điều chuyển nào đang đến Hub này.")
            for o in d["incoming_orders"]:
                text, tone = ORDER_TEXT.get(o["status"], (o["status"], "gray"))
                transiting = o["status"] == service.DISPATCH_TRANSITING
                note = "Đang giữ ô tiếp nhận"
                if transiting:
                    eta = _fmt_dt(o["eta"], " ")[-8:-3]
                    note = f"Dự kiến đến {eta}" if o["eta"] else "Chưa có giờ dự kiến đến"
                    if o["eta"] and not o["minutes_left"]:
                        note += " · Chờ xác nhận đến"
                st.markdown(
                    f'<div class="s5-box"><div style="text-align:right">{_pill(text, tone)}</div>'
                    f'<div style="display:flex;justify-content:space-between;margin-top:6px">'
                    f'<span><b>{esc(o["order_id"])}</b> · {esc(o["source_name"])}</span>'
                    f'<span>{esc(_qty_text(o["quantities"]))}</span></div>'
                    f'<div class="s5-dim" style="margin-top:6px">{esc(note)}</div></div>',
                    unsafe_allow_html=True,
                )
                if problem := o.get("dispatch_problem"):
                    st.caption(f"Cần kiểm tra · {problem}")
                if transiting:
                    st.button(
                        "Xác nhận đã đến",
                        key=f"sub05_arrive_{o['order_id']}",
                        on_click=_complete_order,
                        args=(o["order_id"],),
                    )

        with st.container(border=True, key="s5_panel_hub_inc"):
            st.markdown('<div class="s5-h">Sự cố cần can thiệp</div>', unsafe_allow_html=True)
            if not d["incidents"]:
                st.caption("Hub không có sự cố đang mở.")
            for inc in d["incidents"]:
                with st.container(key=f"s5_hub_inc_{inc['incident_id']}"):
                    c_t, c_b = _cols([3.2, 1.5], vertical_alignment="center")
                    c_t.markdown(
                        f'<div style="font-size:.88rem;color:#9f1239;font-weight:500">'
                        f'<b>{esc(inc["resource_label"])}</b>: {esc(inc["description"])}</div>',
                        unsafe_allow_html=True,
                    )
                    c_b.button(
                        "Báo kỹ thuật",
                        key=f"sub05_hubinc_{inc['incident_id']}",
                        on_click=_go,
                        args=("incidents",),
                        kwargs={PREFILL_KEY: inc["resource_id"], SHOW_FORM_KEY: True},
                        **_FULL,
                    )

        st.button(
            "+ Tạo thêm lệnh điều chuyển xe đến Hub này",
            type="primary",
            key="sub05_new_dispatch_here",
            on_click=_go,
            args=("dispatch",),
            kwargs={"sub05_tgt": hub_id},
            **_FULL,
        )


# ---------------------------------------------------------------------------
# Page: Điều chuyển xe
# ---------------------------------------------------------------------------

def _complete_order(order_id: str) -> None:
    result = service.complete_dispatch_order(order_id)
    _flash("success" if result["ok"] else "error", result["message"])


def _depart_order(order_id: str) -> None:
    result = service.depart_dispatch_order(order_id)
    _flash("success" if result["ok"] else "error", result["message"])


def _cancel_order(order_id: str) -> None:
    result = service.cancel_dispatch_order(order_id)
    _flash("success" if result["ok"] else "error", result["message"])


def _page_dispatch(data: dict, user: str) -> None:
    st.markdown('<div class="s5-page-title">Điều chuyển xe</div>', unsafe_allow_html=True)
    hubs = {h["hub_id"]: _hub_label(h) for h in data["hubs"]}
    unreliable_hubs = {h["hub_id"] for h in data["hubs"] if h["stale"]}
    ids = list(hubs)
    recommendation = st.session_state.get("sub05_dispatch_recommendation")
    if recommendation:
        st.caption(f"Đề xuất What-if đã điền sẵn: {recommendation} · Operator có thể chỉnh trước khi xác nhận.")

    with st.container(border=True, key="s5_panel_dispatch_form"):
        st.markdown(
            '<div class="s5-h"><span style="color:#789c28;margin-right:6px">●</span> Tạo lệnh điều chuyển xe</div>',
            unsafe_allow_html=True,
        )
        if len(ids) > 1:
            st.session_state.setdefault("sub05_tgt", ids[1])

        c_src, c_arr, c_tgt, c_qty, c_btn = _cols([2.35, 0.25, 2.35, 2.1, 1.35], vertical_alignment="top")

        with c_src:
            st.markdown('<div class="s5-field-lbl">HUB NGUỒN (TRẠM XUẤT XE) *</div>', unsafe_allow_html=True)
            src = st.selectbox(
                "HUB NGUỒN (TRẠM XUẤT XE) *",
                ids,
                format_func=hubs.get,
                key="sub05_src",
                label_visibility="collapsed",
            )
        with c_arr:
            st.markdown('<div class="s5-field-lbl"></div>', unsafe_allow_html=True)
            st.markdown(
                '<div style="height:42px;display:flex;align-items:center;'
                'justify-content:center;color:#789c28;font-size:1.3rem;font-weight:600">→</div>',
                unsafe_allow_html=True,
            )
        with c_tgt:
            st.markdown('<div class="s5-field-lbl">HUB ĐÍCH (TRẠM NHẬN XE) *</div>', unsafe_allow_html=True)
            tgt = st.selectbox(
                "HUB ĐÍCH (TRẠM NHẬN XE) *",
                ids,
                format_func=hubs.get,
                key="sub05_tgt",
                label_visibility="collapsed",
            )

        info = service.get_transferable_vehicles(src)
        cap = service.get_receiving_capacity(tgt)
        by_type = " · ".join(
            f"{n} {_type_label(t).lower()}" for t, n in info["by_type"].items()
        )
        held_note = (
            f" · {info['held_for_reservations']} xe đang giữ cho đặt trước"
            if info["held_for_reservations"]
            else ""
        )
        incoming_note = f" · {cap['incoming']} xe đã có lệnh đến" if cap["incoming"] else ""
        c_src.markdown(
            f'<div class="s5-field-sub">Khả dụng: <b>{info["max_transferable"]} xe</b> '
            f'({esc(by_type or "không có xe")}){esc(held_note)}</div>',
            unsafe_allow_html=True,
        )
        c_tgt.markdown(
            f'<div class="s5-field-sub">Có thể tiếp nhận: <b>{cap["can_receive"]} chỗ</b> '
            f'({cap["free_spaces"]} ô còn trống, gồm ô đã giữ cho điều chuyển{esc(incoming_note)})</div>',
            unsafe_allow_html=True,
        )

        quantities: dict[str, int] = {}
        qty_keys = []
        short_labels = {"ELECTRIC_BICYCLE": "Xe đạp", "ELECTRIC_MOTORCYCLE": "Xe máy"}
        with c_qty:
            st.markdown('<div class="s5-field-lbl">SỐ LƯỢNG ĐIỀU CHUYỂN THEO LOẠI</div>', unsafe_allow_html=True)
            q_cols = st.columns(len(service.VEHICLE_TYPE_LABELS), gap="small")
            for col, (vtype, label) in zip(q_cols, service.VEHICLE_TYPE_LABELS.items()):
                max_v = min(info["by_type"].get(vtype, 0), info["max_transferable"])
                key = f"sub05_qty_{src}_{vtype}"
                qty_keys.append(key)
                if st.session_state.get(key, 0) > max_v:
                    st.session_state[key] = max_v
                short = short_labels.get(vtype, label)
                quantities[vtype] = col.number_input(
                    short,
                    min_value=0,
                    max_value=max_v,
                    step=1,
                    key=key,
                    disabled=max_v == 0,
                    label_visibility="collapsed",
                )
                col.markdown(
                    f'<div class="s5-field-sub"><b>{esc(short)}</b> · Tối đa {max_v}</div>',
                    unsafe_allow_html=True,
                )

        total = sum(quantities.values())
        beyond_source = total > info["max_transferable"]
        beyond_destination = total > cap["can_receive"]
        connection_unreliable = bool({src, tgt} & unreliable_hubs)
        with c_btn:
            st.markdown('<div class="s5-field-lbl"></div>', unsafe_allow_html=True)
            confirm = st.button(
                "Xác nhận điều phối",
                type="primary",
                key="sub05_confirm",
                disabled=total == 0 or src == tgt or beyond_source or beyond_destination or connection_unreliable,
                **_FULL,
            )

        if src == tgt:
            st.warning("Hub nguồn và Hub đích phải khác nhau.")
        if connection_unreliable:
            st.warning("Dữ liệu trạm nguồn hoặc trạm đích chưa đáng tin cậy. Hãy chờ dữ liệu mới.")
        if beyond_source:
            st.warning(f"Số lượng vượt quá {info['max_transferable']} xe khả dụng tại Hub nguồn.")
        if beyond_destination:
            st.warning(f"Số lượng vượt quá {cap['can_receive']} chỗ trống có thể tiếp nhận tại Hub đích.")
        if confirm:
            result = service.create_dispatch_order(
                src, tgt, quantities=quantities, created_by=user
            )
            _flash("success" if result["ok"] else "error", result["message"])
            if result["ok"]:
                for key in qty_keys:
                    st.session_state.pop(key, None)
                st.session_state.pop("sub05_dispatch_recommendation", None)
            st.rerun()

    orders = service.get_dispatch_orders()
    with st.container(border=True, key="s5_panel_dispatch_log"):
        head_l, head_r = _cols([4, 1.2], vertical_alignment="center")
        head_l.markdown(
            '<div class="s5-h" style="margin:0">Nhật ký & tiến độ các lệnh điều chuyển phương tiện</div>',
            unsafe_allow_html=True,
        )
        head_r.markdown(
            f'<div style="text-align:right">{_pill(f"Tổng cộng: {len(orders)} lệnh", "gray")}</div>',
            unsafe_allow_html=True,
        )
        with st.container(border=True, key="s5_panel_dispatch_table"):
            widths = [2.0, 2.2, 2.2, 2.6, 1.6, 1.8]
            head = st.columns(widths)
            for col, text in zip(
                head,
                ["THỜI ĐIỂM TẠO", "HUB NGUỒN (XUẤT XE)", "HUB ĐÍCH (NHẬN XE)", "SỐ LƯỢNG THEO LOẠI", "TRẠNG THÁI VẬN CHUYỂN", ""],
            ):
                col.markdown(f'<div class="s5-thead">{text}</div>', unsafe_allow_html=True)
            st.markdown('<hr class="s5-thead-line">', unsafe_allow_html=True)
            if not orders:
                st.markdown(
                    '<div class="s5-dim" style="padding:4px 0">Chưa có lệnh điều chuyển nào.</div>',
                    unsafe_allow_html=True,
                )
            for idx, o in enumerate(orders):
                row = _cols(widths, vertical_alignment="center")
                row[0].markdown(
                    f'<div class="s5-cell"><b>{esc(o["order_id"])}</b>'
                    f'<div class="s5-dim">{esc(_fmt_dt(o["created_at"]))}</div></div>',
                    unsafe_allow_html=True,
                )
                row[1].markdown(f'<div class="s5-cell s5-strong">{esc(hubs.get(o["source_hub_id"], o["source_hub_id"]))}</div>', unsafe_allow_html=True)
                row[2].markdown(f'<div class="s5-cell s5-strong">{esc(hubs.get(o["target_hub_id"], o["target_hub_id"]))}</div>', unsafe_allow_html=True)
                row[3].markdown(
                    f'<div class="s5-cell"><b>{len(o["vehicle_ids"])} xe</b><div class="s5-dim">{esc(_qty_text(o["quantities"]))}</div></div>',
                    unsafe_allow_html=True,
                )
                text, tone = ORDER_TEXT.get(o["status"], (o["status"], "gray"))
                row[4].markdown(f'<div class="s5-cell">{_pill(text, tone)}</div>', unsafe_allow_html=True)
                if reconciliation := o.get("arrival_reconciliation"):
                    row[4].caption(f"Chờ đối soát · {reconciliation['reason']}")
                if o["status"] == service.DISPATCH_PREPARING:
                    b1, b2 = row[5].columns(2)
                    b1.button(
                        "Xuất xe",
                        key=f"sub05_depart_{o['order_id']}",
                        on_click=_depart_order,
                        args=(o["order_id"],),
                        **_FULL,
                    )
                    b2.button(
                        "Hủy",
                        key=f"sub05_cancel_{o['order_id']}",
                        on_click=_cancel_order,
                        args=(o["order_id"],),
                        **_FULL,
                    )
                elif o["status"] == service.DISPATCH_TRANSITING:
                    row[5].button(
                        "Hoàn tất",
                        key=f"sub05_done_{o['order_id']}",
                        on_click=_complete_order,
                        args=(o["order_id"],),
                        **_FULL,
                    )
                if idx < len(orders) - 1:
                    st.markdown('<hr class="s5-sep">', unsafe_allow_html=True)

# ---------------------------------------------------------------------------
# Page: Sự cố
# ---------------------------------------------------------------------------

RESOURCE_TYPE_LABELS = {
    "VEHICLE": "Phương tiện (Xe)",
    "CHARGING_POINT": "Trụ sạc",
    "PARKING_SPACE": "Chỗ đỗ xe",
    "HUB": "Toàn Hub",
}


def _resolve(incident_id: str, user: str = "Operator") -> None:
    result = service.resolve_incident(incident_id, resolved_by=user)
    _flash("success" if result["ok"] else "error", result["message"])


def _emergency_stop(incident_id: str, user: str = "Operator") -> None:
    result = service.emergency_stop_resource_session(
        incident_id, operator_name=user, safe_stop_confirmed=True
    )
    _flash("warning" if result["ok"] else "error", result["message"])


def _clear_incident_form_state() -> None:
    for key in (
        PREFILL_KEY,
        "sub05_inc_prefilled_for",
        "sub05_inc_hub",
        "sub05_inc_rtype",
        "sub05_inc_res",
        "sub05_inc_sev",
        "sub05_inc_desc",
    ):
        st.session_state.pop(key, None)


def _toggle_form() -> None:
    opening = not st.session_state.get(SHOW_FORM_KEY, False)
    st.session_state[SHOW_FORM_KEY] = opening
    _clear_incident_form_state()


def _incident_form(user: str) -> None:
    resources = service.list_resources()
    if not resources:
        st.info("Chưa có tài nguyên nào để báo cáo sự cố.")
        return

    hubs = {h["hub_id"]: _hub_label(h) for h in service.get_network_dashboard()["hubs"]}
    hub_ids = [hid for hid in hubs if any(r["hub_id"] == hid for r in resources)]
    if not hub_ids:
        hub_ids = list(dict.fromkeys(r["hub_id"] for r in resources))

    prefill = st.session_state.get(PREFILL_KEY)
    if prefill and st.session_state.get("sub05_inc_prefilled_for") != prefill:
        match = next((r for r in resources if r["resource_id"] == prefill), None)
        if match:
            st.session_state["sub05_inc_hub"] = match["hub_id"]
            st.session_state["sub05_inc_rtype"] = match["resource_type"]
            st.session_state["sub05_inc_res"] = match["resource_id"]
            st.session_state["sub05_inc_prefilled_for"] = prefill

    if st.session_state.get("sub05_inc_hub") not in hub_ids:
        st.session_state["sub05_inc_hub"] = hub_ids[0]

    with st.container(border=True, key="s5_panel_incident_form"):
        st.markdown('<div class="s5-h">Báo cáo sự cố mới</div>', unsafe_allow_html=True)

        c1, c2 = st.columns(2)
        selected_hub = c1.selectbox(
            "1. Chọn Hub *",
            hub_ids,
            format_func=lambda hid: hubs.get(hid, hid),
            key="sub05_inc_hub",
        )

        type_order = tuple(RESOURCE_TYPE_LABELS)
        available_types = [
            t
            for t in type_order
            if any(r["hub_id"] == selected_hub and r["resource_type"] == t for r in resources)
        ]
        if st.session_state.get("sub05_inc_rtype") not in available_types:
            st.session_state["sub05_inc_rtype"] = available_types[0]

        selected_type = c2.selectbox(
            "2. Chọn loại tài nguyên *",
            available_types,
            format_func=lambda t: RESOURCE_TYPE_LABELS.get(t, t),
            key="sub05_inc_rtype",
        )

        filtered = [
            r
            for r in resources
            if r["hub_id"] == selected_hub and r["resource_type"] == selected_type
        ]
        res_ids = [r["resource_id"] for r in filtered]
        res_labels = {
            r["resource_id"]: r["label"].split(" · ")[0]
            for r in filtered
        }
        if st.session_state.get("sub05_inc_res") not in res_ids:
            st.session_state["sub05_inc_res"] = res_ids[0]

        c3, c4 = st.columns(2)
        resource_id = c3.selectbox(
            "3. Chọn tài nguyên *",
            res_ids,
            format_func=lambda rid: res_labels.get(rid, rid),
            key="sub05_inc_res",
        )
        st.session_state.setdefault("sub05_inc_sev", service.SEVERITY_MEDIUM)
        severity = c4.selectbox(
            "Mức độ sự cố *",
            list(service.SEVERITIES),
            format_func=lambda s: SEVERITY_TEXT[s].capitalize(),
            key="sub05_inc_sev",
        )

        description = st.text_area("Mô tả sự cố *", key="sub05_inc_desc")
        b_submit, b_cancel, _ = st.columns([1.2, 1.0, 4.0])
        submitted = b_submit.button(
            "Gửi báo cáo",
            type="primary",
            key="sub05_inc_submit",
            **_FULL,
        )
        if b_cancel.button("Hủy", key="sub05_inc_cancel", **_FULL):
            st.session_state[SHOW_FORM_KEY] = False
            _clear_incident_form_state()
            st.rerun()

    if submitted:
        result = service.create_or_update_incident(
            resource_id, description, severity=severity, reported_by=user
        )
        _flash("success" if result["ok"] else "error", result["message"])
        if result["ok"]:
            st.session_state[SHOW_FORM_KEY] = False
            _clear_incident_form_state()
        st.rerun()


def _page_incidents(user: str) -> None:
    st.markdown('<div class="s5-page-title">Quản lý sự cố</div>', unsafe_allow_html=True)
    sm = service.get_incident_summary()
    cols = st.columns(4)
    cards = [
        ("Tổng sự cố", sm["total"], "#e5e7eb", "#111827", "#6b7280", "#111827"),
        ("Nghiêm trọng", sm["high"], "#fecdd3", "#e11d48", "#e11d48", "#e11d48"),
        ("Trung bình", sm["medium"], "#fde68a", "#d97706", "#d97706", "#f59e0b"),
        ("Đang chờ xử lý / Nhẹ", sm["low"], "#bfdbfe", "#2563eb", "#2563eb", "#3b82f6"),
    ]
    for col, (title, value, border, num_c, title_c, dot_c) in zip(cols, cards):
        col.markdown(
            _incident_metric_card(title, value, border, num_c, title_c, dot_c),
            unsafe_allow_html=True,
        )

    with st.container(border=True, key="s5_panel_incidents"):
        c_head, c_chk, c_btn = _cols([5.8, 1.75, 1.25], vertical_alignment="center")
        c_head.markdown('<div class="s5-h" style="margin:0">Danh sách sự cố</div>', unsafe_allow_html=True)
        show_all = c_chk.checkbox("Hiện cả sự cố đã giải quyết", key="sub05_show_resolved")
        c_btn.button(
            "+ Báo cáo sự cố mới",
            type="primary",
            key="sub05_new_incident",
            on_click=_toggle_form,
            **_FULL,
        )
        if st.session_state.get(SHOW_FORM_KEY):
            _incident_form(user)

        views = service.get_incident_views(include_resolved=show_all)
        if not views:
            st.markdown(
                '<div class="s5-empty-box">Không có sự cố nào để hiển thị.</div>',
                unsafe_allow_html=True,
            )
            return

        widths = [1.85, 2.75, 1.45, 1.75, 3.2]
        head = st.columns(widths)
        headers = [
            ("THỜI GIAN & TÀI NGUYÊN", ""),
            ("MỨC ĐỘ & MÔ TẢ", ""),
            ("TRẠNG THÁI TÀI NGUYÊN", ""),
            ("ẢNH HƯỞNG NGHIỆP VỤ", ""),
            ("HÀNH ĐỘNG XỬ LÝ", " s5-thead-center"),
        ]
        for col, (text, extra_cls) in zip(head, headers):
            col.markdown(f'<div class="s5-thead{extra_cls}">{text}</div>', unsafe_allow_html=True)
        st.markdown('<hr class="s5-thead-line">', unsafe_allow_html=True)
        for idx, inc in enumerate(views):
            row = _cols(widths, vertical_alignment="center")
            row[0].markdown(
                f'<div class="s5-dim">{esc(_fmt_dt(inc["created_at"], " • "))}</div>'
                f'<div class="s5-strong" style="font-size:.98rem">{esc(inc["resource_label"])}</div>'
                f'<div class="s5-dim">{esc(inc["location"])}</div>',
                unsafe_allow_html=True,
            )
            sev = inc["severity"]
            resolved = inc["status"] == service.INCIDENT_RESOLVED
            row[1].markdown(
                f'{_pill(SEVERITY_TEXT.get(sev, sev), SEVERITY_TONE.get(sev, "gray"))}'
                f'{" " + _pill("ĐÃ GIẢI QUYẾT", "green") if resolved else ""}'
                f'<div class="s5-strong" style="margin-top:4px">{esc(inc["description"])}</div>',
                unsafe_allow_html=True,
            )
            status = inc["resource_status"]
            row[2].markdown(
                _pill(status, STATUS_TONE.get(status, "gray")) if status else '<span class="s5-dim">-</span>',
                unsafe_allow_html=True,
            )
            impact_color = (
                "#e11d48"
                if "Ảnh hưởng" in inc["impact"]
                else "#d97706"
                if "Thiếu" in inc["impact"] or "Giảm" in inc["impact"]
                else "#374151"
            )
            row[3].markdown(
                f'<div style="font-weight:600;color:{impact_color}">{esc(inc["impact"])}</div>',
                unsafe_allow_html=True,
            )
            if not resolved:
                action = inc["action"]
                b1, b2 = row[4].columns([1.05, 1.35], gap="small")
                b1.button(
                    action["label"],
                    key=f"sub05_act_{inc['incident_id']}",
                    on_click=_follow,
                    args=(action["target"], inc["hub_id"]),
                    **_FULL,
                )
                b2.button(
                    "Đánh dấu đã giải quyết",
                    key=f"sub05_res_{inc['incident_id']}",
                    on_click=_resolve,
                    args=(inc["incident_id"], user),
                    **_FULL,
                )
                if (
                    sev == service.SEVERITY_HIGH
                    and status == "IN_USE"
                    and inc["resource_type"] == "VEHICLE"
                ):
                    row[4].button(
                        "Xác nhận xe đã dừng an toàn",
                        key=f"sub05_cancel_sess_{inc['incident_id']}",
                        on_click=_emergency_stop,
                        args=(inc["incident_id"], user),
                        **_FULL,
                    )
            if idx < len(views) - 1:
                st.markdown('<hr class="s5-sep">', unsafe_allow_html=True)

# ---------------------------------------------------------------------------
# Entry point called by app.py
# ---------------------------------------------------------------------------

def render(state: dict | None = None, current_user: dict | None = None, page: str | None = None) -> None:
    current_user = current_user or {}
    st.markdown(_CSS, unsafe_allow_html=True)
    user = _user_name(current_user)
    service.refresh(operator_id=current_user.get("user_id") or user)

    with st.container(key="sub05_root"):
        st.session_state.setdefault(PAGE_KEY, "overview")
        pending_internal = st.session_state.pop(PENDING_PAGE_KEY, None)
        if pending_internal is not None:
            st.session_state[PAGE_KEY] = pending_internal
            if page is not None:
                st.session_state[EXT_PAGE_KEY] = page
        elif page is not None:
            if st.session_state.get(EXT_PAGE_KEY) != page:
                st.session_state[EXT_PAGE_KEY] = page
                st.session_state[PAGE_KEY] = page
        else:
            current = st.session_state[PAGE_KEY]
            st.session_state.setdefault(NAV_KEY, PAGES.get(current, PAGES["overview"]))
            st.radio(
                "Điều hướng SUB-05",
                list(PAGES.values()),
                key=NAV_KEY,
                horizontal=True,
                on_change=_on_nav_change,
                label_visibility="collapsed",
            )

        _show_flash()

        current = st.session_state[PAGE_KEY]
        if current == "hub":
            hub_id = st.session_state.get(HUB_KEY)
            if hub_id:
                _page_hub(hub_id)
                return
            current = "overview"

        data = service.get_network_dashboard()
        if current == "dispatch":
            _page_dispatch(data, user)
        elif current == "incidents":
            _page_incidents(user)
        else:
            _page_overview(data, user)
