#!/usr/bin/env python3
"""Night Shift Ugly Sweater Stylist — a personal agent for Fly.io Hack-mas.

Runs on a Fly Sprite. The wardrobe lives on the Sprite's persistent disk.
It uses Sprites connectors, so no credential ever lives on the Sprite:
- Fly private network connector (provider "fly"): discovered via
  `sprite-env connectors find fly`; the Sprite can reach the org's Fly
  private names directly, with no VPN or token on disk.
- GitHub connector (provider "github"): tonight's look can be filed as a
  GitHub issue through the connector gateway (gateway_base_url +
  /repos/<owner>/<repo>/issues, no Authorization header — the gateway
  injects the credential).
Styling advice is a deterministic local stylist, so the demo never goes blank.
"""
import json, os, random, subprocess, urllib.request, urllib.error
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DATA = Path(os.environ.get("WARDROBE_PATH", ROOT / "wardrobe.json"))
PORT = int(os.environ.get("PORT", "8080"))
GH_REPO = os.environ.get("GH_REPO", "whfmaple/ugly-sweater-stylist")

SEED = [
    {"name": "Reindeer With One Antler", "kind": "sweater", "colors": ["red", "brown"], "tacky": 9, "warmth": 8, "note": "The other antler is a candy cane. Nobody knows why."},
    {"name": "Tinsel Turtleneck", "kind": "sweater", "colors": ["silver", "green"], "tacky": 10, "warmth": 4, "note": "Sheds glitter on every chair it has ever met."},
    {"name": "Grandma's Revenge Cardigan", "kind": "cardigan", "colors": ["mustard", "purple"], "tacky": 8, "warmth": 9, "note": "Knitted during a grudge. Pockets hold Werther's."},
    {"name": "Blinking Snowman Vest", "kind": "vest", "colors": ["navy", "white"], "tacky": 9, "warmth": 5, "note": "Battery pack hums in B-flat."},
    {"name": "Plaid-On-Plaid Scarf", "kind": "scarf", "colors": ["plaid", "plaid"], "tacky": 7, "warmth": 7, "note": "Two plaids enter. Neither leaves."},
    {"name": "Elf Shoes With Bells", "kind": "shoes", "colors": ["green", "gold"], "tacky": 8, "warmth": 3, "note": "You can hear the night shift coming."},
]

def load():
    if DATA.exists():
        try:
            d = json.loads(DATA.read_text())
            if isinstance(d, dict) and "garments" in d:
                return d
        except Exception:
            pass
    return {"garments": list(SEED), "looks": [], "shift_log": []}

def save(state):
    DATA.write_text(json.dumps(state, indent=2, ensure_ascii=False))

STATE = load()

# ---------- connector discovery ----------
_cache = {}

def discover(provider):
    """sprite-env connectors find <provider> -> connector dict or None. Keyless."""
    if provider in _cache:
        return _cache[provider]
    info = None
    try:
        out = subprocess.run(["sprite-env", "connectors", "find", provider],
                             capture_output=True, text=True, timeout=8)
        if out.returncode == 0 and out.stdout.strip():
            data = json.loads(out.stdout)
            if data.get("match") == "connected" and isinstance(data.get("connector"), dict):
                info = data["connector"]
    except Exception:
        pass
    _cache[provider] = info
    return info

def connector_summary():
    out = []
    for provider in ("fly", "github", "tavily", "cohere"):
        c = discover(provider)
        if c:
            out.append({"provider": provider, "match": "connected",
                        "display_name": c.get("display_name"),
                        "gateway": bool(c.get("gateway_base_url"))})
    return out

