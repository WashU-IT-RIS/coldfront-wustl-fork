import argparse

from django.core.management.base import BaseCommand

from coldfront.plugins.qumulo.tasks_organized.align_ad_groups import align_ad_groups


class Command(BaseCommand):
    help = "Align AD groups for a specific storage group"

    def add_arguments(self, parser):
        parser.add_argument(
            "--dry-run",
            action=argparse.BooleanOptionalAction,
            default=True,
            help="Only report misalignments without making changes (default: true). "
            "Use --no-dry-run to apply changes.",
        )
        parser.add_argument(
            "--target-allocation-id",
            type=int,
            default=None,
            help="Only align the AD groups for this storage allocation ID.",
        )

    def handle(self, *args, **options):
        align_ad_groups(
            dry_run=options["dry_run"],
            target_allocation_id=options["target_allocation_id"],
        )
