# OrbitWatch 🛰️

**Satellite change alerts for your own patch of land.**

Draw a boundary around a place you care about (a farm, a plot, a neighbourhood) and OrbitWatch tells you when free satellite imagery shows something has changed there: vegetation loss, flooding, new construction or burn scars. A locally hosted AI assistant then explains each change in plain language, so you don't need a remote-sensing background to understand it.

> **Status:** Phase 1 (pipeline proof) is working on one test event: the 2022 Sindh floods (see [docs/phase1-pipeline-proof.md](docs/phase1-pipeline-proof.md)). The app, alerts and AI explanations are not built yet.

📄 **Phase 1 write-up:** [docs/phase1-pipeline-proof.md](docs/phase1-pipeline-proof.md)

---

## Why

Satellites like Sentinel-2 and Landsat photograph almost every part of the Earth every few days, and the data is free. Hardly anyone outside research labs uses it, because getting from raw imagery to "something changed on my land" takes GIS tools, spectral indices and a lot of time.

OrbitWatch hides that pipeline behind a simple loop: **draw an area → get an alert → read a one-paragraph explanation.**

## How it works

```
 ┌──────────────┐     ┌──────────────────────┐     ┌───────────────────┐
 │  Mobile app  │────▶│  Geofence store       │────▶│  Scheduled check   │
 │ draw an area │     │  (Firebase Firestore) │     │  (Cloud Functions) │
 └──────────────┘     └──────────────────────┘     └─────────┬─────────┘
        ▲                                                    │
        │ push alert                                         ▼
 ┌──────┴───────┐     ┌──────────────────────┐     ┌───────────────────┐
 │ Firebase FCM │◀────│  Local LLM summary    │◀────│  Change detection  │
 │              │     │  (Ollama)             │     │  NDVI / NDWI / NDBI│
 └──────────────┘     └──────────────────────┘     └───────────────────┘
```

1. **Geofence:** the user draws a polygon in the app. It is stored in Firestore.
2. **Fetch:** a scheduled job pulls the latest cloud-free Sentinel-2 scene for each polygon via the Earth Search STAC catalogue (AWS), reading only the pixels inside the polygon.
3. **Detect:** Python computes spectral indices inside the polygon and compares them against a seasonal baseline:
   - **NDVI**: vegetation health / loss
   - **NDWI**: water, flooding, waterlogging
   - **NDBI**: built-up area, new construction
4. **Explain:** significant changes are passed to a locally hosted LLM, which writes a short plain-language summary.
5. **Alert:** the user gets a push notification with before/after imagery and the summary.

## Planned stack

| Layer | Tools |
|---|---|
| Mobile app | React Native (Expo), map polygon drawing |
| Backend | Firebase Firestore, Cloud Functions, Cloud Messaging (FCM) |
| Satellite data | Sentinel-2 L2A via the Earth Search STAC catalogue (AWS, no account needed); possible later options: Google Earth Engine, Landsat 8/9, ISRO Bhuvan |
| Processing | Python (earthengine-api, rasterio, numpy) |
| AI summaries | Local LLM via Ollama |

## Roadmap

- [x] **Phase 1: Pipeline proof:** compute NDVI/NDWI/NDBI for one hard-coded polygon and detect a known past change (e.g. a flood event)
- [ ] **Phase 2: Thresholds:** tune change thresholds against a seasonal baseline to cut false alarms from clouds and normal crop cycles
- [ ] **Phase 3: App:** Expo app to draw and save geofences; Firestore storage
- [ ] **Phase 4: Alerts:** scheduled checks + FCM push notifications with before/after images
- [ ] **Phase 5: Explanations:** LLM summaries of each detected change
- [ ] **Phase 6: Field test:** validate with real users / ground-truth land records

## Planned repo layout

```
orbitwatch/
├── app/         # React Native (Expo) mobile app
├── pipeline/    # Python satellite fetch + change detection
├── functions/   # Firebase Cloud Functions (scheduling, alerts)
├── assistant/   # LLM prompt + summary service
└── docs/        # design notes, experiments
```

## Collaborators wanted

Especially people with **remote sensing / GIS** experience (Earth Engine, QGIS, Sentinel-2 processing), or access to **ground-truth data** (farm or land-use records) for testing. Open an issue or reach out.

## License

MIT. See [LICENSE](LICENSE).
