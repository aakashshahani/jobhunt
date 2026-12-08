import collections
import csv
import re

rows = list(csv.DictReader(open("all_h1b_tech.csv", encoding="utf-8")))
# brand = first meaningful token(s); explicit merges for multi-entity companies
MERGE = {"amazon":"Amazon","aws":"Amazon","microsoft":"Microsoft","google":"Google","meta":"Meta",
 "tiktok":"TikTok/ByteDance","bytedance":"TikTok/ByteDance","jpmorgan":"JPMorgan Chase","apple":"Apple",
 "walmart":"Walmart","wal-mart":"Walmart","wal mart":"Walmart","ibm":"IBM","oracle":"Oracle","intel":"Intel",
 "deloitte":"Deloitte","ernst":"EY","pricewaterhousecoopers":"PwC","pwc":"PwC","kpmg":"KPMG","cognizant":"Cognizant",
 "infosys":"Infosys","tata consultancy":"TCS","capgemini":"Capgemini","hcl":"HCL","wipro":"Wipro","accenture":"Accenture",
 "ltimindtree":"LTIMindtree","tech mahindra":"Tech Mahindra","citibank":"Citi","citigroup":"Citi","bank of america":"Bank of America","bofa":"Bank of America","merrill":"Bank of America",
 "salesforce":"Salesforce","nvidia":"NVIDIA","cisco":"Cisco","qualcomm":"Qualcomm","goldman":"Goldman Sachs","morgan stanley":"Morgan Stanley",
 "capital one":"Capital One","uber":"Uber","paypal":"PayPal","optum":"UnitedHealth/Optum","unitedhealth":"UnitedHealth/Optum",
 "fidelity":"Fidelity","american express":"American Express","visa":"Visa","mastercard":"Mastercard","adobe":"Adobe",
 "linkedin":"LinkedIn (Microsoft)","intuit":"Intuit","servicenow":"ServiceNow","vmware":"VMware/Broadcom","broadcom":"VMware/Broadcom",
 "micron":"Micron","amd":"AMD","advanced micro":"AMD","samsung":"Samsung","snowflake":"Snowflake","databricks":"Databricks",
 "workday":"Workday","ebay":"eBay","dell":"Dell","hewlett":"HPE/HP","hp inc":"HPE/HP","wells fargo":"Wells Fargo",
 "atlassian":"Atlassian","stripe":"Stripe","airbnb":"Airbnb","doordash":"DoorDash","netflix":"Netflix","tesla":"Tesla",
 "comcast":"Comcast","at&t":"AT&T","verizon":"Verizon","t-mobile":"T-Mobile","charter":"Charter","mphasis":"Mphasis",
 "virtusa":"Virtusa","ust global":"UST","hexaware":"Hexaware","synechron":"Synechron","ey ":"EY","expedia":"Expedia",
 "lyft":"Lyft","pinterest":"Pinterest","snap":"Snap","block":"Block","square":"Block","roblox":"Roblox","coinbase":"Coinbase",
 "palo alto":"Palo Alto Networks","crowdstrike":"CrowdStrike","splunk":"Splunk","autodesk":"Autodesk","synopsys":"Synopsys",
 "cadence":"Cadence","applied materials":"Applied Materials","kla":"KLA","lam research":"Lam Research","western digital":"Western Digital",
 "texas instruments":"Texas Instruments","marvell":"Marvell","twitter":"X/Twitter","x corp":"X/Twitter","bloomberg":"Bloomberg",
 "two sigma":"Two Sigma","citadel":"Citadel","jane street":"Jane Street","de shaw":"D.E. Shaw","d e shaw":"D.E. Shaw",
 "general motors":"General Motors","ford":"Ford","cvs":"CVS","humana":"Humana","anthem":"Elevance","elevance":"Elevance",
 "cgi":"CGI","ntt data":"NTT Data","randstad":"Randstad","kforce":"Kforce","compunnel":"Compunnel","geico":"GEICO",
 "state farm":"State Farm","us bank":"U.S. Bank","u s bank":"U.S. Bank","schwab":"Charles Schwab","charles schwab":"Charles Schwab",
 "fis ":"FIS","fiserv":"Fiserv","disney":"Disney","nike":"Nike","target":"Target","home depot":"Home Depot","lowe":"Lowe's",
}
def brand(name):
    n = re.sub(r"[^a-z0-9&\- ]+"," ",name.lower()).strip()
    n = re.sub(r"\s+"," ",n)+" "
    for k,v in MERGE.items():
        if n.startswith(k) or n.startswith("the "+k):
            return v
    n2 = re.sub(r"[,.]", " ", name)
    n2 = re.sub(r"\b(llc|l l c|inc|incorporated|corp|corporation|co|company|lp|llp|pbc|ltd|limited|n a|na|us|u s|usa|america|americas|services|group|holdings|d/b/a.*)\b", " ", n2, flags=re.I)
    n2 = re.sub(r"\s+", " ", n2).strip(" ,.&-")
    return n2.title() if n2.isupper() or n2.islower() else n2
tot = collections.Counter(); alltot = collections.Counter(); ents = collections.defaultdict(list)
for r in rows:
    b = brand(r["employer"]); tot[b]+=int(r["tech_lcas_fy2025"]); alltot[b]+=int(r["all_lcas_fy2025"]); ents[b].append(r["employer"])
OUTSOURCE = {"Skilltune Technologies","Decision Six","Infocons","Infinite Computer Solutions","Innova Solutions",
 "Htc Global","Eficens Systems","V-Soft Consulting","Mastech Digital Technologies","Satin Solutions","Quadrant Technologies",
 "Brillio","Populus","System Soft Technologies","Pyramid Consulting","Msr Technology","Sage It","Genesis","Gp Technologies",
 "Swanktek","Digipulse Technologies","Photon Infotech","Natsoft","Denken Solutions","Orion Systems Integrators",
 "Vista Applied Solutions","Slk America","Antra","Hire It People","Artech","Pioneer Consulting","3I Infotech","Insight Global",
 "Globallogic","Persistent Systems","Coforge","Citiustech","Zensar Technologies","Atos Syntel","L&T Technology","Genpact",
 "Computer Sciences","Mphasis","Cognizant Technology Solutions","Cognizant","Infosys","TCS","Capgemini","HCL","Wipro","Accenture","LTIMindtree","Tech Mahindra",
 "Deloitte","EY","PwC","KPMG","Virtusa","UST","Hexaware","Synechron","CGI","NTT Data","Randstad","Kforce","Compunnel"}
with open("all_brands.csv","w",newline="",encoding="utf-8") as f:
    w=csv.writer(f); w.writerow(["rank","company","tech_h1b_lcas_fy2025","all_h1b_lcas_fy2025","type","legal_entities"])
    for i,(b,c) in enumerate([x for x in tot.most_common() if x[1] > 0],1):
        w.writerow([i,b,c,alltot[b],"outsourcing/staffing" if b in OUTSOURCE else "",
                    " | ".join(ents[b][:4])])
print(len(tot))
