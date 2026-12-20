import { createContext, useContext, useEffect, useState, type ReactNode } from "react";

export type LangCode = "en" | "te" | "hi" | "ta" | "kn" | "ml" | "mr" | "bn";

export interface LanguageOption {
  code: LangCode;
  nativeName: string;
  englishName: string;
  shortLabel: string;
}

export const LANGUAGES: LanguageOption[] = [
  { code: "en", nativeName: "English", englishName: "English", shortLabel: "EN" },
  { code: "te", nativeName: "తెలుగు", englishName: "Telugu", shortLabel: "TE" },
  { code: "hi", nativeName: "हिन्दी", englishName: "Hindi", shortLabel: "HI" },
  { code: "ta", nativeName: "தமிழ்", englishName: "Tamil", shortLabel: "TA" },
  { code: "kn", nativeName: "ಕನ್ನಡ", englishName: "Kannada", shortLabel: "KN" },
  { code: "ml", nativeName: "മലയാളം", englishName: "Malayalam", shortLabel: "ML" },
  { code: "mr", nativeName: "मराठी", englishName: "Marathi", shortLabel: "MR" },
  { code: "bn", nativeName: "বাংলা", englishName: "Bengali", shortLabel: "BN" },
];

export interface UiStrings {
  now: string;
  nearMe: string;
  locating: string;
  language: string;
  chooseLanguage: string;
  languageSubtitle: string;
  from: string;
  to: string;
  fromPlaceholder: string;
  toPlaceholder: string;
  swapAria: string;
  emptyHeading: string;
  emptyBody: string;
  calculating: string;
  updating: string;
  rideApps: string;
  startNavigation: string;
  pauseNavigation: string;
  fastest: string;
  cheapest: string;
  quickest: string;
  firstVehicleCaption: string;
  dropPrefix: string;
  liveLocation: string;
  selectOrPin: string;
  pinFrom: string;
  pinTo: string;
  tapMapToDrop: string;
  resetView: string;
  reCenter: string;
  navigate: string;
  pause: string;
  clear: string;
  mod: string;
  jam: string;
  routeHopsTitle: string;
  arrives: string;
  reaches: string;
  visibility: string;
  winterFogNote: string;
  bedrockTip: string;
  departSubtitle: string;
  doorToDoor: string;
  lastMileTransfer: string;
  fogLabels: Record<"clear" | "haze" | "moderate_fog" | "dense_fog", string>;
  backToList: string;
  all3Modes: string;
  reliable: string;
  rideCategories: string;
  planDeparture: string;
  resetToNow: string;
  apply: string;
  dateLabel: string;
  timeLabel: string;
  modes: Record<
    "all" | "bus" | "train" | "metro" | "mmts" | "airplane" | "ship" | "bike" | "auto" | "car" | "walk",
    string
  >;
}

const EN_STRINGS: UiStrings = {
  now: "Now",
  nearMe: "Near Me",
  locating: "Locating…",
  language: "Language",
  chooseLanguage: "Choose Language",
  languageSubtitle: "Updates map labels, buttons & menus",
  from: "From",
  to: "To",
  fromPlaceholder: "Enter pickup place or stop…",
  toPlaceholder: "Where do you want to go?",
  swapAria: "Swap From and To",
  emptyHeading: "Where are you heading?",
  emptyBody: "Enter your From and To places, pin them on the map, or tap Near Me to use your live GPS location.",
  calculating: "Calculating live routes & traffic…",
  updating: "Updating routes…",
  rideApps: "Ride Apps",
  startNavigation: "Start Navigation",
  pauseNavigation: "Pause Navigation",
  fastest: "Fastest:",
  cheapest: "Cheapest:",
  quickest: "Quickest",
  firstVehicleCaption: "First vehicle from your location",
  dropPrefix: "Drop",
  liveLocation: "Live location:",
  selectOrPin: "Select From & To or pin on map",
  pinFrom: "Pin From",
  pinTo: "Pin To",
  tapMapToDrop: "Tap map to drop pin",
  resetView: "Reset View",
  reCenter: "Re-center",
  navigate: "Navigate",
  pause: "Pause",
  clear: "Clear",
  mod: "Mod",
  jam: "Jam",
  routeHopsTitle: "Route Hops (tap hop to zoom map)",
  arrives: "Boards:",
  reaches: "Drops:",
  visibility: "vis",
  winterFogNote: "Winter fog/cold may slow road transfers — buffer included in ETA.",
  bedrockTip: "Amazon Bedrock",
  departSubtitle: "Adjusts ETA & rush-hour / night ride fares",
  doorToDoor: "Door-to-door",
  lastMileTransfer: "Last-mile transfer",
  fogLabels: {
    clear: "Clear",
    haze: "Haze",
    moderate_fog: "Mod Fog",
    dense_fog: "Dense Fog",
  },
  backToList: "Back to List",
  all3Modes: "All 3 Modes",
  reliable: "RELIABLE",
  rideCategories: "Ride Categories",
  planDeparture: "Plan Departure",
  resetToNow: "Reset to Now",
  apply: "Apply",
  dateLabel: "Date",
  timeLabel: "Time",
  modes: {
    all: "All",
    bus: "Bus",
    train: "Train",
    metro: "Metro",
    mmts: "MMTS",
    airplane: "Flight",
    ship: "Ship",
    bike: "Bike",
    auto: "Auto",
    car: "Cab / Car",
    walk: "Walk",
  },
};

