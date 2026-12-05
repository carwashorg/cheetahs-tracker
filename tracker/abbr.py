"""Short team names for the score ticker ("UIC", "NIU", "MIZZ").

Tracked schools use "abbr" from data/schools.json. Opponents come from the list
below, then from data/abbreviations.json (add or fix any name there), and last
from a simple rule: initials for multi-word names, the first four letters otherwise.
"""

from __future__ import annotations

import re

from .util import DATA, load_json

KNOWN = {
    "alabama": "BAMA", "arizona": "ARIZ", "arizona state": "ASU", "arkansas": "ARK", "auburn": "AUB",
    "baylor": "BAY", "boston college": "BC", "boston u": "BU", "boston university": "BU", "bowling green": "BGSU",
    "bradley": "BRAD", "brown": "BRWN", "buffalo": "BUFF", "butler": "BUT", "cal": "CAL", "california": "CAL",
    "cal state fullerton": "CSUF", "cal state bakersfield": "CSUB", "california baptist": "CBU", "csun": "CSUN",
    "central michigan": "CMU", "charleston": "COFC", "college of charleston": "COFC", "clemson": "CLEM",
    "coastal carolina": "CCU", "columbia": "COLU", "connecticut": "CONN", "uconn": "CONN", "cornell": "COR",
    "creighton": "CREI", "dartmouth": "DART", "depaul": "DEP", "duke": "DUKE", "east carolina": "ECU",
    "eastern illinois": "EIU", "florida": "FLA", "florida state": "FSU", "florida atlantic": "FAU", "fiu": "FIU",
    "georgia": "UGA", "georgia tech": "GT", "georgia southern": "GASO", "georgia state": "GAST", "harvard": "HARV",
    "hawaii": "HAW", "illinois": "ILL", "illinois state": "ILST", "indiana": "IND", "indiana state": "INST",
    "iowa": "IOWA", "iowa state": "ISU", "james madison": "JMU", "jacksonville state": "JVST", "jacksonville st": "JVST",
    "kansas city": "UMKC", "kennesaw state": "KENN", "kennesaw st": "KENN", "kent state": "KENT", "kentucky": "UK",
    "liberty": "LIB", "long beach state": "LBSU", "louisiana monroe": "ULM", "louisville": "LOU", "lsu": "LSU",
    "marshall": "MRSH", "massachusetts": "UMASS", "umass": "UMASS", "memphis": "MEM", "miami": "MIA",
    "michigan": "MICH", "michigan state": "MSU", "minnesota": "MINN", "mississippi state": "MSST", "missouri": "MIZZ",
    "nc state": "NCST", "nebraska": "NEB", "north carolina": "UNC", "north dakota": "UND", "north florida": "UNF",
    "northern illinois": "NIU", "northern iowa": "UNI", "uni": "UNI", "northern kentucky": "NKU",
    "northwestern": "NU", "notre dame": "ND", "ohio": "OHIO", "ohio state": "OSU", "oklahoma": "OU",
    "oklahoma state": "OKST", "ole miss": "MISS", "omaha": "OMA", "oregon": "ORE", "penn": "PENN",
    "penn state": "PSU", "princeton": "PRIN", "purdue": "PUR", "sacramento state": "SAC", "saint marys": "SMC",
    "san diego": "USD", "san jose state": "SJSU", "santa clara": "SCU", "seton hall": "HALL", "south alabama": "USA",
    "south carolina": "SC", "south carolina state": "SCST", "south dakota state": "SDST", "southern illinois": "SIU",
    "southern miss": "USM", "st johns": "SJU", "stanford": "STAN", "syracuse": "SYR", "tennessee": "TENN",
    "texas": "TEX", "texas a m": "TA&M", "texas state": "TXST", "texas tech": "TTU", "toledo": "TOL", "troy": "TROY",
    "ucla": "UCLA", "ucf": "UCF", "uab": "UAB", "unlv": "UNLV", "uc davis": "UCD", "uc riverside": "UCR",
    "uc san diego": "UCSD", "uc santa barbara": "UCSB", "ut arlington": "UTA", "ut martin": "UTM",
    "utah valley": "UVU", "valparaiso": "VALP", "villanova": "NOVA", "virginia": "UVA", "virginia tech": "VT",
    "washington": "WASH", "western michigan": "WMU", "wichita state": "WICH", "yale": "YALE",
    "youngstown state": "YSU", "uic": "UIC", "akron": "AKR", "cal poly": "CP", "mclennan": "MCC",
    "rock valley": "RVC", "baylor university": "BAY", "blinn": "BLIN", "ranger": "RANG", "hill": "HILL",
}
DROP = {"university", "college", "community", "junior", "of", "the", "at", "and"}


def _norm(name: str) -> str:
    return " ".join(re.sub(r"[^a-z0-9 ]+", " ", name.lower().replace("'", "")).split())


def abbreviate(name: str, extra: dict | None = None) -> str:
    key = _norm(name)
    extra = extra if extra is not None else load_json(DATA / "abbreviations.json", {})
    for table in ({_norm(k): v for k, v in extra.items()}, KNOWN):
        if key in table:
            return table[key]
    words = [w for w in key.split() if w not in DROP]
    if key in KNOWN or " ".join(words) in KNOWN:
        return KNOWN[" ".join(words)]
    if not words:
        return name[:4].upper()
    if len(words) == 1:
        return words[0][:4].upper()
    if words[-1] == "state":
        return "".join(w[0] for w in words[:-1]).upper() + "SU"
    return "".join(w[0] for w in words).upper()[:5]
