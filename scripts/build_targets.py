#!/usr/bin/env python
"""Build config/target_companies.yaml from data/top300_h1b_tech_employers.csv.

The CSV ranks employers by FY2025 certified H-1B LCAs in computer/math SOC
codes (15-xxxx). Each target gets a career-site domain (for fantastic.jobs'
exact `domainFilter`) or, when unknown, a name (for `organizationSearch`), and
is marked `free:` when an existing free source already covers it.

Usage: .venv/Scripts/python.exe scripts/build_targets.py [--top 300]
"""
from __future__ import annotations

import argparse
import csv
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]

DOMAINS = {
    "Amazon": "amazon.com", "Microsoft": "microsoft.com", "Apple": "apple.com",
    "Google": "google.com", "Meta": "meta.com", "Walmart": "walmart.com",
    "JPMorgan Chase": "jpmorganchase.com", "Fidelity": "fidelity.com", "IBM": "ibm.com",
    "TikTok/ByteDance": "bytedance.com", "Salesforce": "salesforce.com", "Citi": "citi.com",
    "Oracle": "oracle.com", "Intel": "intel.com", "NVIDIA": "nvidia.com",
    "Capital One": "capitalone.com", "PayPal": "paypal.com", "Charter": "spectrum.com",
    "CVS": "cvshealth.com", "Caremark": "cvshealth.com", "Visa": "visa.com",
    "Morgan Stanley": "morganstanley.com", "U.S. Bank": "usbank.com", "Cisco": "cisco.com",
    "FIS": "fisglobal.com", "Mastercard": "mastercard.com", "Goldman Sachs": "goldmansachs.com",
    "Uber": "uber.com", "UnitedHealth/Optum": "unitedhealthgroup.com",
    "American Express": "americanexpress.com", "Bank of America": "bankofamerica.com",
    "Comcast": "comcast.com", "General Motors": "gm.com", "Barclays": "barclays.com",
    "AT&T": "att.com", "Charles Schwab": "schwab.com", "Government Employee Insurance (GEICO)": "geico.com",
    "Qualcomm": "qualcomm.com", "Adobe": "adobe.com", "Intuit": "intuit.com", "Ford": "ford.com",
    "T-Mobile": "t-mobile.com", "Elevance": "elevancehealth.com", "Tesla": "tesla.com",
    "Bloomberg": "bloomberg.com", "Medline Industries": "medline.com", "HPE/HP": "hpe.com",
    "Cigna-Evernorth": "thecignagroup.com", "Fiserv": "fiserv.com", "Federal Express": "fedex.com",
    "Wells Fargo": "wellsfargo.com", "DoorDash": "doordash.com", "Dell": "dell.com",
    "LinkedIn (Microsoft)": "linkedin.com", "Lowe's": "lowes.com", "Snowflake": "snowflake.com",
    "American Airlines": "aa.com", "eBay": "ebay.com", "Expedia": "expediagroup.com",
    "ZS Associates": "zs.com", "CitiusTech": "citiustech.com", "ServiceNow": "servicenow.com",
    "Atlassian": "atlassian.com", "Palo Alto Networks": "paloaltonetworks.com",
    "Navy Federal Credit Union": "navyfederal.org", "UBS Business Solutions": "ubs.com",
    "Home Depot": "homedepot.com", "Humana": "humana.com", "Aetna Resources": "cvshealth.com",
    "Verizon": "verizon.com", "Pinterest": "pinterest.com", "Netflix": "netflix.com",
    "Starbucks Coffee": "starbucks.com", "GlobalLogic": "globallogic.com",
    "State Street Bank and Trust": "statestreet.com", "Health Care Service": "hcsc.com",
    "Snap": "snap.com", "Truist Bank": "truist.com", "AMD": "amd.com", "Sap": "sap.com",
    "Docusign": "docusign.com", "Citadel": "citadel.com", "BlackRock Financial Management": "blackrock.com",
    "Toyota Motor Engineering & Manufacturing North (TEMA)": "toyota.com",
    "Robinhood Markets": "robinhood.com", "DFS Corporate": "discover.com", "ADP Technology": "adp.com",
    "Emc": "dell.com", "Nike": "nike.com", "Samsung": "samsung.com", "Workday": "workday.com",
    "Relx": "relx.com", "Target": "target.com", "Databricks": "databricks.com",
    "MPG Operations": "mcdonalds.com", "Yahoo": "yahooinc.com", "Block": "block.xyz",
    "DB Global Technology": "db.com", "DB Core": "db.com", "United Parcel Service General": "ups.com",
    "Social Finance": "sofi.com", "United Wholesale Mortgage": "uwm.com", "Deere": "deere.com",
    "Roblox": "roblox.com", "Cummins": "cummins.com", "Safeway": "albertsons.com",
    "Eli Lilly and": "lilly.com", "Caterpillar": "caterpillar.com", "Juniper Networks": "juniper.net",
    "Federal Home Loan Mortgage": "freddiemac.com", "Wolters Kluwer DXG": "wolterskluwer.com",
    "DISH Network": "echostar.com", "Dish Wireless": "echostar.com", "Best Buy": "bestbuy.com",
    "The Vanguard": "vanguard.com", "LexisNexis Risk Solutions FL": "lexisnexisrisk.com",
    "LexisNexis Risk Solutions": "lexisnexisrisk.com", "Lucid": "lucidmotors.com",
    "Environmental Systems Research Institute": "esri.com", "Cardinal Health": "cardinalhealth.com",
    "Rockwell Collins": "rtx.com", "The Prudential Insurance of": "prudential.com",
    "Stripe": "stripe.com", "Coupang Global": "coupang.com", "Anthropic": "anthropic.com",
    "Centene Management": "centene.com", "Intercontinental Exchange": "ice.com",
    "Ice Mortgage Technology": "ice.com", "LPL Financial": "lpl.com", "Mongodb": "mongodb.com",
    "University of Michigan": "umich.edu", "Fujitsu North": "fujitsu.com", "Costco Wholesale": "costco.com",
    "Airbnb": "airbnb.com", "Thermo Fisher Scientific": "thermofisher.com",
    "Raymond James & Associates": "raymondjames.com", "Educational Testing Service": "ets.org",
    "7-Eleven": "7-eleven.com", "Equifax": "equifax.com", "Siemens Industry Software": "siemens.com",
    "McKinsey & United States": "mckinsey.com", "CyberSource": "visa.com",
    "Concentrix CVG Customer Management": "concentrix.com", "Tiger Analytics": "tigeranalytics.com",
    "Twilio": "twilio.com", "Chewy": "chewy.com", "Citizens Financial": "citizensbank.com",
    "Qualtrics": "qualtrics.com", "Worldpay": "worldpay.com", "Sony Interactive Entertainment": "sony.com",
    "ExlService com": "exlservice.com", "Northwestern Mutual Life Insurance": "northwesternmutual.com",
    "Birlasoft": "birlasoft.com", "Birlasoft Solutions": "birlasoft.com", "Experis": "experis.com",
    "Total System": "globalpayments.com", "Farmers": "farmers.com", "Zillow": "zillow.com",
    "F5": "f5.com", "CrowdStrike": "crowdstrike.com", "Veeva Systems": "veeva.com",
    "Paycom Payroll": "paycom.com", "HubSpot": "hubspot.com", "HCA Management": "hcahealthcare.com",
    "Nagarro": "nagarro.com", "MetLife": "metlife.com", "Tredence": "tredence.com",
    "Nutanix": "nutanix.com", "The Northern Trust": "northerntrust.com", "Amgen": "amgen.com",
    "Epsilon Data Management": "epsilon.com", "Red Hat": "redhat.com", "The MathWorks": "mathworks.com",
    "Perficient": "perficient.com", "Nordstrom": "nordstrom.com", "Confluent": "confluent.io",
    "Waymo": "waymo.com", "Akamai Technologies": "akamai.com", "Inovalon": "inovalon.com",
    "Laboratory of": "labcorp.com", "Pure Storage": "purestorage.com", "The PNC Financial": "pnc.com",
    "The Depository Trust & Clearing": "dtcc.com", "LatentView Analytics": "latentview.com",
    "Nokia of": "nokia.com", "Sirius Xm Radio": "siriusxm.com", "Athenahealth": "athenahealth.com",
    "Tavant Technologies": "tavant.com", "Motorola Solutions": "motorolasolutions.com",
    "Saama Technologies": "saama.com", "Ameriprise Financial": "ameriprise.com", "Abbvie": "abbvie.com",
    "Iqvia": "iqvia.com", "Staples": "staples.com", "Two Sigma": "twosigma.com",
    "Boston Consulting": "bcg.com", "J B Hunt Transport": "jbhunt.com", "Moody's Analytics": "moodys.com",
    "Box": "box.com", "Fortinet": "fortinet.com", "Genuine Parts": "genpt.com", "KLA": "kla.com",
    "Synchrony Bank": "synchrony.com", "Zscaler": "zscaler.com",
    "New York Life Insurance": "newyorklife.com", "Reddit": "reddit.com",
    "United Automobile Association": "usaa.com", "Mckinsey & United States": "mckinsey.com",
    "Cotiviti": "cotiviti.com", "Autodesk": "autodesk.com", "Coinbase": "coinbase.com",
    "Arista Networks": "arista.com", "NetApp": "netapp.com", "Indeed": "indeed.com",
    "Wayfair": "wayfair.com", "Discover Products": "discover.com", "VMware/Broadcom": "broadcom.com",
    "Rivian and VW Technology": "rivian.com", "Rivian Automotive": "rivian.com",
    "ICE Mortgage Technology": "ice.com", "Medtronic": "medtronic.com", "AbbVie": "abbvie.com",
    "Delta Air Lines": "delta.com", "Zoox": "zoox.com", "Zoom Communications": "zoom.com",
    "McKesson": "mckesson.com", "Insurance Office": "verisk.com", "Bristol-Myers Squibb": "bms.com",
    "Lyft": "lyft.com", "GoDaddy com": "godaddy.com", "eClinicalWorks": "eclinicalworks.com",
    "TransUnion": "transunion.com", "Government Employees Insurance (GEICO)": "geico.com",
    "Hughes Network Systems": "hughes.com", "The Bank of New York Mellon": "bny.com",
    "Southwest Airlines": "southwest.com", "Datadog": "datadoghq.com", "Audible": "audible.com",
    "BILL Operations": "bill.com", "SAP Labs": "sap.com", "Micron": "micron.com",
    "The Leland Stanford Jr University": "stanford.edu", "Johns Hopkins University": "jhu.edu",
    "Asml": "asml.com", "Trustees Of The University Of Pennsylvania": "upenn.edu",
    "Applied Materials": "appliedmaterials.com", "St Jude Children'S Research Hospital": "stjude.org",
    "The University of Alabama at Birmingham": "uab.edu", "Fca": "stellantis.com",
    "Analog Devices": "analog.com", "Cadence": "cadence.com", "Arm": "arm.com",
    "The University of Chicago": "uchicago.edu", "Gilead Sciences": "gilead.com",
    "General Hospital": "massgeneralbrigham.org", "Ut-Battelle (Oak Ridge National Laboratory)": "ornl.gov",
    "University of California Los Angeles": "ucla.edu", "The University of Southern California": "usc.edu",
    "Marvell": "marvell.com", "Lam Research": "lamresearch.com",
    "Virginia Polytechnic Institute & State University": "vt.edu", "Western Digital": "westerndigital.com",
    "FedEx Dataworks": "fedex.com", "Xilinx": "amd.com", "Sandisk Technologies": "sandisk.com",
    "Nxp": "nxp.com", "Henry Ford Health System": "henryford.com",
    "Honeywell International": "honeywell.com", "Vertex Pharmaceuticals": "vrtx.com",
    "Synopsys": "synopsys.com", "The Children's Hospital of Philadelphia": "chop.edu",
    # large IT-services firms (flagged staffing) with well-known domains
    "Cognizant": "cognizant.com", "Infosys": "infosys.com", "TCS": "tcs.com", "Deloitte": "deloitte.com",
    "EY": "ey.com", "HCL": "hcltech.com", "Capgemini": "capgemini.com", "Accenture": "accenture.com",
    "Wipro": "wipro.com", "LTIMindtree": "ltimindtree.com", "Mphasis": "mphasis.com",
    "Tech Mahindra": "techmahindra.com", "CGI": "cgi.com", "Virtusa": "virtusa.com", "UST": "ust.com",
    "Hexaware": "hexaware.com", "Synechron": "synechron.com", "PwC": "pwc.com", "KPMG": "kpmg.com",
    "NTT Data": "nttdata.com", "Genpact": "genpact.com", "Persistent Systems": "persistent.com",
    "Coforge": "coforge.com", "Zensar Technologies": "zensar.com", "Collabera": "collabera.com",
    "Ascendion (Formerly known as Collabera )": "ascendion.com",
    "EPAM Systems": "epam.com", "Slalom": "slalom.com", "Latentview Analytics": "latentview.com",
}

