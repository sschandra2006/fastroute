"""Curated Indian multi-modal transit hubs (Bus Terminals, Metro, MMTS, Rail, Airports, Ports)."""

from __future__ import annotations

from dataclasses import dataclass
from math import asin, cos, radians, sin, sqrt
from typing import Literal


@dataclass(frozen=True)
class TransitHub:
    """A real-world Bus Terminal, Metro, MMTS, Railway, Airport, or Ferry/Ship terminal."""

    id: str
    code: str
    name: str
    lat: float
    lon: float
    kind: Literal["bus", "metro", "mmts", "train", "airplane", "ship"]
    intercity: bool = True
    line: str = ""


BUS_HUBS: tuple[TransitHub, ...] = (
    # Hyderabad / Telangana
    TransitHub("B_SC", "SC/JBS", "Secunderabad / JBS Bus Hub", 17.4483, 78.4983, "bus"),
    TransitHub("B_MGBS", "MGBS", "MGBS Bus Terminal (Imlibun)", 17.3782, 78.4804, "bus"),
    TransitHub("B_MYP", "MYP", "Miyapur Bus & Metro Hub", 17.4968, 78.3731, "bus", intercity=False),
    TransitHub("B_UPL", "UPL", "Uppal Bus & Metro Hub", 17.4018, 78.5602, "bus", intercity=False),
    TransitHub(
        "B_LBN", "LBN", "LB Nagar Bus & Metro Hub", 17.3497, 78.5477, "bus", intercity=False
    ),
    TransitHub("B_KMT", "KMT-BUS", "Khammam New Bus Stand", 17.2473, 80.1514, "bus"),
    TransitHub("B_WGL", "WGL-BUS", "Hanamkonda / Warangal Bus Stand", 18.0072, 79.5584, "bus"),
    TransitHub("B_KRM", "KRMR-BUS", "Karimnagar Bus Stand", 18.4369, 79.1243, "bus"),
    # Delhi NCR & North India
    TransitHub("B_ISBT_KG", "KG-ISBT", "Kashmere Gate ISBT (Delhi)", 28.6675, 77.2282, "bus"),
    TransitHub("B_ISBT_AV", "AV-ISBT", "Anand Vihar ISBT (Delhi)", 28.6469, 77.3160, "bus"),
    TransitHub("B_ISBT_SK", "SK-ISBT", "Sarai Kale Khan ISBT (Delhi)", 28.5889, 77.2535, "bus"),
    TransitHub("B_JAI", "JAI-BUS", "Sindhi Camp Bus Stand (Jaipur)", 26.9225, 75.7985, "bus"),
    TransitHub("B_CHD", "CHD-ISBT", "Sector 17 ISBT (Chandigarh)", 30.7398, 76.7827, "bus"),
    TransitHub("B_LKO", "LKO-BUS", "Alambagh Bus Terminal (Lucknow)", 26.8130, 80.9016, "bus"),
    # West India (Maharashtra & Gujarat)
    TransitHub("B_MUM_D", "DADAR-BUS", "Dadar TT Bus Hub (Mumbai)", 19.0178, 72.8478, "bus"),
    TransitHub("B_MUM_B", "BOR-BUS", "Borivali Bus Hub (Mumbai)", 19.2288, 72.8541, "bus"),
    TransitHub("B_THANE", "THN-BUS", "Thane Vandana Bus Stand", 19.1972, 72.9722, "bus"),
    TransitHub("B_PUNE_S", "SWG-BUS", "Swargate Bus Hub (Pune)", 18.5018, 73.8636, "bus"),
    TransitHub("B_PUNE_SH", "SHV-BUS", "Shivajinagar Bus Stand (Pune)", 18.5314, 73.8446, "bus"),
    TransitHub("B_NSK", "NSK-CBS", "Nashik Mahamarg CBS", 19.9975, 73.7898, "bus"),
    TransitHub("B_NGP", "NGP-BUS", "Ganeshpeth Bus Stand (Nagpur)", 21.1436, 79.0928, "bus"),
    TransitHub("B_AMD", "AMD-BUS", "Geeta Mandir Bus Hub (Ahmedabad)", 23.0124, 72.5920, "bus"),
    TransitHub("B_ST", "ST-BUS", "Surat Central Bus Station", 21.2049, 72.8411, "bus"),
    # South & East India
    TransitHub("B_BLR_M", "KBS-BLR", "Majestic / Kempegowda Bus Hub", 12.9778, 77.5713, "bus"),
    TransitHub("B_BLR_S", "SB-BLR", "Silk Board Hub (Bengaluru)", 12.9177, 77.6238, "bus"),
    TransitHub("B_MAA_K", "CMBT", "Koyambedu CMBT (Chennai)", 13.0694, 80.2054, "bus"),
    TransitHub("B_MAA_KL", "KLM-BUS", "Kilambakkam KCBT (Chennai)", 12.8705, 80.0706, "bus"),
    TransitHub("B_COK", "VYT-HUB", "Vyttila Mobility Hub (Kochi)", 9.9685, 76.3182, "bus"),
    TransitHub("B_BZA", "PNBS", "Pandit Nehru Bus Station (Vijayawada)", 16.5091, 80.6194, "bus"),
    TransitHub("B_VTZ", "VTZ-BUS", "Dwaraka Bus Station (Visakhapatnam)", 17.7267, 83.3075, "bus"),
    TransitHub("B_TPTY", "TPTY-BUS", "Tirupati APSRTC Central Bus Stand", 13.6285, 79.4253, "bus"),
    TransitHub("B_CCU", "ESP-BUS", "Esplanade / Dharmatala Hub (Kolkata)", 22.5649, 88.3516, "bus"),
    TransitHub("B_PDY", "PDY-BUS", "Puducherry New Bus Stand (PRTC)", 11.9332, 79.8147, "bus"),
    TransitHub("B_VM", "VM-BUS", "Villupuram New Bus Stand", 11.9401, 79.4861, "bus"),
    TransitHub("B_TPJ", "TPJ-BUS", "Tiruchirappalli Central Bus Stand", 10.7995, 78.6820, "bus"),
    TransitHub("B_MDU", "MDU-BUS", "Madurai Mattuthavani Bus Terminus", 9.9461, 78.1558, "bus"),
    TransitHub("B_CBE", "CBE-BUS", "Coimbatore Gandhipuram Bus Stand", 11.0176, 76.9674, "bus"),
    TransitHub("B_BPL", "BPL-ISBT", "Bhopal Habibganj / Nadra ISBT", 23.2295, 77.4366, "bus"),
    TransitHub("B_IDR", "IDR-BUS", "Indore Sarwate / AICTSL Bus Hub", 22.7126, 75.8698, "bus"),
    TransitHub("B_JBP", "JBP-ISBT", "Jabalpur Deendayal ISBT", 23.1847, 79.9036, "bus"),
    TransitHub("B_GWL", "GWL-BUS", "Gwalior Intercity Bus Stand", 26.2248, 78.1870, "bus"),
    TransitHub("B_RPR", "RPR-ISBT", "Raipur Pandri / Bhatagaon ISBT", 21.2194, 81.6169, "bus"),
    TransitHub("B_JL", "JL-CBS", "Jalgaon Central Bus Stand (MSRTC)", 21.0077, 75.5626, "bus"),
    TransitHub("B_AWB", "AWB-CBS", "Aurangabad Central Bus Stand", 19.8762, 75.3433, "bus"),
    TransitHub("B_NED", "NED-CBS", "Nanded Bus Stand (MSRTC)", 19.1606, 77.3150, "bus"),
    TransitHub("B_AK", "AK-CBS", "Akola Central Bus Stand", 20.7002, 77.0082, "bus"),
    TransitHub("B_SOL", "SOL-CBS", "Solapur Central Bus Stand", 17.6599, 75.9064, "bus"),
    TransitHub("B_KLB", "KLB-CBS", "Kalaburagi Central Bus Stand", 17.3297, 76.8343, "bus"),
    TransitHub("B_NZB", "NZB-BUS", "Nizamabad Bus Stand (TGSRTC)", 18.6725, 78.0941, "bus"),
    TransitHub("B_ADB", "ADB-BUS", "Adilabad Bus Stand (TGSRTC)", 19.6641, 78.5320, "bus"),
)

