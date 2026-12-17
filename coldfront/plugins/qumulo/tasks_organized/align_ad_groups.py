from datetime import date
from pprint import pprint
import json

from django.core.mail import EmailMessage

from coldfront.core.allocation.models import (
    Allocation,
    AllocationUser,
    AllocationAttribute,
)
from django.contrib.auth.models import User
from coldfront.core.utils.common import import_from_settings
from coldfront.plugins.qumulo.utils.active_directory_api import ActiveDirectoryAPI
from coldfront.plugins.qumulo.utils.update_user_data import (
    update_user_with_additional_data,
)

EMAIL_SENDER = import_from_settings("EMAIL_SENDER")
EMAIL_ADMIN_LIST = import_from_settings("EMAIL_ADMIN_LIST", [])
EMAIL_ENABLED = import_from_settings("EMAIL_ENABLED", False)


# Compare allocation users against AD group members and gather misalignments.
# If dry_run is False, edit allocation to match AD group membership.
def align_ad_groups(dry_run: bool = True, target_allocation_id: int | None = None):
    storage_allocation_pks = Allocation.objects.active_storage().values_list(
        "pk", flat=True
    )
    if target_allocation_id:
        storage_allocation_pks = storage_allocation_pks.filter(pk=target_allocation_id)

    storage_allocation_pks = list(map(lambda x: str(x), storage_allocation_pks))

    acl_allocation_pks = (
        AllocationAttribute.objects.filter(
            allocation_attribute_type__name="storage_allocation_pk"
        )
        .filter(
            value__in=storage_allocation_pks,
        )
        .values_list("allocation", flat=True)
    )

    acl_allocations = Allocation.objects.filter(pk__in=acl_allocation_pks)

    ad_api = ActiveDirectoryAPI()

    misalignments = []
    for allocation in acl_allocations:
        additional_errors = []
        group_name = allocation.get_attribute("storage_acl_name")
        allocation_users = AllocationUser.objects.filter(allocation=allocation)
        allocation_usernames = [
            allocation_user.user.username for allocation_user in allocation_users
        ]

        try:
            ad_members = ad_api.get_group_members(group_name)
        except ValueError:
            # Group missing in AD or has no members
            additional_errors.append(f"Group {group_name} missing in AD.")
            ad_members = []
        except Exception as e:
            print(f"Error fetching AD members for group {group_name}: {e}")
            exit(1)

        allocation_set = {name.lower() for name in allocation_usernames}
        ad_set = {name.lower() for name in ad_members if name}

        only_in_allocation = sorted(allocation_set - ad_set)
        only_in_allocation = ad_api.get_members(only_in_allocation)
        only_in_allocation = [
            member["attributes"]["sAMAccountName"] for member in only_in_allocation
        ]

        only_in_ad = sorted(ad_set - allocation_set)

        if only_in_allocation or only_in_ad or additional_errors:
            misalignments.append(
                {
                    "allocation_pk": allocation.pk,
                    "group_name": group_name,
                    "in_allocation_not_in_ad": only_in_allocation,
                    "in_ad_not_in_allocation": only_in_ad,
                    "additional_errors": additional_errors,
                }
            )

    if misalignments:
        if EMAIL_ENABLED:
            _email_misalignments_report(misalignments, dry_run=dry_run)
        else:
            pprint(misalignments)

        if not dry_run:
            _run_alignment(misalignments)


def _run_alignment(misalignments: list) -> None:
    for misalignment in misalignments:
        allocation = Allocation.objects.get(pk=misalignment["allocation_pk"])

        for username in misalignment["in_allocation_not_in_ad"]:
            allocation_user = AllocationUser.objects.get(
                allocation=allocation, user__username=username
            )
            allocation_user.delete()

        for username in misalignment["in_ad_not_in_allocation"]:
            try:
                user = User.objects.get(username=username)
            except User.DoesNotExist:
                user = update_user_with_additional_data(username)

            AllocationUser.objects.create(allocation=allocation, user=user)


def _email_misalignments_report(misalignments: list, dry_run: bool = True) -> None:
    today = date.today().isoformat()
    attachment = (
        f"ad_group_misalignments_{today}.json",
        json.dumps(misalignments, indent=4),
        "application/json",
    )

    body = "Attached is the list of storage ACL allocations whose users do not match their AD group members."
    if not dry_run:
        body += " Coldfront records will be updated to reflect the current AD group membership."

    message = EmailMessage(
        subject=f"AD group misalignment report ({today})",
        body=body,
        from_email=EMAIL_SENDER,
        to=EMAIL_ADMIN_LIST,
        attachments=[attachment],
    )
    message.send(fail_silently=False)
