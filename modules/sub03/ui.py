"""Streamlit Mobile UI for SUB-03: Private EV Parking & Charging."""

from __future__ import annotations

from datetime import datetime, time, timedelta
from html import escape
import inspect
import streamlit as st

from modules.sub03 import service as sub03_service
from shared.enums import (
    CHARGING_REQUEST_CONFIRMED,
    CHARGING_REQUEST_PENDING,
    PARKING_AVAILABLE,
    PARKING_IN_USE,
    PARKING_RESERVED,
)
from shared.labels import charging_point_label

_FULL = (
    {"width": "stretch"}
    if "width" in inspect.signature(st.button).parameters
    else {"use_container_width": True}
)

_SUB03_CSS = """
<style>
.s3-sec-hdr {
    font-size: 0.74rem;
    font-weight: 800;
    letter-spacing: 0.04em;
    color: #334155;
    text-transform: uppercase;
    margin: 14px 0 8px 0;
}
.s3-hub-summary {
    background: #FFFFFF;
    border: 1.5px solid #E2E8F0;
    border-radius: 16px;
    padding: 13px 14px;
    margin: 8px 0 12px 0;
    box-shadow: 0 2px 8px rgba(15, 23, 42, 0.025);
}
.s3-two-boxes {
    display: grid;
    grid-template-columns: 1fr 1fr;
    gap: 10px;
    margin-top: 10px;
}
.s3-mini-box {
    background: #F8FAFC;
    border-radius: 12px;
    padding: 9px 10px;
}
.s3-legend {
    display: flex;
    align-items: center;
    gap: 8px;
    font-size: 0.66rem;
    font-weight: 700;
    color: #475569;
}
.s3-success-circle {
    width: 48px;
    height: 48px;
    border-radius: 999px;
    background: #8CE600;
    color: #0F172A;
    font-size: 1.45rem;
    font-weight: 900;
    display: flex;
    align-items: center;
    justify-content: center;
    margin: 6px auto 10px auto;
}
.s3-receipt-card {
    background: #FFFFFF;
    border: 1.5px solid #E2E8F0;
    border-radius: 20px;
    padding: 16px;
    margin: 14px 0 18px 0;
    box-shadow: 0 4px 16px rgba(15, 23, 42, 0.03);
}
.s3-big-slot-box {
    background: #F8FAFC;
    border-radius: 14px;
    padding: 14px 10px;
    text-align: center;
    margin-bottom: 12px;
}
.s3-kv-row {
    display: flex;
    justify-content: space-between;
    align-items: center;
    padding: 7px 0;
    font-size: 0.82rem;
}
.s3-kv-divider {
    border-top: 1px solid #F1F5F9;
    margin: 4px 0;
}

/* Nút quay lại tròn < */
div[class*="st-key-s3_"][class*="_back"] div[data-testid="stButton"] button {
    width: 36px !important;
    height: 36px !important;
    min-height: 36px !important;
    border-radius: 999px !important;
    background-color: #F1F5F9 !important;
    border: none !important;
    color: #334155 !important;
    padding: 0 !important;
    font-size: 1.15rem !important;
    font-weight: 700 !important;
    box-shadow: none !important;
}

/* Thanh chọn trạm Hub dạng pill đen #0F172A khi active */
div[class*="st-key-s3_main_hub_on_"] div[data-testid="stButton"] button {
    background-color: #0F172A !important;
    color: #FFFFFF !important;
    border: 1px solid #0F172A !important;
    border-radius: 999px !important;
    padding: 0 6px !important;
    min-height: 2.1rem !important;
    box-shadow: none !important;
}
div[class*="st-key-s3_main_hub_on_"] div[data-testid="stButton"] button p {
    color: #FFFFFF !important;
    font-size: 0.7rem !important;
    font-weight: 700 !important;
    white-space: nowrap !important;
}
div[class*="st-key-s3_main_hub_off_"] div[data-testid="stButton"] button {
    background-color: #FFFFFF !important;
    color: #475569 !important;
    border: 1px solid #E2E8F0 !important;
    border-radius: 999px !important;
    padding: 0 6px !important;
    min-height: 2.1rem !important;
    box-shadow: none !important;
}
div[class*="st-key-s3_main_hub_off_"] div[data-testid="stButton"] button p {
    color: #475569 !important;
    font-size: 0.7rem !important;
    font-weight: 600 !important;
    white-space: nowrap !important;
}

/* Nút Đổi trạm nhỏ gọn */
div[class*="st-key-s3_cg_switch_hub"] div[data-testid="stButton"] button {
    background: transparent !important;
    border: none !important;
    box-shadow: none !important;
    min-height: auto !important;
    padding: 2px 4px !important;
    text-align: right !important;
}
div[class*="st-key-s3_cg_switch_hub"] div[data-testid="stButton"] button p {
    color: #16A34A !important;
    font-size: 0.76rem !important;
    font-weight: 800 !important;
    text-align: right !important;
}

/* =========================================================================
   THẺ DỊCH VỤ CHÍNH (ĐẶT CHỖ ĐỖ XE & ĐĂNG KÝ LỊCH SẠC)
   ========================================================================= */
div[class*="st-key-s3_svc_"] div[data-testid="stButton"] button[kind="secondary"] {
    background-color: #FFFFFF !important;
    border: 1.5px solid #E2E8F0 !important;
    border-radius: 16px !important;
    padding: 13px 14px !important;
    min-height: auto !important;
    display: block !important;
    width: 100% !important;
    max-width: 100% !important;
    text-align: left !important;
    white-space: normal !important;
    box-shadow: 0 2px 8px rgba(15, 23, 42, 0.025) !important;
}
div[class*="st-key-s3_svc_"] div[data-testid="stButton"] button[kind="secondary"]:hover {
    border-color: #8CE600 !important;
    background-color: #FAFFF2 !important;
}
div[class*="st-key-s3_svc_"] div[data-testid="stButton"] button > div,
div[class*="st-key-s3_svc_"] div[data-testid="stButton"] button [data-testid="stMarkdownContainer"] {
    display: block !important;
    width: 100% !important;
    max-width: 100% !important;
}
div[class*="st-key-s3_svc_"] button [data-testid="stMarkdownContainer"] p:nth-child(1) {
    display: flex !important;
    align-items: center !important;
    gap: 10px !important;
    width: 100% !important;
    margin: 0 !important;
    font-size: 0.92rem !important;
    font-weight: 800 !important;
    color: #0F172A !important;
    white-space: normal !important;
}
div[class*="st-key-s3_svc_open_parking"] button [data-testid="stMarkdownContainer"] p:nth-child(1) code {
    display: inline-flex !important;
    align-items: center !important;
    justify-content: center !important;
    width: 34px !important;
    height: 34px !important;
    border-radius: 10px !important;
    background-color: #EFF6FF !important;
    font-family: inherit !important;
    font-size: 1.05rem !important;
    padding: 0 !important;
    flex-shrink: 0 !important;
}
div[class*="st-key-s3_svc_open_charging"] button [data-testid="stMarkdownContainer"] p:nth-child(1) code {
    display: inline-flex !important;
    align-items: center !important;
    justify-content: center !important;
    width: 34px !important;
    height: 34px !important;
    border-radius: 10px !important;
    background-color: #FEF9C3 !important;
    font-family: inherit !important;
    font-size: 1.05rem !important;
    padding: 0 !important;
    flex-shrink: 0 !important;
}
div[class*="st-key-s3_svc_"] button [data-testid="stMarkdownContainer"] p:nth-child(1)::after {
    content: "›";
    margin-left: auto !important;
    width: 24px;
    height: 24px;
    border-radius: 999px;
    background: #F8FAFC;
    border: 1px solid #E2E8F0;
    color: #64748B;
    font-size: 0.95rem;
    font-weight: 700;
    display: inline-flex;
    align-items: center;
    justify-content: center;
    flex-shrink: 0;
}
div[class*="st-key-s3_svc_"] button [data-testid="stMarkdownContainer"] p:nth-child(2) {
    margin: 10px 0 0 0 !important;
    padding-top: 8px !important;
    border-top: 1px solid #F1F5F9 !important;
    text-align: right !important;
    font-size: 0.76rem !important;
    color: #64748B !important;
    font-weight: 500 !important;
}
div[class*="st-key-s3_svc_"] button [data-testid="stMarkdownContainer"] p:nth-child(2) strong {
    color: #0F172A !important;
    font-weight: 800 !important;
}

/* =========================================================================
   Ô ĐỖ XE, CA GỬI XE, TRỤ SẠC, KHUNG GIỜ SẠC (CÓ DẤU TÍCH XANH KHI CHỌN)
   ========================================================================= */
div[class*="st-key-s3_sl_"] div[data-testid="stButton"] button[kind="secondary"],
div[class*="st-key-s3_sh_"] div[data-testid="stButton"] button[kind="secondary"],
div[class*="st-key-s3_cp_"] div[data-testid="stButton"] button[kind="secondary"],
div[class*="st-key-s3_ts_"] div[data-testid="stButton"] button[kind="secondary"] {
    border-radius: 14px !important;
    padding: 10px 6px !important;
    min-height: auto !important;
    display: block !important;
    width: 100% !important;
    max-width: 100% !important;
    white-space: normal !important;
    position: relative !important;
    overflow: visible !important;
}
div[class*="st-key-s3_sl_"] div[data-testid="stButton"] button > div,
div[class*="st-key-s3_sl_"] div[data-testid="stButton"] button [data-testid="stMarkdownContainer"],
div[class*="st-key-s3_sh_"] div[data-testid="stButton"] button > div,
div[class*="st-key-s3_sh_"] div[data-testid="stButton"] button [data-testid="stMarkdownContainer"],
div[class*="st-key-s3_cp_"] div[data-testid="stButton"] button > div,
div[class*="st-key-s3_cp_"] div[data-testid="stButton"] button [data-testid="stMarkdownContainer"],
div[class*="st-key-s3_ts_"] div[data-testid="stButton"] button > div,
div[class*="st-key-s3_ts_"] div[data-testid="stButton"] button [data-testid="stMarkdownContainer"] {
    display: block !important;
    width: 100% !important;
    max-width: 100% !important;
}

/* Trạng thái ĐANG CHỌN: nền xanh nhạt #F7FEE7, viền #8CE600, dấu tích ✓ góc trên phải */
div[class*="st-key-s3_sl_on_"] div[data-testid="stButton"] button[kind="secondary"],
div[class*="st-key-s3_cp_on_"] div[data-testid="stButton"] button[kind="secondary"],
div[class*="st-key-s3_sh_on_"] div[data-testid="stButton"] button[kind="secondary"],
div[class*="st-key-s3_ts_on_"] div[data-testid="stButton"] button[kind="secondary"] {
    background-color: #F7FEE7 !important;
    border: 2px solid #8CE600 !important;
    color: #0F172A !important;
}
div[class*="st-key-s3_sl_on_"] div[data-testid="stButton"] button[kind="secondary"]::after,
div[class*="st-key-s3_cp_on_"] div[data-testid="stButton"] button[kind="secondary"]::after,
div[class*="st-key-s3_sh_on_"] div[data-testid="stButton"] button[kind="secondary"]::after,
div[class*="st-key-s3_ts_on_"] div[data-testid="stButton"] button[kind="secondary"]::after {
    content: "✓";
    position: absolute;
    top: -6px;
    right: -6px;
    width: 17px;
    height: 17px;
    border-radius: 999px;
    background-color: #8CE600;
    color: #0F172A;
    font-size: 0.65rem;
    font-weight: 900;
    display: flex;
    align-items: center;
    justify-content: center;
    box-shadow: 0 2px 6px rgba(140, 230, 0, 0.35);
}

/* Trạng thái TRỐNG / CHƯA CHỌN */
div[class*="st-key-s3_sl_av_"] div[data-testid="stButton"] button[kind="secondary"],
div[class*="st-key-s3_cp_av_"] div[data-testid="stButton"] button[kind="secondary"],
div[class*="st-key-s3_sh_off_"] div[data-testid="stButton"] button[kind="secondary"],
div[class*="st-key-s3_ts_off_"] div[data-testid="stButton"] button[kind="secondary"] {
    background-color: #FFFFFF !important;
    border: 1.5px solid #E2E8F0 !important;
    color: #0F172A !important;
}

/* Trạng thái BẬN / ĐÃ KÍN / BẢO TRÌ */
div[class*="st-key-s3_sl_bz_"] div[data-testid="stButton"] button[kind="secondary"],
div[class*="st-key-s3_cp_bz_"] div[data-testid="stButton"] button[kind="secondary"],
div[class*="st-key-s3_cp_mt_"] div[data-testid="stButton"] button[kind="secondary"],
div[class*="st-key-s3_ts_bz_"] div[data-testid="stButton"] button[kind="secondary"] {
    background-color: #F1F5F9 !important;
    border: 1.5px solid #E2E8F0 !important;
    color: #94A3B8 !important;
    opacity: 1 !important;
}

/* Căn chữ và tô màu dòng phụ trong từng loại thẻ */
div[class*="st-key-s3_sl_"] button [data-testid="stMarkdownContainer"] p,
div[class*="st-key-s3_sh_"] button [data-testid="stMarkdownContainer"] p,
div[class*="st-key-s3_cp_"] button [data-testid="stMarkdownContainer"] p {
    margin: 1px 0 !important;
    text-align: center !important;
    line-height: 1.25 !important;
    font-size: 0.76rem !important;
    white-space: normal !important;
}
div[class*="st-key-s3_sl_on_"] button [data-testid="stMarkdownContainer"] p:nth-child(2) {
    color: #365314 !important;
    font-weight: 700 !important;
    font-size: 0.68rem !important;
}
div[class*="st-key-s3_sl_av_"] button [data-testid="stMarkdownContainer"] p:nth-child(2),
div[class*="st-key-s3_sh_"] button [data-testid="stMarkdownContainer"] p:nth-child(2) {
    color: #64748B !important;
    font-weight: 600 !important;
    font-size: 0.68rem !important;
}
div[class*="st-key-s3_sl_bz_"] button [data-testid="stMarkdownContainer"] p {
    color: #94A3B8 !important;
}

/* Màu chữ Trụ sạc */
div[class*="st-key-s3_cp_on_"] button [data-testid="stMarkdownContainer"] p:nth-child(2),
div[class*="st-key-s3_cp_av_"] button [data-testid="stMarkdownContainer"] p:nth-child(2) {
    color: #16A34A !important;
    font-weight: 800 !important;
    font-size: 0.7rem !important;
}
div[class*="st-key-s3_cp_bz_"] button [data-testid="stMarkdownContainer"] p {
    color: #94A3B8 !important;
    font-size: 0.7rem !important;
}
div[class*="st-key-s3_cp_mt_"] button [data-testid="stMarkdownContainer"] p:nth-child(1) {
    color: #94A3B8 !important;
    font-size: 0.74rem !important;
}
div[class*="st-key-s3_cp_mt_"] button [data-testid="stMarkdownContainer"] p:nth-child(2) {
    color: #E11D48 !important;
    font-weight: 800 !important;
    font-size: 0.7rem !important;
}

/* Khung giờ sạc căn trái */
div[class*="st-key-s3_ts_"] button [data-testid="stMarkdownContainer"] p {
    margin: 1px 4px !important;
    text-align: left !important;
    line-height: 1.3 !important;
    font-size: 0.78rem !important;
    white-space: normal !important;
}
div[class*="st-key-s3_ts_on_"] button [data-testid="stMarkdownContainer"] p:nth-child(2),
div[class*="st-key-s3_ts_off_"] button [data-testid="stMarkdownContainer"] p:nth-child(2) {
    color: #16A34A !important;
    font-weight: 700 !important;
    font-size: 0.68rem !important;
}
div[class*="st-key-s3_ts_bz_"] button [data-testid="stMarkdownContainer"] p:nth-child(1) {
    color: #94A3B8 !important;
}
div[class*="st-key-s3_ts_bz_"] button [data-testid="stMarkdownContainer"] p:nth-child(2) {
    color: #E11D48 !important;
    font-weight: 700 !important;
    font-size: 0.68rem !important;
}
</style>
"""


