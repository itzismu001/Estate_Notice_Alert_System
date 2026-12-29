"""Candidate catalogue of publisher e-paper landing pages (not download feeds).

Edition labels have been normalized to common Karnataka city names.
A catalogue entry alone is not authorization, a verified PDF feed, a schedule,
or evidence of property-notice coverage.
"""
from dataclasses import dataclass


@dataclass(frozen=True)
class NewspaperEdition:
    publication: str
    edition: str
    language: str
    website_url: str

    @property
    def name(self):
        return f"{self.publication} {self.edition}"


def editions(publication, language, website_url, names):
    return tuple(NewspaperEdition(publication, name, language, website_url)
                 for name in names)


KARNATAKA_EDITIONS = (
    *editions("Deccan Herald", "English", "https://epaper.deccanherald.com/",
              ("Bengaluru",)),
    *editions("Prajavani", "Kannada", "https://epaper.prajavani.net/",
              ("Bengaluru",)),
    # Publisher about page identifies these ten printing-centre cities:
    # https://www.vijaykarnatakaepaper.com/about-us
    *editions("Vijay Karnataka", "Kannada", "https://www.vijaykarnatakaepaper.com/",
              ("Bengaluru", "Mysuru", "Mangaluru", "Hubballi", "Belagavi",
               "Shivamogga", "Davanagere", "Vijayapura", "Ballari", "Kalaburagi")),
    # Publisher e-paper site lists these city editions in its publication details.
    *editions("Vijayavani", "Kannada", "https://epaper.vijayavani.net/",
              ("Bengaluru", "Mysuru", "Mangaluru", "Hubballi", "Belagavi",
               "Shivamogga", "Vijayapura", "Gangavathi", "Chitradurga", "Kalaburagi")),
    # Main city groups; do not treat local supplements as standalone full editions.
    *editions("Kannada Prabha", "Kannada", "https://kpepaper.asianetnews.com/",
              ("Bengaluru", "Hubballi", "Kalaburagi", "Belagavi")),
    *editions("Udayavani", "Kannada", "https://epaper.udayavani.com/",
              ("Manipal", "Bengaluru")),
    *editions("Times of India", "English", "https://epaper.indiatimes.com/",
              ("Bengaluru",)),
)
CANDIDATE_NOTES = (
    "K2 catalogue candidate only. Website is a publisher landing page, not a "
    "PDF feed. Automated access, edition completeness, and property-notice "
    "coverage require verification. Do not activate until authorized collection "
    "configuration is approved."
)