export const TRANSLATIONS: Record<LangCode, UiStrings> = {
  en: EN_STRINGS,
  te: {
    ...EN_STRINGS,
    now: "ఇప్పుడు",
    nearMe: "నా దగ్గర",
    locating: "గుర్తిస్తోంది…",
    language: "భాష",
    chooseLanguage: "భాషను ఎంచుకోండి",
    languageSubtitle: "మ్యాప్ పేర్లు, బటన్లు & మెనూలను మారుస్తుంది",
    from: "నుండి",
    to: "వరకు",
    fromPlaceholder: "ఎక్కడ నుండి బయలుదేరాలి…",
    toPlaceholder: "ఎక్కడికి వెళ్లాలి?",
    swapAria: "నుండి మరియు వరకు మార్చు",
    emptyHeading: "ఎక్కడికి వెళ్తున్నారు?",
    emptyBody: "నుండి మరియు వరకు ప్రదేశాలను ఎంచుకోండి, మ్యాప్‌లో పిన్ చేయండి లేదా నా దగ్గర నొక్కండి.",
    calculating: "లైవ్ రూట్లు & ట్రాఫిక్ లెక్కిస్తోంది…",
    updating: "రూట్లు అప్‌డేట్ అవుతున్నాయి…",
    rideApps: "రైడ్ యాప్స్",
    startNavigation: "నావిగేషన్ ప్రారంభించు",
    pauseNavigation: "నావిగేషన్ ఆపు",
    fastest: "వేగవంతమైనది:",
    cheapest: "తక్కువ ధర:",
    quickest: "వేగవంతం",
    firstVehicleCaption: "మీ స్థానం నుండి మొదటి వాహనం",
    dropPrefix: "దిగే చోటు",
    liveLocation: "లైవ్ స్థానం:",
    selectOrPin: "ప్రదేశాలు ఎంచుకోండి లేదా పిన్ చేయండి",
    pinFrom: "పిన్ నుండి",
    pinTo: "పిన్ వరకు",
    tapMapToDrop: "పిన్ చేయడానికి మ్యాప్ నొక్కండి",
    resetView: "మొత్తం చూడండి",
    reCenter: "మధ్యలో పెట్టు",
    navigate: "నావిగేట్",
    pause: "ఆపు",
    clear: "క్లియర్",
    mod: "మధ్యస్థం",
    jam: "ట్రాఫిక్",
    routeHopsTitle: "రూట్ స్టాప్‌లు (జూమ్ చేయడానికి నొక్కండి)",
    arrives: "వస్తుంది:",
    reaches: "చేరుతుంది:",
    backToList: "జాబితాకు వెళ్లు",
    all3Modes: "అన్ని 3 రకాలు",
    reliable: "నమ్మకం",
    rideCategories: "రైడ్ విభాగాలు",
    planDeparture: "బయలుదేరే సమయం",
    resetToNow: "ఇప్పటికి మార్చు",
    apply: "వర్తింపజేయి",
    dateLabel: "తేదీ",
    timeLabel: "సమయం",
    modes: {
      all: "అన్నీ",
      bus: "బస్సు",
      train: "రైలు",
      metro: "మెట్రో",
      mmts: "MMTS",
      airplane: "విమానం",
      ship: "నౌక",
      bike: "బైక్",
      auto: "ఆటో",
      car: "క్యాబ్ / కారు",
      walk: "నడక",
    },
  },
  hi: {
    ...EN_STRINGS,
    now: "अभी",
    nearMe: "मेरे पास",
    locating: "खोज रहा है…",
    language: "भाषा",
    chooseLanguage: "भाषा चुनें",
    languageSubtitle: "मैप नाम, बटन और मेनू बदलता है",
    from: "कहाँ से",
    to: "कहाँ तक",
    fromPlaceholder: "पिकअप स्थान या स्टॉप लिखें…",
    toPlaceholder: "आप कहाँ जाना चाहते हैं?",
    swapAria: "स्थान बदलें",
    emptyHeading: "आप कहाँ जा रहे हैं?",
    emptyBody: "कहाँ से और कहाँ तक दर्ज करें, मैप पर पिन करें, या लाइव लोकेशन के लिए मेरे पास टैप करें।",
    calculating: "लाइव रूट और ट्रैफ़िक गणना…",
    updating: "रूट अपडेट हो रहे हैं…",
    rideApps: "राइड ऐप्स",
    startNavigation: "नेविगेशन शुरू करें",
    pauseNavigation: "नेविगेशन रोकें",
    fastest: "सबसे तेज़:",
    cheapest: "सबसे सस्ता:",
    quickest: "सबसे तेज़",
    firstVehicleCaption: "आपके स्थान से पहला वाहन",
    dropPrefix: "ड्रॉप",
    liveLocation: "लाइव लोकेशन:",
    selectOrPin: "स्थान चुनें या मैप पर पिन करें",
    pinFrom: "पिन प्रारंभ",
    pinTo: "पिन गंतव्य",
    tapMapToDrop: "पिन लगाने के लिए मैप टैप करें",
    resetView: "रीसेट व्यू",
    reCenter: "री-सेंटर",
    navigate: "नेविगेट",
    pause: "रोकें",
    clear: "साफ़",
    mod: "मध्यम",
    jam: "जाम",
    routeHopsTitle: "रूट स्टॉप (ज़ूम करने के लिए टैप करें)",
    arrives: "आगमन:",
    reaches: "पहुँच:",
    backToList: "सूची पर वापस",
    all3Modes: "सभी 3 मोड",
    reliable: "भरोसेमंद",
    rideCategories: "राइड श्रेणियाँ",
    planDeparture: "प्रस्थान समय",
    resetToNow: "अभी पर रीसेट",
    apply: "लागू करें",
    dateLabel: "तारीख़",
    timeLabel: "समय",
    modes: {
      all: "सभी",
      bus: "बस",
      train: "ट्रेन",
      metro: "मेट्रो",
      mmts: "MMTS",
      airplane: "फ़्लाइट",
      ship: "जहाज़",
      bike: "बाइक",
      auto: "ऑटो",
      car: "कैब / कार",
      walk: "पैदल",
    },
  },
  ta: {
    ...EN_STRINGS,
    now: "இப்போது",
    nearMe: "அருகில்",
    locating: "கண்டறிகிறது…",
    language: "மொழி",
    chooseLanguage: "மொழியைத் தேர்ந்தெடுக்கவும்",
    languageSubtitle: "வரைபடப் பெயர்கள், பொத்தான்கள் மற்றும் மெனுக்கள் மாறும்",
    from: "இருந்து",
    to: "வரை",
    fromPlaceholder: "புறப்படும் இடம்…",
    toPlaceholder: "எங்கு செல்ல வேண்டும்?",
    swapAria: "இடங்களை மாற்று",
    emptyHeading: "எங்கு செல்கிறீர்கள்?",
    emptyBody: "இருந்து மற்றும் வரை இடங்களை உள்ளிடவும் அல்லது அருகில் என்பதைத் தட்டவும்.",
    calculating: "வழிகள் மற்றும் போக்குவரத்து கணக்கிடப்படுகிறது…",
    updating: "வழிகள் புதுப்பிக்கப்படுகின்றன…",
    rideApps: "ரைடு ஆப்ஸ்",
    startNavigation: "வழிகாட்டுதலைத் தொடங்கு",
    pauseNavigation: "இடைநிறுத்து",
    fastest: "வேகமானது:",
    cheapest: "மலிவானது:",
    quickest: "வேகம்",
    firstVehicleCaption: "உங்கள் இடத்திலிருந்து முதல் வாகனம்",
    dropPrefix: "இறங்கும் இடம்",
    liveLocation: "நேரடி இடம்:",
    selectOrPin: "இடத்தைத் தேர்ந்தெடு அல்லது பின் செய்",
    pinFrom: "பின் தொடக்கம்",
    pinTo: "பின் சேருமிடம்",
    tapMapToDrop: "வரைபடத்தைத் தட்டி பின் செய்",
    resetView: "மீட்டமை",
    reCenter: "மையப்படுத்து",
    navigate: "செல்",
    pause: "நிறுத்து",
    clear: "தெளிவு",
    mod: "மிதம்",
    jam: "நெரிசல்",
    routeHopsTitle: "நிறுத்தங்கள் (பெரிதாக்க தட்டவும்)",
    arrives: "வருகை:",
    reaches: "சேரும் நேரம்:",
    backToList: "பட்டியலுக்குத் திரும்பு",
    all3Modes: "அனைத்து 3 வகை",
    reliable: "நம்பகமானது",
    rideCategories: "ரைடு வகைகள்",
    planDeparture: "புறப்படும் நேரம்",
    resetToNow: "இப்போதுக்கு மீட்டமை",
    apply: "பயன்படுத்து",
    dateLabel: "தேதி",
    timeLabel: "நேரம்",
    modes: {
      all: "அனைத்தும்",
      bus: "பேருந்து",
      train: "ரயில்",
      metro: "மெட்ரோ",
      mmts: "MMTS",
      airplane: "விமானம்",
      ship: "கப்பல்",
      bike: "பைக்",
      auto: "ஆட்டோ",
      car: "கேப் / கார்",
      walk: "நடை",
    },
  },
  kn: {
    ...EN_STRINGS,
    now: "ಈಗ",
    nearMe: "ನನ್ನ ಹತ್ತಿರ",
    locating: "ಹುಡುಕುತ್ತಿದೆ…",
    language: "ಭಾಷೆ",
    chooseLanguage: "ಭಾಷೆಯನ್ನು ಆಯ್ಕೆಮಾಡಿ",
    languageSubtitle: "ನಕ್ಷೆ ಹೆಸರುಗಳು, ಬಟನ್‌ಗಳು & ಮೆನುಗಳು ಬದಲಾಗುತ್ತವೆ",
    from: "ಇಂದ",
    to: "ಗೆ",
    fromPlaceholder: "ಹೊರಡುವ ಸ್ಥಳ…",
    toPlaceholder: "ಎಲ್ಲಿಗೆ ಹೋಗಬೇಕು?",
    swapAria: "ಸ್ಥಳಗಳನ್ನು ಬದಲಿಸಿ",
    emptyHeading: "ಎಲ್ಲಿಗೆ ಹೋಗುತ್ತಿದ್ದೀರಿ?",
    emptyBody: "ಇಂದ ಮತ್ತು ಗೆ ಸ್ಥಳಗಳನ್ನು ನಮೂದಿಸಿ ಅಥವಾ ನನ್ನ ಹತ್ತಿರ ಒತ್ತಿರಿ.",
    calculating: "ಮಾರ್ಗಗಳು & ಟ್ರಾಫಿಕ್ ಲೆಕ್ಕಿಸುತ್ತಿದೆ…",
    updating: "ಮಾರ್ಗಗಳು ಅಪ್‌ಡೇಟ್ ಆಗುತ್ತಿವೆ…",
    rideApps: "ರೈಡ್ ಆ್ಯಪ್‌ಗಳು",
    startNavigation: "ನ್ಯಾವಿಗೇಷನ್ ಆರಂಭಿಸಿ",
    pauseNavigation: "ವಿರಾಮ",
    fastest: "ವೇಗ:",
    cheapest: "ಅಗ್ಗ:",
    quickest: "ವೇಗ",
    firstVehicleCaption: "ನಿಮ್ಮ ಸ್ಥಳದಿಂದ ಮೊದಲ ವಾಹನ",
    dropPrefix: "ಡ್ರಾಪ್",
    liveLocation: "ಲೈವ್ ಸ್ಥಳ:",
    selectOrPin: "ಸ್ಥಳ ಆರಿಸಿ ಅಥವಾ ನಕ್ಷೆಯಲ್ಲಿ ಪಿನ್ ಮಾಡಿ",
    pinFrom: "ಪಿನ್ ಇಂದ",
    pinTo: "ಪಿನ್ ಗೆ",
    tapMapToDrop: "ಪಿನ್ ಮಾಡಲು ನಕ್ಷೆ ಟ್ಯಾಪ್ ಮಾಡಿ",
    resetView: "ಮರುಹೊಂದಿಸಿ",
    reCenter: "ಕೇಂದ್ರಕ್ಕೆ",
    navigate: "ನ್ಯಾವಿಗೇಟ್",
    pause: "ನಿಲ್ಲಿಸಿ",
    clear: "ಮುಕ್ತ",
    mod: "ಮಧ್ಯಮ",
    jam: "ಜಾಮ್",
    routeHopsTitle: "ಮಾರ್ಗ ನಿಲ್ದಾಣಗಳು",
    arrives: "ಬರುವುದು:",
    reaches: "ತಲುಪುವುದು:",
    backToList: "ಪಟ್ಟಿಗೆ ಹಿಂತಿರುಗಿ",
    all3Modes: "ಎಲ್ಲಾ 3 ವಿಧಗಳು",
    reliable: "ವಿಶ್ವಾಸಾರ್ಹ",
    rideCategories: "ರೈಡ್ ವಿಭಾಗಗಳು",
    planDeparture: "ಹೊರಡುವ ಸಮಯ",
    resetToNow: "ಈಗಕ್ಕೆ ಹೊಂದಿಸಿ",
    apply: "ಅನ್ವಯಿಸಿ",
    dateLabel: "ದಿನಾಂಕ",
    timeLabel: "ಸಮಯ",
    modes: {
      all: "ಎಲ್ಲಾ",
      bus: "ಬಸ್",
      train: "ರೈಲು",
      metro: "ಮೆಟ್ರೋ",
      mmts: "MMTS",
      airplane: "ವಿಮಾನ",
      ship: "ಹಡಗು",
      bike: "ಬೈಕ್",
      auto: "ಆಟೋ",
      car: "ಕ್ಯಾಬ್ / ಕಾರು",
      walk: "ನಡಿಗೆ",
    },
  },
  ml: {
    ...EN_STRINGS,
    now: "ഇപ്പോൾ",
    nearMe: "സമീപം",
    locating: "കണ്ടെത്തുന്നു…",
    language: "ഭാഷ",
    chooseLanguage: "ഭാഷ തിരഞ്ഞെടുക്കുക",
    languageSubtitle: "മാപ്പ് പേരുകൾ, ബട്ടണുകൾ, മെനുകൾ എന്നിവ മാറും",
    from: "നിന്ന്",
    to: "ലേക്ക്",
    fromPlaceholder: "പുറപ്പെടുന്ന സ്ഥലം…",
    toPlaceholder: "എവിടേക്കാണ് പോകേണ്ടത്?",
    swapAria: "സ്ഥലങ്ങൾ മാറ്റുക",
    emptyHeading: "എവിടേക്കാണ് യാത്ര?",
    emptyBody: "നിന്ന്, ലേക്ക് സ്ഥലങ്ങൾ നൽകുക അല്ലെങ്കിൽ സമീപം അമർത്തുക.",
    calculating: "റൂട്ടുകളും ട്രാഫിക്കും കണക്കാക്കുന്നു…",
    updating: "റൂട്ടുകൾ അപ്ഡേറ്റ് ചെയ്യുന്നു…",
    rideApps: "റൈഡ് ആപ്പുകൾ",
    startNavigation: "നാവിഗേഷൻ തുടങ്ങുക",
    pauseNavigation: "നിർത്തുക",
    fastest: "വേഗത:",
    cheapest: "കുറഞ്ഞത്:",
    quickest: "വേഗത",
    firstVehicleCaption: "നിങ്ങളുടെ സ്ഥലത്തുനിന്നുള്ള ആദ്യ വാഹനം",
    dropPrefix: "ഡ്രോപ്പ്",
    liveLocation: "ലൈവ് ലൊക്കേഷൻ:",
    selectOrPin: "സ്ഥലം തിരഞ്ഞെടുക്കുക അല്ലെങ്കിൽ പിൻ ചെയ്യുക",
    pinFrom: "പിൻ തുടക്കം",
    pinTo: "പിൻ ലക്ഷ്യം",
    tapMapToDrop: "പിൻ ചെയ്യാൻ മാപ്പിൽ തൊടുക",
    resetView: "പുനഃസജ്ജമാക്കുക",
    reCenter: "മധ്യത്തിലാക്കുക",
    navigate: "നാവിഗേറ്റ്",
    pause: "താൽക്കാലികം",
    clear: "തെളിഞ്ഞത്",
    mod: "മിതമായത്",
    jam: "ബ്ലോക്ക്",
    routeHopsTitle: "റൂട്ട് സ്റ്റോപ്പുകൾ",
    arrives: "വരുന്നു:",
    reaches: "എത്തുന്നു:",
    backToList: "പട്ടികയിലേക്ക്",
    all3Modes: "എല്ലാ 3 തരങ്ങളും",
    reliable: "വിശ്വസനീയം",
    rideCategories: "റൈഡ് വിഭാഗങ്ങൾ",
    planDeparture: "പുറപ്പെടുന്ന സമയം",
    resetToNow: "ഇപ്പോഴത്തേക്ക്",
    apply: "പ്രയോഗിക്കുക",
    dateLabel: "തീയതി",
    timeLabel: "സമയം",
    modes: {
      all: "എല്ലാം",
      bus: "ബസ്",
      train: "ട്രെയിൻ",
      metro: "മെട്രോ",
      mmts: "MMTS",
      airplane: "ഫ്ലൈറ്റ്",
      ship: "കപ്പൽ",
      bike: "ബൈക്ക്",
      auto: "ഓട്ടോ",
      car: "ക്യാബ് / കാർ",
      walk: "നടത്തം",
    },
  },
  mr: {
    ...EN_STRINGS,
    now: "आता",
    nearMe: "माझ्या जवळ",
    locating: "शोधत आहे…",
    language: "भाषा",
    chooseLanguage: "भाषा निवडा",
    languageSubtitle: "नकाशा नावे, बटणे आणि मेनू बदलतील",
    from: "पासून",
    to: "पर्यंत",
    fromPlaceholder: "पिकअप ठिकाण लिहा…",
    toPlaceholder: "कुठे जायचे आहे?",
    swapAria: "ठिकाणे अदलाबदल करा",
    emptyHeading: "कुठे जायचे आहे?",
    emptyBody: "पासून आणि पर्यंत ठिकाणे निवडा किंवा माझ्या जवळ वर टॅप करा.",
    calculating: "लाइव्ह मार्ग व ट्रॅफिक मोजत आहे…",
    updating: "मार्ग अपडेट होत आहेत…",
    rideApps: "राइड अ‍ॅप्स",
    startNavigation: "नेव्हिगेशन सुरू करा",
    pauseNavigation: "थांबवा",
    fastest: "वेगवान:",
    cheapest: "स्वस्त:",
    quickest: "वेगवान",
    firstVehicleCaption: "तुमच्या ठिकाणापासून पहिले वाहन",
    dropPrefix: "ड्रॉप",
    liveLocation: "लाइव्ह लोकेशन:",
    selectOrPin: "ठिकाण निवडा किंवा पिन करा",
    pinFrom: "पिन पासून",
    pinTo: "पिन पर्यंत",
    tapMapToDrop: "पिन ठेवण्यासाठी नकाशावर टॅप करा",
    resetView: "रीसेट व्ह्यू",
    reCenter: "केंद्रित करा",
    navigate: "नेव्हिगेट",
    pause: "थांबा",
    clear: "मोकळे",
    mod: "मध्यम",
    jam: "ट्रॅफिक",
    routeHopsTitle: "मार्ग थांबे",
    arrives: "आगमन:",
    reaches: "पोहोच:",
    backToList: "यादीकडे परत",
    all3Modes: "सर्व 3 प्रकार",
    reliable: "विश्वासार्ह",
    rideCategories: "राइड प्रकार",
    planDeparture: "निघण्याची वेळ",
    resetToNow: "आत्तावर रीसेट",
    apply: "लागू करा",
    dateLabel: "तारीख",
    timeLabel: "वेळ",
    modes: {
      all: "सर्व",
      bus: "बस",
      train: "ट्रेन",
      metro: "मेट्रो",
      mmts: "MMTS",
      airplane: "विमान",
      ship: "जहाज",
      bike: "बाईक",
      auto: "ऑटो",
      car: "कॅब / कार",
      walk: "चालणे",
    },
  },
  bn: {
    ...EN_STRINGS,
    now: "এখন",
    nearMe: "আমার কাছে",
    locating: "খোঁজা হচ্ছে…",
    language: "ভাষা",
    chooseLanguage: "ভাষা নির্বাচন করুন",
    languageSubtitle: "ম্যাপের নাম, বোতাম এবং মেনু পরিবর্তন হবে",
    from: "থেকে",
    to: "পর্যন্ত",
    fromPlaceholder: "পিকআপ স্থান লিখুন…",
    toPlaceholder: "কোথায় যেতে চান?",
    swapAria: "স্থান বদল করুন",
    emptyHeading: "কোথায় যাচ্ছেন?",
    emptyBody: "থেকে এবং পর্যন্ত স্থান লিখুন, ম্যাপে পিন করুন অথবা আমার কাছে চাপুন।",
    calculating: "লাইভ রুট ও ট্রাফিক হিসাব হচ্ছে…",
    updating: "রুট আপডেট হচ্ছে…",
    rideApps: "রাইড অ্যাপস",
    startNavigation: "নেভিগেশন শুরু",
    pauseNavigation: "বিরতি",
    fastest: "দ্রুততম:",
    cheapest: "সস্তা:",
    quickest: "দ্রুততম",
    firstVehicleCaption: "আপনার অবস্থান থেকে প্রথম যান",
    dropPrefix: "ড্রপ",
    liveLocation: "লাইভ অবস্থান:",
    selectOrPin: "স্থান বেছে নিন বা পিন করুন",
    pinFrom: "পিন শুরু",
    pinTo: "পিন গন্তব্য",
    tapMapToDrop: "পিন করতে ম্যাপে ট্যাপ করুন",
    resetView: "রিসেট ভিউ",
    reCenter: "মাঝখানে আনুন",
    navigate: "নেভিগেট",
    pause: "থামুন",
    clear: "পরিষ্কার",
    mod: "মাঝারি",
    jam: "জ্যাম",
    routeHopsTitle: "রুট স্টপসমূহ",
    arrives: "আগমন:",
    reaches: "পৌঁছানো:",
    backToList: "তালিকায় ফিরুন",
    all3Modes: "সব ৩টি ধরন",
    reliable: "নির্ভরযোগ্য",
    rideCategories: "রাইড বিভাগ",
    planDeparture: "যাত্রার সময়",
    resetToNow: "এখন-এ রিসেট",
    apply: "প্রয়োগ করুন",
    dateLabel: "তারিখ",
    timeLabel: "সময়",
    modes: {
      all: "সব",
      bus: "বাস",
      train: "ট্রেন",
      metro: "মেট্রো",
      mmts: "MMTS",
      airplane: "ফ্লাইট",
      ship: "জাহাজ",
      bike: "বাইক",
      auto: "অটো",
      car: "ক্যাব / গাড়ি",
      walk: "হাঁটা",
    },
  },
};

const STORAGE_KEY = "fastroute_lang";

interface I18nContextValue {
  lang: LangCode;
  setLang: (code: LangCode) => void;
  t: UiStrings;
}

const I18nContext = createContext<I18nContextValue>({
  lang: "en",
  setLang: () => undefined,
  t: EN_STRINGS,
});

function readStoredLang(): LangCode {
  try {
    const saved = window.localStorage.getItem(STORAGE_KEY) as LangCode | null;
    if (saved && saved in TRANSLATIONS) return saved;
  } catch {
    // Ignore storage access errors
  }
  return "en";
}

export function I18nProvider({ children }: { children: ReactNode }) {
  const [lang, setLangState] = useState<LangCode>(readStoredLang);

  const setLang = (code: LangCode) => {
    setLangState(code);
    try {
      window.localStorage.setItem(STORAGE_KEY, code);
    } catch {
      // Ignore storage access errors
    }
  };

  useEffect(() => {
    document.documentElement.lang = lang;
  }, [lang]);

  return (
    <I18nContext.Provider value={{ lang, setLang, t: TRANSLATIONS[lang] }}>
      {children}
    </I18nContext.Provider>
  );
}

export function useI18n() {
  return useContext(I18nContext);
}
