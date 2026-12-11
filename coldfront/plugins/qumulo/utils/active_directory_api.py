from typing import Optional

from ldap3 import Server, Connection, ALL, NTLM, MODIFY_DELETE
from ldap3.extend.microsoft.addMembersToGroups import (
    ad_add_members_to_groups,
)
from ldap3.utils.conv import escape_filter_chars

import os
import re
from dotenv import load_dotenv

load_dotenv(override=True)


class ActiveDirectoryAPI:
    def __init__(self) -> None:
        serverName = os.environ.get("AD_SERVER_NAME")
        adUser = os.environ.get("AD_USERNAME")
        adUserPwd = os.environ.get("AD_USER_PASS")
        server = Server(host=serverName, use_ssl=True, get_info=ALL)
        self.conn = Connection(
            server,
            user="ACCOUNTS\\" + adUser,
            password=adUserPwd,
            authentication=NTLM,
        )
        if not self.conn.bind():
            raise self.conn.result

    def get_user(
        self,
        wustlkey: str,
        search_base: Optional[str] = None,
        attributes: Optional[list[str]] = None,
        memberof_dn: Optional[str] = None,
    ):
        if not wustlkey:
            raise ValueError(("wustlkey must be defined"))

        if search_base is None:
            search_base = "dc=accounts,dc=ad,dc=wustl,dc=edu"

        if attributes is None:
            attributes = ["sAMAccountName", "mail", "givenName", "sn"]

        memberof_clause = f"(memberOf={memberof_dn})" if memberof_dn else ""

        search_filter = f"(&(objectClass=person)(sAMAccountName={escape_filter_chars(wustlkey)}){memberof_clause})"

        self.conn.search(search_base, search_filter, attributes=attributes)

        if not self.conn.response:
            raise ValueError(f"Invalid wustlkey: {wustlkey}")

        return self.conn.response[0]

    def get_users(self, wustlkeys: list[str]):
        search_base = "dc=accounts,dc=ad,dc=wustl,dc=edu"

        user_filter_base = lambda user: f"(sAMAccountName={user})"

        user_filters = f"(|{''.join(map(user_filter_base, wustlkeys))})"

        self.conn.search(
            search_base,
            f"(&(objectClass=person){user_filters})",
            attributes=["sAMAccountName", "mail", "givenName", "sn"],
        )

        if not self.conn.response:
            raise ValueError("Invalid wustlkey")

        return self.conn.response

    def get_member(self, account_name: str):
        search_base = "dc=accounts,dc=ad,dc=wustl,dc=edu"

        self.conn.search(
            search_base,
            f"(&(|(objectClass=group)(objectClass=person))(sAMAccountName={account_name}))",
            attributes=["sAMAccountName", "objectClass"],
        )

        if not self.conn.response:
            raise ValueError("Invalid account_name")

        return self.conn.response[0]

    def get_members(self, account_names: list[str]):
        if not account_names:
            return []

        search_base = "dc=accounts,dc=ad,dc=wustl,dc=edu"

        member_filter_base = lambda member: f"(sAMAccountName={member})"
        member_filters = f"(|{''.join(map(member_filter_base, account_names))})"

        self.conn.search(
            search_base,
            f"(&(|(objectClass=group)(objectClass=person)){member_filters})",
            attributes=["sAMAccountName", "objectClass"],
        )

        if not self.conn.response:
            return []

        return self.conn.response

    def get_members_by_dn(self, dns: list[str]):
        if not dns:
            return []

        search_base = "dc=accounts,dc=ad,dc=wustl,dc=edu"

        member_filter_base = (
            lambda member: f"(distinguishedName={escape_filter_chars(member)})"
        )
        member_filters = f"(|{''.join(map(member_filter_base, dns))})"

        self.conn.search(
            search_base,
            f"(&(|(objectClass=group)(objectClass=person)){member_filters})",
            attributes=["sAMAccountName", "objectClass"],
        )

        if not self.conn.response:
            return []

        return self.conn.response

    def get_user_by_email(
        self,
        email: str,
        attributes: Optional[list[str]] = None,
    ):
        if not email:
            raise ValueError(("email must be defined"))

        if attributes is None:
            attributes = ["sAMAccountName", "mail", "givenName", "sn"]

        search_base = "dc=accounts,dc=ad,dc=wustl,dc=edu"

        self.conn.search(
            search_base,
            f"(&(objectClass=person)(mail={email}))",
            attributes=attributes,
        )

        if not self.conn.response:
            raise ValueError("Invalid email")

        return self.conn.response[0]

    def create_ad_group(self, group_name: str) -> None:
        new_group_DN = self.generate_group_dn(group_name)

        self.conn.add(
            new_group_DN,
            "group",
            attributes={"sAMAccountName": group_name},
        )

    def add_members_to_ad_group(self, member_dns: list[str], group_name: str):
        group_dn = self.get_group_dn(group_name)

        if not ad_add_members_to_groups(self.conn, member_dns, group_dn):
            raise RuntimeError(
                f"Failed to add members to AD group {group_name}: {self.conn.result}"
            )

    def add_user_to_ad_group(self, wustlkey: str, group_name: str):
        group_dn = self.get_group_dn(group_name)

        user = self.get_user(wustlkey)
        user_dn = user["dn"]

        ad_add_members_to_groups(self.conn, user_dn, group_dn)

    def get_group(self, group_name: str) -> str:
        groups_OU = os.environ.get("AD_GROUPS_OU")
        self.conn.search(
            groups_OU, f"(&(objectClass=group)(sAMAccountName={group_name}))"
        )

        if not self.conn.response:
            raise ValueError("Invalid group_name")

        return self.conn.response[0]

    def get_group_dn(self, group_name: str) -> str:
        return self.get_group(group_name)["dn"]

    def get_group_members(self, group_name: str) -> list[dict]:
        groups_OU = os.environ.get("AD_GROUPS_OU")

        cleaned_group_name = escape_filter_chars(group_name.strip())

        self.conn.search(
            search_base=groups_OU,
            search_filter=f"(&(objectClass=group)(sAMAccountName={cleaned_group_name}))",
            attributes=["member"],
        )

        if not self.conn.response:
            raise ValueError("Invalid group DN")

        member_dns: list[str] = (
            self.conn.response[0].get("attributes", {}).get("member")
        )

        members = self.get_members_by_dn(member_dns)

        members = map(
            lambda member: member.get("attributes", {}).get("sAMAccountName"), members
        )

        return list(members)

    def delete_ad_group(self, group_name: str):
        group_dn = self.get_group_dn(group_name)

        return self.conn.delete(group_dn)

    def remove_member_from_group(self, member_name: str, group_name: str):
        member_dn = self.get_member(member_name)["dn"]
        group_dn = self.get_group_dn(group_name)

        self.conn.modify(group_dn, {"member": [(MODIFY_DELETE, [member_dn])]})

    def is_faculty_member(self, wustlkey: str) -> bool:
        faculty_group_dn = (
            "CN=Faculty,OU=WU,OU=IdM Groups,DC=accounts,DC=ad,DC=wustl,DC=edu"
        )
        try:
            user = self.get_user(wustlkey, memberof_dn=faculty_group_dn)
            return bool(user)
        except ValueError:
            print(
                f"User with wustlkey {wustlkey} is not a faculty member or does not exist."
            )
            return False

    def get_user_with_email(self, wustlkey: str):
        if not wustlkey or not re.fullmatch(r"[A-Za-z0-9._-]+", wustlkey):
            raise ValueError(
                "wustlkey must be provided and must contain only letters, digits, '.', '-', or '_'"
            )

        # TODO Consider making the search base configurable via environment variable
        # or add it to the get_user as a default.
        current_people_ou = "OU=Current,OU=People,DC=accounts,DC=ad,DC=wustl,DC=edu"
        attributes_for_emails = [
            "sAMAccountName",
            "mail",
            "userPrincipalName",
        ]

        return self.get_user(
            wustlkey=wustlkey,
            search_base=current_people_ou,
            attributes=attributes_for_emails,
        )

    @staticmethod
    def generate_group_dn(group_name: str) -> str:
        groups_OU = os.environ.get("AD_GROUPS_OU")
        return f"cn={group_name},{groups_OU}"
