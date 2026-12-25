"""EstateGuard internal account roles and permission policies."""

ROLE_OWNER = "OWNER"
ROLE_MANAGER = "MANAGER"
ROLE_EMPLOYEE = "EMPLOYEE"

MANAGER_GROUP = "EstateGuard Managers"
EMPLOYEE_GROUP = "EstateGuard Employees"

ROLE_GROUPS = {
    ROLE_MANAGER: MANAGER_GROUP,
    ROLE_EMPLOYEE: EMPLOYEE_GROUP,
}


EMPLOYEE_PERMISSIONS = frozenset({
    # Company information
    "companies.view_company",
    "companies.view_companycontact",

    # Registered properties
    "properties.view_property",
    "properties.view_propertyidentifier",

    # Property documents
    "property_files.view_propertydocument",
    "property_files.download_propertydocument",

    # Newspaper documents
    "documents.view_sourcedocument",
    "documents.view_documentpage",
    "documents.view_processingjob",

    # Notices and evidence
    "notices.view_notice",
    "notices.view_noticeentity",
    "notices.view_noticepage",
    "notices.view_noticeextractionevidence",
    "notices.view_reviewhistory",

    # Matching information
    "matching.view_propertymatch",
    "matching.view_propertymatchevidence",
    "matching.view_scheduleassociationreview",

    # Monitoring information
    "monitoring.view_monitoringschedule",
    "monitoring.view_monitoringrun",
    "monitoring.view_monitoringresult",
    "monitoring.view_monitoringreevaluation",
    "monitoring.view_monitoringrundocument",
    "monitoring.view_companyalert",
    "monitoring.view_monitoringmatchprovenance",
    "monitoring.view_propertymatchreviewhistory",
    "monitoring.view_noticeassociationreview",
    "monitoring.view_noticescheduleassignment",

    # Newspaper collection
    "collection.view_collectionrun",
    "collection.view_collectionrundocument",
    "sources.view_source",
})


MANAGER_PERMISSIONS = EMPLOYEE_PERMISSIONS | frozenset({
    # Company management
    "companies.add_company",
    "companies.change_company",

    # Contact management
    "companies.add_companycontact",
    "companies.change_companycontact",

    # Consent management
    "companies.view_companycontactconsent",
    "companies.add_companycontactconsent",
    "companies.change_companycontactconsent",
    "companies.view_companycontactconsenthistory",

    # Property management
    "properties.add_property",
    "properties.change_property",
    "properties.add_propertyidentifier",
    "properties.change_propertyidentifier",

    # Property documents
    "property_files.add_propertydocument",
    "property_files.change_propertydocument",

    # Verified association and matching
    "matching.verify_schedule_associations",
    "monitoring.verify_notice_associations",
    "notices.change_notice",
    "monitoring.review_propertymatch",

    # Operational audit and reporting
    "monitoring.view_noticeassociationhistory",
    "monitoring.view_alerthistory",
    "notifications.view_notificationlog",
    "notifications.view_companyalertdelivery",
})


ROLE_PERMISSIONS = {
    ROLE_MANAGER: MANAGER_PERMISSIONS,
    ROLE_EMPLOYEE: EMPLOYEE_PERMISSIONS,
}


def get_internal_role(user):
    """Return a recognized internal role, or None."""

    if not (
        user
        and user.is_authenticated
        and user.is_active
        and user.is_staff
    ):
        return None

    if user.is_superuser:
        return ROLE_OWNER

    groups = set(
        user.groups.filter(
            name__in=ROLE_GROUPS.values()
        ).values_list("name", flat=True)
    )

    if groups == {MANAGER_GROUP}:
        return ROLE_MANAGER

    if groups == {EMPLOYEE_GROUP}:
        return ROLE_EMPLOYEE

    # Users without a role or with conflicting roles
    # must not receive internal application access.
    return None
