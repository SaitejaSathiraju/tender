from .cppp        import CPPPScraper
from .gem         import GeMScraper
from .nic         import make_nic
from .tendertiger import TenderTigerScraper
from .telangana   import TelanganaScraper

# ── Helper: leave search_path="" for auto-detection ──────────────────────────
def _nic(name, domain, path=""):
    return make_nic(name, domain, path)

# ── CENTRAL ───────────────────────────────────────────────────────────────────
# Only portals confirmed to run NIC eProcurement or have their own scraper.
# NMDC / Railways / IREPS removed — they use different platforms.
_CENTRAL = {
    "CPPP":               CPPPScraper,
    "GeM":                GeMScraper,
    "Tender Tiger":       TenderTigerScraper,
    "Defense (MoD)":      _nic("Defense (MoD)",      "defproc.gov.in",         "/nicgep/app"),
    "Goa Shipyard":       _nic("Goa Shipyard",        "eprocuregsl.nic.in",     "/nicgep/app"),
    "MIDHANI":            _nic("MIDHANI",             "eprocuremidhani.nic.in", "/nicgep/app"),
    "Hindustan Shipyard": _nic("Hindustan Shipyard",  "eprocurehsl.nic.in",     "/nicgep/app"),
    "BEL":                _nic("BEL",                 "eprocurebel.co.in",      "/nicgep/app"),
    "IOCL":               _nic("IOCL",                "iocltenders.nic.in",     "/nicgep/app"),
    "ECIL":               _nic("ECIL",                "eciltenders.nic.in",     "/nicgep/app"),
}

# ── STATE — path="" lets auto-detection find the right one ───────────────────
_STATE = {
    "Andhra Pradesh":    _nic("Andhra Pradesh",    "tender.apeprocurement.gov.in"),
    "Arunachal Pradesh": _nic("Arunachal Pradesh", "arunachaltenders.gov.in"),
    "Assam":             _nic("Assam",             "assameprocurement.gov.in"),
    "Bihar":             _nic("Bihar",             "eproc.bihar.gov.in"),
    "Delhi":             _nic("Delhi",             "etenders.delhi.gov.in"),
    "Goa":               _nic("Goa",               "goatenders.nic.in"),
    "Gujarat":           _nic("Gujarat",           "nprocure.com"),
    "Haryana":           _nic("Haryana",           "hry.nic.in"),
    "Himachal Pradesh":  _nic("Himachal Pradesh",  "hptenders.gov.in",   "/nicgep/app"),
    "Jammu & Kashmir":   _nic("Jammu & Kashmir",   "jktenders.gov.in",   "/nicgep/app"),
    "Jharkhand":         _nic("Jharkhand",         "jharkhandtenders.gov.in", "/nicgep/app"),
    "Karnataka":         _nic("Karnataka",         "kppp.karnataka.gov.in",   "/kppp/app"),
    "Kerala":            _nic("Kerala",            "etenders.kerala.gov.in"),
    "Madhya Pradesh":    _nic("Madhya Pradesh",    "mptenders.gov.in",   "/nicgep/app"),
    "Maharashtra":       _nic("Maharashtra",       "mahatenders.gov.in", "/nicgep/app"),
    "Manipur":           _nic("Manipur",           "manipurtenders.gov.in", "/nicgep/app"),
    "Meghalaya":         _nic("Meghalaya",         "meghalayatenders.gov.in", "/nicgep/app"),
    "Mizoram":           _nic("Mizoram",           "mztenders.gov.in"),
    "Nagaland":          _nic("Nagaland",          "nagalandtenders.gov.in", "/nicgep/app"),
    "Odisha":            _nic("Odisha",            "tendersodisha.gov.in",   "/nicgep/app"),
    "Punjab":            _nic("Punjab",            "eproc.punjab.gov.in"),
    "Rajasthan":         _nic("Rajasthan",         "sppp.raj.nic.in",    "/sppp/app"),
    "Tamil Nadu":        _nic("Tamil Nadu",        "tntenders.gov.in",   "/nicgep/app"),
    "Telangana":         TelanganaScraper,
    "Tripura":           _nic("Tripura",           "tripuratenders.gov.in", "/nicgep/app"),
    "Uttar Pradesh":     _nic("Uttar Pradesh",     "etender.up.nic.in"),
    "Uttarakhand":       _nic("Uttarakhand",       "uktenders.gov.in",   "/nicgep/app"),
    "West Bengal":       _nic("West Bengal",       "wbtenders.gov.in",   "/nicgep/app"),
}

# ── METRO ─────────────────────────────────────────────────────────────────────
_METRO = {
    "Bangalore Metro (BMRCL)": _nic("Bangalore Metro (BMRCL)", "bmrc.co.in"),
    "Mumbai Metro":            _nic("Mumbai Metro",            "mmmocl.co.in"),
    "Chennai Metro (CMRL)":    _nic("Chennai Metro (CMRL)",    "chennaimetrorail.gov.in"),
    "Bengaluru Airport":       _nic("Bengaluru Airport",       "bialtenders.com"),
    "Nagpur+Pune Metro":       _nic("Nagpur+Pune Metro",       "mahametro.co.in"),
}

# ── OTHER / UTs ───────────────────────────────────────────────────────────────
_OTHER = {
    "Chandigarh UT":     _nic("Chandigarh UT",     "chd.nic.in",         "/nicgep/app"),
    "Puducherry":        _nic("Puducherry",         "pudutenders.gov.in", "/nicgep/app"),
    "Diu & Daman":       _nic("Diu & Daman",        "ddtenders.gov.in",   "/nicgep/app"),
    "Dadra & NH":        _nic("Dadra & NH",         "dnhtenders.gov.in",  "/nicgep/app"),
    "Andaman & Nicobar": _nic("Andaman & Nicobar",  "andaman.gov.in"),
    "Lakshadweep":       _nic("Lakshadweep",        "tendersutl.gov.in",  "/nicgep/app"),
}

# ── Master registry ───────────────────────────────────────────────────────────
SCRAPERS = {**_CENTRAL, **_STATE, **_METRO, **_OTHER}

PORTAL_GROUPS = {
    "Central":    list(_CENTRAL.keys()),
    "State":      list(_STATE.keys()),
    "Metro":      list(_METRO.keys()),
    "Other / UTs": list(_OTHER.keys()),
}