METRO_HUBS: tuple[TransitHub, ...] = (
    # Hyderabad Metro: Red (Miyapur–LB Nagar), Blue (Nagole–Raidurg), Green (JBS–MGBS)
    TransitHub("M_MYP", "MYP", "Miyapur Metro", 17.4968, 78.3731, "metro", line="red"),
    TransitHub("M_JNTU", "JNTU", "JNTU College Metro", 17.4987, 78.3887, "metro", line="red"),
    TransitHub("M_KPHB", "KPHB", "KPHB Colony Metro", 17.4939, 78.4017, "metro", line="red"),
    TransitHub("M_KUK", "KUK", "Kukatpally Metro", 17.4851, 78.4116, "metro", line="red"),
    TransitHub("M_BAL", "BAL", "Balanagar Metro", 17.4765, 78.4216, "metro", line="red"),
    TransitHub("M_MSP", "MSP", "Moosapet Metro", 17.4694, 78.4267, "metro", line="red"),
    TransitHub("M_ERG", "ERG", "Erragadda Metro", 17.4567, 78.4337, "metro", line="red"),
    TransitHub("M_SRN", "SRN", "SR Nagar Metro", 17.4437, 78.4418, "metro", line="red"),
    TransitHub(
        "M_AMP", "AMP", "Ameerpet Metro Interchange", 17.4375, 78.4483, "metro", line="red,blue"
    ),
    TransitHub("M_PNJ", "PNJ", "Punjagutta Metro", 17.4288, 78.4513, "metro", line="red"),
    TransitHub("M_KRT", "KRT", "Khairatabad Metro", 17.4106, 78.4606, "metro", line="red"),
    TransitHub("M_LKD", "LKD", "Lakdikapul Metro", 17.4048, 78.4642, "metro", line="red"),
    TransitHub("M_NAM", "NAM-M", "Nampally Metro", 17.3921, 78.4702, "metro", line="red"),
    TransitHub(
        "M_MGBS", "MGBS", "MGBS Metro Interchange", 17.3782, 78.4804, "metro", line="red,green"
    ),
    TransitHub("M_MLK", "MLK-M", "Malakpet Metro", 17.3772, 78.4945, "metro", line="red"),
    TransitHub("M_DSN", "DSN", "Dilsukhnagar Metro", 17.3688, 78.5257, "metro", line="red"),
    TransitHub("M_LBN", "LBN", "LB Nagar Metro", 17.3497, 78.5477, "metro", line="red"),
    TransitHub("M_NGL", "NGL", "Nagole Metro", 17.3908, 78.5594, "metro", line="blue"),
    TransitHub("M_UPL", "UPL", "Uppal Metro", 17.4018, 78.5602, "metro", line="blue"),
    TransitHub("M_HBS", "HBS", "Habsiguda Metro", 17.4198, 78.5396, "metro", line="blue"),
    TransitHub("M_TRN", "TRN", "Tarnaka Metro", 17.4282, 78.5322, "metro", line="blue"),
    TransitHub("M_SEC", "SEC-M", "Secunderabad East Metro", 17.4344, 78.5018, "metro", line="blue"),
    TransitHub(
        "M_JBS", "JBS", "JBS Parade Ground Metro", 17.4452, 78.4979, "metro", line="blue,green"
    ),
    TransitHub("M_PAR", "PAR", "Paradise Metro", 17.4435, 78.4851, "metro", line="blue"),
    TransitHub("M_BGP", "BGP-M", "Begumpet Metro", 17.4374, 78.4582, "metro", line="blue"),
    TransitHub(
        "M_JHC", "JHC", "Jubilee Hills Check Post Metro", 17.4288, 78.4126, "metro", line="blue"
    ),
    TransitHub("M_MDP", "MDP", "Madhapur Metro", 17.4372, 78.3982, "metro", line="blue"),
    TransitHub("M_DGC", "DGC", "Durgam Cheruvu Metro", 17.4426, 78.3877, "metro", line="blue"),
    TransitHub("M_HTC", "HTC", "Hitec City Metro", 17.4486, 78.3832, "metro", line="blue"),
    TransitHub("M_RDG", "RDG", "Raidurg Metro", 17.4422, 78.3775, "metro", line="blue"),
    TransitHub(
        "M_SECW", "SECW-M", "Secunderabad West Metro", 17.4337, 78.4995, "metro", line="green"
    ),
    TransitHub("M_RTC", "RTC-M", "RTC Cross Roads Metro", 17.4068, 78.4969, "metro", line="green"),
    TransitHub("M_NRG", "NRG-M", "Narayanaguda Metro", 17.3945, 78.4895, "metro", line="green"),
    # Delhi NCR Metro
    TransitHub(
        "M_DEL_RC",
        "RC-M",
        "Rajiv Chowk Metro (Delhi)",
        28.6328,
        77.2197,
        "metro",
        line="blue,yellow",
    ),
    TransitHub(
        "M_DEL_KG",
        "KG-M",
        "Kashmere Gate Metro (Delhi)",
        28.6675,
        77.2282,
        "metro",
        line="red,yellow,violet",
    ),
    TransitHub(
        "M_DEL_HK",
        "HK-M",
        "Hauz Khas Metro (Delhi)",
        28.5433,
        77.2066,
        "metro",
        line="yellow,magenta",
    ),
    TransitHub(
        "M_DEL_ND", "NDLS-M", "New Delhi Metro", 28.6429, 77.2215, "metro", line="yellow,airport"
    ),
    TransitHub(
        "M_DEL_BG",
        "BG-M",
        "Botanical Garden Metro (Noida)",
        28.5641,
        77.3342,
        "metro",
        line="blue,magenta",
    ),
    TransitHub(
        "M_DEL_HC",
        "HDA-M",
        "Millennium City Centre Metro (Gurugram)",
        28.4593,
        77.0724,
        "metro",
        line="yellow",
    ),
    # Mumbai Metro
    TransitHub(
        "M_BOM_GH", "GHK-M", "Ghatkopar Metro (Mumbai)", 19.0867, 72.9081, "metro", line="l1"
    ),
    TransitHub(
        "M_BOM_AN", "AND-M", "Andheri Metro (Mumbai)", 19.1197, 72.8464, "metro", line="l1,l2a"
    ),
    TransitHub("M_BOM_BK", "BKC-M", "BKC Metro (Mumbai)", 19.0653, 72.8682, "metro", line="l3"),
    TransitHub("M_BOM_DD", "DAD-M", "Dadar Metro (Mumbai)", 19.0178, 72.8432, "metro", line="l3"),
    # Bengaluru Metro (Namma Metro)
    TransitHub(
        "M_BLR_MJ",
        "MJ-M",
        "Nadaprabhu Kempegowda Majestic Metro",
        12.9756,
        77.5728,
        "metro",
        line="purple,green",
    ),
    TransitHub(
        "M_BLR_MG", "MG-M", "MG Road Metro (Bengaluru)", 12.9755, 77.6066, "metro", line="purple"
    ),
    TransitHub(
        "M_BLR_IN",
        "IND-M",
        "Indiranagar Metro (Bengaluru)",
        12.9784,
        77.6387,
        "metro",
        line="purple",
    ),
    TransitHub(
        "M_BLR_WF", "WFD-M", "Whitefield Kadugodi Metro", 12.9956, 77.7575, "metro", line="purple"
    ),
    # Chennai, Kolkata, Pune, Kochi, Ahmedabad, Jaipur, Nagpur, Lucknow
    TransitHub("M_MAA_C", "MAA-M", "Puratchi Thalaivar Central Metro", 13.0815, 80.2755, "metro"),
    TransitHub("M_MAA_AL", "ALN-M", "Alandur Metro (Chennai)", 13.0041, 80.2015, "metro"),
    TransitHub("M_CCU_ES", "ESP-M", "Esplanade Metro (Kolkata)", 22.5649, 88.3516, "metro"),
    TransitHub("M_CCU_HW", "HWH-M", "Howrah Maidan Metro (Kolkata)", 22.5835, 88.3341, "metro"),
    TransitHub("M_PNQ_CC", "CIV-M", "Civil Court Metro (Pune)", 18.5308, 73.8548, "metro"),
    TransitHub("M_PNQ_SW", "SWG-M", "Swargate Metro (Pune)", 18.5018, 73.8636, "metro"),
    TransitHub("M_COK_AL", "ALV-M", "Aluva Metro (Kochi)", 10.1098, 76.3495, "metro"),
    TransitHub("M_COK_ER", "ERS-M", "Ernakulam South Metro (Kochi)", 9.9682, 76.2921, "metro"),
    TransitHub("M_AMD_OH", "OHC-M", "Old High Court Metro (Ahmedabad)", 23.0389, 72.5683, "metro"),
    TransitHub("M_JAI_SC", "JAI-M", "Sindhi Camp Metro (Jaipur)", 26.9225, 75.7985, "metro"),
    TransitHub("M_NGP_SB", "SIT-M", "Sitabuldi Metro (Nagpur)", 21.1436, 79.0805, "metro"),
    TransitHub("M_LKO_CB", "CBG-M", "Charbagh Metro (Lucknow)", 26.8317, 80.9191, "metro"),
)

