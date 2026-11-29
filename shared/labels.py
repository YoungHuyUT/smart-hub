"""Display labels shared by the Student and Operator interfaces."""


def charging_point_label(point_id: str | None) -> str:
    if not point_id:
        return "—"
    number = point_id.removeprefix("CP-")
    if point_id.startswith("CP-") and number.isdecimal():
        return f"Trụ #{int(number):02d}"
    return point_id
