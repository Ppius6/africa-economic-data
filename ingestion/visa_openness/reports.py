"""The published reports of the Africa Visa Openness Index, and the country names they use.

See https://www.visaopenness.org/reports/. Each December, add the new report to REPORT_FILES.
"""
import re
import unicodedata

BASE_URL = "https://www.visaopenness.org/fileadmin/uploads/afdb/Documents"

# The file names follow no pattern, so they cannot be worked out from the year.
REPORT_FILES = {
    2016: "Africa_Visa_Openness_Report_2016.pdf",
    2017: "VisaOReport2017_web_12mai17.pdf",
    2018: "VisaOReport2018_R15jan19.pdf",
    2019: "visa_openness_2019.pdf",
    2020: "VisaOReport2020_R8_14dec20.pdf",
    2021: "VOI_2021_fin_R20_14dec21_01.pdf",
    2022: "VOI_2022_final3_19dec22.pdf",
    2023: "AVOI_2023_Final_R18_7dec23.pdf",
    2024: "2024_AVOI_final_R3_20nov24_2.pdf",
    2025: "2025AVOI_R15_9FEB26.pdf",
    2026: "2026AVOI-final_R16dec26.pdf",
}

# The first two reports list it with a score. It is not one of the 54 countries of this project.
OUT_OF_SCOPE = {"western sahara"}

# Every spelling in the reports, as plain_name() writes it.
COUNTRY_CODES = {
    "algeria": "DZA", "angola": "AGO", "benin": "BEN", "botswana": "BWA", "burkina faso": "BFA",
    "burundi": "BDI", "cabo verde": "CPV", "cape verde": "CPV", "cameroon": "CMR",
    "car": "CAF", "central african republic": "CAF", "chad": "TCD", "comoros": "COM",
    "congo democratic republic": "COD", "democratic republic of congo": "COD",
    "democratic republic of the congo": "COD", "dr congo": "COD", "drc": "COD",
    "congo republic": "COG", "republic of congo": "COG", "republic of the congo": "COG",
    "cote d ivoire": "CIV", "djibouti": "DJI", "egypt": "EGY", "equatorial guinea": "GNQ",
    "eritrea": "ERI", "eswatini": "SWZ", "eswatini swaziland": "SWZ", "swaziland": "SWZ",
    "ethiopia": "ETH", "gabon": "GAB", "gambia": "GMB", "gambia the": "GMB", "the gambia": "GMB",
    "ghana": "GHA", "guinea": "GIN", "guinea bissau": "GNB", "kenya": "KEN", "lesotho": "LSO",
    "liberia": "LBR", "libya": "LBY", "madagascar": "MDG", "malawi": "MWI", "mali": "MLI",
    "mauritania": "MRT", "mauritius": "MUS", "morocco": "MAR", "mozambique": "MOZ",
    "namibia": "NAM", "niger": "NER", "nigeria": "NGA", "rwanda": "RWA",
    "sao tome and principe": "STP", "sao tome et principe": "STP", "senegal": "SEN",
    "seychelles": "SYC", "sierra leone": "SLE", "somalia": "SOM", "south africa": "ZAF",
    "south sudan": "SSD", "sudan": "SDN", "tanzania": "TZA", "togo": "TGO", "tunisia": "TUN",
    "uganda": "UGA", "zambia": "ZMB", "zimbabwe": "ZWE",
}


def plain_name(name: str) -> str:
    """Returns the name in lower case, without accents or punctuation: "Côte d’Ivoire" becomes "cote d ivoire"."""
    letters = unicodedata.normalize("NFKD", name)
    without_accents = "".join(char for char in letters if not unicodedata.combining(char))
    return " ".join(re.findall(r"[a-z]+", without_accents.lower()))
