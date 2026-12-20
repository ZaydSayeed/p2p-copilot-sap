"""Reference data for the synthetic generator: fictional suppliers and an industrial
parts catalog. All names are invented for this project."""

SUPPLIER_PREFIXES = [
    "Brightwater",
    "Copperline",
    "Delmont",
    "Eastfield",
    "Foxbrook",
    "Graywood",
    "Harborview",
    "Ironvale",
    "Juniper",
    "Kestrel",
    "Lakemont",
    "Millbrook",
    "Northgate",
    "Oakhurst",
    "Pinecrest",
    "Quarryside",
    "Redstone",
    "Silverton",
    "Timberline",
    "Westbury",
]
SUPPLIER_SUFFIXES = [
    "Fasteners",
    "Industrial Supply",
    "Metals",
    "Bearings",
    "Hydraulics",
    "Electrical",
    "Plastics",
    "Tooling",
    "Packaging",
    "Components",
]
SUPPLIER_LEGAL = ["Inc.", "LLC", "Co.", "Corp."]

# (description, base unit, (min unit price, max unit price))
MATERIALS = [
    ("Hex bolt M10x50 zinc", "EA", (0.18, 0.45)),
    ("Hex nut M10 zinc", "EA", (0.05, 0.15)),
    ("Flat washer M10", "EA", (0.03, 0.09)),
    ("Socket cap screw M8x30", "EA", (0.22, 0.60)),
    ("Deep groove ball bearing 6205", "EA", (3.50, 9.00)),
    ("Tapered roller bearing 30206", "EA", (8.00, 19.00)),
    ("Hydraulic hose 1/2in", "M", (6.00, 14.00)),
    ("Hydraulic fitting JIC 1/2in", "EA", (2.50, 7.50)),
    ("Hydraulic cylinder 2in bore", "EA", (140.00, 320.00)),
    ("Steel sheet 4x8 16ga", "EA", (55.00, 110.00)),
    ("Aluminum bar 6061 1in", "M", (9.00, 18.00)),
    ("Stainless round bar 304 1/2in", "M", (12.00, 26.00)),
    ("Copper wire 12AWG", "M", (0.90, 2.10)),
    ("Control cable 4-core", "M", (2.20, 5.40)),
    ("Proximity sensor M18", "EA", (28.00, 65.00)),
    ("Contactor 24V 25A", "EA", (35.00, 80.00)),
    ("PLC I/O module 16ch", "EA", (210.00, 480.00)),
    ("Servo motor 400W", "EA", (380.00, 820.00)),
    ("V-belt A42", "EA", (6.00, 15.00)),
    ("Roller chain #40", "M", (7.50, 16.00)),
    ("O-ring kit nitrile", "BOX", (18.00, 42.00)),
    ("Shaft seal 35x52x7", "EA", (1.80, 4.90)),
    ("Lubricant grease EP2 18kg", "EA", (65.00, 140.00)),
    ("Cutting fluid concentrate 20L", "EA", (75.00, 160.00)),
    ("Carbide end mill 10mm", "EA", (22.00, 55.00)),
    ("Drill bit HSS 8mm", "EA", (2.40, 6.80)),
    ("Grinding wheel 7in", "EA", (8.00, 19.00)),
    ("Welding wire ER70S-6 15kg", "EA", (38.00, 85.00)),
    ("Shielding gas cylinder Ar/CO2", "EA", (55.00, 120.00)),
    ("Safety gloves cut-resistant", "BOX", (24.00, 58.00)),
    ("Corrugated carton 24x18x12", "EA", (0.95, 2.40)),
    ("Stretch wrap film 18in", "EA", (14.00, 32.00)),
    ("Wood pallet 48x40", "EA", (9.00, 21.00)),
    ("Polypropylene pellets", "KG", (1.10, 2.60)),
    ("ABS pellets", "KG", (1.80, 3.90)),
    ("Epoxy adhesive 50ml", "EA", (6.50, 14.00)),
    ("Powder coat paint RAL 9005", "KG", (7.00, 15.00)),
    ("Spring steel compression spring", "EA", (0.35, 1.20)),
    ("Linear guide rail 1m", "EA", (85.00, 190.00)),
    ("Pneumatic valve 5/2 1/4in", "EA", (42.00, 95.00)),
]

# Alternate units used to plant unit-of-measure mismatches.
ALTERNATE_UNIT = {"EA": "BOX", "BOX": "EA", "M": "FT", "KG": "LB"}

PLANTS = ["1010", "1020", "1030", "1040"]
COMPANY_CODE = "1000"
CURRENCY = "USD"
COUNTRIES = ["US", "US", "US", "CA", "MX", "DE"]
PAYMENT_TERMS = ["NT30", "NT45", "NT60", "2/10 NT30"]