def _format_slot_code(space_id: str, fallback_idx: int) -> str:
    digits = "".join(ch for ch in space_id if ch.isdigit())
    if digits:
        return f"P-{int(digits):02d}"
    return f"P-{fallback_idx:02d}"


def _format_booking_window(start_iso: str, end_iso: str) -> str:
    start = datetime.fromisoformat(start_iso)
    end = datetime.fromisoformat(end_iso)
    end_label = f"{end:%H:%M}" if end.date() == start.date() else f"{end:%d/%m/%Y %H:%M}"
    return f"{start:%d/%m/%Y} · {start:%H:%M} – {end_label}"


def _render_charging_slots(slots, selected_idx):
    st.markdown('<div class="s3-sec-hdr">CHỌN KHUNG GIỜ SẠC:</div>', unsafe_allow_html=True)
    for row_start in range(0, len(slots), 2):
        columns = st.columns(2)
        for idx, col in enumerate(columns, start=row_start):
            slot = slots[idx]
            window = f"{slot['start']:%H:%M} - {slot['end']:%H:%M}"
            disabled = bool(slot["reason"])
            label = slot["reason"] or f"{len(slot['point_ids'])} trụ có thể chọn"
            prefix = "bz" if disabled else "on" if idx == selected_idx else "off"
            if col.button(
                f"**{window}**\n\n{label}",
                key=f"s3_ts_{prefix}_{idx}",
                disabled=disabled,
                **_FULL,
            ):
                st.session_state["s3_cg_slot"] = idx
                st.rerun()


