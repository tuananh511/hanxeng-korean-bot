from datetime import date, datetime, timedelta, timezone

VN_TZ = timezone(timedelta(hours=7))


def today_vn() -> date:
    return datetime.now(VN_TZ).date()
