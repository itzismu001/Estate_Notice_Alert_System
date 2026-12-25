"""Professional messages for administrator-confirmed property alerts."""


def build_alert_message(*, company, property, notice, match):
    location = ", ".join(
        dict.fromkeys(
            value.strip()
            for value in [
                property.village,
                property.locality,
                property.hobli,
                property.taluk,
                property.district,
                property.state,
            ]
            if value and value.strip()
        )
    ) or "Not available"

    identifiers = []

    evidence = match.evidence.filter(
        comparison_status__in=["EXACT", "NORMALIZED"],
        property_identifier__property_id=property.pk,
        notice_entity__notice_id=notice.pk,
    ).select_related(
        "property_identifier"
    ).order_by("pk")

    for item in evidence:
        identifier = item.property_identifier
        value = identifier.value

        if identifier.hissa_number:
            value = f"{value}/{identifier.hissa_number}"

        label = (
            f"{identifier.get_identifier_type_display()}: {value}"
        )

        if label not in identifiers:
            identifiers.append(label)

    publications = {}

    pages = notice.notice_pages.select_related(
        "document_page__document__source"
    ).order_by(
        "document_page__document_id",
        "document_page__page_number",
    )

    for link in pages:
        page = link.document_page
        document = page.document

        publication_date = (
            document.publication_date.strftime("%d %B %Y")
            if document.publication_date
            else "Date unavailable"
        )

        key = (
            document.pk,
            document.source.name,
            publication_date,
        )

        publications.setdefault(key, set()).add(
            page.page_number
        )

    publication_lines = []

    for (_, source, date), page_numbers in publications.items():
        numbers = ", ".join(
            str(number) for number in sorted(page_numbers)
        )

        publication_lines.append(
            f"- {source} | {date} | Page(s): {numbers}"
        )

    lines = [
        "EstateGuard - Property Notice Alert",
        "",
        f"Dear {company.name},",
        "",
        "A public notice potentially related to your registered "
        "property has been reviewed and confirmed as a match "
        "by our administrator.",
        "",
        "PROPERTY DETAILS",
        f"Property reference: {property.property_code}",
        f"Project: {property.project_name}",
        f"Location: {location}",
        "",
        "MATCHED IDENTIFIERS",
        *(
            identifiers
            or ["Refer to the reviewed matching evidence."]
        ),
        "",
        "PUBLICATION DETAILS",
        *(
            publication_lines
            or ["Publication details unavailable."]
        ),
        f"Notice reference: {notice.pk}",
        f"Notice type: {notice.notice_type or 'Not specified'}",
        "",
        "VERIFICATION STATUS",
        "Administrator confirmed",
        f"Alert reference: MATCH-{match.pk}",
        "",
        "RECOMMENDED ACTION",
        "Please review the original notice and consult your "
        "legal representative promptly regarding applicable "
        "deadlines and necessary action.",
        "",
        "This alert is informational and does not establish "
        "ownership, title validity or legal clearance.",
        "",
        "EstateGuard - Intelligent Property Protection",
    ]

    return {
        "title": "Property notice match confirmed",
        "message": "\n".join(lines),
    }
