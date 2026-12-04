# Maps operating MIC codes (from exchanges_v2) to FactSet exchange codes.
# FactSet codes sourced from FactSet Exchange DataFeed Data Model v2.0K, Section 5.6.
# For X-prefixed MICs the FactSet code is typically the MIC with the leading X stripped;
# exceptions and non-X-prefixed MICs are listed explicitly.
MIC_TO_FACTSET = {
    # United States
    'XNYS': 'NYS',   # New York Stock Exchange
    'XNAS': 'NAS',   # Nasdaq
    'XASE': 'ASE',   # NYSE American (AMEX)
    'OTCM': 'OTC',   # OTC Markets
    # Canada
    'XTSE': 'TSE',   # Toronto Stock Exchange
    'XTSX': 'TSX',   # TSX Venture Exchange
    'XCNQ': 'CNQ',   # Canadian Securities Exchange
    'NEXX': 'PLU',   # NEX Exchange (formerly PLUS Markets)
    # United Kingdom
    'XLON': 'LON',   # London Stock Exchange
    'TGAT': 'TGAT',  # Tradegate (DE-registered but GB MIC)
    # Germany
    'XETR': 'ETR',   # XETRA
    'XFRA': 'FRA',   # Frankfurt Stock Exchange (floor)
    'XMUN': 'MUN',   # Munich Stock Exchange
    'XDUS': 'DUS',   # Dusseldorf Stock Exchange
    'XHAM': 'HAM',   # Hamburg Stock Exchange
    'XSTU': 'STU',   # Stuttgart Stock Exchange
    'XHAN': 'HAN',   # Hannover Stock Exchange
    # Switzerland
    'XSWX': 'SWX',   # SIX Swiss Exchange
    'XBRN': 'BRN',   # Berne Xchange
    # Euronext
    'XBRU': 'BRU',   # Euronext Brussels
    'XPAR': 'PAR',   # Euronext Paris
    'XAMS': 'AMS',   # Euronext Amsterdam
    'XLIS': 'LIS',   # Euronext Lisbon
    'XDUB': 'DUB',   # Euronext Dublin
    # Other Western Europe
    'XMIL': 'MIL',   # Borsa Italiana (Milan)
    'XLUX': 'LUX',   # Luxembourg Stock Exchange
    'XWBO': 'WBO',   # Vienna Stock Exchange
    'BMEX': 'MCE',   # Bolsas y Mercados Españoles (Madrid)
    'XCYS': 'CYS',   # Cyprus Stock Exchange
    # Nordics
    'XHEL': 'HEL',   # Helsinki Stock Exchange
    'XSTO': 'OME',   # Nasdaq OMX Stockholm (MIC strip gives STO, FactSet uses OME)
    'XOSL': 'OSL',   # Oslo Exchange
    'XCSE': 'CSE',   # Copenhagen Stock Exchange
    'XICE': 'ICE',   # Nasdaq OMX Iceland
    'XNGM': 'NGM',   # Nordic Growth Market (Spotlight)
    'XSAT': 'SAT',   # Nordic ATS
    # Baltic
    'XTAL': 'TAL',   # Nasdaq OMX Tallinn
    'XRIS': 'RIS',   # Nasdaq OMX Riga
    'XLIT': 'LIT',   # Nasdaq OMX Vilnius
    # Eastern Europe
    'XWAR': 'WAR',   # Warsaw Stock Exchange
    'XBUD': 'BUD',   # Budapest Stock Exchange
    'XPRA': 'PRA',   # Prague Stock Exchange
    'XBSE': 'BSE',   # Bucharest Stock Exchange
    'XZAG': 'ZAG',   # Zagreb Stock Exchange
    'XLJU': 'LJU',   # Ljubljana Stock Exchange
    'XBEL': 'BEL',   # Belgrade Stock Exchange
    'XBRA': 'BRA',   # Bratislava Stock Exchange
    'XBUL': 'BUL',   # Bulgaria Stock Exchange
    'XBLB': 'BLB',   # Banja Luka Stock Exchange (Bosnia)
    'XSSE': 'SSE',   # Sarajevo Stock Exchange (Bosnia)
    'XMNX': 'MNX',   # Montenegro Stock Exchange
    'XMAE': 'MAE',   # Macedonian Stock Exchange
    # Greece
    'ASEX': 'ATH',   # Athens Stock Exchange
    # Russia / CIS
    'MISX': 'MIC',   # Moscow Exchange (equities)
    'RUSX': 'RUS',   # Moscow Exchange (RTS market)
    'PFTS': 'PFTS',  # PFTS Ukraine Stock Exchange
    'XKAZ': 'KAZ',   # Kazakhstan Stock Exchange
    # Middle East
    'XTAE': 'TAE',   # Tel Aviv Stock Exchange
    'XADS': 'ADS',   # Abu Dhabi Securities Exchange
    'XDFM': 'DFM',   # Dubai Financial Market
    'DIFX': 'DIFX',  # Nasdaq Dubai
    'XAMM': 'AMM',   # Amman Stock Exchange
    'XBAH': 'BAH',   # Bahrain Bourse
    'XMUS': 'MUS',   # Muscat Securities Market
    'DSMD': 'DSMD',  # Qatar Exchange
    'XCAS': 'CAS',   # Casablanca Stock Exchange
    'XSAU': 'SAU',   # Saudi Arabia Stock Exchange (Tadawul)
    'XKUW': 'KUW',   # Kuwait Stock Exchange
    'XBEY': 'BEY',   # Beirut Stock Exchange
    # Africa
    'XJSE': 'JSE',   # Johannesburg Stock Exchange
    'XNAI': 'NAI',   # Nairobi Stock Exchange
    'XNSA': 'NSA',   # Nigerian Stock Exchange
    'XCAI': 'CAI',   # Egyptian Exchange
    'XGHA': 'GHA',   # Ghana Stock Exchange
    'XBRV': 'BRV',   # Bourse Régionale des Valeurs Mobilières (W. Africa)
    'XMSW': 'MSW',   # Malawi Stock Exchange
    'XZIM': 'ZIM',   # Zimbabwe Stock Exchange
    # Asia-Pacific
    'XHKG': 'HKG',   # Hong Kong Stock Exchange
    'XSHG': 'SHG',   # Shanghai Stock Exchange
    'XSHE': 'SHE',   # Shenzhen Stock Exchange
    'XJPX': 'TKS',   # Japan Exchange Group / Tokyo (XJPX strips to JPX, FactSet uses TKS)
    'XTKO': 'TKS',   # Tokyo Stock Exchange legacy MIC
    'XNGO': 'NGO',   # Nagoya Stock Exchange
    'XFKA': 'FKA',   # Fukuoka Stock Exchange
    'XSAP': 'SAP',   # Sapporo Stock Exchange
    'XKRX': 'KRX',   # Korea Exchange
    'XTAI': 'TAI',   # Taiwan Stock Exchange
    'ROCO': 'ROCO',  # Taipei Exchange (OTC)
    'XSES': 'SES',   # Singapore Exchange
    'XKLS': 'KLS',   # Bursa Malaysia
    'XIDX': 'JKT',   # Indonesia Stock Exchange (XIDX strips to IDX, FactSet uses JKT)
    'XPHS': 'PHS',   # Philippines Stock Exchange
    'XBKK': 'BKK',   # Stock Exchange of Thailand
    'XBOM': 'BOM',   # BSE India
    'XNSE': 'NSE',   # National Stock Exchange of India
    'XASX': 'ASX',   # Australian Securities Exchange
    'XNZE': 'NZE',   # New Zealand Stock Exchange
    'XKAR': 'KAR',   # Karachi Stock Exchange
    'XCOL': 'COL',   # Colombo Stock Exchange (Sri Lanka)
    'XDHA': 'DHA',   # Dhaka Stock Exchange (Bangladesh)
    'XCSX': 'CSX',   # Cambodia Securities Exchange
    'HSTC': 'HSTC',  # Ho Chi Minh Stock Exchange (Vietnam)
    'XSTC': 'STC',   # Hanoi Stock Exchange (Vietnam)
    'XULA': 'ULA',   # Mongolian Stock Exchange
    # Latin America
    'XBUE': 'BUE',   # Buenos Aires Stock Exchange
    'BVMF': 'BSP',   # B3 / Sao Paulo Stock Exchange
    'XSGO': 'SGO',   # Santiago Stock Exchange
    'XBOG': 'BOG',   # Colombia Stock Exchange
    'XLIM': 'LIM',   # Lima Stock Exchange
    'XMEX': 'MEX',   # Mexican Stock Exchange
    'XBNV': 'BNV',   # Costa Rica Stock Exchange
    'XGUA': 'GUA',   # Guatemala Stock Exchange
    'XJAM': 'JAM',   # Jamaica Stock Exchange
    'XTRN': 'TRN',   # Trinidad & Tobago Stock Exchange
    'XBDA': 'BDA',   # Bermuda Stock Exchange
    # Other
    'XMAU': 'MAU',   # Stock Exchange of Mauritius
    'XMAL': 'MAL',   # Malta Stock Exchange
    'XTUN': 'TUN',   # Tunis Stock Exchange
}

OPENFIGI_TO_FACTSET = {
    'IM': 'MIL',  # Borsa Italiana (Milan)
    'LN': 'LON',  # London Stock Exchange
    'SE': 'EBS',  # SIX Swiss Exchange
    'SS': 'STO',  # Stockholm (Nasdaq Nordic)
    'NO': 'OSL',  # Oslo Stock Exchange
    'JT': 'TKS',  # Tokyo Stock Exchange
    'GY': 'GER',  # Xetra (Germany)
    'UN': 'NYS',  # New York Stock Exchange
    'UW': 'NAS',  # Nasdaq Global Select Market
    'KA': 'NGM',  # Spotlight Stock Market (Sweden)
    'BB': 'BRU',  # Euronext Brussels
    'UR': 'NAS',  # Nasdaq Capital Market
    'UQ': 'NAS',  # Nasdaq Global Market
    'DC': 'CSE',  # Copenhagen Stock Exchange
    'FP': 'PAR',  # Euronext Paris
    'AT': 'ASX',  # Australian Securities Exchange
    'CT': 'TSX',  # Toronto Stock Exchange
    'FH': 'HEL',  # Helsinki Stock Exchange
}