# Established consulting / IT-services employers: real new-grad & analyst programs,
# reliable sponsors -> included by default (staffing: large). Everything else
# flagged staffing is a small staffing shop / body shop (staffing: small), skipped
# by default (bench time, "marketing" fees, fake-posting risk for F-1 students).
LARGE_SERVICES = {
    "Cognizant", "Infosys", "TCS", "Deloitte", "EY", "HCL", "Capgemini", "Accenture", "Wipro",
    "LTIMindtree", "Mphasis", "Tech Mahindra", "CGI", "Virtusa", "UST", "Hexaware", "Synechron",
    "PwC", "KPMG", "NTT Data", "Genpact", "Persistent Systems", "Coforge", "Zensar Technologies",
    "EPAM Systems", "Slalom", "GlobalLogic", "Nagarro", "Perficient", "CitiusTech", "Tiger Analytics",
    "LatentView Analytics", "Latentview Analytics", "Tredence", "Birlasoft", "Birlasoft Solutions",
    "Concentrix CVG Customer Management", "ExlService com", "Saama Technologies", "Tavant Technologies",
}

# extra domains for brands whose jobs may be tagged with another domain
ALIASES = {
    "TikTok/ByteDance": ["tiktok.com"], "Meta": ["facebook.com", "metacareers.com"],
    "JPMorgan Chase": ["jpmorgan.com", "chase.com"], "Citi": ["citigroup.com"],
    "UnitedHealth/Optum": ["optum.com", "uhg.com"], "HPE/HP": ["hp.com"],
    "Block": ["squareup.com", "block.com"], "Charter": ["charter.com"],
    "Cigna-Evernorth": ["cigna.com", "evernorth.com"], "Sony Interactive Entertainment": ["sonyinteractive.com", "playstation.com"],
    "Yahoo": ["yahoo.com"], "Google": ["alphabet.com"], "Microsoft": ["careers.microsoft.com"],
    "Apple": ["jobs.apple.com"], "Goldman Sachs": ["gs.com"], "Elevance": ["anthem.com"],
    "Rockwell Collins": ["collinsaerospace.com"], "Siemens Industry Software": ["sw.siemens.com"],
    "Total System": ["tsys.com"], "DISH Network": ["dish.com"], "Dish Wireless": ["dish.com"],
    "Health Care Service": ["bcbsil.com"], "Toyota Motor Engineering & Manufacturing North (TEMA)": ["toyota.jobs"],
    "Wolters Kluwer DXG": ["wk.com"], "Relx": ["elsevier.com", "lexisnexis.com"],
}

