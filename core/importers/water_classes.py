"""Water class of each Water Quality Portal sampling site (US-16; decision D73; docs/session-6-water-quality-plan.md
sections 1 and 6).

Built Nov 24, 2026: each surface station was matched to the nearest classified segment in NYSDEC's Water Quality
Classifications layer (ArcGIS Online, Division of Water; PARTITEM = Part and item), and every match was then checked
against the regulation's own table text (Parts 801.4 Olean Creek, 802.4 Allegheny River, 811.6 Chemung River,
821.6 Upper Genesee River). The regulation is the authority; the citation names its table item.

The WQP importer sets a class only on a site that has none, so a Steward's change (US-16) survives every re-run.
Not listed, on purpose:
  - 21NYDECA_WQX-48100 (04-SPMI-3.3, Spring Mills Creek): DEC's layer says item 821-481 without a class, and the
    published Part 821 table (Cornell LII copy) has no item 481. Unclassified until a Steward finds the citation
    (Kayden, Nov 24). Checked Nov 24: the creek is Ont. 117-201-11-2, trib. 2 of Wileyville Creek (Cryder Creek
    basin). Its tributaries are item 482 (C) and Wileyville Creek above its mouth is item 479 (C(TS)), so its own row
    would be item 481. DEC Region 9 fisheries reports (2020, 2024) call it a wild brook trout stream. The official
    NYCRR (govt.westlaw.com/nycrr, 6 NYCRR 821.6) or DEC Region 9 can settle it; do not borrow a neighbour's item.
  - NALMS-F947916, NALMS-F963105 (Cuba Lake, Rushford Lake): Secchi depth only, so no site is created.
Close call: 21NYDECA_WQX-24832 (04-UGNS-137.8) lies on item 5, C(T); item 6, A(T), starts 29 m away at the mouth of
Dyke Creek. Item 5 confirmed by Kayden, Nov 24.

Rebuild when DEC reclassifies a stream or a new station appears (the importer lists unclassified sites).
"""

# All fresh groundwater is class GA (6 NYCRR 701.15), so every WQP well gets it by rule.
GROUNDWATER = ('GA', '6 NYCRR 701.15')

