from coldfront.core.allocation.models import (
    Allocation,
    AllocationAttribute,
    AllocationAttributeUsage,
)
from django.contrib.auth.models import User
from django.db.models import OuterRef, Subquery
from datetime import date

from pint import UnitRegistry

#TODO: Replace hardcoded usage date with a configurable option or environment variable.
usage_date = date(2026, 12, 1)

#TODO: Replace hardcoded input file path with a configurable option or environment variable.
with open("/tmp/input_keys.txt", "r") as f:
    washu_keys = [line.strip() for line in f if line.strip()]

storage_filesystem_path_sub_query = Subquery(
    AllocationAttribute.objects.filter(
        allocation=OuterRef("pk"),
        allocation_attribute_type__name="storage_filesystem_path",
    ).values("value")
)

usage_sub_query = Subquery(
    AllocationAttributeUsage.history.filter(
        allocation_attribute__allocation=OuterRef("pk"),
        allocation_attribute__allocation_attribute_type__name="storage_quota",
        history_date__date=usage_date,
    ).values("value"),
)

usages_date_for_active_allocations = (
    (
        Allocation.objects.parents()
        .active_storage()
        .consumption()
        .annotate(storage_filesystem_path=storage_filesystem_path_sub_query)
        .annotate(storage_quota_usage=usage_sub_query)
        .order_by(
            "project__pi__last_name",
            "project__pi__first_name",
            "storage_filesystem_path",
        )
    )
    .select_related(
        "project__pi__first_name",
        "project__pi__last_name",
        "project__pi__username",
    )
    .values_list(
        "project__pi__first_name",
        "project__pi__last_name",
        "project__pi__username",
        "storage_filesystem_path",
        "storage_quota_usage",
    )
)

usages_date_for_active_allocations = usages_date_for_active_allocations.filter(
    project__pi__username__in=washu_keys
)


unit_registry = UnitRegistry()


def to_tb(storage_quota_usage):
    if not storage_quota_usage:
        return 0
    return round(
        (max(0, storage_quota_usage) * unit_registry.byte)
        .to(unit_registry.terabyte)
        .magnitude,
        2,
    )


# Group allocation rows by PI username (right side of the join).
allocations_by_username = {}
for (
    first_name,
    last_name,
    username,
    storage_filesystem_path,
    storage_quota_usage,
) in usages_date_for_active_allocations:
    allocations_by_username.setdefault(username, []).append(
        (storage_filesystem_path, storage_quota_usage)
    )

# Names for every requested user that exists, even without a project/allocation.
users_by_username = {
    username: (first_name, last_name)
    for username, first_name, last_name in User.objects.filter(
        username__in=washu_keys
    ).values_list("username", "first_name", "last_name")
}

# LEFT OUTER JOIN: input keys (user) -> project PI -> allocations.
# Every input key produces at least one row; missing data is left blank.
# entry example: (first_name, last_name, username, storage_filesystem_path, storage_quota_usage_tb)
# TODO: Folded into the ORM staement above to avoid the manual join here.
for username in washu_keys:
    first_name, last_name = users_by_username.get(username, ("", ""))
    allocations = allocations_by_username.get(username) or [(None, None)]
    for storage_filesystem_path, storage_quota_usage in allocations:
        print(
            f"{first_name}, {last_name}, {username}, "
            f"{storage_filesystem_path or ''}, "
            f"{to_tb(storage_quota_usage) if storage_filesystem_path else ''}"
        )