# small IT staffing / consulting firms (body shops) not caught by the ranking's flag
STAFFING_EXTRA = {
    "Sapphire Software Solutions", "Slk", "Beacon Hill Solutions", "Hire IT people", "3i INFOTECH",
    "Mindlance", "Sophlogic Global", "SRS Consulting", "Squad Software", "Avco Consulting",
    "ERP Analysts", "Iris Software", "Elite IT Technologies", "Miracle Software Systems", "Technumen",
    "Stier Solutions", "Intraedge", "Greycell Labs", "Strategic Resources International",
    "Everest Consulting", "Epitec", "Cognier", "Relanto", "Ipolarity", "Collaborate Solutions",
    "Ust Healthproof", "RJT Compuquest dba Apolis", "Marlabs", "Egen Solutions", "Datanormus",
    "Millennium Software", "Northstar", "Ardor It Solutions", "Experis", "Nagarro", "Perficient",
    "Tredence", "Tiger Analytics", "LatentView Analytics", "Saama Technologies", "Tavant Technologies",
    "Birlasoft", "Birlasoft Solutions", "GlobalLogic", "CitiusTech", "Concentrix CVG Customer Management",
    "ExlService com", "People Tech", "Slalom", "Forthright Soft", "Murthy Law Firm",
    "Strategic Systems", "Visionet Systems", "BeaconFire Staffing Solutions", "Cigniti Technologies",
    "Infogain", "EPAM Systems", "Latentview Analytics", "Infostretch", "Ancile", "Astir It Solutions",
    "Incedo", "Amalgam Technologies", "Axtria", "Diaspark",
}

