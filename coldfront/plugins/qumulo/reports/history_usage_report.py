from coldfront.core.allocation.models import (
    Allocation,
    AllocationAttribute,
    AllocationAttributeUsage,
)
from django.db.models import OuterRef, Subquery
from datetime import date

from pint import UnitRegistry

usage_date = date(2026, 12, 1)

with open("input_keys", "r") as f:
    washu_keys = [line.strip() for line in f]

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


# entry example: (first_name, last_name, username, storage_filesystem_path, storage_quota_usage)
for (
    first_name,
    last_name,
    username,
    storage_filesystem_path,
    storage_quota_usage,
) in usages_date_for_active_allocations:
    storage_quota_usage_tb = (
        round(
            (max(0, storage_quota_usage or 0) * unit_registry.byte)
            .to(unit_registry.terabyte)
            .magnitude,
            2,
        )
        if storage_quota_usage
        else 0
    )
    print(
        f"{first_name}, {last_name}, {username}, {storage_filesystem_path}, {storage_quota_usage_tb}"
    )
