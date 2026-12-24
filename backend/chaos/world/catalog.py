"""Static descriptions of Novara used to create a new world. People and places are fictional."""

from typing import NamedTuple

REGIONS = [
    # key, region, city, description, population share, income index, rent index
    ("solhaven", "Solhaven Coast", "Port Solara", "The commercial capital: busy harbours, tourism and trade.", 0.28, 1.08, 1.30),
    ("kessler", "Kessler Valley", "Kessler", "A wealthy technology and university valley with demanding customers.", 0.18, 1.25, 1.45),
    ("ironvale", "Ironvale", "Brask", "The industrial heartland, home to foundries and logistics hubs.", 0.22, 0.95, 0.85),
    ("meridia", "Meridia Plains", "Althea", "Farmland and market towns where value for money matters.", 0.20, 0.84, 0.70),
    ("northreach", "Northreach", "Skarn", "A sparse northern region of energy producers and outdoor life.", 0.12, 0.96, 0.75),
]

RESOURCES = [
    # key, name, base price
    ("grain", "Grain & produce", "2.00"),
    ("textiles", "Textiles", "5.00"),
    ("timber", "Timber", "9.00"),
    ("chemicals", "Bio-chemicals", "4.00"),
    ("metals", "Refined metals", "18.00"),
    ("components", "Electronic components", "26.00"),
]

# Real companies are a backdrop. Their prices, capacity and behaviour here are made up and say nothing about them.
SUPPLIERS = [
    # name, resource, region, price factor, daily capacity, flexibility
    ("Cargill", "grain", "meridia", 1.00, 2400, 0.7),
    ("The Greenery", "grain", "solhaven", 1.08, 1600, 0.4),
    ("Lenzing", "textiles", "ironvale", 1.00, 900, 0.6),
    ("Vlisco", "textiles", "solhaven", 1.12, 600, 0.8),
    ("Stora Enso", "timber", "northreach", 1.00, 700, 0.6),
    ("UPM", "timber", "meridia", 1.07, 400, 0.5),
    ("Corbion", "chemicals", "kessler", 1.00, 800, 0.5),
    ("Tata Steel", "metals", "ironvale", 1.00, 320, 0.4),
    ("ArcelorMittal", "metals", "northreach", 1.06, 240, 0.7),
    ("NXP", "components", "kessler", 1.00, 420, 0.3),
    ("Infineon", "components", "solhaven", 1.09, 300, 0.6),
]

BRANDS = {
    # market: (name, price factor, popularity)
    "food": [("Lidl", 0.86, 1.0), ("Albert Heijn", 1.04, 1.2), ("Carrefour", 1.0, 0.8)],
    "fashion": [("H&M", 0.85, 1.2), ("Zara", 1.0, 1.0), ("Hugo Boss", 1.3, 0.4)],
    "electronics": [("Xiaomi", 0.82, 0.9), ("Samsung", 1.0, 1.2), ("Apple", 1.25, 1.0)],
    "mobility": [("Decathlon", 0.8, 1.0), ("Gazelle", 1.05, 1.0), ("Vespa", 1.25, 0.6)],
    "home": [("IKEA", 0.85, 1.6), ("JYSK", 0.95, 0.9), ("Vitra", 1.35, 0.3)],
    "wellness": [("Nivea", 0.85, 1.1), ("Holland & Barrett", 1.0, 0.8), ("Rituals", 1.15, 0.9)],
    "entertainment": [("Netflix", 0.85, 1.2), ("Nintendo", 1.15, 1.0), ("Efteling", 1.2, 0.5)],
    "software": [("Google", 0.9, 1.2), ("Microsoft", 1.05, 1.2), ("Adobe", 1.25, 0.6)],
    "education": [("Duolingo", 0.8, 1.2), ("Coursera", 1.0, 0.9), ("LOI", 1.15, 0.7)],
    "energy": [("Anker", 0.85, 1.0), ("Enphase", 1.05, 0.8), ("Tesla", 1.2, 0.9)],
}

