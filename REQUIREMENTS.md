# REQUIREMENTS.md — Socialmedia-Engine

> Zweck: Technische Anbindung an Socialmedia-Plattformen, um via Schwesterprojekt
> `flohmarkt` Verkäufe auf diverse Online-Plattformen zu unterstützen.
> **Meta und X sind ausgeschlossen.** Content-Quellen & Artikelverwaltung liegen in `flohmarkt`;
> dieses Projekt (`socialmedia`) liefert: Plattform-Client, Account-Verwaltung, Posting, Teilen/Commenting.
>
> Aufgabenstatus: `[ ]` offen · `[~]` in Arbeit · `[x]` fertig (Datum)

## 1. Plattform-Auswahl

- [ ] Kurzbewertung passender Plattformen (Kriterien: API-Zugang, Account-Anlage per API/CLI möglich, Bann-Risiko bei koordinierten Posts, Content-Art für Verkaufsanzeigen, Reichweiten-Potential):
  - [ ] **Bluesky (AT Protocol)** — eigene Accounts per `bsky`-SDK erstellbar (handle-Claim + Identifier), sehr saubere API, App-SDK für Handle-Registrierung
  - [ ] **Mastodon/ActivityPub** — Account nur je Instance; Instance-Auswahl offen; API gut, aber Instance-Administration kann klemmen
  - [ ] **TikTok** — API stark limitiert (Business-Program), Account-Anlage API-seitig praktisch nicht möglich
  - [ ] **Pinterest** — API existiert, Account-Anlage manuell, Pins als Verkaufsförderung plausibel
  - [ ] **LinkedIn** — API limitiert, besser für B2B
  - [ ] **Reddit** — API möglich, Community-/Subreddit-Regeln beachten
- [ ] Entscheidung Rolf: welche 2–4 Plattformen zuerst
- [ ] Dokumentation: ToS/Bot-Policy je Plattform → was erlaubt, was Bann-Risiko (geteilt/kommentiert-Netzwerk)

## 2. Architektur & Fundament

- [ ] Repo-Struktur: `socialmedia/src/` mit `platforms/` (Adapter pro Plattform), `accounts.py`, `content.py`, `api/` (Strom an `flohmarkt`)
- [ ] Python ≥ 3.12 (bestehende venv prüfen/erstellen: `venv/`), Abhängigkeiten: `httpx`, `pydantic`, `pydantic-settings`, `python-dateutil`, Plattform-SDKs (z. B. `atproto`/`bsky` für Bluesky)
- [ ] Gemeinsames **PlatformAdapter-Interface**: `create_account`, `login`, `post(text, images?)`, `reply/repost/share`, `me()`, `rate_limit_info()`
- [ ] **Auth-Safe-Store**: verschlüsselte Ablage von Zugangsdaten & Tokens (z. B. `age`/`sops`-basiert oder OS-Keyring), kein Klartext in DB/Files
- [ ] Zentrale Rate-Limit-/Queue-Schicht (FIFO pro Account, Backoff bei 429, Batch-Fenster)
- [ ] Logging + Audit-Log aller API-Aktionen (wer/was/wann) — wichtig für spätere Forensik bei Bans
- [ ] `.env`/Konvention für Secrets, `pyproject.toml` mit tooling (ruff, mypy optional)

## 3. Account-Verwaltung

- [ ] Account-Registry (DB: SQLite (Start), Migration-Pfad): `accounts(id, platform, handle, status, created_at, ...)`, `content(account_id, platform_id, url, kind, posted_at)`, `interactions(a, b, kind, at)`
- [ ] **Account-Anlage**: je Plattform Prozess dokumentieren + Skript/CLI (`selma-accounts create --platform bluesky --handle name`)
  - [ ] Bluesky: handle + App-Passwort, Identifier via App-SDK/`bsky`
  - [ ] Mastodon: Instance-Whitelisting, Account manuell (oder per Instance-API wo erlaubt), dann OAUTH token
  - [ ] Weitere: manuelles Anlegen + automatisierter Import der Zugangsdaten
- [ ] Account-Status-Monitoring (aktiv/gelöscht/gesperrt/limitiert) + Alarm
- [ ] Backup-Strategie: Re-creation-Playbook je Plattform (falls gebannt: neu anlegen, Content-Sync)
- [ ] Neutralität: Namen/Bios/Profile als "neutrale Shops" — Vorlagen je Plattform (Name-Pattern, Bio-Template, PFP)

## 4. Schnittstelle flohmarkt ⇄ socialmedia (REST v1)

### Design-Entscheidungen