def file_look_on_github(entry):
    """File tonight's look as a GitHub issue via the Sprites GitHub connector."""
    c = discover("github")
    if not c or not c.get("gateway_base_url"):
        return None, "github connector not connected/granted to this Sprite"
    body = json.dumps({
        "title": f"Night shift look: {', '.join(entry['look'])}",
        "body": (f"**Occasion:** {entry['occasion']} ({entry['temp_c']}°C)\n\n"
                 f"**Look:** {', '.join(entry['look'])}\n\n{entry['advice']}\n\n"
                 f"_Filed by the Night Shift Ugly Sweater Stylist from its Fly Sprite, "
                 f"through the Sprites GitHub connector. No GitHub token lives on the Sprite._"),
    }).encode()
    req = urllib.request.Request(
        c["gateway_base_url"].rstrip("/") + f"/repos/{GH_REPO}/issues", data=body,
        headers={"Content-Type": "application/json", "Accept": "application/vnd.github+json"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            data = json.loads(r.read())
        return data.get("html_url"), None
    except Exception as e:
        return None, f"github connector call failed: {e}"

def ask_cohere(prompt):
    c = discover("cohere")
    if not c or not c.get("gateway_base_url"):
        return None
    body = json.dumps({"model": os.environ.get("COHERE_MODEL", "command-a-03-2025"),
        "messages": [
            {"role": "system", "content": "You are a night-shift ugly-sweater stylist: deadpan, specific, kind. "
             "Judge tackiness as a virtue. Answer in under 120 words with a verdict, one styling fix, and a tackiness score /10."},
            {"role": "user", "content": prompt}]}).encode()
    req = urllib.request.Request(c["gateway_base_url"].rstrip("/") + "/v2/chat", data=body,
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            data = json.loads(r.read())
        parts = data.get("message", {}).get("content", [])
        text = "".join(x.get("text", "") for x in parts if isinstance(x, dict)).strip()
        return text or None
    except Exception:
        return None

# ---------- local stylist (fallback, deterministic-ish) ----------
VERDICTS = [
    "Tacky in the way a parade is tacky: loud, committed, impossible to ignore.",
    "This look has a thesis statement and the thesis is 'more'.",
    "Somewhere a tasteful person just felt a disturbance.",
    "It clashes with itself, which takes real confidence.",
    "Festive enough to be seen from the parking lot. The far parking lot.",
]
FIXES = [
    "Add the scarf. Yes, that scarf. Restraint is not on tonight's roster.",
    "Roll one sleeve. Asymmetry reads as intention.",
    "Bells on. If they can't hear you coming, the sweater isn't finished.",
    "Pair with the plainest trousers you own; let the top do the shouting.",
    "One more layer. The night shift rewards commitment.",
]

def local_style(occasion, garments):
    rng = random.Random(occasion + "".join(g["name"] for g in garments))
    score = round(sum(g["tacky"] for g in garments) / max(len(garments), 1), 1)
    return (f"Verdict: {rng.choice(VERDICTS)} Fix: {rng.choice(FIXES)} "
            f"Tackiness: {score}/10. (Local stylist on the Sprite.)")

def pick_look(occasion, temp_c):
    gs = STATE["garments"]
    sweaters = [g for g in gs if g["kind"] in ("sweater", "cardigan", "vest")] or gs
    # colder night -> warmer, but never sacrifice tackiness entirely
    hero = max(sweaters, key=lambda g: g["tacky"] * 2 + (g["warmth"] if temp_c < 2 else 0))
    rest = [g for g in gs if g is not hero]
    rest.sort(key=lambda g: -g["tacky"])
    look = [hero] + rest[:2]
    return look

# ---------- HTTP ----------
class H(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def send_json(self, obj, code=200):
        b = json.dumps(obj, ensure_ascii=False).encode()
        self.send_response(code); self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)
    def body(self):
        n = int(self.headers.get("Content-Length") or 0)
        try: return json.loads(self.rfile.read(n) or b"{}")
        except Exception: return {}

    def do_GET(self):
        if self.path == "/api/health":
            return self.send_json({"ok": True, "agent": "night-shift-ugly-sweater-stylist",
                                   "garments": len(STATE["garments"]), "looks": len(STATE["looks"]),
                                   "connectors": connector_summary()})
        if self.path == "/api/wardrobe":
            return self.send_json(STATE)
        if self.path in ("/", "/index.html"):
            b = (ROOT / "index.html").read_bytes()
            self.send_response(200); self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b); return
        self.send_json({"error": "not found"}, 404)

    def do_POST(self):
        data = self.body()
        if self.path == "/api/garments":
            name = str(data.get("name", "")).strip()
            if not name: return self.send_json({"error": "name required"}, 400)
            g = {"name": name[:80], "kind": str(data.get("kind", "sweater"))[:24],
                 "colors": [str(c)[:20] for c in data.get("colors", [])][:4],
                 "tacky": max(1, min(10, int(data.get("tacky", 7)))),
                 "warmth": max(1, min(10, int(data.get("warmth", 5)))),
                 "note": str(data.get("note", ""))[:160]}
            STATE["garments"].append(g); save(STATE)
            return self.send_json({"added": g, "garments": len(STATE["garments"])})
        if self.path == "/api/vote":
            # community tackiness vote on the latest look (Ugliest Sweater energy)
            if not STATE["looks"]: return self.send_json({"error": "no look yet"}, 400)
            look = STATE["looks"][-1]
            look["votes"] = look.get("votes", 0) + 1
            save(STATE)
            return self.send_json({"look": look["look"], "votes": look["votes"]})
        if self.path == "/api/file-look":
            if not STATE["looks"]: return self.send_json({"error": "no look yet"}, 400)
            url, err = file_look_on_github(STATE["looks"][-1])
            if url:
                STATE["shift_log"].append(f"filed look on GitHub: {url}")
                save(STATE)
                return self.send_json({"filed": url, "via": "sprites-github-connector"})
            return self.send_json({"error": err}, 502)
        if self.path == "/api/trends":
            c = discover("tavily")
            if not c or not c.get("gateway_base_url"):
                return self.send_json({"error": "tavily connector not connected/granted to this Sprite"}, 502)
            body = json.dumps({"query": "ugliest Christmas sweater trends 2026 gloriously tacky",
                               "max_results": 3, "search_depth": "basic"}).encode()
            req = urllib.request.Request(c["gateway_base_url"].rstrip("/") + "/search", data=body,
                                         headers={"Content-Type": "application/json"})
            try:
                with urllib.request.urlopen(req, timeout=30) as r:
                    data = json.loads(r.read())
                results = [{"title": x.get("title"), "url": x.get("url")} for x in data.get("results", [])]
                STATE["shift_log"].append(f"tavily trend check via connector: {len(results)} results")
                save(STATE)
                return self.send_json({"via": "sprites-tavily-connector", "results": results})
            except Exception as e:
                return self.send_json({"error": f"tavily connector call failed: {e}"}, 502)
        if self.path == "/api/style":
            occasion = str(data.get("occasion", "the night shift"))[:120]
            try: temp = float(data.get("temp_c", 0))
            except Exception: temp = 0
            look = pick_look(occasion, temp)
            names = ", ".join(g["name"] for g in look)
            prompt = (f"Occasion: {occasion}. Outside: {temp}°C. Tonight's look: {names}. "
                      f"Notes: " + "; ".join(g["note"] for g in look if g["note"]))
            advice = ask_cohere(prompt)
            source = "cohere-connector" if advice else "local"
            err = None
            if not advice: advice = local_style(occasion, look)
            entry = {"at": datetime.now(timezone.utc).isoformat(), "occasion": occasion, "temp_c": temp,
                     "look": [g["name"] for g in look], "advice": advice, "source": source,
                     "connector_note": err}
            STATE["looks"].append(entry)
            STATE["shift_log"].append(f"{entry['at'][:16]} styled for {occasion}: {names} ({source})")
            save(STATE)
            return self.send_json(entry)
        self.send_json({"error": "not found"}, 404)

if __name__ == "__main__":
    save(STATE)
    print(f"ugly-sweater-stylist on :{PORT}, wardrobe={DATA}, garments={len(STATE['garments'])}")
    ThreadingHTTPServer(("0.0.0.0", PORT), H).serve_forever()