MARKETS = [
    # key, name, description, budget weight, reference price, recipe, labour hours, elasticity, quality weight, perishable
    ("food", "Food & dining", "Everyday meals, groceries and drinks.", 0.19, "14.00", {"grain": 2}, 0.28, 2.6, 0.8, False),
    ("fashion", "Fashion", "Clothing, footwear and accessories.", 0.12, "58.00", {"textiles": 3}, 1.3, 1.9, 1.2, False),
    ("electronics", "Consumer electronics", "Devices for work, home and play.", 0.14, "340.00", {"components": 4}, 6.0, 2.0, 1.4, False),
    ("mobility", "Mobility", "Bikes, scooters and light vehicles.", 0.12, "780.00", {"metals": 10, "components": 4}, 14.0, 2.1, 1.2, False),
    ("home", "Home & furniture", "Furniture and goods for the home.", 0.11, "115.00", {"timber": 4}, 2.4, 2.1, 1.0, False),
    ("wellness", "Health & wellness", "Personal care, supplements and fitness.", 0.09, "32.00", {"chemicals": 2}, 0.7, 1.7, 1.3, False),
    ("entertainment", "Entertainment", "Games, shows and experiences.", 0.08, "18.00", {}, 0.6, 2.0, 1.3, True),
    ("software", "Digital services", "Apps and subscriptions that save time.", 0.06, "28.00", {}, 0.9, 1.6, 1.5, True),
    ("education", "Education", "Courses, coaching and training.", 0.05, "66.00", {}, 2.2, 1.5, 1.6, True),
    ("energy", "Clean energy", "Home batteries, solar kits and power packs.", 0.04, "96.00", {"metals": 1, "components": 1}, 1.6, 1.8, 1.0, False),
]

PROPERTY_KINDS = {
    # kind: (label, headcount capacity, base daily rent, number per 100 residents)
    "studio": ("Studio", 5, "28.00", 5),
    "workshop": ("Workshop", 14, "85.00", 3),
    "factory": ("Factory", 45, "240.00", 2),
    "outlet": ("Outlet", 0, "45.00", 5),
}

STREETS = ["Lantern", "Harbour", "Foundry", "Orchard", "Quarry", "Mill", "Beacon", "Cinder", "Willow", "Granite", "Juniper", "Anchor"]

SEGMENTS = [
    # name, share, income multiplier, price sensitivity, quality sensitivity
    ("student", 0.14, 0.62, 1.35, 0.8),
    ("value", 0.26, 0.80, 1.25, 0.8),
    ("family", 0.30, 1.00, 1.05, 1.0),
    ("professional", 0.20, 1.30, 0.85, 1.25),
    ("affluent", 0.10, 1.90, 0.60, 1.5),
]

FIRST_NAMES = """Ada Aron Bea Bram Cato Cleo Dara Dion Edda Emil Fenn Flora Gale Greta Hugo Ida Ines Ivo Jara Joel Kai
Karin Lars Lena Lior Luna Maeve Milo Nadia Nils Noor Odin Olga Otis Petra Pim Quinn Rhea Rolf Runa Saga Sami Sven
Tara Theo Tilda Umar Vera Viggo Wilma Yara Yusuf Zane Zelda""".split()
LAST_NAMES = """Aldane Barrow Brask Calder Corvin Dalgaard Dresner Elmhart Fairley Falk Garrick Hallow Hartwell Ingram
Jessen Kestrel Kovane Larkin Lindqvist Marlowe Merrin Nordahl Oakes Orlov Pell Quist Ravn Renshaw Selwyn Sorrel Strand
Tallis Thorne Ullman Varga Vesper Westray Wilder Yarrow Zeller""".split()


class CeoProfile(NamedTuple):
    name: str
    archetype: str
    personality: str
    background: str
    risk_tolerance: int
    innovation: int
    competitiveness: int
    financial_discipline: int
    negotiation_style: str
    ambition: str
    business_strategy: str