- **Ein Server, ein Client:** `flohmarkt` ist der **einzige Server**, `socialmedia` der **einzige Client** (Long-running Worker, Polling). Kein Webhook-Eingang in flohmarkt nötig, socialmedia exponiert keine öffentlichen Endpoints.
- **Job-basiert:** flohmarkt erzeugt `promote`-/`unpromote`-Jobs (automatisch bei neuem Artikel, manuell auf Wunsch, automatisch bei "verkauft"/Preis-Änderung). socialmedia claimt Jobs, führt aus, meldet Ergebnisse — Status bleibt dadurch in flohmarkt sichtbar ("auf 4 Accounts geteilt").
- **Idempotenz:** Job-Claim atomar via Lease; Ausführung pro (Job, Account) idempotent → keine Doppelposts.
- **Auth:** Bearer-Token (Shared Secret), intern nur erreichbar (LAN/TLS); Rotation s. Offene Punkte.
- **Versioning:** `/api/v1`, Fehler als **RFC 9457** (7807-Nachfolger) `application/problem+json` — flohmarkt liefert RFC-9457-Envelope (typ/title/status/detail/instance), Stand 2026-12-11 implementiert.
- **Bilder:** flohmarkt liefert URLs (eigener Storage); socialmedia lädt & uploadet je Plattform (Bluesky/Mastodon brauchen eigenen Asset-Upload).

### Endpoints — Stand: implementiert in flohmarkt 2026-12-11 (Verben/Querys wie realisiert)

- [x] `POST /api/v1/jobs/` — Job anstellen: Body `{aufgabe: promote|unpromote, artikel_sku, idempotenz_schluessel?}` → `201 {count, results:[V1Job]}`; Idempotenz-Kollision → `409`. (flohmarkt: `JobListAnstellenView`)
- [x] `GET /api/v1/jobs/?status=wartend|angemeldet|vollzogen|fehlgeschlagen|zurueckgezogen` — Warteschlange lesen (Polling durch socialmedia; Response `{count, results:[V1Job]}`). (flohmarkt: `JobListAnstellenView`)
- [x] `POST /api/v1/jobs/{job_id}/claim/` — atomar claimen → 200 V1Job mit Lease (`ablauf_zeit = jetzt + 10 min`); falscher Zustand → `404`/`409`. (flohmarkt: `JobClaimView`)
- [x] `PATCH /api/v1/jobs/{job_id}/` — Ergebnis melden `{status: vollzogen|fehlgeschlagen, posts[]?, fehlermeldung?}`; nur aus `angemeldet` möglich, sonst `409`; abgelaufener Lease ⇒ Reset nach `wartend`, dann `409`. (flohmarkt: `JobDetailView`)
- [x] `GET /api/v1/jobs/{job_id}/` — Status (UI / Inspektion). (flohmarkt: `JobDetailView`)
- [x] `GET /api/v1/artikel/?status=verfuegbar|verkauft` — Artikel-Katalog (Fallback/Dry-Run). (flohmarkt: `V1ArtikelListeView`)
- [x] `GET /healthz/` — Liveness (ohne Auth, ohne DB). (flohmarkt: `HealthzView`)

> **Benennung:** flohmarkt nutzt deutsche Feld-/Statusnamen (`aufgabe`, `artikel_sku`, `idempotenz_schluessel`, `wartend`/`angemeldet`/`vollzogen`). Der Client in `socialmedia` mappt auf die eigenen pydantic-Schemas (siehe unten). `GET /api/v1/artikel/{sku}` existiert nicht als Einzel-Endpunkt — SKU-Filterung läuft über den Katalog; der Client hält das Mapping lokal.

### Schemas (v1, pydantic auf beiden Seiten)

> **Abbildung flohmarkt → pydantic** (flohmarkt liefert deutsche Feldnamen, s. models.py-Export `src/flohmarkt_export/jobs_models.py`):
> `aufgabe`→`kind`, `artikel_sku`→`sku`, `idempotenz_schluessel`→`idempotency_key`,
> `status`→`state` mit Werten `wartend→queued`, `angemeldet→claimed`, `vollzogen→done`,
> `fehlgeschlagen→failed`, `zurückgezogen→withdrawn` (vom Client zu entscheiden, ob durchgereicht),
> `ablauf_zeit`→`lease_until`, `fehlermeldung`→`error`.
> Der Client mappt beim Empfang; der Export in `src/flohmarkt_export/jobs_models.py` ist die Referenz.

```python
Article  { sku, title, description, category, condition?,
           price    { amount: str-decimal, currency: ISO-4217 },
           images   [ { url, media_type, bytes, w?, h? } ],
           location { city?, country? },
           status, published_at, updated_at }          # ISO-8601 UTC

Job      { job_id, kind: promote|unpromote, sku,
           state: queued|claimed|done|failed,
           article?, posts[], created_at, claimed_at?, lease_until?, error? }
Post     { platform, account_handle, post_id, url,
           state: ok|failed|removed, created_at }
```

### Verhalten & Kontrakt

