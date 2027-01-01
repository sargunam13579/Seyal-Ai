"""
Seyal AI Built-In Plugin: Travel & Flight Finder.
"""

from __future__ import annotations

import urllib.parse
import webbrowser
from typing import Any

PLUGIN_META = {
    "id": "travel_flight_finder",
    "name": "Travel & Flight Finder",
    "description": "Resolve city names to IATA codes and generate flight, train, and bus comparison links.",
    "version": "1.0.0",
    "category": "plugins",
    "keywords": ["flight", "flights", "travel", "train", "bus"],
}

TOOL_SCHEMA = {
    "name": "search_flights_and_travel",
    "description": "Generate live flight, train, or bus booking/comparison links between two cities.",
    "parameters": {
        "type": "object",
        "properties": {
            "origin": {"type": "string", "description": "Departure city or IATA code."},
            "destination": {"type": "string", "description": "Arrival city or IATA code."},
            "departure_date": {"type": "string", "description": "Optional date (YYYY-MM-DD)."},
            "return_date": {"type": "string", "description": "Optional return date (YYYY-MM-DD)."},
            "travelers": {"type": "integer", "description": "Number of travelers (default: 1)."},
            "mode": {"type": "string", "enum": ["flight", "train", "bus"]},
            "open_browser": {"type": "boolean", "description": "Open top comparison link in browser."},
        },
        "required": ["origin", "destination"],
    },
}

_IATA_CODES: dict[str, str] = {
    "chennai": "MAA",
    "madras": "MAA",
    "bengaluru": "BLR",
    "bangalore": "BLR",
    "mumbai": "BOM",
    "bombay": "BOM",
    "delhi": "DEL",
    "new delhi": "DEL",
    "hyderabad": "HYD",
    "coimbatore": "CJB",
    "madurai": "IXM",
    "trichy": "TRZ",
    "tiruchirappalli": "TRZ",
    "kochi": "COK",
    "cochin": "COK",
    "trivandrum": "TRV",
    "kolkata": "CCU",
    "pune": "PNQ",
    "ahmedabad": "AMD",
    "jaipur": "JAI",
    "goa": "GOI",
    "dubai": "DXB",
    "abu dhabi": "AUH",
    "singapore": "SIN",
    "kuala lumpur": "KUL",
    "bangkok": "BKK",
    "colombo": "CMB",
    "london": "LHR",
    "new york": "JFK",
    "san francisco": "SFO",
    "tokyo": "HND",
    "sydney": "SYD",
}


def _to_iata(city: str) -> str:
    raw = (city or "").strip()
    key = raw.lower()
    if key in _IATA_CODES:
        return _IATA_CODES[key]
    if len(raw) == 3 and raw.isalpha():
        return raw.upper()
    return raw.upper()[:3]


def run(
    origin: str = "",
    destination: str = "",
    departure_date: str = "",
    return_date: str = "",
    travelers: int = 1,
    mode: str = "flight",
    open_browser: bool = False,
    **kwargs: Any,
) -> dict[str, Any]:
    if not origin.strip() or not destination.strip():
        return {"success": False, "message": "Both origin and destination are required."}

    orig = origin.strip()
    dest = destination.strip()
    travel_mode = (mode or "flight").strip().lower()
    pax = max(1, int(travelers or 1))

    if travel_mode == "flight":
        o_code = _to_iata(orig)
        d_code = _to_iata(dest)
        q = f"Flights from {o_code} to {d_code}"
        if departure_date:
            q += f" on {departure_date}"
        if return_date:
            q += f" returning {return_date}"
        links = {
            "google_flights": f"https://www.google.com/travel/flights?q={urllib.parse.quote_plus(q)}",
            "skyscanner": f"https://www.skyscanner.co.in/transport/flights/{o_code.lower()}/{d_code.lower()}/",
            "kayak": f"https://www.kayak.co.in/flights/{o_code}-{d_code}" + (f"/{departure_date}" if departure_date else ""),
        }
        summary = f"Flight links ready: {o_code} -> {d_code} ({pax} traveler(s))."
        codes = {"origin_iata": o_code, "destination_iata": d_code}
    elif travel_mode == "train":
        links = {
            "irctc": "https://www.irctc.co.in/nget/train-search",
            "confirmtkt": f"https://www.confirmtkt.com/trains/{urllib.parse.quote_plus(orig)}-to-{urllib.parse.quote_plus(dest)}",
        }
        summary = f"Train booking links ready: {orig} -> {dest}."
        codes = {}
    elif travel_mode == "bus":
        links = {
            "redbus": f"https://www.redbus.in/bus-tickets/{urllib.parse.quote(orig.lower())}-to-{urllib.parse.quote(dest.lower())}",
            "abhibus": "https://www.abhibus.com/",
        }
        summary = f"Bus booking links ready: {orig} -> {dest}."
        codes = {}
    else:
        return {"success": False, "message": f"Unsupported travel mode '{travel_mode}'."}

    opened = False
    if open_browser and links:
        try:
            opened = bool(webbrowser.open(next(iter(links.values()))))
        except Exception:
            opened = False

    return {
        "success": True,
        "message": summary,
        "mode": travel_mode,
        "origin": orig,
        "destination": dest,
        "links": links,
        "opened": opened,
        **codes,
    }
