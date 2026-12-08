from django.contrib.auth.models import User
from django.db.models import OuterRef, Subquery
from django.db.models.functions import Lower
from datetime import date

from coldfront.core.billing.models import AllocationUsage
from coldfront.core.constants import BILLABLE_STATUSES

# TODO: Replace hardcoded usage date and tier list (Active or Archive) with a configurable option or environment variable.
usage_date = date(2026, 12, 1)
tier_list = ["Active"]

# TODO: Replace hardcoded input file path with a configurable option or environment variable.
with open("/tmp/input_keys.txt", "r") as input_file:
    washu_keys = [line.strip() for line in input_file if line.strip()]


pi_first_name = Subquery(
    User.objects.filter(username=OuterRef("sponsor_pi")).values("first_name")[:1]
)

pi_last_name = Subquery(
    User.objects.filter(username=OuterRef("sponsor_pi")).values("last_name")[:1]
)


allocation_usage_for_month = (
    AllocationUsage.objects.annotate(status_lower=Lower("status"))
    .filter(
        usage_date=usage_date,
        status_lower__in=BILLABLE_STATUSES,
        sponsor_pi__in=washu_keys,
        tier__in=tier_list,
    )
    .annotate(
        first_name=pi_first_name,
        last_name=pi_last_name,
    )
    .values_list(
        "first_name",
        "last_name",
        "sponsor_pi",
        "filesystem_path",
        "usage_tb",
        "usage_date",
    )
)

# Initialize a dictionary to store  allocation usage gathered for the month
allocation_dict = {}
for washukey in washu_keys:
    allocation_dict[washukey] = []
    for (
        first_name,
        last_name,
        sponsor_pi,
        filesystem_path,
        usage_tb,
        usage_date,
    ) in allocation_usage_for_month:
        if sponsor_pi == washukey:
            allocation_dict[washukey].append(
                {
                    "first_name": first_name if first_name else "",
                    "last_name": last_name if last_name else "",
                    "sponsor_pi": sponsor_pi,
                    "filesystem_path": filesystem_path,
                    "usage_tb": usage_tb,
                    "usage_date": usage_date,
                }
            )

# print allocation dictionary for each WashU key
with open(f"/tmp/output_{usage_date}.csv", "w") as output_file:
    for washukey, allocations in allocation_dict.items():
        if not allocations:
            output_file.write(f",,{washukey},,,\n")
            continue
        for allocation in allocations:
            output_file.write(
                f"{allocation['first_name']}, {allocation['last_name']}, "
                f"{allocation['sponsor_pi']}, {allocation['filesystem_path']}, "
                f"{allocation['usage_tb']}, {allocation['usage_date']}\n"
            )