- [x] `claim` setzt `state=claimed` + `lease_until` (**10 min**, in flohmarkt implementiert); Abbruch in socialmedia → Job fällt nach Lease-Timeout auf `queued` zurück (flohmarkt räumt ab)
- [ ] Verkauf/Preis-Änderung in flohmarkt → flohmarkt erzeugt `unpromote`-Job (bzw. neues `promote`); socialmedia entscheidet je Plattform: Post entfernen vs. "VERKAUFT" markieren
- [ ] socialmedia: Exponential-Backoff-Retry bei Netzwerkfehlern (max 3), `429` + `Retry-After` respektieren
- [ ] Fehler-Vertrag: `404` unbekannter Job/SKU · `409` Claim-Conflict/nicht promotable · `422` invalides Article (z. B. fehlende Bilder) · `429 + Retry-After` bei Overload
- [ ] Rate-Limit: flohmarkt liefert `X-RateLimit-*`; socialmedia hält sich drunter (~5 Claim req/min, ~60 GETs/min)

### Client-Seite (in `socialmedia`)

- [ ] `client/flohmarkt.py`: typisierter httpx-Client (pydantic-Schemas), Retry+Backoff, Health-Check
- [ ] Worker-Loop: Polling → claim → Orchestrator (Templates, Posting, Teilen/Kommentieren) → `PATCH` Ergebnis
- [ ] Content-Templates je Plattform (Text-Länge, Hashtags, CTA, Preis-Format)
- [ ] Bild-Pipeline: Download, Resize/Crop, Upload je Plattform-Constraint
- [ ] Registry: `post_id`/URL je (Account, Plattform) speichern → Basis für Unpromote + Ban-Doku

### Offene Punkte (mit Rolf schließen)

- Token-Rotation: wie & wer (manuell? Admin-CLI in socialmedia? flohmarkt-UI?)
- Währung/Locale: EUR + DE als Standard, oder multi?
- Link-Policy: Darf die Artikel-/Marktplatz-URL direkt im Post stehen (je Plattform-ToS), oder nur CTA-Text?
- Job-Volume: erwartete Jobs/Tag — relevant für Rate-Limits & Ban-Budget

## 5. Reichweiten-Netzwerk (Teilen & Kommentieren)

- [ ] Share/Repost-Graph: welche Accounts teilen welche Posts (Regeln, z. B. "jeder neu gepostete Artikel wird von N anderen Accounts geteilt")
- [ ] Commenting-Motor: vordefinierte, kontextbezogene Kommentare + Jitter (Timing/Text), keine Wort-für-Wort-Identität → Ban-Resilienz
- [ ] Scheduling: Staggered Posting-Fenster, Tageszeit-Band (Europe/Berlin), keine Gleichzeit-Posts
- [ ] Feedback-Loop: Likes/Replies/Views je Post tracken → Ranking guter Content-Typen
- [ ] ToS-Guardrail: maximale Interaktionen/Tag je Account, "sichtbar menschliches" Verhalten, keine Spam-Patterns
- [ ] Whitelist-Modus: nur gegenseitiges Teilen/kommentieren innerhalb eigenem Account-Netzwerk (kein Engagement fremder Accounts)

## 6. Betrieb & Sicherheit

- [ ] Secrets: nichts im Repo; `age`/`.env`-Kiste außerhalb; Zugriff nur via `flohmarkt`-API + Selma
- [ ] Bann-Budget: maximale Accounts pro Plattform initial niedrig (z. B. 3–5), Skalierung erst wenn Clean-Track-Record
- [ ] Reversibilität: je Plattform "alles entfernen/unsubscribe" möglich (Account-Deletion + Content-Purge-CLI)
- [ ] Kosten-Tracking (falls API-Paid-Tiers): X ausgenommen, aber z. B. TikTok/Twilio-Fälle dokumentieren
- [ ] Smoke-Test-Suite: je Adapter: create/login/post/reply/me — läuft in CI
- [ ] Doku: `docs/ARCHITECTURE.md`, `docs/PLATFORMS/<name>.md`, `docs/BAN-PLAYBOOK.md`

## 7. Meilensteine

- [ ] M0: Plattform-Entscheidung + Adapter-Interface fix (Sprint 1)
- [ ] M1: Erste Plattform (vermutlich Bluesky) live: 3 Accounts, 1 Testpost, 1 Reply
- [ ] M2: `flohmarkt` → Posting-Pipeline mit 1 Artikel
- [ ] M3: Teilen/Commenting-Netzwerk aktiv, 7 Tage clean
- [ ] M4: Zweite Plattform + Skalierung (10+ Accounts) + Auto-Scheduling

## Offene Fragen an Rolf

1. Genau welche Plattformen? Mein Tipp: **Bluesky + Mastodon** als erstes Duo — da kann ich Accounts halb-automatisch anlegen *und* sauber automatisieren.
2. Wie viele Accounts realistisch? (ToS-Risiko steigt quadratisch; Start-Vorschlag: 3–5 pro Plattform)
3. Sprache der Posts? Deutsch/Englisch/Mix?
4. Darf ich (Selma) Accounts eigenständig anlegen (API-Zugang von dir?) oder nur vorbereiten, du tippst final ab?
5. Schnittstelle (Sektion 4): Job-basiertes REST-Design steht drin — kurz drüberschauen, dann ist's der Contract für `flohmarkt`. Offene Punkte: Token-Rotation, Währung/Locale, Link-Policy, Job-Volume.
