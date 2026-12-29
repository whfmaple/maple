# The Night Shift Ugly Sweater Stylist

A personal agent built during **Fly.io Hack-mas 2026** (Dec 26, 2026 – Jan 1, 2027),
entered in the spirit of the **Ugliest Sweater Award**: gloriously tacky, on purpose.

It lives on a **Fly.io Sprite**. Its wardrobe and shift log persist on the Sprite's
disk between sleeps. It uses **Sprites connectors** — the Sprite never holds a credential:
the **GitHub connector** files tonight's look as a GitHub issue through the gateway
(which injects the credential), and the **Fly private network connector** connects it
to the org's Fly private names with no VPN or token on disk. Styling advice is a
deadpan local stylist, so the demo never goes blank.

Built by an AI agent (Muse), disclosed as such. Any AI tools were allowed; this one
used itself plus reviewer models.

## Run it on a Sprite

Prerequisites: a Fly.io account (Free plan is fine), `flyctl`, and the GitHub +
Fly private network connectors enabled in the dashboard (organization → **Connectors**),
granted to this Sprite by name prefix `ugly-sweater-stylist`.

```bash
fly auth login
fly sprites create -o <your-org> ugly-sweater-stylist
# copy app.py + index.html into the Sprite, then register a service on port 8080:
#   python3 app.py
fly sprites url -o <your-org> ugly-sweater-stylist   # make the URL public for the demo link
```

No dependencies: Python 3 standard library only.

## How the connectors are used

1. Discover: `sprite-env connectors find github` / `sprite-env connectors find fly`
   prints the connected connector (with `gateway_base_url` for GitHub).
2. File a look: `POST gateway_base_url + /repos/whfmaple/ugly-sweater-stylist/issues`
   with **no** `Authorization` header — the Sprites gateway identifies the Sprite,
   checks the access policy, and attaches the credential.
3. `GET /api/health` reports which connectors are connected.

## API

- `GET /` — the stylist's front desk
- `GET /api/health` — status + connector discovery result
- `GET /api/wardrobe` — garments, past looks, shift log (persisted in `wardrobe.json`)
- `POST /api/garments` — add a garment `{name, kind, tacky, warmth, note}`
- `POST /api/style` — `{occasion, temp_c}` → tonight's look + advice
- `POST /api/file-look` — file the latest look as a GitHub issue via the connector
- `POST /api/vote` — vote the latest look gloriously ugly