def render(state: dict, current_user: dict) -> None:
    st.markdown(_SUB03_CSS, unsafe_allow_html=True)
    student_id = (
        current_user.get("user_id")
        or current_user.get("id")
        or current_user.get("username")
        or "STU-001"
    )

    hubs = state["hubs"]
    hub_names = {hub["hub_id"]: hub["name"] for hub in hubs}
    hub_ids = list(hub_names)
    if st.session_state.get("s3_selected_hub") not in hub_ids:
        st.session_state["s3_selected_hub"] = "HUB-03" if "HUB-03" in hub_ids else hub_ids[0]
    selected_hub_id = st.session_state["s3_selected_hub"]
    selected_hub_name = hub_names[selected_hub_id]

    st.session_state.setdefault("s3_view", "main")
    view = st.session_state["s3_view"]

    # =========================================================================
    # MÀN HÌNH 4: ĐẶT CHỖ ĐỖ THÀNH CÔNG
    # =========================================================================
    if view == "parking_success":
        back_col, _ = st.columns([1, 5])
        if back_col.button("‹", key="s3_ps_back"):
            st.session_state["s3_view"] = "main"
            st.rerun()

        info = st.session_state.get("s3_last_parking_receipt", {})
        st.markdown(
            f"""
            <div class="s3-success-circle">✓</div>
            <div style="text-align:center;font-size:1.35rem;font-weight:800;color:#0F172A;">Đặt chỗ đỗ thành công</div>
            <div class="s3-receipt-card">
                <div class="s3-big-slot-box">
                    <div style="font-size:0.7rem;font-weight:700;color:#64748B;letter-spacing:0.04em;">VỊ TRÍ Ô ĐỖ</div>
                    <div style="font-size:1.85rem;font-weight:900;color:#0F172A;margin-top:4px;">{escape(info.get('slot_label', 'P-03'))}</div>
                </div>
                <div class="s3-kv-row">
                    <span style="color:#64748B;">Trạm Hub</span>
                    <span style="font-weight:800;color:#0F172A;">{escape(hub_names.get(info.get('hub_id', selected_hub_id), selected_hub_name))}</span>
                </div>
                <div class="s3-kv-row">
                    <span style="color:#64748B;">Khung giờ</span>
                    <span style="font-weight:800;color:#0F172A;">{escape(info.get('time_range', '—'))}</span>
                </div>
                <div class="s3-kv-divider"></div>
            </div>
            """,
            unsafe_allow_html=True,
        )
        if st.button("Về trang chủ", type="primary", key="s3_ps_home", **_FULL):
            st.session_state["s3_view"] = "main"
            st.rerun()
        return

    # =========================================================================
    # MÀN HÌNH 5: ĐĂNG KÝ LỊCH SẠC THÀNH CÔNG
    # =========================================================================
    if view == "charging_success":
        back_col, _ = st.columns([1, 5])
        if back_col.button("‹", key="s3_cs_back"):
            st.session_state["s3_view"] = "main"
            st.rerun()

        info = st.session_state.get("s3_last_charging_receipt", {})
        st.markdown(
            f"""
            <div class="s3-success-circle">✓</div>
            <div style="text-align:center;font-size:1.3rem;font-weight:800;color:#0F172A;">Đã gửi yêu cầu sạc</div>
            <div class="s3-receipt-card">
                <div class="s3-big-slot-box">
                    <div style="font-size:0.7rem;font-weight:700;color:#64748B;letter-spacing:0.04em;">TRỤ SẠC ƯU TIÊN</div>
                    <div style="font-size:1.85rem;font-weight:900;color:#0F172A;margin-top:4px;">{escape(charging_point_label(info.get('charging_point_id')))}</div>
                </div>
                <div class="s3-kv-row">
                    <span style="color:#64748B;">Trạm sạc</span>
                    <span style="font-weight:800;color:#0F172A;">{escape(hub_names.get(info.get('hub_id', selected_hub_id), selected_hub_name))}</span>
                </div>
                <div class="s3-kv-row">
                    <span style="color:#64748B;">Khung giờ</span>
                    <span style="font-weight:800;color:#0F172A;">{escape(info.get('time_range', '—'))}</span>
                </div>
                <div class="s3-kv-divider"></div>
            </div>
            """,
            unsafe_allow_html=True,
        )
        st.caption("Lịch và trụ sạc chính thức sẽ hiển thị sau khi Operator xác nhận.")
        if st.button("Về trang chủ", type="primary", key="s3_cs_home", **_FULL):
            st.session_state["s3_view"] = "main"
            st.rerun()
        return

    # =========================================================================
    # MÀN HÌNH 2: ĐẶT CHỖ ĐỖ XE
    # =========================================================================
    if view == "parking":
        c_back, c_title = st.columns([0.8, 4.2])
        if c_back.button("‹", key="s3_pk_back"):
            st.session_state["s3_view"] = "main"
            st.rerun()
        c_title.markdown(
            '<div style="font-size:1.25rem;font-weight:800;color:#0F172A;padding-top:4px;">Đặt chỗ đỗ xe</div>',
            unsafe_allow_html=True,
        )

        now = datetime.now().astimezone()
        default_day = now.date() if now.time() < time(22) else now.date() + timedelta(days=1)
        day = st.date_input("Ngày muốn gửi xe", value=default_day, min_value=now.date(), key="s3_pk_day")
        st.markdown('<div class="s3-sec-hdr">CHỌN KHUNG GIỜ GỬI XE:</div>', unsafe_allow_html=True)
        shifts = [
            ("Ca sáng", time(7), time(12)),
            ("Ca chiều", time(12), time(18)),
            ("Cả ngày", time(7), time(22)),
        ]
        windows = {
            name: (datetime.combine(day, start, tzinfo=now.tzinfo), datetime.combine(day, end, tzinfo=now.tzinfo))
            for name, start, end in shifts
        }
        active_shifts = [name for name, (_, end) in windows.items() if end > now]
        sel_shift = st.session_state.get("s3_pk_shift")
        if sel_shift not in active_shifts:
            sel_shift = next((name for name in ("Ca chiều", "Cả ngày") if name in active_shifts), None)
            st.session_state["s3_pk_shift"] = sel_shift

        for idx, (col, (name, start, end)) in enumerate(zip(st.columns(3), shifts)):
            selected = sel_shift == name
            expired = name not in active_shifts
            label = "Đã qua giờ" if expired else f"{start:%H:%M} – {end:%H:%M}"
            if col.button(
                f"**{name}**\n\n{label}",
                key=f"s3_sh_{'on' if selected else 'off'}_{idx}",
                disabled=expired,
                **_FULL,
            ):
                if not selected:
                    st.session_state["s3_pk_shift"] = name
                    st.rerun()

        if sel_shift is None:
            st.warning("Ngày đã chọn đã hết ca gửi xe. Vui lòng chọn ngày khác.")
            return

        start, end = windows[sel_shift]
        spaces = sub03_service.get_parking_spaces_by_hub(
            state, selected_hub_id, start=start, end=end
        )
        avail_spaces = [s for s in spaces if s["effective_status"] == PARKING_AVAILABLE]

        st.markdown(
            f"""
            <div class="s3-hub-summary" style="padding:12px 14px;">
                <div style="display:flex;justify-content:space-between;align-items:center;gap:6px;">
                    <div>
                        <div style="font-size:0.65rem;font-weight:700;color:#64748B;">BÃI ĐỖ XE ĐÃ CHỌN</div>
                        <div style="font-size:0.92rem;font-weight:800;color:#0F172A;">{escape(selected_hub_name)}</div>
                    </div>
                    <span style="background:#DCFCE7;color:#15803D;font-size:0.68rem;font-weight:800;padding:3px 10px;border-radius:999px;white-space:nowrap;">
                        Còn {len(avail_spaces)} chỗ trống
                    </span>
                </div>
            </div>
            <div style="display:flex;justify-content:space-between;align-items:center;margin:12px 0 8px 0;">
                <span class="s3-sec-hdr" style="margin:0;">SƠ ĐỒ BÃI ĐỖ XE</span>
                <div class="s3-legend">
                    <span><b style="color:#8CE600;">●</b> Đang chọn</span>
                    <span><b style="color:#94A3B8;">○</b> Trống</span>
                    <span><b style="color:#CBD5E1;">●</b> Đã kín</span>
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )

        if not avail_spaces:
            st.warning("Ca đã chọn không còn ô đỗ. Hãy đổi ca hoặc trạm.")
            return

        show_all = st.checkbox("Hiện tất cả ô đỗ", key="s3_pk_show_all")
        display_spaces = spaces if show_all or not any(
            space["effective_status"] == PARKING_AVAILABLE for space in spaces[:6]
        ) else spaces[:6]
        disp_avail_ids = [s["space_id"] for s in display_spaces if s["effective_status"] == PARKING_AVAILABLE]
        fallback_pool = disp_avail_ids or [s["space_id"] for s in avail_spaces]
        if st.session_state.get("s3_pk_chosen_slot") not in fallback_pool:
            st.session_state["s3_pk_chosen_slot"] = (
                fallback_pool[2] if len(fallback_pool) >= 3 else fallback_pool[0]
            )
        chosen_slot = st.session_state["s3_pk_chosen_slot"]

        slot_label_map: dict[str, str] = {}
        for r_idx in range(0, len(display_spaces), 3):
            cols = st.columns(3)
            for offset, (col, sp) in enumerate(zip(cols, display_spaces[r_idx : r_idx + 3])):
                idx = r_idx + offset + 1
                sid = sp["space_id"]
                p_code = _format_slot_code(sid, idx)
                slot_label_map[sid] = p_code

                is_avail = sp["effective_status"] == PARKING_AVAILABLE
                is_sel = sid == chosen_slot
                if is_sel:
                    prefix, lbl = "on", "Đang chọn"
                elif is_avail:
                    prefix, lbl = "av", "Trống"
                else:
                    prefix, lbl = "bz", "Đã kín"
                if sp["has_charger"]:
                    lbl += " · Có sạc"

                if col.button(
                    f"**{p_code}**\n\n{lbl}",
                    key=f"s3_sl_{prefix}_{sid}",
                    disabled=not is_avail,
                    **_FULL,
                ):
                    if is_avail and not is_sel:
                        st.session_state["s3_pk_chosen_slot"] = sid
                        st.rerun()

        st.session_state["s3_pk_plate_val"] = st.text_input(
            "Biển số xe cá nhân",
            value=st.session_state.get("s3_pk_plate_val", ""),
            key="s3_pk_plate_input",
        )

        chosen_p_code = slot_label_map.get(chosen_slot, _format_slot_code(chosen_slot, 1))

        st.markdown(
            f"""
            <div style="display:flex;justify-content:space-between;align-items:flex-end;border-top:1px solid #E2E8F0;padding:12px 2px 8px 2px;margin-top:10px;">
                <div>
                    <div style="font-size:0.7rem;color:#64748B;">Vị trí ô đỗ:</div>
                    <div style="font-size:0.9rem;font-weight:800;color:#0F172A;">Ô {escape(chosen_p_code)} ({sel_shift})</div>
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )

        current_choice = (chosen_slot, start.isoformat(), end.isoformat())
        displayed_choice = st.session_state.get("s3_pk_displayed_choice")
        st.session_state["s3_pk_displayed_choice"] = current_choice
        if st.button(
            f"Xác nhận giữ chỗ đỗ {chosen_p_code} →",
            type="primary",
            key="s3_pk_confirm",
            **_FULL,
        ):
            if displayed_choice != current_choice:
                st.error("Ô đỗ hoặc khung giờ vừa thay đổi. Vui lòng kiểm tra và xác nhận lại.")
                return
            license_plate = st.session_state["s3_pk_plate_val"].strip()
            if not license_plate:
                st.error("Vui lòng nhập biển số xe điện cá nhân.")
                return
            hold = None
            try:
                active_hold = sub03_service.get_active_hold_for_student(state, student_id)
                if active_hold is not None:
                    sub03_service.release_temporary_hold(state, active_hold["hold_id"], student_id)
                hold = sub03_service.create_temporary_hold(state, chosen_slot, student_id, start=start, end=end)
                reservation = sub03_service.confirm_parking_reservation(
                    state=state,
                    hold_id=hold["hold_id"],
                    student_id=student_id,
                    license_plate=license_plate,
                    start_time=start.isoformat(),
                    end_time=end.isoformat(),
                )
                st.session_state["s3_last_parking_receipt"] = {
                    "slot_label": chosen_p_code,
                    "hub_id": selected_hub_id,
                    "time_range": _format_booking_window(reservation["start_iso"], reservation["end_iso"]),
                }
                st.session_state["s3_view"] = "parking_success"
                st.rerun()
            except ValueError as err:
                if hold is not None:
                    sub03_service.release_temporary_hold(state, hold["hold_id"], student_id)
                st.error(str(err))
        return

    # =========================================================================
    # MÀN HÌNH 3: ĐĂNG KÝ LỊCH SẠC
    # =========================================================================
    if view == "charging":
        c_back, c_title = st.columns([0.8, 4.2])
        if c_back.button("‹", key="s3_cg_back"):
            st.session_state["s3_view"] = "main"
            st.rerun()
        c_title.markdown(
            '<div style="font-size:1.25rem;font-weight:800;color:#0F172A;padding-top:4px;">Đăng ký lịch sạc</div>',
            unsafe_allow_html=True,
        )

        st.markdown(
            f"""
            <div class="s3-hub-summary" style="padding:12px 14px;margin-bottom:4px;">
                <div style="display:flex;justify-content:space-between;align-items:center;">
                    <div>
                        <div style="font-size:0.65rem;font-weight:700;color:#64748B;">TRẠM SẠC ĐÃ CHỌN</div>
                        <div style="font-size:0.92rem;font-weight:800;color:#0F172A;">{escape(selected_hub_name)}</div>
                    </div>
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )
        _, sw_col = st.columns([3.2, 1.3])
        if sw_col.button("Đổi trạm", key="s3_cg_switch_hub", **_FULL):
            cur_i = hub_ids.index(selected_hub_id)
            st.session_state["s3_selected_hub"] = hub_ids[(cur_i + 1) % len(hub_ids)]
            st.rerun()

        now = datetime.now().astimezone()
        earliest = (now + timedelta(minutes=1)).replace(second=0, microsecond=0)
        templates = (("11:30", "13:00"), ("13:30", "15:00"), ("15:30", "17:00"), ("17:30", "19:00"))
        default_day = now.date() if earliest.time() < time(19) and earliest.date() == now.date() else now.date() + timedelta(days=1)
        day = st.date_input("Ngày muốn sạc", value=default_day, min_value=now.date(), key="s3_cg_day")
        slots = []
        for from_time, to_time in templates:
            start = datetime.combine(day, time.fromisoformat(from_time), tzinfo=now.tzinfo)
            end = datetime.combine(day, time.fromisoformat(to_time), tzinfo=now.tzinfo)
            if start < earliest < end:
                start = earliest
            slots.append(sub03_service.get_charging_booking_option(state, student_id, selected_hub_id, start, end))

        enabled_slots = [idx for idx, slot in enumerate(slots) if not slot["reason"]]
        selected_idx = st.session_state.get("s3_cg_slot")
        if selected_idx not in enabled_slots:
            selected_idx = enabled_slots[0] if enabled_slots else None
            st.session_state["s3_cg_slot"] = selected_idx

        if selected_idx is None:
            _render_charging_slots(slots, selected_idx)
            if any(slot["reason"] == "Hết ô đỗ hỗ trợ sạc" for slot in slots):
                st.warning("Hub không còn ô đỗ hỗ trợ sạc để đăng ký. Vui lòng chọn trạm khác.")
            else:
                st.warning("Ngày đã chọn không có khung giờ đủ điều kiện. Vui lòng đổi ngày hoặc đổi trạm.")
            return

        slot = slots[selected_idx]
        sel_cg_slot = f"{slot['start']:%H:%M} - {slot['end']:%H:%M}"
        st.markdown('<div class="s3-sec-hdr">CHỌN TRỤ SẠC TẠI HUB:</div>', unsafe_allow_html=True)
        hub_cps = sorted(
            (cp for cp in state["charging_points"] if cp["hub_id"] == selected_hub_id),
            key=lambda cp: cp["charging_point_id"],
        )[:sub03_service.get_reference_charging_availability(state, selected_hub_id)["total_points"]]
        chosen_point_id = st.session_state.get("s3_cg_point")
        if chosen_point_id not in slot["point_ids"]:
            chosen_point_id = slot["point_ids"][0]
            st.session_state["s3_cg_point"] = chosen_point_id
        for row_start in range(0, len(hub_cps), 4):
            batch = hub_cps[row_start:row_start + 4]
            for col, cp in zip(st.columns(len(batch)), batch):
                point_id = cp["charging_point_id"]
                enabled = point_id in slot["point_ids"]
                prefix = "on" if point_id == chosen_point_id else "av" if enabled else "bz"
                if not enabled:
                    label = "Không khả dụng"
                elif point_id == chosen_point_id:
                    label = "Đã chọn"
                else:
                    label = "Trống"
                if col.button(
                    f"{charging_point_label(point_id)}\n\n**{label}**",
                    key=f"s3_cp_{prefix}_{point_id}",
                    disabled=not enabled,
                    **_FULL,
                ):
                    st.session_state["s3_cg_point"] = point_id
                    st.rerun()

        _render_charging_slots(slots, selected_idx)

        st.caption("Trụ khả dụng theo khung giờ là thông tin tham khảo. Operator xác nhận phân bổ khi lập lịch.")

        if slot["reservation_id"]:
            reservation = next(
                row for row in state["parking_reservations"]
                if row["reservation_id"] == slot["reservation_id"]
            )
            license_plate = reservation["license_plate"]
            st.caption(f"Dùng phiếu đỗ {reservation['reservation_id']} · Biển số {license_plate}")
        else:
            license_plate = st.text_input(
                "Biển số xe cá nhân",
                value=st.session_state.get("s3_pk_plate_val", ""),
                key="s3_cg_plate_input",
            ).strip()
            st.session_state["s3_pk_plate_val"] = license_plate
            st.caption("Khi gửi yêu cầu, hệ thống sẽ giữ kèm một ô đỗ có sạc cho xe này.")

        st.session_state.setdefault("s3_cg_cur_val", 30)
        st.session_state.setdefault("s3_cg_tgt_val", 85)
        with st.expander(f"Tùy chỉnh mức pin sạc ({st.session_state['s3_cg_cur_val']}% → {st.session_state['s3_cg_tgt_val']}%)"):
            c_b1, c_b2 = st.columns(2)
            st.session_state["s3_cg_cur_val"] = c_b1.number_input(
                "Pin hiện tại (%)", 0, 99, st.session_state["s3_cg_cur_val"], key="s3_cg_cur_bat"
            )
            st.session_state["s3_cg_tgt_val"] = c_b2.number_input(
                "Pin mục tiêu (%)", 1, 100, st.session_state["s3_cg_tgt_val"], key="s3_cg_tgt_bat"
            )

        charger_lbl = charging_point_label(chosen_point_id)

        st.markdown(
            f"""
            <div style="display:flex;justify-content:space-between;align-items:flex-end;border-top:1px solid #E2E8F0;padding:12px 2px 8px 2px;margin-top:10px;">
                <div>
                    <div style="font-size:0.7rem;color:#64748B;">Trụ ưu tiên và giờ đề nghị:</div>
                    <div style="font-size:0.88rem;font-weight:800;color:#0F172A;">{charger_lbl} ({sel_cg_slot})</div>
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )

        current_choice = (selected_hub_id, chosen_point_id, slot["start"].isoformat(), slot["end"].isoformat())
        displayed_choice = st.session_state.get("s3_cg_displayed_choice")
        st.session_state["s3_cg_displayed_choice"] = current_choice
        if st.button(
            f"Gửi yêu cầu sạc ({charger_lbl}) →",
            type="primary",
            key="s3_cg_confirm",
            **_FULL,
        ):
            if displayed_choice != current_choice:
                st.error("Khung giờ hoặc trụ ưu tiên vừa thay đổi. Vui lòng kiểm tra và xác nhận lại.")
                return
            try:
                sub03_service.request_charging_at_hub(
                    state, student_id, selected_hub_id,
                    license_plate,
                    slot["start"].isoformat(), slot["end"].isoformat(),
                    int(st.session_state["s3_cg_cur_val"]), int(st.session_state["s3_cg_tgt_val"]),
                    preferred_point_id=chosen_point_id,
                )
                st.session_state["s3_last_charging_receipt"] = {
                    "charging_point_id": chosen_point_id,
                    "hub_id": selected_hub_id,
                    "time_range": f"{slot['start']:%d/%m/%Y} · {sel_cg_slot}",
                }
                st.session_state["s3_view"] = "charging_success"
                st.rerun()
            except ValueError as err:
                st.error(str(err))
        return

    # =========================================================================
    # MÀN HÌNH 1: TRANG CHÍNH TAB ĐỖ & SẠC XE
    # =========================================================================
    st.markdown(
        '<div style="font-size:1.45rem;font-weight:800;color:#0F172A;margin-bottom:6px;">Đỗ &amp; Sạc xe</div>'
        '<div class="s3-sec-hdr">1. CHỌN TRẠM HUB</div>',
        unsafe_allow_html=True,
    )

    preferred_order = ["HUB-03", "HUB-02", "HUB-01"]
    pill_ids = [hid for hid in preferred_order if hid in hub_ids]
    if selected_hub_id not in pill_ids:
        pill_ids = [selected_hub_id] + pill_ids[:2]

    hub_cols = st.columns([1.45, 0.95, 1.15])
    for col, hid in zip(hub_cols, pill_ids):
        is_sel = hid == selected_hub_id
        short_lbl = hub_names[hid].removeprefix("Trạm ")
        if col.button(
            short_lbl,
            key=f"s3_main_hub_{'on' if is_sel else 'off'}_{hid}",
            **_FULL,
        ):
            if not is_sel:
                st.session_state["s3_selected_hub"] = hid
                st.rerun()

    avail_parks_cnt = len(sub03_service.get_parking_spaces_by_hub(state, selected_hub_id, only_available=True))
    avail_cps_cnt = sub03_service.get_reference_charging_availability(
        state, selected_hub_id
    )["available_now_points"]

    st.markdown(
        f"""
        <div class="s3-hub-summary">
            <div style="font-weight:800;font-size:0.96rem;color:#0F172A;">{escape(selected_hub_name)}</div>
            <div class="s3-two-boxes">
                <div class="s3-mini-box">
                    <div style="font-size:0.65rem;font-weight:700;color:#64748B;">CHỖ ĐỖ XE</div>
                    <div style="font-size:0.88rem;font-weight:800;color:#16A34A;margin-top:2px;">Còn {avail_parks_cnt} ô trống</div>
                </div>
                <div class="s3-mini-box">
                    <div style="font-size:0.65rem;font-weight:700;color:#64748B;">TRỤ SẠC ĐIỆN</div>
                    <div style="font-size:0.88rem;font-weight:800;color:#16A34A;margin-top:2px;">Còn {avail_cps_cnt} trụ trống</div>
                </div>
            </div>
        </div>
        <div class="s3-sec-hdr">2. CHỌN DỊCH VỤ BẠN CẦN SỬ DỤNG:</div>
        """,
        unsafe_allow_html=True,
    )

    if st.button(
        "`🅿️` Đặt chỗ đỗ xe",
        key="s3_svc_open_parking",
        **_FULL,
    ):
        st.session_state["s3_view"] = "parking"
        st.rerun()

    if st.button(
        "`⚡` Đăng ký lịch sạc",
        key="s3_svc_open_charging",
        **_FULL,
    ):
        st.session_state["s3_view"] = "charging"
        st.rerun()

    my_res = sub03_service.get_student_parking_reservations(state, student_id)
    my_reqs = sub03_service.get_student_charging_requests(state, student_id)
    if my_res or my_reqs:
        with st.expander(f"Phiếu đỗ & Lịch sạc của tôi ({len(my_res)} phiếu đỗ · {len(my_reqs)} lịch sạc)"):
            for res in my_res:
                window = (
                    _format_booking_window(res["start_iso"], res["end_iso"])
                    if res.get("start_iso") and res.get("end_iso")
                    else f"{res['start_time']} – {res['end_time']}"
                )
                st.markdown(
                    f"**{res['reservation_id']}** · Ô `{res['space_id']}` ({hub_names.get(res['hub_id'], res['hub_name'])}) — **{res['status']}** "
                    f"({window})"
                )
                if res["status"] == PARKING_RESERVED:
                    b1, b2 = st.columns(2)
                    if b1.button("Check-in", key=f"s3_ci_{res['reservation_id']}", **_FULL):
                        ok, msg = sub03_service.check_in_vehicle(state, res["reservation_id"], student_id)
                        if ok:
                            st.success(msg)
                            st.rerun()
                        else:
                            st.error(msg)
                    if b2.button("Hủy phiếu", key=f"s3_can_{res['reservation_id']}", **_FULL):
                        ok, msg = sub03_service.cancel_parking_reservation(state, res["reservation_id"], student_id)
                        if ok:
                            st.warning(msg)
                            st.rerun()
                        else:
                            st.error(msg)
                elif res["status"] == PARKING_IN_USE:
                    if st.button("Check-out rời bãi", key=f"s3_co_{res['reservation_id']}", **_FULL):
                        ok, msg = sub03_service.check_out_vehicle(state, res["reservation_id"], student_id)
                        if ok:
                            st.success(msg)
                            st.rerun()
                        else:
                            st.error(msg)

            assigned_schedules = sub03_service.get_student_charging_schedules(state, student_id)
            for req in my_reqs:
                st.markdown(
                    f"**{req['request_id']}** · Ô `{req['space_id']}` — **{req['status']}** "
                    f"(Pin {req['current_battery']}% → {req['target_battery']}%)"
                )
                schedule = assigned_schedules.get(req["request_id"])
                if schedule:
                    point = charging_point_label(schedule["charging_point_id"])
                    if schedule["needs_reschedule"]:
                        if schedule["status"] == "IN_USE":
                            st.warning(f"Phiên sạc tại {point} đang bị ảnh hưởng. Vui lòng liên hệ Operator.")
                        else:
                            st.warning(f"{point} đang không khả dụng. Chờ Operator xác nhận trụ thay thế.")
                    else:
                        st.caption(f"Trụ đã phân bổ · {point}")
                    st.caption(_format_booking_window(schedule["start_time"], schedule["end_time"]))
                elif req["status"] == CHARGING_REQUEST_PENDING and req.get("preferred_charging_point_id"):
                    st.caption(f"Trụ ưu tiên · {charging_point_label(req['preferred_charging_point_id'])}")
                if req["status"] in (CHARGING_REQUEST_PENDING, CHARGING_REQUEST_CONFIRMED):
                    if st.button("Hủy lịch sạc", key=f"s3_ccg_{req['request_id']}", **_FULL):
                        ok, msg = sub03_service.cancel_charging_request(state, req["request_id"], student_id)
                        if ok:
                            st.warning(msg)
                            st.rerun()
                        else:
                            st.error(msg)