MMTS_HUBS: tuple[TransitHub, ...] = (
    # Phase I Core: Lingampalli - Secunderabad - Falaknuma & Hyderabad (Nampally)
    TransitHub("MM_LPI", "LPI", "Lingampally MMTS", 17.4841, 78.3168, "mmts", line="phase1"),
    TransitHub("MM_CDNR", "CDNR", "Chandanagar MMTS", 17.4936, 78.3292, "mmts", line="phase1"),
    TransitHub("MM_HFZ", "HFZ", "Hafeezpet MMTS", 17.4823, 78.3533, "mmts", line="phase1"),
    TransitHub("MM_HTC", "HTCY", "Hi-Tech City MMTS", 17.4682, 78.3833, "mmts", line="phase1"),
    TransitHub("MM_BRBD", "BRBD", "Borabanda MMTS", 17.4567, 78.4048, "mmts", line="phase1"),
    TransitHub("MM_BTNR", "BTNR", "Bharatnagar MMTS", 17.4616, 78.4265, "mmts", line="phase1"),
    TransitHub("MM_FNB", "FNB", "Fatehnagar MMTS", 17.4559, 78.4426, "mmts", line="phase1"),
    TransitHub(
        "MM_NCHS", "NCHS", "Nature Cure Hospital MMTS", 17.4465, 78.4525, "mmts", line="phase1"
    ),
    TransitHub("MM_BGP", "BMT", "Begumpet MMTS", 17.4384, 78.4586, "mmts", line="phase1"),
    TransitHub("MM_LKPL", "LKPL", "Lakdikapul MMTS", 17.4042, 78.4638, "mmts", line="phase1"),
    TransitHub("MM_KQD", "KQD", "Khairatabad MMTS", 17.4126, 78.4596, "mmts", line="phase1"),
    TransitHub("MM_NCHS_NR", "NLRD", "Necklace Road MMTS", 17.4241, 78.4648, "mmts", line="phase1"),
    TransitHub("MM_SJVP", "SJVP", "Sanjeevaiah Park MMTS", 17.4301, 78.4774, "mmts", line="phase1"),
    TransitHub("MM_JET", "JET", "James Street MMTS", 17.4328, 78.4879, "mmts", line="phase1"),
    TransitHub(
        "MM_NAM", "HYB", "Hyderabad (Nampally) MMTS", 17.3921, 78.4676, "mmts", line="phase1"
    ),
    TransitHub("MM_SEC", "SC", "Secunderabad MMTS", 17.4344, 78.5018, "mmts", line="phase1"),
    TransitHub("MM_STPD", "STPD", "Sitaphalmandi MMTS", 17.4267, 78.5112, "mmts", line="phase1"),
    TransitHub("MM_ATC", "ATC", "Arts College MMTS", 17.4178, 78.5131, "mmts", line="phase1"),
    TransitHub("MM_JOO", "JOO", "Jamia Osmania MMTS", 17.4094, 78.5114, "mmts", line="phase1"),
    TransitHub("MM_VAR", "VAR", "Vidyanagar MMTS", 17.4021, 78.5078, "mmts", line="phase1"),
    TransitHub("MM_KCG", "KCG", "Kacheguda MMTS", 17.3887, 78.4945, "mmts", line="phase1"),
    TransitHub("MM_MXT", "MXT", "Malakpet MMTS", 17.3771, 78.4932, "mmts", line="phase1"),
    TransitHub("MM_DQR", "DQR", "Dabirpura MMTS", 17.3679, 78.4867, "mmts", line="phase1"),
    TransitHub("MM_YKA", "YKA", "Yakutpura MMTS", 17.3587, 78.4841, "mmts", line="phase1"),
    TransitHub("MM_HPG", "HPG", "Huppuguda MMTS", 17.3422, 78.4773, "mmts", line="phase1"),
    TransitHub("MM_FM", "FM", "Falaknuma MMTS", 17.3301, 78.4683, "mmts", line="phase1"),
    # Phase II Extensions: Medchal, Bolarum, Moula Ali, Ghatkesar, Umdanagar
    TransitHub("MM_ALWL", "ALW", "Alwal MMTS", 17.5008, 78.5092, "mmts", line="phase2"),
    TransitHub("MM_BOL", "BMO", "Bolarum MMTS", 17.5159, 78.5133, "mmts", line="phase2"),
    TransitHub("MM_MED", "MED", "Medchal MMTS", 17.6295, 78.4814, "mmts", line="phase2"),
    TransitHub("MM_MLY", "MLY", "Moula Ali MMTS", 17.4567, 78.5621, "mmts", line="phase2"),
    TransitHub("MM_GT", "GT", "Ghatkesar MMTS", 17.4526, 78.6819, "mmts", line="phase2"),
    TransitHub("MM_UMD", "UMD", "Umdanagar MMTS", 17.2468, 78.4041, "mmts", line="phase2"),
)