# MonitoringLocationIdentifier -> (WaterClass code, citation)
SURFACE = {
    '21NYDECA_WQX-24230': ('C', '6 NYCRR 801.4 Table I, item 58'),  # 02-GRIF-1.4
    '21NYDECA_WQX-24239': ('C(T)', '6 NYCRR 802.4 Table I, item 12'),  # 02-HOYE_T9-0.3
    '21NYDECA_WQX-24255': ('C(T)', '6 NYCRR 802.4 Table I, item 20'),  # 02-LGEN-3.6
    '21NYDECA_WQX-24257': ('C(T)', '6 NYCRR 802.4 Table I, item 20'),  # 02-LGEN-6.2
    '21NYDECA_WQX-24258': ('C(T)', '6 NYCRR 802.4 Table I, item 21'),  # 02-LGEN-7.0
    '21NYDECA_WQX-24286': ('C', '6 NYCRR 801.4 Table I, item 54'),  # 02-RAWS-0.8
    '21NYDECA_WQX-24594': ('C', '6 NYCRR 821.6 Table I, item 412'),  # 04-ANGL-1.1
    '21NYDECA_WQX-24597': ('C', '6 NYCRR 821.6 Table I, item 412'),  # 04-ANGL-12.9
    '21NYDECA_WQX-24648': ('C', '6 NYCRR 821.6 Table I, item 387'),  # 04-CNEA-0.1
    '21NYDECA_WQX-24651': ('C', '6 NYCRR 821.6 Table I, item 388'),  # 04-CNEA-6.5
    '21NYDECA_WQX-24680': ('C', '6 NYCRR 821.6 Table I, item 465'),  # 04-FORD-0.2
    '21NYDECA_WQX-24726': ('C', '6 NYCRR 821.6 Table I, item 429'),  # 04-KNIT-0.3
    '21NYDECA_WQX-24783': ('C', '6 NYCRR 821.6 Table I, item 424'),  # 04-PLBO-3.3
    '21NYDECA_WQX-24794': ('C(T)', '6 NYCRR 821.6 Table I, item 296'),  # 04-RAGA_T40-0.2
    '21NYDECA_WQX-24799': ('C(TS)', '6 NYCRR 821.6 Table I, item 393'),  # 04-RSHC-2.5
    '21NYDECA_WQX-24807': ('C(T)', '6 NYCRR 821.6 Table I, item 292'),  # 04-SLAD-1.2
    '21NYDECA_WQX-24830': ('C(T)', '6 NYCRR 821.6 Table I, item 5'),  # 04-UGNS-132.0
    '21NYDECA_WQX-24832': ('C(T)', '6 NYCRR 821.6 Table I, item 5'),  # 04-UGNS-137.8
    '21NYDECA_WQX-24834': ('C(T)', '6 NYCRR 821.6 Table I, item 7'),  # 04-UGNS-146.5
    '21NYDECA_WQX-24841': ('C(TS)', '6 NYCRR 821.6 Table I, item 429.1'),  # 04-VANM-8.2
    '21NYDECA_WQX-24865': ('C', '6 NYCRR 821.6 Table I, item 411'),  # 04-WHIC-0.1
    '21NYDECA_WQX-24915': ('C', '6 NYCRR 811.6 Table I, item 102'),  # 05-CDEA-11.5
    '21NYDECA_WQX-24916': ('C', '6 NYCRR 811.6 Table I, item 100'),  # 05-CDEA-6.3
    '21NYDECA_WQX-25041': ('C', '6 NYCRR 811.6 Table I, item 137'),  # 05-STEO-55.4
    '21NYDECA_WQX-48086': ('C', '6 NYCRR 821.6 Table I, item 4'),  # 04-UGNS-115.7
    '21NYDECA_WQX-48099': ('C', '6 NYCRR 821.6 Table I, item 384'),  # 04-HOUG-1.3
    '21NYDECA_WQX-48101': ('C(T)', '6 NYCRR 821.6 Table I, item 205.2'),  # 04-RAGA-27.7
    'CENAB-1ALM3': ('C', '6 NYCRR 811.6 Table I, item 100'),
    'CENAB-ALM3': ('C', '6 NYCRR 811.6 Table I, item 100'),
    'CHESAPEAKEMONITORINGCOOP-CMC.CSI.Canacadea Creek at Alfred Station Fire': ('C', '6 NYCRR 811.6 Table I, item 102'),
    'CHESAPEAKEMONITORINGCOOP-CMC.CSI.Karr Valley Creek at Marvin Ln': ('C', '6 NYCRR 811.6 Table I, item 103'),
    'CHESAPEAKEMONITORINGCOOP-CMC.CSI.McHenry Valley Creek': ('C', '6 NYCRR 811.6 Table I, item 103'),
    'CHESAPEAKEMONITORINGCOOP-CMC.NYWS.CANCRE6.25': ('C', '6 NYCRR 811.6 Table I, item 100'),  # CANCRE 6.25
    'CHESAPEAKEMONITORINGCOOP-CMC.NYWS.CANRIV55.88': ('C', '6 NYCRR 811.6 Table I, item 72'),  # CANRIV 55.88
    'CHESAPEAKEMONITORINGCOOP-CMC.NYWS.KARVALCRE5.40': ('C', '6 NYCRR 811.6 Table I, item 103'),  # KARVALCRE 5.40
    'CHESAPEAKEMONITORINGCOOP-CMC.NYWS.KARVALCRE8.92': ('C', '6 NYCRR 811.6 Table I, item 103'),  # KARVALCRE 8.92
    'CHESAPEAKEMONITORINGCOOP-CMC.NYWS.UNTCANRIV0.15': ('C', '6 NYCRR 811.6 Table I, item 137'),  # UNTCANRIV 0.15
}


def water_class_for(station_id, site_type):
    """(class code, citation) for a WQP station, or None when its class is not known."""
    if site_type == 'groundwater_well':
        return GROUNDWATER
    return SURFACE.get(station_id)
