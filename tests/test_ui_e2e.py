"""End-to-end Streamlit UI tests (AppTest) across unified Student Mobile UI + Operator Console UI."""

from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timedelta
from pathlib import Path
from threading import Event
import unittest
from tests.sqlite_fixtures import SQLiteTestCase
from unittest.mock import patch

from modules.sub01 import service as discovery
from modules.sub02 import service as trips
from modules.sub04 import service as charging
from modules.sub05 import service as operations
from modules.sub06 import service as simulation
from modules.sub06.ui import SCENARIOS
from shared.state import get_sandbox_store, get_state, reset_state

APP_PATH = str((Path(__file__).resolve().parents[1] / "app.py").resolve())


class StreamlitUIEndToEndTests(SQLiteTestCase):
    def setUp(self) -> None:
        super().setUp()

    def _login(self, app, username: str, password: str = "123") -> None:
        if any(b.key == "welcome_goto_signin" for b in app.button):
            app.button(key="welcome_goto_signin").click().run()
        app.text_input(key="si_user").set_value(username)
        app.text_input(key="si_pass").set_value(password)
        app.button(key="si_submit_btn").click().run()
        self.assertFalse(app.exception, [str(e.value) for e in app.exception])

    def _enter_pickup_code(self, app, reservation) -> None:
        app.text_input(key=f"s2_pu_code_input_{reservation['reservation_id']}").set_value(
            reservation["pickup_code"]
        ).run()

    def test_student_mobile_tabs_and_operator_console_all_five_whatif_scenarios(self) -> None:
        from streamlit.testing.v1 import AppTest

        # 1. Student Mobile App (4 bottom tabs + subviews)
        app = AppTest.from_file(APP_PATH, default_timeout=30).run()
        self.assertFalse(app.exception)
        self._login(app, "student")
        self.assertTrue(any("Xin chào, Hồ Nguyễn Thùy Dung" in row.value for row in app.markdown))
        metro = next(button for button in app.button if (button.key or "").startswith("s1_hub_")
                     and button.key.endswith("_HUB-01"))
        self.assertIn("Trạm Ga Metro ĐHQG", metro.label)

        for tab_key in ("explore", "mine", "parking", "profile"):
            app.button(key=f"mob_nav_{tab_key}").click().run()
            self.assertFalse(app.exception, (tab_key, [str(e.value) for e in app.exception]))
            self.assertFalse(app.error, (tab_key, [e.value for e in app.error]))

        # Verify SUB-01 Home 4 filter pills actively filter and re-order Hubs
        app.button(key="mob_nav_explore").click().run()
        hub_cards_all = [b.key.rsplit("_", 1)[-1] for b in app.button if (b.key or "").startswith("s1_hub_")]
        self.assertEqual(hub_cards_all, ["HUB-01", "HUB-02", "HUB-03", "HUB-04", "HUB-05"])

        app.button(key="s1_pill_veh").click().run()
        hub_cards_veh = [b.key.rsplit("_", 1)[-1] for b in app.button if (b.key or "").startswith("s1_hub_")]
        self.assertEqual(hub_cards_veh, ["HUB-03", "HUB-01", "HUB-02", "HUB-05"])

        app.button(key="s1_pill_park").click().run()
        hub_cards_park = [b.key.rsplit("_", 1)[-1] for b in app.button if (b.key or "").startswith("s1_hub_")]
        self.assertEqual(hub_cards_park, ["HUB-05", "HUB-02", "HUB-01", "HUB-03", "HUB-04"])

        app.button(key="s1_pill_chg").click().run()
        hub_cards_chg = [b.key.rsplit("_", 1)[-1] for b in app.button if (b.key or "").startswith("s1_hub_")]
        self.assertEqual(hub_cards_chg, ["HUB-02", "HUB-03", "HUB-01", "HUB-04"])

        app.button(key="s1_pill_all").click().run()
        hub_cards_reset = [b.key.rsplit("_", 1)[-1] for b in app.button if (b.key or "").startswith("s1_hub_")]
        self.assertEqual(hub_cards_reset, ["HUB-01", "HUB-02", "HUB-03", "HUB-04", "HUB-05"])

        app.button(key="mob_nav_profile").click().run()
        app.button(key="prof_signout").click().run()
        self.assertFalse(app.exception)

        # 2. Operator Desktop Console (7 sidebar pages + Hub detail + 5 What-if scenarios)
        self._login(app, "operator")
        self.assertTrue(any("Xin chào, Đạt (Operator)" in row.value for row in app.markdown))
        self.assertTrue(any("Đạt (Operator)" in row.value for row in app.sidebar.markdown))
        self.assertEqual(app.button(key="sub05_open_HUB-01").label, "Trạm Ga Metro ĐHQG")
        for page_key in ("network", "dispatch", "resources", "priority", "schedule", "incidents", "simulation"):
            app.button(key=f"operator_nav_button_{page_key}").click().run()
            self.assertFalse(app.exception, (page_key, [str(e.value) for e in app.exception]))
            self.assertFalse(app.error, (page_key, [e.value for e in app.error]))

        # Open Hub detail in SUB-05 then return via back button
        app.button(key="operator_nav_button_network").click().run()
        app.button(key="sub05_open_HUB-01").click().run()
        self.assertFalse(app.exception)
        app.button(key="sub05_back").click().run()
        self.assertFalse(app.exception)

        # Open What-if from the dashboard and run all five scenarios.
        app.button(key="sub05_whatif").click().run()
        self.assertFalse(app.exception)
        self.assertEqual(app.session_state["operator_nav"], "simulation")
        for idx, scenario_name in enumerate(SCENARIOS):
            opt_btn = next(b for b in app.button if (b.key or "").endswith(f"_{idx}") and "s6_opt_" in (b.key or ""))
            opt_btn.click().run()
            self.assertFalse(app.exception, (scenario_name, [str(e.value) for e in app.exception]))
            app.button(key="sub06_capture_snapshot").click().run()
            self.assertFalse(app.exception, (scenario_name, [str(e.value) for e in app.exception]))
            self.assertIn("sub06_operator_snapshot", app.session_state)
            snapshot = app.session_state["sub06_operator_snapshot"]
            self.assertIsNone(snapshot["selected_hub_id"])
            self.assertEqual(snapshot["summary"]["hub_count"], len(get_state()["hubs"]))
            app.button(key="sub06_run_simulation").click().run()
            self.assertFalse(app.exception, (scenario_name, [str(e.value) for e in app.exception]))
            self.assertFalse(app.error, (scenario_name, [e.value for e in app.error]))
            if "sub06_operator_job" in app.session_state:
                _, future, _ = app.session_state["sub06_operator_job"]
                future.result(timeout=10)
                app.run()
            self.assertEqual(app.session_state["sub06_operator_result"]["ui_scenario_name"], scenario_name)
            self.assertTrue(any(item.key == "sub06_download_csv" for item in app.download_button))
            self.assertTrue(
                any("Kết quả mô phỏng" in m.value for m in app.markdown),
                f"Missing result heading for {scenario_name}",
            )
            app.button(key="sub06_edit_parameters").click().run()
            self.assertFalse(app.exception)

        app.button(key="operator_sign_out").click().run()
        self.assertFalse(app.exception)

    def test_interactive_student_pickup_swap_low_battery_to_operator_schedule(self) -> None:
        from streamlit.testing.v1 import AppTest

        app = AppTest.from_file(APP_PATH, default_timeout=30).run()
        self._login(app, "student")

        # SUB-01: Open HUB-01 detail -> book shared bicycle -> go directly to pickup
        app.button(key="s1_hub_ok_HUB-01").click().run()
        self.assertFalse(app.exception)
        app.button(key="s1_det_book_veh").click().run()
        self.assertFalse(app.exception)
        self.assertEqual(len(get_state()["reservations"]), 1)

        app.button(key="s1_succ_goto_pickup").click().run()
        self.assertFalse(app.exception)

        # SUB-02: Report defective vehicle at pickup (UC-04 A1) -> swap to another vehicle
        app.button(key="s2_pu_fault_nav").click().run()
        self.assertFalse(app.exception)
        app.button(key="s2_pi_submit").click().run()
        self.assertFalse(app.exception)
        self.assertGreaterEqual(len(get_state()["incidents"]), 1)
        self.assertEqual(get_state()["reservations"][0]["status"], "PENDING")

        # Keep verification on the replacement vehicle as well.
        reservation = get_state()["reservations"][0]
        code_input = app.text_input(key=f"s2_pu_code_input_{reservation['reservation_id']}")
        self.assertEqual(code_input.value, "")
        wrong_code = "000000" if reservation["pickup_code"] != "000000" else "111111"
        code_input.set_value(wrong_code).run()
        app.button(key="s2_pu_confirm").click().run()
        self.assertTrue(app.error)
        self.assertEqual(get_state()["reservations"][0]["status"], "PENDING")
        self.assertFalse(get_state()["trips"])
        self._enter_pickup_code(app, reservation)
        app.button(key="s2_pu_confirm").click().run()
        self.assertFalse(app.exception)
        self.assertEqual(len(get_state()["trips"]), 1)

        # Return with low battery (12% < 20%) -> triggers shared charging request in SUB-04
        app.button(key="s2_goto_return").click().run()
        self.assertFalse(app.exception)
        app.slider(key="s2_ret_battery").set_value(12).run()
        app.button(key="s2_ret_confirm").click().run()
        self.assertFalse(app.exception)
        self.assertEqual(len(get_state()["shared_charging_requests"]), 1)

        # Sign out student -> Sign in Operator -> Priority -> Save departure -> Propose -> Confirm
        app.button(key="mob_nav_profile").click().run()
        app.button(key="prof_signout").click().run()
        self._login(app, "operator")

        app.button(key="operator_nav_button_priority").click().run()
        self.assertFalse(app.exception)
        app.button(key="sub04_save_departure").click().run()
        self.assertFalse(app.exception)

        state = get_state()
        request = state["shared_charging_requests"][0]
        req_id = request["request_id"]
        app.button(key=f"sub04_priority_{req_id}").click().run()
        self.assertFalse(app.exception)
        self.assertEqual(app.session_state["operator_nav"], "schedule")
        self.assertEqual(request["status"], "PENDING")
        draft = deepcopy(state["charging_schedules"][0])
        sched_id = draft["schedule_id"]
        self.assertEqual(draft["status"], "PROPOSED")

        app.button(key="operator_nav_button_priority").click().run()
        existing_proposal = app.button(key=f"sub04_priority_{req_id}")
        self.assertEqual(existing_proposal.label, "Xem đề xuất →")
        existing_proposal.click().run()
        self.assertEqual(state["charging_schedules"], [draft])

        app.button(key="operator_nav_button_resources").click().run()
        self.assertFalse(any(button.key == f"sub04_confirm_res_{sched_id}" for button in app.button))
        app.button(key=f"sub04_view_proposal_{sched_id}").click().run()
        self.assertEqual(app.session_state["operator_nav"], "schedule")
        self.assertEqual(state["charging_schedules"], [draft])

        now = datetime.now().astimezone()
        unallocated = dict(
            request, request_id="UNALLOCATED", departure_time=(now - timedelta(hours=1)).isoformat(),
            created_at=(now - timedelta(hours=2)).isoformat(),
        )
        with self.edit_state():
            state["shared_charging_requests"].append(unallocated)
        app.run()
        self.assertFalse(app.exception)
        self.assertTrue(any('class="s4-pill s4-red">Chưa phân bổ' in row.value for row in app.markdown))
        self.assertFalse(any(">Từ chối<" in row.value for row in app.markdown))
        self.assertEqual(unallocated["status"], "PENDING")
        with self.edit_state():
            state["shared_charging_requests"].pop()
        app.button(key="sub04_plan_queue").click().run()
        self.assertFalse(app.exception)
        app.button(key="sub04_confirm_plan").click().run()
        self.assertFalse(app.exception)
        self.assertEqual(get_state()["charging_schedules"][0]["schedule_id"], sched_id)
        self.assertEqual(get_state()["charging_schedules"][0]["status"], "CONFIRMED")

        app.button(key="operator_nav_button_resources").click().run()
        self.assertFalse(app.exception)
        self.assertIsNotNone(app.date_input(key="sub04_monitor_day"))
        self.assertIsNotNone(app.time_input(key="sub04_monitor_from"))
        self.assertIn("Đỉnh công suất đã phân bổ", [metric.label for metric in app.metric])

    def test_student_mobile_parking_charging_and_operator_dispatch_reschedule(self) -> None:
        from streamlit.testing.v1 import AppTest

        app = AppTest.from_file(APP_PATH, default_timeout=30).run()
        self._login(app, "student")

        # Exercise the same full-day parking booking and charging slot regardless of the server hour.
        day = datetime.now().astimezone().date() + timedelta(days=1)
        app.button(key="mob_nav_parking").click().run()
        app.button(key="s3_svc_open_parking").click().run()
        self.assertFalse(app.exception)
        app.date_input(key="s3_pk_day").set_value(day).run()
        charging_bay = next(button for button in app.button if (button.key or "").endswith("_PS-201"))
        charging_bay.click().run()
        if any(button.key == "s3_sh_off_2" for button in app.button):
            app.button(key="s3_sh_off_2").click().run()
        app.text_input(key="s3_pk_plate_input").set_value("59A-12345").run()
        app.button(key="s3_pk_confirm").click().run()
        self.assertFalse(app.exception)
        self.assertEqual(len(get_state()["parking_reservations"]), 1)
        app.button(key="s3_ps_home").click().run()

        app.button(key="s3_svc_open_charging").click().run()
        app.date_input(key="s3_cg_day").set_value(day).run()
        self.assertFalse(app.exception)
        self.assertTrue(any("Trạm ĐH Bách Khoa (CS2)" in row.value for row in app.markdown))
        self.assertIn("Trụ #09", app.button(key="s3_cp_on_CP-009").label)
        self.assertIn("Đã chọn", app.button(key="s3_cp_on_CP-009").label)
        self.assertEqual(sum(button.label == "Đổi trạm" for button in app.button), 1)
        app.button(key="s3_cg_confirm").click().run()
        self.assertFalse(app.exception)
        self.assertEqual(len(get_state()["charging_requests"]), 1)
        self.assertEqual(len(get_state()["parking_reservations"]), 1)
        self.assertEqual(get_state()["charging_requests"][0]["license_plate"], "59A-12345")
        self.assertTrue(any("Trụ #09" in row.value for row in app.markdown))
        app.button(key="s3_cs_home").click().run()
        app.button(key="s3_svc_open_charging").click().run()
        self.assertEqual(sum(button.label == "Đổi trạm" for button in app.button), 1)
        app.button(key="s3_cg_switch_hub").click().run()
        self.assertEqual(app.session_state["s3_selected_hub"], "HUB-04")
        app.button(key="s3_cg_back").click().run()

        # Switch to Operator: Dispatch 1 bike & complete arrival; confirm schedule then replace broken point
        app.button(key="mob_nav_profile").click().run()
        app.button(key="prof_signout").click().run()
        self._login(app, "operator")

        app.button(key="operator_nav_button_dispatch").click().run()
        qty_input = next(n for n in app.number_input if (n.key or "").startswith("sub05_qty_"))
        qty_input.set_value(1).run()
        app.button(key="sub05_confirm").click().run()
        self.assertFalse(app.exception)
        oid = get_state()["dispatch_orders"][0]["order_id"]
        app.button(key=f"sub05_depart_{oid}").click().run()
        self.assertFalse(app.exception)
        app.button(key=f"sub05_done_{oid}").click().run()
        self.assertFalse(app.exception)
        self.assertEqual(get_state()["dispatch_orders"][0]["status"], "COMPLETED")

        # Schedule student parking charging at HUB-03, report an incident, then replace the charger
        app.button(key="operator_nav_button_schedule").click().run()
        app.selectbox(key="sub04_selected_hub").set_value("HUB-03").run()
        creq_id = get_state()["charging_requests"][0]["request_id"]
        app.button(key=f"sub04_propose_{creq_id}").click().run()
        sched_id = get_state()["charging_schedules"][0]["schedule_id"]
        app.button(key=f"sub04_confirm_{sched_id}").click().run()
        assigned_pt = get_state()["charging_schedules"][0]["charging_point_id"]
        self.assertEqual(assigned_pt, "CP-009")
        self.assertTrue(any("Trụ #09" in row.value for row in app.markdown))

        app.button(key="operator_nav_button_resources").click().run()
        # Report incident on assigned point via Incidents page
        app.button(key="operator_nav_button_incidents").click().run()
        app.button(key="sub05_new_incident").click().run()
        app.selectbox(key="sub05_inc_hub").set_value("HUB-03").run()
        app.selectbox(key="sub05_inc_rtype").set_value("CHARGING_POINT").run()
        app.selectbox(key="sub05_inc_res").set_value(assigned_pt).run()
        app.text_area(key="sub05_inc_desc").set_value("Mất tín hiệu trụ sạc").run()
        app.button(key="sub05_inc_submit").click().run()
        self.assertFalse(app.exception)

        # Jump from incident row to Lập lịch sạc -> preview & confirm replacement point
        inc_id = get_state()["incidents"][-1]["incident_id"]
        app.button(key=f"sub05_act_{inc_id}").click().run()
        self.assertFalse(app.exception)
        app.button(key=f"sub04_act_findrep_{sched_id}").click().run()
        self.assertFalse(app.exception)
        self.assertEqual(get_state()["charging_schedules"][0]["charging_point_id"], assigned_pt)
        app.button(key=f"sub04_confirm_rep_{sched_id}").click().run()
        self.assertFalse(app.exception)
        self.assertEqual(get_state()["charging_schedules"][0]["charging_point_id"], "CP-010")

        app.button(key="operator_sign_out").click().run()
        self._login(app, "student")
        app.button(key="mob_nav_profile").click().run()
        self.assertTrue(any("Hồ Nguyễn Thùy Dung" in row.value for row in app.markdown))
        app.button(key="mob_nav_parking").click().run()
        self.assertIn("Trụ đã phân bổ · Trụ #10", [row.value for row in app.caption])


    def test_operator_charging_actions_restore_view_and_interrupt(self):
        from streamlit.testing.v1 import AppTest

        state = get_state()
        reservation = discovery.create_reservation(state, "STU-001", "HUB-01")
        vehicle = trips.get_available_vehicles_at_hub(state, "HUB-01")[0]
        pickup = trips.pickup_vehicle(
            state, "STU-001", reservation["reservation_id"], vehicle["vehicle_id"], reservation["pickup_code"]
        )
        self.assertTrue(pickup["ok"])
        returned = trips.return_vehicle(state, "STU-001", pickup["trip"]["trip_id"], "HUB-01", 12)
        self.assertTrue(returned["ok"])
        request_id = returned["charging_request"]["request_id"]

        app = AppTest.from_file(APP_PATH, default_timeout=30).run()
        self._login(app, "operator")
        seed_point = next(p for p in state["charging_points"] if p["charging_point_id"] == "CP-003")
        with self.edit_state():
            seed_point["data_validity"] = "DISCONNECTED"
        app.button(key="operator_nav_button_resources").click().run()
        self.assertFalse(app.exception)
        resource_text = [row.value for row in app.markdown]
        self.assertTrue(any("Chưa có bản ghi phiên sạc" in row for row in resource_text))
        self.assertFalse(any("EV-009" in row for row in resource_text))
        self.assertTrue(any(">2 Không khả dụng<" in row for row in resource_text))
        self.assertFalse(any(" Hỏng<" in row for row in resource_text))
        seed_point.pop("data_validity")

        from modules.sub04.ui import _format_battery

        battery_samples = (
            (None, "—"), ("bad", "—"), (float("nan"), "—"), ("NaN", "—"),
            (float("inf"), "—"), (-1, "—"), (101, "—"), (True, "—"),
            (10**1000, "—"), ("24.5", "24.5%"), (0, "0%"), (100, "100%"),
        )
        for index, (value, expected) in enumerate(battery_samples):
            with self.subTest(battery_case=index):
                self.assertEqual(_format_battery(value), expected)
            with self.edit_state():
                state["shared_charging_requests"].append(dict(
                    state["shared_charging_requests"][0],
                    request_id=f"BATTERY-{index}", vehicle_id=f"BATTERY-FIXTURE-{index}",
                    current_battery=value,
                ))
        app.button(key="operator_nav_button_priority").click().run()
        self.assertFalse(app.exception)
        self.assertTrue(any(">24.5%</div>" in row.value for row in app.markdown))
        for index in range(len(battery_samples)):
            self.assertIsNotNone(app.button(key=f"sub04_skip_BATTERY-{index}"))
        with self.edit_state():
            del state["shared_charging_requests"][1:]

        app.button(key=f"sub04_skip_{request_id}").click().run()
        self.assertFalse(any(b.key == f"sub04_skip_{request_id}" for b in app.button))
        self.assertEqual(state["shared_charging_requests"][0]["status"], "PENDING")
        app.button(key="sub04_restore_hidden").click().run()
        self.assertIsNotNone(app.button(key=f"sub04_skip_{request_id}"))
        app.button(key="sub04_save_departure").click().run()

        draft = charging.propose_charging_schedule(state, request_id)
        sid = draft["schedule_id"]
        charging.confirm_charging_schedule(state, sid)
        app.button(key="operator_nav_button_resources").click().run()
        app.button(key=f"sub04_view_sc_{sid}").click().run()
        self.assertFalse(app.exception, [e.value for e in app.exception])
        self.assertEqual(app.session_state["operator_nav"], "schedule")
        self.assertEqual(app.session_state["sub04_focused_schedule"], sid)
        self.assertIsNotNone(app.button(key=f"sub04_cancel_{sid}"))
        self.assertFalse(any(button.key == "sub04_update_progress" for button in app.button))

        session_start = datetime.fromisoformat(draft["start_time"]) + timedelta(seconds=1)
        with patch.object(charging, "_now", return_value=session_start):
            charging.update_charging_progress(state, sid, 40)
            point = next(p for p in state["charging_points"] if p["charging_point_id"] == draft["charging_point_id"])
            with self.edit_state():
                point["data_validity"] = "DISCONNECTED"
            app.button(key="sub04_go_resources").click().run()
            self.assertEqual(app.session_state["operator_nav"], "resources")
            self.assertTrue(app.button(key="sub04_resource_update").disabled)
            self.assertIn("PHIÊN BỊ ẢNH HƯỞNG", " ".join(row.value for row in app.markdown))
            app.button(key=f"sub04_stop_sc_{sid}").click().run()
        self.assertFalse(app.exception, [e.value for e in app.exception])
        self.assertEqual(state["charging_schedules"][0]["status"], "INTERRUPTED")
        self.assertEqual(state["charging_schedules"][0]["progress"], 40)
        self.assertEqual(vehicle["status"], "CHARGING")
        queued = charging.get_pending_charging_requests(state, "HUB-01")
        self.assertEqual(len(queued), 1)
        self.assertEqual(queued[0]["vehicle_id"], vehicle["vehicle_id"])

    def test_parking_date_is_explicit_and_invalid_submission_keeps_bays_free(self):
        from streamlit.testing.v1 import AppTest

        now = datetime.now().astimezone().replace(hour=20, minute=0, second=0, microsecond=0)

        class FixedClock(datetime):
            @classmethod
            def now(cls, tz=None):
                return now.astimezone(tz) if tz else now.replace(tzinfo=None)

        with patch("modules.sub03.ui.datetime", FixedClock), patch("modules.sub03.service._now", return_value=now):
            app = AppTest.from_file(APP_PATH, default_timeout=30).run()
            self._login(app, "student")
            app.button(key="mob_nav_parking").click().run()
            app.button(key="s3_svc_open_parking").click().run()
            self.assertTrue(app.button(key="s3_sh_off_0").disabled)
            self.assertTrue(app.button(key="s3_sh_off_1").disabled)
            day = now.date() + timedelta(days=1)
            app.date_input(key="s3_pk_day").set_value(day).run()
            app.button(key="s3_sh_off_0").click().run()
            app.text_input(key="s3_pk_plate_input").set_value("").run()
            app.button(key="s3_pk_confirm").click().run()
            self.assertTrue(app.error)
            self.assertFalse(get_state()["temporary_holds"])
            self.assertFalse(get_state()["parking_reservations"])

            app.text_input(key="s3_pk_plate_input").set_value("59A-12345").run()
            app.button(key="s3_pk_confirm").click().run()
            self.assertFalse(app.exception)
            reservation = get_state()["parking_reservations"][0]
            self.assertEqual(datetime.fromisoformat(reservation["start_iso"]).date(), day)
            self.assertTrue(any(day.strftime("%d/%m/%Y") in row.value for row in app.markdown))

    def test_charging_screen_blocks_all_slots_when_charger_bays_are_full(self):
        from streamlit.testing.v1 import AppTest

        state = get_state()
        with self.edit_state():
            for space in state["parking_spaces"]:
                if space["hub_id"] == "HUB-01" and space["has_charger"]:
                    space["status"] = "RESERVED"

        app = AppTest.from_file(APP_PATH, default_timeout=30).run()
        self._login(app, "student")
        app.button(key="mob_nav_parking").click().run()
        app.button(key="s3_main_hub_off_HUB-01").click().run()
        app.button(key="s3_svc_open_charging").click().run()
        self.assertFalse(app.exception)
        slots = [button for button in app.button if (button.key or "").startswith("s3_ts_")]
        self.assertEqual(len(slots), 4)
        self.assertTrue(all(slot.disabled for slot in slots))
        self.assertTrue(any("Hết ô đỗ hỗ trợ sạc" in slot.label for slot in slots))
        self.assertFalse(any(button.key == "s3_cg_confirm" for button in app.button))
        self.assertFalse(state["charging_requests"])

    def test_invalid_charging_submission_does_not_book_parking(self):
        from streamlit.testing.v1 import AppTest

        app = AppTest.from_file(APP_PATH, default_timeout=30).run()
        self._login(app, "student")
        app.button(key="mob_nav_parking").click().run()
        app.button(key="s3_svc_open_charging").click().run()
        app.number_input(key="s3_cg_cur_bat").set_value(95).run()
        app.button(key="s3_cg_confirm").click().run()
        self.assertFalse(app.exception)
        self.assertTrue(any("Mức pin mục tiêu" in error.value for error in app.error))
        self.assertFalse(get_state()["parking_reservations"])
        self.assertFalse(get_state()["charging_requests"])
        self.assertFalse(get_state()["temporary_holds"])

    def test_student_can_retry_acknowledged_return_from_ui(self):
        from streamlit.testing.v1 import AppTest

        app = AppTest.from_file(APP_PATH, default_timeout=30).run()
        self._login(app, "student")
        for key in ("s1_hub_ok_HUB-01", "s1_det_book_veh", "s1_succ_goto_pickup"):
            app.button(key=key).click().run()
            self.assertFalse(app.exception)
        self._enter_pickup_code(app, get_state()["reservations"][0])
        for key in ("s2_pu_confirm", "s2_goto_return"):
            app.button(key=key).click().run()
            self.assertFalse(app.exception)
        app.slider(key="s2_ret_battery").set_value(12).run()
        with patch.object(charging, "receive_shared_vehicle_charging_need", side_effect=RuntimeError("test")):
            with self.assertLogs(trips.__name__, level="ERROR"):
                app.button(key="s2_ret_confirm").click().run()
        self.assertFalse(app.exception)
        trip = get_state()["trips"][0]
        self.assertTrue(trip["is_active"])
        bay_id = trip["return_reconciliation"]["space_id"]
        self.assertTrue(any("Đang đối soát" in message.value for message in app.warning))
        app.button(key="s2_retry_return").click().run()
        self.assertFalse(app.exception)
        self.assertFalse(trip["is_active"])
        self.assertEqual(trip["returned_space_id"], bay_id)
        self.assertEqual(len(get_state()["shared_charging_requests"]), 1)

    def test_trip_incident_report_leaves_trip_running_until_safe_stop(self):
        from streamlit.testing.v1 import AppTest

        app = AppTest.from_file(APP_PATH, default_timeout=30).run()
        self._login(app, "student")
        for key in ("s1_hub_ok_HUB-01", "s1_det_book_veh", "s1_succ_goto_pickup"):
            app.button(key=key).click().run()
            self.assertFalse(app.exception, (key, [e.value for e in app.exception]))
        self._enter_pickup_code(app, get_state()["reservations"][0])
        for key in ("s2_pu_confirm", "s2_goto_mid_inc", "s2_mi_submit"):
            app.button(key=key).click().run()
            self.assertFalse(app.exception, (key, [e.value for e in app.exception]))
        state = get_state()
        trip = state["trips"][0]
        self.assertTrue(trip["is_active"])
        self.assertIsNone(trip["destination_hub_id"])
        self.assertEqual(state["incidents"][-1]["resource_id"], trip["vehicle_id"])
        self.assertFalse(any(p.get("vehicle_id") == trip["vehicle_id"] for p in state["parking_spaces"]))

    def test_operator_follows_existing_incoming_order_from_shortage_alert(self):
        from streamlit.testing.v1 import AppTest

        hub_id = "HUB-03"
        healthy = operations.get_transferable_vehicles(hub_id)["vehicles"]
        with self.edit_state():
            for vehicle in healthy[3:]:
                vehicle["status"] = "UNAVAILABLE"
        incident = operations.create_or_update_incident(healthy[0]["vehicle_id"], "Xe phải bảo trì")["incident"]

        app = AppTest.from_file(APP_PATH, default_timeout=30).run()
        self._login(app, "operator")
        app.button(key="operator_nav_button_incidents").click().run()
        app.button(key=f"sub05_act_{incident['incident_id']}").click().run()
        self.assertEqual(app.selectbox(key="sub05_tgt").value, hub_id)
        app.number_input(key="sub05_qty_HUB-01_ELECTRIC_BICYCLE").set_value(1).run()
        app.button(key="sub05_confirm").click().run()
        order = get_state()["dispatch_orders"][0]

        app.button(key="operator_nav_button_network").click().run()
        track = next(button for button in app.button if button.label == "Theo dõi xe đến →")
        track.click().run()
        arrive_key = f"sub05_arrive_{order['order_id']}"
        self.assertFalse(any(button.key == arrive_key for button in app.button))
        self.assertTrue(any("Đang giữ ô tiếp nhận" in row.value for row in app.markdown))

        self.assertTrue(operations.depart_dispatch_order(order["order_id"])["ok"])
        app.run()
        app.button(key=arrive_key).click().run()
        self.assertFalse(app.exception)
        self.assertEqual(self.record("dispatch_orders", "order_id", order["order_id"])["status"], "COMPLETED")
        app.button(key="operator_nav_button_incidents").click().run()
        self.assertEqual(app.button(key=f"sub05_act_{incident['incident_id']}").label, "Xem trạm")

    def test_operator_cannot_confirm_dispatch_above_target_capacity(self):
        from streamlit.testing.v1 import AppTest

        with self.edit_state() as state:
            for space in state["parking_spaces"]:
                if space["hub_id"] == "HUB-05" and space["status"] == "AVAILABLE":
                    space["status"] = "IN_USE"
        app = AppTest.from_file(APP_PATH, default_timeout=30).run()
        self._login(app, "operator")
        app.button(key="operator_nav_button_dispatch").click().run()
        app.selectbox(key="sub05_tgt").set_value("HUB-05").run()
        app.number_input(key="sub05_qty_HUB-01_ELECTRIC_BICYCLE").set_value(1).run()
        self.assertTrue(app.button(key="sub05_confirm").disabled)
        self.assertTrue(any("Hub đích" in warning.value for warning in app.warning))
        self.assertFalse(get_state()["dispatch_orders"])

    def test_operator_can_switch_to_dashboard_and_cancel_running_simulation(self):
        from streamlit.testing.v1 import AppTest

        original = simulation._simulate_metro_surge
        started, release = Event(), Event()

        def hold_calculation(result):
            started.set()
            if not release.wait(timeout=10):
                raise RuntimeError("Test did not release the worker")
            original(result)

        app = AppTest.from_file(APP_PATH, default_timeout=30).run()
        self._login(app, "operator")
        with patch.object(simulation, "_simulate_metro_surge", hold_calculation):
            try:
                app.button(key="operator_nav_button_simulation").click().run()
                app.button(key="sub06_capture_snapshot").click().run()
                app.button(key="sub06_run_simulation").click().run()
                self.assertTrue(started.wait(timeout=5))
                app.button(key="operator_nav_button_network").click().run()
                self.assertFalse(app.exception)
                app.button(key="operator_nav_button_simulation").click().run()
                app.button(key="sub06_cancel_simulation").click().run()
                self.assertFalse(app.exception)
                self.assertTrue(any("Đã hủy mô phỏng" in msg.value for msg in app.info))
            finally:
                release.set()
        self.assertEqual(get_sandbox_store()["sessions"][-1]["status"], "CANCELLED")
        self.assertFalse(simulation.get_sandbox_history())


if __name__ == "__main__":
    unittest.main()