RAIL_HUBS: tuple[TransitHub, ...] = (
    TransitHub("R_SC", "SC", "Secunderabad Jn (SC)", 17.4344, 78.5018, "train"),
    TransitHub("R_KCG", "KCG", "Kacheguda Jn (KCG)", 17.3887, 78.4945, "train"),
    TransitHub("R_HYB", "HYB", "Hyderabad Deccan (HYB)", 17.3921, 78.4676, "train"),
    TransitHub("R_LPI", "LPI", "Lingampally Jn (LPI)", 17.4841, 78.3168, "train"),
    TransitHub("R_BDCR", "BDCR", "Bhadrachalam Road (BDCR)", 17.5543, 80.6197, "train"),
    TransitHub("R_KMT", "KMT", "Khammam Jn (KMT)", 17.2473, 80.1437, "train"),
    TransitHub("R_WL", "WL", "Warangal Jn (WL)", 17.9689, 79.6033, "train"),
    TransitHub("R_PDPL", "PDPL", "Peddapalli Jn (PDPL)", 18.6164, 79.3792, "train"),
    TransitHub("R_KZJ", "KZJ", "Kazipet Jn (KZJ)", 17.9718, 79.5112, "train"),
    TransitHub("R_KRMR", "KRMR", "Karimnagar (KRMR)", 18.4386, 79.1288, "train"),
    TransitHub("R_NZB", "NZB", "Nizamabad Jn (NZB)", 18.6725, 78.0941, "train"),
    TransitHub("R_TPTY", "TPTY", "Tirupati (TPTY)", 13.6288, 79.4192, "train"),
    TransitHub("R_GNT", "GNT", "Guntur Jn (GNT)", 16.3067, 80.4365, "train"),
    TransitHub("R_BKN", "BKN", "Bikaner Jn (BKN)", 28.0176, 73.3119, "train"),
    TransitHub("R_JP", "JP", "Jaipur Jn (JP)", 26.9196, 75.7880, "train"),
    TransitHub("R_NDLS", "NDLS", "New Delhi (NDLS)", 28.6429, 77.2191, "train"),
    TransitHub("R_CSMT", "CSMT", "Mumbai CSMT", 18.9398, 72.8355, "train"),
    TransitHub("R_LTT", "LTT", "Mumbai Lokmanya Tilak (LTT)", 19.0695, 72.8917, "train"),
    TransitHub("R_SBC", "SBC", "KSR Bengaluru (SBC)", 12.9784, 77.5714, "train"),
    TransitHub("R_MAS", "MAS", "Chennai Central (MAS)", 13.0827, 80.2750, "train"),
    TransitHub("R_HWH", "HWH", "Howrah Jn (HWH)", 22.5839, 88.3426, "train"),
    TransitHub("R_PUNE", "PUNE", "Pune Jn (PUNE)", 18.5289, 73.8744, "train"),
    TransitHub("R_NK", "NK", "Nashik Road (NK)", 19.9478, 73.8427, "train"),
    TransitHub("R_NGP", "NGP", "Nagpur Jn (NGP)", 21.1520, 79.0888, "train"),
    TransitHub("R_BZA", "BZA", "Vijayawada Jn (BZA)", 16.5187, 80.6199, "train"),
    TransitHub("R_VSKP", "VSKP", "Visakhapatnam Jn (VSKP)", 17.7221, 83.2896, "train"),
    TransitHub("R_ADI", "ADI", "Ahmedabad Jn (ADI)", 23.0265, 72.6008, "train"),
    TransitHub("R_ST", "ST", "Surat (ST)", 21.2049, 72.8411, "train"),
    TransitHub("R_BRC", "BRC", "Vadodara Jn (BRC)", 22.3106, 73.1812, "train"),
    TransitHub("R_ERS", "ERS", "Ernakulam Jn (ERS)", 9.9693, 76.2907, "train"),
    TransitHub("R_TVC", "TVC", "Thiruvananthapuram Central (TVC)", 8.4875, 76.9525, "train"),
    TransitHub("R_MAO", "MAO", "Madgaon Jn (MAO)", 15.2689, 73.9694, "train"),
    TransitHub("R_AGC", "AGC", "Agra Cantt (AGC)", 27.1578, 77.9899, "train"),
    TransitHub("R_CNB", "CNB", "Kanpur Central (CNB)", 26.4539, 80.3510, "train"),
    TransitHub("R_LKO", "LKO", "Lucknow Charbagh (LKO)", 26.8317, 80.9191, "train"),
    TransitHub("R_BSB", "BSB", "Varanasi Jn (BSB)", 25.3270, 82.9866, "train"),
    TransitHub("R_PRYJ", "PRYJ", "Prayagraj Jn (PRYJ)", 25.4460, 81.8300, "train"),
    TransitHub("R_PNBE", "PNBE", "Patna Jn (PNBE)", 25.6030, 85.1376, "train"),
    TransitHub("R_BBS", "BBS", "Bhubaneswar (BBS)", 20.2665, 85.8435, "train"),
    TransitHub("R_GHY", "GHY", "Guwahati (GHY)", 26.1818, 91.7503, "train"),
    TransitHub("R_BPL", "BPL", "Bhopal Jn (BPL)", 23.2686, 77.4134, "train"),
    TransitHub("R_INDB", "INDB", "Indore Jn (INDB)", 22.7177, 75.8682, "train"),
    TransitHub("R_R", "R", "Raipur Jn (R)", 21.2569, 81.6296, "train"),
    TransitHub("R_CDG", "CDG", "Chandigarh Jn (CDG)", 30.7019, 76.8213, "train"),
    TransitHub("R_ASR", "ASR", "Amritsar Jn (ASR)", 31.6331, 74.8672, "train"),
    TransitHub("R_JAT", "JAT", "Jammu Tawi (JAT)", 32.7070, 74.8808, "train"),
    TransitHub("R_MDU", "MDU", "Madurai Jn (MDU)", 9.9193, 78.1103, "train"),
    TransitHub("R_CBE", "CBE", "Coimbatore Jn (CBE)", 10.9970, 76.9668, "train"),
    TransitHub("R_MYS", "MYS", "Mysuru Jn (MYS)", 12.3168, 76.6448, "train"),
    TransitHub("R_UDZ", "UDZ", "Udaipur City (UDZ)", 24.5683, 73.6993, "train"),
    TransitHub("R_JU", "JU", "Jodhpur Jn (JU)", 26.2838, 73.0218, "train"),
    TransitHub("R_PDY", "PDY", "Puducherry (PDY)", 11.9265, 79.8267, "train"),
    TransitHub("R_VM", "VM", "Villupuram Jn (VM)", 11.9430, 79.4981, "train"),
    TransitHub("R_TPJ", "TPJ", "Tiruchirappalli Jn (TPJ)", 10.7946, 78.6854, "train"),
    TransitHub("R_TJ", "TJ", "Thanjavur Jn (TJ)", 10.7794, 79.1391, "train"),
    TransitHub("R_KIK", "KIK", "Karaikal (KIK)", 10.9234, 79.8256, "train"),
    TransitHub("R_SA", "SA", "Salem Jn (SA)", 11.6708, 78.1118, "train"),
    TransitHub("R_ED", "ED", "Erode Jn (ED)", 11.3282, 77.7259, "train"),
    TransitHub("R_KPD", "KPD", "Katpadi Jn (KPD)", 12.9718, 79.1378, "train"),
    TransitHub("R_TBM", "TBM", "Tambaram (TBM)", 12.9259, 80.1172, "train"),
    TransitHub("R_JBP", "JBP", "Jabalpur Jn (JBP)", 23.1656, 79.9502, "train"),
    TransitHub("R_ET", "ET", "Itarsi Jn (ET)", 22.6137, 77.7647, "train"),
    TransitHub("R_GWL", "GWL", "Gwalior Jn (GWL)", 26.2156, 78.1822, "train"),
    TransitHub("R_KTE", "KTE", "Katni Jn (KTE)", 23.8318, 80.3992, "train"),
    TransitHub("R_BINA", "BINA", "Bina Jn (BINA)", 24.1790, 78.2039, "train"),
    TransitHub("R_UJN", "UJN", "Ujjain Jn (UJN)", 23.1782, 75.7797, "train"),
    TransitHub("R_BSP", "BSP", "Bilaspur Jn (BSP)", 22.0620, 82.1489, "train"),
    TransitHub("R_RNC", "RNC", "Ranchi Jn (RNC)", 23.3502, 85.3350, "train"),
    TransitHub("R_JL", "JL", "Jalgaon Jn (JL)", 21.0185, 75.5628, "train"),
    TransitHub("R_BSL", "BSL", "Bhusawal Jn (BSL)", 21.0457, 75.7885, "train"),
    TransitHub("R_AWB", "AWB", "Aurangabad (AWB)", 19.8602, 75.3111, "train"),
    TransitHub("R_NED", "NED", "Hazur Sahib Nanded (NED)", 19.1608, 77.3153, "train"),
    TransitHub("R_MMR", "MMR", "Manmad Jn (MMR)", 20.2529, 74.4384, "train"),
    TransitHub("R_AK", "AK", "Akola Jn (AK)", 20.7072, 77.0086, "train"),
    TransitHub("R_SUR", "SUR", "Solapur (SUR)", 17.6695, 75.8998, "train"),
    TransitHub("R_KLBG", "KLBG", "Kalaburagi (KLBG)", 17.3168, 76.8424, "train"),
    TransitHub("R_ADB", "ADB", "Adilabad (ADB)", 19.6713, 78.5280, "train"),
)

