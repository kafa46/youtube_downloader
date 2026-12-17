# server/state_quota.py

from datetime import datetime, timezone
from server import db
from server.models import QuotaStatus


def _ensure_today_quota(quota: QuotaStatus) -> QuotaStatus:
    """
    일일 한도는 날짜 기준으로 자동 리셋한다.
    - last_updated가 없거나 오늘 이전이면 remaining을 10,000으로 되돌린다.
    """
    now = datetime.now(timezone.utc)
    print(f"Checking quota reset: now={now}, last_updated={quota.last_updated}")
    print(f"Current remaining quota: {quota.remaining}")
    if not quota.last_updated or quota.last_updated.date() < now.date():
        quota.remaining = 10_000
        quota.last_updated = now
        db.session.commit()
    return quota

def get_quota() -> int:
    quota = QuotaStatus.query.first()
    if not quota:
        quota = QuotaStatus(remaining=10_000)
        db.session.add(quota)
        db.session.commit()
    quota = _ensure_today_quota(quota)
    return quota.remaining


def reduce_quota(amount=100):
    quota = QuotaStatus.query.first()
    if quota:
        quota.remaining = max(0, quota.remaining - amount)
        quota.last_updated = datetime.now(timezone.utc)
        db.session.commit()


def reset_quota():
    quota = QuotaStatus.query.first()
    if not quota:
        quota = QuotaStatus(remaining=10_000)
        db.session.add(quota)
    else:
        quota.remaining = 10000
    quota.last_updated = datetime.now(timezone.utc)
    db.session.commit()
