import os, httpx
from dotenv import load_dotenv

load_dotenv()
ac = os.environ.get("SS_ACCOUNT", "")
k = os.environ.get("SS_API_KEY", "")

print("acct len:", len(ac), "| digits only:", ac.isdigit())
print("key len:", len(k), "| has space/quote:", any(c in k for c in " \"'"))

u = "https://api.ssactivewear.com/v2/styles/?search=Gildan&mediatype=json"
print("no auth:", httpx.get(u).status_code)
print("with auth:", httpx.get(u, auth=(ac, k)).status_code)