CEOS = [
    CeoProfile(
        "Marcus", "Aggressive growth strategist",
        "Impatient, energetic and convinced that market share today is profit tomorrow. Would rather ask forgiveness than wait.",
        "Built and sold a delivery network in Port Solara before turning thirty.",
        82, 55, 80, 35, "Fast and forceful: opens high, closes quickly, dislikes long contracts.",
        "Own the largest company in Novara by revenue.",
        "Grow quickly in large markets, spend on marketing, and use debt to get ahead of slower rivals.",
    ),
    CeoProfile(
        "Sophia", "Analytical long-term strategist",
        "Calm and methodical. Reads the numbers twice and changes one thing at a time.",
        "Former economist at the Kessler Institute who modelled consumer demand for a decade.",
        42, 60, 50, 78, "Evidence first: brings data, states a fair price and rarely moves far from it.",
        "Build a company that is still leading its market in a thousand days.",
        "Choose markets with healthy margins and weak competition, then compound quality and reputation.",
    ),
    CeoProfile(
        "Alex", "Innovative entrepreneur",
        "Curious and restless. Falls in love with ideas and wants the product to be the best argument.",
        "Ran a hardware lab in Kessler with eleven patents and two failed start-ups.",
        66, 92, 48, 45, "Collaborative: looks for deals where both sides build something new.",
        "Create a product category that did not exist before.",
        "Invest early in research and premium quality, and open new markets when existing ones feel crowded.",
    ),
    CeoProfile(
        "Victor", "Highly competitive businessman",
        "Proud, combative and allergic to second place. Tracks rivals by name.",
        "A former champion rower who took over a failing foundry in Brask and buried its competitors.",
        68, 45, 96, 50, "Hard: tests limits, remembers slights and makes low offers to weak opponents.",
        "Leave no serious rival standing in any market he enters.",
        "Go where the leaders are, undercut or outspend them, and buy competitors when they stumble.",
    ),
    CeoProfile(
        "Isabella", "Financially conservative founder",
        "Prudent, patient and precise. Sleeps well only with a full quarter of costs in the bank.",
        "Twenty years as finance director of a family retailer in Althea.",
        18, 35, 35, 96, "Polite and immovable: knows her walk-away number before the meeting starts.",
        "Never miss a payroll, never owe the bank, and pay a dividend every season.",
        "Stay debt-free, keep a large cash reserve and expand only from retained profit.",
    ),
    CeoProfile(
        "Daniel", "Opportunistic entrepreneur",
        "Quick, charming and flexible. Has no favourite industry, only favourite moments.",
        "Traded everything from timber to concert tickets along the Solhaven docks.",
        70, 50, 60, 48, "Improvises: spots what the other side needs today and prices it accordingly.",
        "Be first to every opportunity the rest of the country notices a week later.",
        "Follow demand spikes and shortages, move into hot markets quickly and leave cold ones without regret.",
    ),
    CeoProfile(
        "Elena", "Relationship-driven founder",
        "Warm, loyal and persuasive. Believes trust is the cheapest form of capital.",
        "Organised a cooperative of two hundred makers across Meridia.",
        44, 52, 32, 62, "Seeks long partnerships and gives a little more than she asks for.",
        "Build the most trusted brand in Novara and a network of allies around it.",
        "Win on customer satisfaction, treat staff well and grow through partnerships.",
    ),
    CeoProfile(
        "Oliver", "Price-focused competitor",
        "Frugal and blunt. Thinks most prices are an insult to the customer.",
        "Grew up behind the counter of a discount store in Skarn.",
        50, 30, 78, 70, "Grinds: every cent matters and every supplier hears about it.",
        "Make good products affordable for every household in Novara.",
        "Sell economy products at the lowest sustainable price and win on volume and procurement.",
    ),
    CeoProfile(
        "Victoria", "Visionary investor",
        "Composed and far-sighted. Prefers owning a piece of five good companies to running one perfect one.",
        "Managed a private fund that backed several of Port Solara's best-known brands.",
        62, 70, 55, 66, "Elegant: flatters the business, then asks for a share of it.",
        "Assemble the country's most valuable portfolio of companies.",
        "Build a profitable core business and use its cash to buy stakes in promising rivals.",
    ),
    CeoProfile(
        "Ethan", "Strategic negotiator",
        "Patient, observant and hard to read. Treats every price as an opening position.",
        "Spent fifteen years mediating contracts between Ironvale unions and employers.",
        48, 46, 58, 68, "Masterful: anchors carefully, trades concessions and always leaves with something.",
        "Control the best contracts in every supply chain that matters.",
        "Lower costs through supplier contracts and alliances, then turn the advantage into steady margins.",
    ),
    CeoProfile(
        "Charlotte", "Experimental risk-taker",
        "Bold, playful and unembarrassed by failure. Runs the company as a series of bets.",
        "A theatre producer whose shows either sold out or closed on opening night.",
        94, 84, 62, 22, "Unpredictable: surprising offers, big swings and quick decisions.",
        "Do something nobody in Novara will ever forget.",
        "Launch often, try unusual markets, double down on hits and kill misses fast.",
    ),
    CeoProfile(
        "Adrian", "Operational efficiency specialist",
        "Orderly, dry and relentless about waste. Sees a company as a machine to be tuned.",
        "Redesigned production lines across Ironvale and halved their downtime.",
        34, 48, 46, 86, "Structured: brings a specification, expects a specification back.",
        "Run the most productive company in the country, whatever it makes.",
        "Match production to demand, keep stock and headcount lean, and raise margins through efficiency.",
    ),
]