# brand -> free source that already covers it (skip in the paid source)
FREE = {"Amazon": "amazon-api", "Stripe": "greenhouse", "Databricks": "greenhouse",
        "Anthropic": "greenhouse", "Airbnb": "greenhouse", "Robinhood Markets": "greenhouse",
        "Pinterest": "greenhouse", "Roblox": "greenhouse", "Mongodb": "greenhouse",
        "Social Finance": "greenhouse", "Coupang Global": "greenhouse", "Reddit": "greenhouse",
        "Snowflake": "ashby", "Coinbase": "greenhouse", "Datadog": "greenhouse"}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--top", type=int, default=1000)
    args = ap.parse_args()
    rows = list(csv.DictReader(open(ROOT / "data" / "top_h1b_targets.csv", encoding="utf-8")))
    out = []
    for r in rows[: args.top]:
        name = r["company"]
        t = {"rank": int(r["rank"]), "name": name, "h1b_tech_lcas": int(r["tech_h1b_lcas_fy2025"])}
        if name in DOMAINS:
            t["domain"] = DOMAINS[name]
        if name in ALIASES:
            t["alt_domains"] = ALIASES[name]
        if name in LARGE_SERVICES:
            t["staffing"] = "large"
        elif r.get("type") or name in STAFFING_EXTRA:
            t["staffing"] = "small"
        if name in FREE:
            t["free"] = FREE[name]
        out.append(t)
    header = ("# Top H-1B tech sponsors (FY2025 DOL LCA, SOC 15-xxxx), generated by\n"
              "# scripts/build_targets.py. `domain` -> fantastic.jobs domainFilter; no domain\n"
              "# -> organizationSearch by name. `free:` = already covered by a free source.\n"
              "# `staffing: large` = established consulting/IT services (included by default);\n"
              "# `staffing: small` = small staffing shop (skipped unless include_staffing: all).\n")
    p = ROOT / "config" / "target_companies.yaml"
    p.write_text(header + yaml.safe_dump({"targets": out}, sort_keys=False, allow_unicode=True),
                 encoding="utf-8")
    n_dom = sum(1 for t in out if "domain" in t)
    print(f"wrote {len(out)} targets -> {p} | {n_dom} with domain, "
          f"{len(out) - n_dom} name-only, {sum(1 for t in out if 'free' in t)} free-covered, "
          f"{sum(1 for t in out if t.get('staffing') == 'large')} large services, "
          f"{sum(1 for t in out if t.get('staffing') == 'small')} small staffing")


if __name__ == "__main__":
    main()