AIRPORT_HUBS: tuple[TransitHub, ...] = (
    TransitHub("A_HYD", "HYD", "Hyderabad Airport (RGIA)", 17.2403, 78.4294, "airplane"),
    TransitHub("A_BKB", "BKB", "Bikaner Nal Airport (BKB)", 28.0706, 73.2070, "airplane"),
    TransitHub("A_JAI", "JAI", "Jaipur Airport (JAI)", 26.8242, 75.8122, "airplane"),
    TransitHub("A_DEL", "DEL", "Delhi IGI Airport (DEL)", 28.5562, 77.1000, "airplane"),
    TransitHub("A_BOM", "BOM", "Mumbai CSMI Airport (BOM)", 19.0896, 72.8656, "airplane"),
    TransitHub("A_BLR", "BLR", "Bengaluru Airport (BLR)", 13.1986, 77.7066, "airplane"),
    TransitHub("A_MAA", "MAA", "Chennai Airport (MAA)", 12.9941, 80.1709, "airplane"),
    TransitHub("A_CCU", "CCU", "Kolkata Airport (CCU)", 22.6547, 88.4467, "airplane"),
    TransitHub("A_GOI", "GOI", "Goa Dabolim Airport (GOI)", 15.3808, 73.8314, "airplane"),
    TransitHub("A_COK", "COK", "Kochi Airport (COK)", 10.1520, 76.4019, "airplane"),
    TransitHub("A_VTZ", "VTZ", "Visakhapatnam Airport (VTZ)", 17.7212, 83.2245, "airplane"),
    TransitHub("A_PNQ", "PNQ", "Pune Airport (PNQ)", 18.5822, 73.9197, "airplane"),
    TransitHub("A_NAG", "NAG", "Nagpur Airport (NAG)", 21.0922, 79.0472, "airplane"),
    TransitHub("A_AMD", "AMD", "Ahmedabad Airport (AMD)", 23.0772, 72.6347, "airplane"),
    TransitHub("A_VGA", "VGA", "Vijayawada Airport (VGA)", 16.5304, 80.7968, "airplane"),
    TransitHub("A_IXZ", "IXZ", "Port Blair Airport (IXZ)", 11.6412, 92.7297, "airplane"),
    TransitHub("A_TIR", "TIR", "Tirupati Airport (TIR)", 13.6325, 79.5433, "airplane"),
    TransitHub("A_LKO", "LKO", "Lucknow Airport (LKO)", 26.7606, 80.8893, "airplane"),
    TransitHub("A_VNS", "VNS", "Varanasi Airport (VNS)", 25.4524, 82.8593, "airplane"),
    TransitHub("A_PAT", "PAT", "Patna Airport (PAT)", 25.5913, 85.0880, "airplane"),
    TransitHub("A_BBI", "BBI", "Bhubaneswar Airport (BBI)", 20.2444, 85.8178, "airplane"),
    TransitHub("A_GAU", "GAU", "Guwahati Airport (GAU)", 26.1061, 91.5859, "airplane"),
    TransitHub("A_IDR", "IDR", "Indore Airport (IDR)", 22.7218, 75.8011, "airplane"),
    TransitHub("A_BHO", "BHO", "Bhopal Airport (BHO)", 23.2875, 77.3374, "airplane"),
    TransitHub("A_RPR", "RPR", "Raipur Airport (RPR)", 21.1804, 81.7388, "airplane"),
    TransitHub("A_UDR", "UDR", "Udaipur Airport (UDR)", 24.6177, 73.8961, "airplane"),
    TransitHub("A_JDH", "JDH", "Jodhpur Airport (JDH)", 26.2511, 73.0489, "airplane"),
    TransitHub("A_IXC", "IXC", "Chandigarh Airport (IXC)", 30.6735, 76.7885, "airplane"),
    TransitHub("A_ATQ", "ATQ", "Amritsar Airport (ATQ)", 31.7096, 74.7973, "airplane"),
    TransitHub("A_SXR", "SXR", "Srinagar Airport (SXR)", 33.9871, 74.7742, "airplane"),
    TransitHub("A_TRV", "TRV", "Thiruvananthapuram Airport (TRV)", 8.4821, 76.9201, "airplane"),
    TransitHub("A_CCJ", "CCJ", "Kozhikode Airport (CCJ)", 11.1368, 75.9553, "airplane"),
    TransitHub("A_CJB", "CJB", "Coimbatore Airport (CJB)", 11.0300, 77.0434, "airplane"),
    TransitHub("A_IXM", "IXM", "Madurai Airport (IXM)", 9.8345, 78.0934, "airplane"),
    TransitHub("A_STV", "STV", "Surat Airport (STV)", 21.1141, 72.7418, "airplane"),
    TransitHub("A_PNY", "PNY", "Puducherry Airport (PNY)", 11.9686, 79.8122, "airplane"),
    TransitHub("A_TRZ", "TRZ", "Tiruchirappalli Airport (TRZ)", 10.7654, 78.7097, "airplane"),
    TransitHub("A_JLR", "JLR", "Jabalpur Airport (JLR)", 23.1778, 80.0520, "airplane"),
    TransitHub("A_GWL", "GWL", "Gwalior Airport (GWL)", 26.2933, 78.2278, "airplane"),
    TransitHub("A_IXE", "IXE", "Mangaluru Airport (IXE)", 12.9613, 74.8901, "airplane"),
    TransitHub("A_JLG", "JLG", "Jalgaon Airport (JLG)", 20.9614, 75.6272, "airplane"),
    TransitHub("A_IXU", "IXU", "Aurangabad Airport (IXU)", 19.8627, 75.3981, "airplane"),
    TransitHub("A_SAG", "SAG", "Shirdi Airport (SAG)", 19.6886, 74.3789, "airplane"),
    TransitHub("A_NDC", "NDC", "Nanded Airport (NDC)", 19.1833, 77.3183, "airplane"),
    TransitHub("A_KLH", "KLH", "Kolhapur Airport (KLH)", 16.6647, 74.2894, "airplane"),
    TransitHub("A_HBX", "HBX", "Hubballi Airport (HBX)", 15.3617, 75.0849, "airplane"),
    TransitHub("A_CNN", "CNN", "Kannur Airport (CNN)", 11.9186, 75.5472, "airplane"),
)

