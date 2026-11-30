#!/usr/bin/env python3

import os
import smtplib
import subprocess
import sys

from argparse import ArgumentParser
from email.message import EmailMessage
from datetime import date
from utils.coldfront_ad_utils import ColdfrontAdUtils

# Generate a list of email addresses by reading output from the
# "getent group <group name>" command from standard input.  Example "getent"
# output is shown here for the "compute-ris" group (getent group compute-ris):
#
# compute-ris:*:1208827:cspohl,mweil,sleong,a.santiago,tz-kai.lin...


def all_services_arg(arg):
    return arg in [None, "all", "All"]


def generate_message_content(service: str, filenames: list):
    return """
Hello-

You are receiving this message because you or someone on your behalf requested
an email address report for users of {} provided by RIS.
Please see the attached {} for the requested {}:

\t{}

Please note that not all user IDs configured to use the service may be
associated with valid email addresses. The user IDs without email addresses
have been appended to the end of the report.

Thank you,

RIS Application Engineering
        """.format(
        service,
        "files" if len(filenames) > 1 else "file",
        "reports" if len(filenames) > 1 else "report",
        "\n\t".join(filenames),
    )


def generate_file_name(service):
    today = date.today()
    return (
        f"{service}-UserList-" f"{today.year:04d}{today.month:02d}{today.day:02d}.csv"
    )


def generate_report(group, debug=False):
    report = ""
    no_email = set()
    utils = ColdfrontAdUtils()
    report += "Email Addresses\n"
    completed_proc = subprocess.run(
        ["/usr/bin/getent", "group", group], capture_output=True
    )
    lines = completed_proc.stdout.decode("utf-8").split("\n")
    for line in lines:
        uids = list(sorted(set(line.split(":")[-1].split(","))))
        for uid in uids:
            if not uid:
                if debug:
                    print(f"DEBUG Skipping bad uid: {uid}.")
                continue
            uid_resp = utils.get_user_include_user_principal_name(uid)
            attribute_values = uid_resp.get("attributes", {})
            if debug:
                print(f"DEBUG Retrieved attributes for uid {uid}: {attribute_values}")
                print(f"Processing uid: {uid}, mail: {attribute_values.get('mail', None)}, userPrincipalName: {attribute_values.get('userPrincipalName', '')}")

            email_address = (
                attribute_values.get("mail", None)
                or attribute_values.get("userPrincipalName", None)
                or ""
            )
            if len(email_address) == 0:
                if debug:
                    print(f"DEBUG No email address found for uid {uid}.")
                no_email.add(uid)
                continue
            report += f"{email_address}\n"
    report += (
        "####################################\n"
        "# WashU Keys Without Email Addresses #\n"
        "####################################\n"
    )
    for uid in sorted(no_email):
        report += f"{uid}\n"
    return bytes(report, encoding="utf-8")


service_group_map = {
    "All": None,
    "Compute1": "compute",
    "Compute2": "compute2",
    "Storage": "storage",
    "Storage1": "storage1",
    "Storage2": "storage2",
    "Storage3": "storage3",
}
ap = ArgumentParser()
ap.add_argument("-d", "--debug", action="store_true", default=False, required=False)
ap.add_argument(
    "-s",
    "--service",
    choices=list(service_group_map.keys()) + [None],
    dest="service",
    required=False,
    type=str,
    default="All"
)
args = ap.parse_args()
msg = EmailMessage()
# TODO: Make the recipient configurable via environment variable or argument
msg["To"] = os.environ.get("REPORT_RECIPIENT", "bmulligan@wustl.edu")
msg["From"] = "ris-svc-builder@wustl.edu"
print(f"Generating report for service: {args.service}")
if args.service != "All":
    msg["Subject"] = f"RIS User Email Address Report for {args.service}"
    report_filename = generate_file_name(args.service)
    report_data = generate_report(service_group_map[args.service], args.debug)
    msg.set_content(
        generate_message_content(f"the {args.service} service", [report_filename])
    )
    msg.add_attachment(
        report_data, maintype="text", subtype="plain", filename=report_filename
    )
else:
    msg["Subject"] = f"RIS User Email Address Report for All Services"
    reports_dict = {}
    for service_name, group_name in service_group_map.items():
        if service_name == "All":
            continue
        report_filename = generate_file_name(service_name)
        reports_dict[report_filename] = generate_report(group_name, args.debug)
    msg.set_content(
        generate_message_content(
            "all Compute and Active Storage services", list(reports_dict.keys())
        )
    )
    for filename, report_data in reports_dict.items():
        msg.add_attachment(
            report_data, maintype="text", subtype="plain", filename=filename
        )

try:
    with smtplib.SMTP(os.environ.get("SMTP_SERVER", "smtp.ris.wustl.edu")) as smtp:
        smtp.send_message(msg)
except smtplib.SMTPException as e:
    print(f"Failed to send email: {e}")
    sys.exit(1)

sys.exit(0)
