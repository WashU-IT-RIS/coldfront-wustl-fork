from coldfront.plugins.qumulo.services.itsm.itsm_client_handler import ItsmClientHandler
from coldfront.plugins.qumulo.validators import is_float
from coldfront.core.allocation.models import (
    Allocation,
    AllocationLinkage,
    AllocationQuerySet,
)
from coldfront.core.project.models import Project
from coldfront.core.constants import CONDO_PROJECT_QUOTA
from datetime import datetime, date, time
from django.utils.html import escape
from typing import Any, Optional
import re


NO_USAGE_DATA = "No data"
HTML_TABLE_STYLE = "border-collapse:collapse;font-family:Arial,Helvetica,sans-serif;font-size:14px;"
HTML_CELL_STYLE = "border:1px solid #ccc;padding:4px 12px;"


class StorageUsageReport:
    def __init__(self, usage_date=None):
        if usage_date is None:
            usage_date = datetime.combine(date.today(), time.min)
        self.usage_date = usage_date

    def _convert_usage_units(self, usages: list) -> list:
        """
        Replace the usage_kb column with usage_gb and usage_tb columns,
        keeping the original column position.
        """
        converted = []
        for entry in usages:
            new_entry = {}
            for key, val in entry.items():
                if key == "usage_kb" and val == NO_USAGE_DATA:
                    new_entry["usage_gb"] = NO_USAGE_DATA
                    new_entry["usage_tb"] = NO_USAGE_DATA
                elif key == "usage_kb":
                    usage_kb = float(val)
                    new_entry["usage_gb"] = str(usage_kb / 1024**2)
                    new_entry["usage_tb"] = str(usage_kb / 1024**3)
                else:
                    new_entry[key] = val
            converted.append(new_entry)
        return converted

    def _table_parts(self, usages: list) -> tuple[list[str], list[bool], list[list[str]]]:
        """
        Turn the list of usages into column titles, a per-column "is numeric" flag,
        and the formatted cell strings, so the text and HTML tables match.
        A column is numeric if every value is a float or NO_USAGE_DATA (and some are floats).
        """
        keys = list(usages[-1].keys())
        titles = []
        is_numeric = []
        rows = [[] for _ in usages]
        for key in keys:
            # GB/TB values are often small, so show them with 2 decimal places
            decimals = 2 if key in ("usage_gb", "usage_tb") else 0
            titles.append(
                re.sub(
                    r" (Kb|Gb|Tb)$",
                    lambda m: f" ({m.group(1).upper()})",
                    re.sub(r"^Pi$", "PI", key.replace("_", " ").title()),
                )
            )
            numeric = all(
                is_float(entry[key]) or entry[key] == NO_USAGE_DATA for entry in usages
            ) and any(is_float(entry[key]) for entry in usages)
            is_numeric.append(numeric)
            for row, entry in zip(rows, usages):
                row.append(self._format_cell(entry[key], numeric, decimals))
        return titles, is_numeric, rows

    def _format_usage_report(self, usages: list) -> str:
        """
        Format the list of usages as a table-like report string.
        If the column is float, align its values to the right, else, align to the left.
        A float column may also contain NO_USAGE_DATA, which is right-aligned as-is.
        """
        if not usages:
            return "No usage data available."

        titles, is_numeric, rows = self._table_parts(usages)
        widths = [
            max(len(title), *(len(row[i]) for row in rows))
            for i, title in enumerate(titles)
        ]

        header = " | ".join(title.center(width) for title, width in zip(titles, widths))
        separator = "-+-".join("-" * width for width in widths)
        lines = [
            " | ".join(
                val.rjust(width) if numeric else val.ljust(width)
                for val, width, numeric in zip(row, widths, is_numeric)
            )
            for row in rows
        ]
        return "\n".join([header, separator] + lines)

    def _format_usage_report_html(self, usages: list) -> str:
        """
        Format the list of usages as an HTML table, with inline styles because
        many email clients ignore <style> blocks. Numeric columns are right-aligned.
        """
        if not usages:
            return "<p>No usage data available.</p>"

        titles, is_numeric, rows = self._table_parts(usages)
        aligns = ["right" if numeric else "left" for numeric in is_numeric]
        header = "".join(
            f'<th style="{HTML_CELL_STYLE}background-color:#f2f2f2;text-align:{align};">'
            f"{escape(title)}</th>"
            for title, align in zip(titles, aligns)
        )
        body = "".join(
            "<tr>"
            + "".join(
                f'<td style="{HTML_CELL_STYLE}text-align:{align};">{escape(val)}</td>'
                for val, align in zip(row, aligns)
            )
            + "</tr>"
            for row in rows
        )
        return (
            f'<table style="{HTML_TABLE_STYLE}">'
            f"<thead><tr>{header}</tr></thead><tbody>{body}</tbody></table>"
        )

    def _format_cell(self, val: Any, is_float_col: bool, decimals: int) -> str:
        if is_float_col and is_float(val):
            return f"{float(val):,.{decimals}f}"
        return str(val)

    def get_departments_by_school(self, school_unit="ALL") -> list:
        itsm_client = ItsmClientHandler("/v2/rest/attr/info/department")
        uri_filters = self._format_filter_for_dept_by_unit(school_unit)
        departments = itsm_client.get_data("number", uri_filters)
        dept_numbers = [dept["number"] for dept in departments]
        return dept_numbers

    def _format_filter_for_dept_by_unit(self, unit: str) -> str:
        if unit == "ALL":
            return f"{{{self._filter_for_valid_dept_number()}}}"
        else:
            return f'{{"unit":"{unit}",{self._filter_for_valid_dept_number()}}}'

    def _filter_for_valid_dept_number(self) -> str:
        # Only include department numbers starting with CH or AU
        # ~* is case-insensitive regex match
        return '"number":{"operator":"~*","value":["^CH|^AU"]}'

    def get_allocations(self) -> AllocationQuerySet:
        return self.get_allocations_by_school("ALL")

    def get_allocations_by_school(self, school_unit="ALL") -> AllocationQuerySet:
        allocations = Allocation.objects.parents().filter(
            allocationattribute__allocation_attribute_type__name="department_number",
            allocationattribute__value__in=self.get_departments_by_school(school_unit),
            status__name="Active",
        )
        return allocations

    def get_allocations_by_project(self, project: str) -> AllocationQuerySet:
        project_object = Project.objects.get(title=project)
        project_id = project_object.pk
        # Every active, top-level storage allocation in the project (no sub-allocations)
        return (
            Allocation.objects.parents()
            .active_storage()
            .filter(project__pk=project_id)
            .distinct()
        )

    def _get_suballocation_ids(self) -> list[int]:
        suballoc_ids = list()
        for linkage in AllocationLinkage.objects.all():
            for child in linkage.children.all():
                suballoc_ids.append(child.pk)
        return suballoc_ids

    def get_usages_by_pi_for_school(self, school_unit="ALL") -> list[dict[str, Any]]:
        pi_usages = list()
        allocations = self.get_allocations_by_school(school_unit)
        for allocation in allocations:
            pi = allocation.project.pi.username
            usage = allocation.get_usage_kb_by_date(self.usage_date)
            if usage is None:
                continue
            if any(entry["pi"] == pi for entry in pi_usages):
                for entry in pi_usages:
                    if entry["pi"] == pi:
                        entry["usage_kb"] = str(float(entry["usage_kb"]) + usage)
                        entry[
                            "filesystem_path"
                        ] += f", {allocation.get_attribute('storage_filesystem_path')}"
            else:
                usage_entry = dict()
                usage_entry["pi"] = pi
                usage_entry["usage_kb"] = str(usage)
                usage_entry["filesystem_path"] = allocation.get_attribute(
                    "storage_filesystem_path"
                )
                pi_usages.append(usage_entry)

        if not pi_usages:
            return []
        sorted_usages_by_pi = sorted(pi_usages, key=lambda x: x["pi"])
        return sorted_usages_by_pi

    def get_usages_for_project(self, project: str) -> list[dict[str, Any]]:
        """
        One row per allocation in the project, sorted by filesystem path.
        Allocations with no usage recorded on the report date get NO_USAGE_DATA.
        """
        usages = list()
        for allocation in self.get_allocations_by_project(project):
            usage = allocation.get_usage_kb_by_date(self.usage_date)
            usages.append(
                {
                    "filesystem_path": allocation.get_attribute(
                        "storage_filesystem_path"
                    ),
                    "usage_kb": NO_USAGE_DATA if usage is None else str(usage),
                }
            )

        return sorted(usages, key=lambda x: str(x["filesystem_path"]))

    def _find_max_length_of_key(self, usage_list: list, key: str) -> int:
        return max(len(entry[key]) for entry in usage_list) if usage_list else 0

    def generate_report_for_school(self, school_unit="ALL") -> str:
        usages = self.get_usages_by_pi_for_school(school_unit)
        return self._format_usage_report(usages)

    def get_project_summary(self, project: str) -> dict[str, float]:
        """
        Summarize the condo's quota and usage, all values in TB.
        storage_quota is stored in TB; usage is converted from KB (1 TB = 1024**3 KB).
        """
        allocated_tb = 0.0
        used_tb = 0.0
        for allocation in self.get_allocations_by_project(project):
            quota = allocation.get_attribute("storage_quota")
            allocated_tb += float(quota)
            usage_kb = allocation.get_usage_kb_by_date(self.usage_date)
            if usage_kb is not None:
                used_tb += usage_kb / 1024**3

        return {
            "total_quota_tb": float(CONDO_PROJECT_QUOTA),
            "allocated_tb": allocated_tb,
            "unallocated_tb": CONDO_PROJECT_QUOTA - allocated_tb,
            "used_tb": used_tb,
        }

    def _format_tb(self, value: float, decimals: int = 0) -> str:
        return f"{value:,.{decimals}f} TB"

    def _format_percent(self, part: float, whole: float) -> str:
        return f"{part / whole * 100:.3f}%" if whole else "N/A"

    def _project_summary_rows(self, summary: dict[str, float]) -> list[tuple[str, str]]:
        total = summary["total_quota_tb"]
        allocated = summary["allocated_tb"]
        return [
            ("Total condo quota", self._format_tb(total)),
            (
                "Allocated to PIs",
                f"{self._format_tb(allocated)} ({self._format_percent(allocated, total)})",
            ),
            ("Unallocated", self._format_tb(summary["unallocated_tb"])),
            (
                "Used",
                f"{self._format_tb(summary['used_tb'], decimals=3)}"
                f" ({self._format_percent(summary['used_tb'], allocated)} of allocated)",
            ),
        ]

    def _format_project_summary(self, summary: dict[str, float]) -> str:
        return "\n".join(
            f"{label}: {value}" for label, value in self._project_summary_rows(summary)
        )

    def _format_project_summary_html(self, summary: dict[str, float]) -> str:
        rows = "".join(
            f'<tr><th style="{HTML_CELL_STYLE}background-color:#f2f2f2;text-align:left;">'
            f"{escape(label)}</th>"
            f'<td style="{HTML_CELL_STYLE}text-align:right;">{escape(value)}</td></tr>'
            for label, value in self._project_summary_rows(summary)
        )
        return f'<table style="{HTML_TABLE_STYLE}"><tbody>{rows}</tbody></table>'

    def generate_report_for_project(self, project: Any) -> str:
        summary = self._format_project_summary(self.get_project_summary(project))
        usages = self.get_usages_for_project(project)
        table = self._format_usage_report(self._convert_usage_units(usages))
        return f"{summary}\n\n{table}"

    def generate_html_report_for_project(self, project: Any) -> str:
        """The same report as generate_report_for_project, as HTML for email."""
        summary = self._format_project_summary_html(self.get_project_summary(project))
        usages = self.get_usages_for_project(project)
        table = self._format_usage_report_html(self._convert_usage_units(usages))
        return f"{summary}<br>{table}"