MAJOR_GATEWAY_AIRPORT_IDS: frozenset[str] = frozenset(
    {
        "A_DEL",
        "A_BOM",
        "A_BLR",
        "A_MAA",
        "A_HYD",
        "A_CCU",
        "A_AMD",
        "A_PNQ",
        "A_COK",
        "A_GOI",
        "A_TRZ",
        "A_BHO",
        "A_IDR",
    }
)

SHIP_PORTS: tuple[TransitHub, ...] = (
    TransitHub("S_BOM", "MBP", "Mumbai Ferry Wharf (Bhaucha Dhakka)", 18.9539, 72.8469, "ship"),
    TransitHub("S_MDW", "MDW", "Mandwa / Alibaug Jetty", 18.8027, 72.8744, "ship"),
    TransitHub("S_GOA", "MRM", "Mormugao / Panaji Port", 15.4114, 73.8005, "ship"),
    TransitHub("S_COK", "COK-P", "Kochi Marine Jetty", 9.9675, 76.2712, "ship"),
    TransitHub("S_MAA", "MAA-P", "Chennai Harbour", 13.0951, 80.2966, "ship"),
    TransitHub("S_VSKP", "VSKP-P", "Visakhapatnam Port", 17.6868, 83.2962, "ship"),
    TransitHub("S_IXZ", "PB-P", "Port Blair Haddo Jetty", 11.6789, 92.7224, "ship"),
    TransitHub("S_TUT", "TUT-P", "Thoothukudi / Tuticorin Port", 8.7540, 78.1877, "ship"),
    TransitHub("S_IXE", "IXE-P", "New Mangaluru Port", 12.9279, 74.8124, "ship"),
    TransitHub("S_CCU", "CCU-P", "Kolkata / Haldia River Jetty", 22.0257, 88.0620, "ship"),
)


