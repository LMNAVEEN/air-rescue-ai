"""Passenger Notification Agent (pure): personalised messages from DB facts in the passenger's language
(English, Tamil, Hindi). Triggered after controller approval and on real-time weather alerts."""
from datetime import timedelta

from .schemas import PassengerV, TransportV

CHANNELS = ["IN_APP", "SMS"]
LANGS = ("EN", "TA", "HI")

REASON = {
    "ASSET_FAULT": {"EN": "a technical fault on the aircraft", "TA": "விமானத்தில் தொழில்நுட்பக் கோளாறு", "HI": "विमान में तकनीकी खराबी"},
    "WEATHER": {"EN": "bad weather", "TA": "மோசமான வானிலை", "HI": "खराब मौसम"},
    "CANCELLATION": {"EN": "an operational cancellation", "TA": "செயல்பாட்டு ரத்து", "HI": "परिचालन रद्दीकरण"},
    "DELAY": {"EN": "operational delays", "TA": "செயல்பாட்டு தாமதம்", "HI": "परिचालन देरी"},
}
CONDITION = {
    "rain": {"EN": "heavy rain", "TA": "கனமழை", "HI": "भारी बारिश"},
    "wind": {"EN": "strong winds", "TA": "பலத்த காற்று", "HI": "तेज़ हवाएँ"},
    "visibility": {"EN": "low visibility", "TA": "குறைந்த பார்வைத் தெளிவு", "HI": "कम दृश्यता"},
}
TEMPLATES = {
    "MOVE": {
        "EN": "Dear {name}, flight {flight} {o}→{d} ({dep}) is disrupted due to {reason}. We are holding a seat for you on {target} departing {tdep}. Open AIR-RESCUE to accept it, choose another flight, or cancel for a full refund.",
        "TA": "அன்புள்ள {name}, {reason} காரணமாக உங்கள் விமானம் {flight} {o}→{d} ({dep}) பாதிக்கப்பட்டுள்ளது. {target} விமானத்தில் ({tdep} புறப்பாடு) உங்களுக்காக ஒரு இருக்கை ஒதுக்கப்பட்டுள்ளது. ஏற்க, வேறு விமானத்தைத் தேர்ந்தெடுக்க அல்லது முழுப் பணத்தைத் திரும்பப் பெற ரத்து செய்ய AIR-RESCUE செயலியைத் திறக்கவும்.",
        "HI": "प्रिय {name}, {reason} के कारण आपकी उड़ान {flight} {o}→{d} ({dep}) बाधित है। हमने {target} उड़ान ({tdep} प्रस्थान) में आपके लिए एक सीट रोकी है। स्वीकार करने, दूसरी उड़ान चुनने या पूरे रिफ़ंड के साथ रद्द करने के लिए AIR-RESCUE खोलें।",
    },
    "DELAY": {
        "EN": "Dear {name}, flight {flight} {o}→{d} will now depart at {ndep} ({delay} min late) due to {reason}. You can keep this flight, choose another one, or cancel for a full refund in AIR-RESCUE.",
        "TA": "அன்புள்ள {name}, {reason} காரணமாக உங்கள் விமானம் {flight} {o}→{d} இப்போது {ndep} மணிக்கு ({delay} நிமிடம் தாமதம்) புறப்படும். இந்த விமானத்தையே தொடரலாம், வேறு விமானத்தைத் தேர்ந்தெடுக்கலாம் அல்லது முழுப் பணத்திற்கு ரத்து செய்யலாம்.",
        "HI": "प्रिय {name}, {reason} के कारण आपकी उड़ान {flight} {o}→{d} अब {ndep} बजे ({delay} मिनट देरी से) प्रस्थान करेगी। आप यही उड़ान रख सकते हैं, दूसरी उड़ान चुन सकते हैं या पूरे रिफ़ंड के साथ रद्द कर सकते हैं।",
    },
    "NO_SEAT": {
        "EN": "Dear {name}, flight {flight} {o}→{d} ({dep}) is disrupted due to {reason} and we could not hold a seat automatically. Open AIR-RESCUE to choose another flight or cancel for a full refund.",
        "TA": "அன்புள்ள {name}, {reason} காரணமாக உங்கள் விமானம் {flight} {o}→{d} ({dep}) பாதிக்கப்பட்டுள்ளது. தானாக இருக்கை ஒதுக்க முடியவில்லை. வேறு விமானத்தைத் தேர்ந்தெடுக்க அல்லது முழுப் பணத்திற்கு ரத்து செய்ய AIR-RESCUE செயலியைத் திறக்கவும்.",
        "HI": "प्रिय {name}, {reason} के कारण आपकी उड़ान {flight} {o}→{d} ({dep}) बाधित है और हम अपने आप सीट नहीं रोक सके। दूसरी उड़ान चुनने या पूरे रिफ़ंड के साथ रद्द करने के लिए AIR-RESCUE खोलें।",
    },
    "WEATHER": {
        "EN": "Weather alert: {condition} at {airport}. Your flight {flight} ({dep}) may be affected. We will notify you of any change.",
        "TA": "வானிலை எச்சரிக்கை: {airport} இல் {condition}. உங்கள் விமானம் {flight} ({dep}) பாதிக்கப்படலாம். ஏதேனும் மாற்றம் இருந்தால் உங்களுக்குத் தெரிவிப்போம்.",
        "HI": "मौसम चेतावनी: {airport} पर {condition}। आपकी उड़ान {flight} ({dep}) प्रभावित हो सकती है। किसी भी बदलाव की सूचना हम आपको देंगे।",
    },
}


def _hm(dt) -> str:
    return dt.strftime("%H:%M")


def lang_of(p: PassengerV) -> str:
    return p.language if p.language in LANGS else "EN"


def reason_text(disruption_type: str, lang: str) -> str:
    kinds = (disruption_type or "").split("+")
    key = "ASSET_FAULT" if "ASSET_FAULT" in kinds else "CANCELLATION" if "CANCELLATION" in kinds else \
        "WEATHER" if "WEATHER" in kinds else "DELAY"
    return REASON[key][lang]


def offer_message(p: PassengerV, kind: str, orig: TransportV, target: TransportV | None, delay_min: int, disruption_type: str) -> str:
    lang = lang_of(p)
    tdep = _hm(target.dep_time + timedelta(minutes=target.delay_minutes)) if target else ""
    return TEMPLATES[kind][lang].format(
        name=p.name, flight=orig.id, o=orig.origin, d=orig.destination, dep=_hm(orig.dep_time),
        reason=reason_text(disruption_type, lang), target=target.id if target else "", tdep=tdep,
        ndep=_hm(orig.dep_time + timedelta(minutes=delay_min)), delay=delay_min)


def weather_message(p: PassengerV, airport: str, condition_key: str, flight: TransportV) -> str:
    lang = lang_of(p)
    return TEMPLATES["WEATHER"][lang].format(condition=CONDITION[condition_key][lang], airport=airport, flight=flight.id,
                                             dep=_hm(flight.dep_time + timedelta(minutes=flight.delay_minutes)))
