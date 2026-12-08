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
with open("/tmp/sponsor_pis.csv", "r") as input_file:
    sponsor_pis = [line.strip().split(",") for line in input_file if line.strip()]


allocation_usage_for_month = (
    AllocationUsage.objects.annotate(status_lower=Lower("status"))
    .filter(
        usage_date=usage_date,
        status_lower__in=BILLABLE_STATUSES,
        sponsor_pi__in=[pi[3] for pi in sponsor_pis],
        tier__in=tier_list,
    )
    .values_list(
        "sponsor_pi",
        "filesystem_path",
        "usage_tb",
        "usage_date",
    )
)

# Initialize a dictionary to store  allocation usage gathered for the month
allocation_dict = {}
for first_name, last_name, email, washukey in sponsor_pis:
    allocation_dict[washukey] = {
        "first_name": first_name,
        "last_name": last_name,
        "email": email,
        "washukey": washukey,
        "allocations": [],
    }
    for allocation in allocation_usage_for_month:
        if allocation[0] == washukey:
            allocation_dict[washukey]["allocations"].append(
                {
                    "first_name": first_name,
                    "last_name": last_name,
                    "email": email,
                    "washukey": washukey,
                    "filesystem_path": allocation[1],
                    "usage_tb": allocation[2],
                    "usage_date": allocation[3],
                }
            )

# print allocation dictionary for each WashU key
with open(f"/tmp/output_{usage_date}.csv", "w") as output_file:
    for washukey, data in allocation_dict.items():
        allocations = data["allocations"]
        print(f"Processing WashU key: {washukey}")
        print(f"Allocations for WashU key {washukey}: {allocations}")
        if not allocations:
            output_file.write(
                f"{data['first_name']},{data['last_name']},{data['email']},{washukey},,,\n"
            )
            continue
        for allocation in allocations:
            output_file.write(
                f"{allocation['first_name']}, {allocation['last_name']}, "
                f"{allocation['email']}, {allocation['washukey']}, {allocation['filesystem_path']}, "
                f"{allocation['usage_tb']}, {allocation['usage_date']}\n"
            )
        print(f"Finished processing WashU key: {washukey}")