def dist_km(a_lat: float, a_lon: float, b_lat: float, b_lon: float) -> float:
    """Great-circle distance in kilometers."""
    r = 6371.0
    dlat = radians(b_lat - a_lat)
    dlon = radians(b_lon - a_lon)
    h = sin(dlat / 2) ** 2 + cos(radians(a_lat)) * cos(radians(b_lat)) * sin(dlon / 2) ** 2
    return round(2 * r * asin(min(1.0, sqrt(h))), 2)


def nearest_hub(
    lat: float,
    lon: float,
    hubs: tuple[TransitHub, ...],
    max_km: float,
) -> tuple[TransitHub, float] | None:
    """Find the closest hub within max_km radius, or None."""
    best: tuple[TransitHub, float] | None = None
    for hub in hubs:
        d = dist_km(lat, lon, hub.lat, hub.lon)
        if d <= max_km and (best is None or d < best[1]):
            best = (hub, d)
    return best


def top_hubs(
    lat: float,
    lon: float,
    hubs: tuple[TransitHub, ...],
    max_km: float,
    limit: int = 3,
) -> list[tuple[TransitHub, float]]:
    """Return nearest hubs within max_km sorted ascending by distance."""
    ranked = [(hub, d) for hub in hubs if (d := dist_km(lat, lon, hub.lat, hub.lon)) <= max_km]
    ranked.sort(key=lambda item: item[1])
    return ranked[:limit]


def best_enroute_hub(
    origin_lat: float,
    origin_lon: float,
    dest_lat: float,
    dest_lon: float,
    hubs: tuple[TransitHub, ...],
    max_km: float,
    side: Literal["origin", "dest"] = "origin",
    max_detour_ratio: float = 1.28,
) -> tuple[TransitHub, float] | None:
    """Pick closest forward hub (minimizing local feeder distance without backward detours)."""
    direct = max(1.0, dist_km(origin_lat, origin_lon, dest_lat, dest_lon))
    candidates: list[tuple[float, TransitHub, float]] = []
    fallback: tuple[TransitHub, float] | None = None
    for hub in hubs:
        d_o = dist_km(origin_lat, origin_lon, hub.lat, hub.lon)
        d_d = dist_km(hub.lat, hub.lon, dest_lat, dest_lon)
        local_d = d_o if side == "origin" else d_d
        remote_d = d_d if side == "origin" else d_o
        if local_d > max_km:
            continue
        if fallback is None or local_d < fallback[1]:
            fallback = (hub, local_d)
        # Forward check: hub may not increase remaining trunk beyond 1.12x (or total > 1.28x).
        forward_ok = local_d <= 35.0 or (
            remote_d <= direct * 1.12 and (d_o + d_d) <= direct * max_detour_ratio
        )
        if forward_ok:
            candidates.append((local_d + 0.15 * (d_o + d_d), hub, local_d))
    if candidates:
        candidates.sort(key=lambda item: item[0])
        return candidates[0][1], candidates[0][2]
    return fallback
