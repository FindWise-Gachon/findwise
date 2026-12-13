# FindWise

**[English](README.md) | [한국어](README.ko.md)**

See the [team development guide and delivery plan](docs/development-plan.md) (Korean) for ownership, module contracts, acceptance criteria, and the submission schedule.

**A search decision-support system combining missing-person location probability prediction with AI-assisted field information integration.**

FindWise helps users decide **where to search first** and **how to revise a search plan when new field reports arrive**. The project aims to generate location probability maps from the last known position, elapsed time, and terrain, then update those maps using human-reviewed field information.

## Motivation

Initial information is incomplete, while unsuccessful searches, clues, and hazards continue to emerge during an operation. FindWise brings initial predictions and field information into one map to reduce the effort needed to organize information for decisions.

It supports human judgment rather than automatically declaring a person found or a case solved. It is also intended for police administration education and exercises, with room to connect additional analysis capabilities later.

## Project goals

- **Location prediction:** compare distance, terrain, and simplified behavioral models using a last known position or candidate area, elapsed time, and terrain.
- **Map visualization:** display probability heatmaps and search status alongside satellite imagery, contours, and other map layers.
- **Field information integration:** structure Korean text reports with AI; apply only information reviewed, corrected, and approved by a person.
- **Reasoning and history:** preserve original reports, review decisions, and map changes so users can inspect why recommendations changed.
- **Evaluation and education:** assess model performance, report extraction quality, update correctness, and usability through documented experiments and educational scenarios.

## Planned workflow

```text
Position, time, and terrain input
  → Initial probability map
  → Field report input and AI extraction
  → Human review, correction, and approval
  → Updated map and search priorities
  → Next search decision informed by the recorded history
```

## Design principles

**Extensibility:** separate configuration and functionality so regions, map/data providers, prediction models, and AI providers can change without rewriting the shared interface and workflow. Add modules as needed without prematurely splitting the project into many services or repositories.

**Intuitive interaction:** distinguish base-map selection from independent overlay toggles. Make report review states and the reasons for map changes visible. Organize the interface around understanding results and deciding what to do next.

## Repository structure

```text
frontend/    Web interface, maps, and layer controls
backend/     Terrain preparation CLI and future analysis and report APIs
data/        Local data, public samples, and provenance
docs/        Development setup
.github/     Pull request checks
```

Keep the top-level structure small. Split code within frontend and backend when actual implementation needs it.

## 20km analysis regions and ABM demo

The default region is **Yosemite · 20km**, with **Yosemite radio case · 20km**, **Bukhansan · 20km**, and **Seoraksan · 20km** also available. All four use a 20 × 20km area and 10m cells (2000 × 2000). The original Yosemite 6km and Bukhansan 9.8 × 15.84km regions remain separate choices so existing terrain, cases, and search records retain their original grids and storage keys. Records are not automatically converted.

In **Yosemite · 20km**, select **20km ABM demo** in **Analysis → Conditions** to load the registered public Yosemite result from #16. This switches to the fixed example PLS and demonstration reference clock; it does not rerun the model for your current input. View 500 agents across 13 snapshots from 0 to 6 hours on the map and timeline. Display-only Gaussian smoothing (150m sigma) combines nearby positions into a display density field, which is then split into the probability bands described below. Initial and single-cell stationary locations remain compact. Cell and candidate-area probabilities are unchanged; visible smoothing does not assert traversability. The display raster is capped at 768 × 768 independently of the analysis grid. The registered demo is included in static builds. Its demonstration clock is not an actual incident timestamp, and predictive accuracy still requires evaluation.

In **Seoraksan · 20km**, **20km ABM demo** loads a reconstruction of the May 2023 Seoraksan incident (SEORAK-2023-0526-01). The last known point and find location are representative coordinates chosen from news reports, not verified GPS fixes. The reference clock is the emergency call time (2023-05-26 19:44 KST); 500 agents are shown from 0 to 24 hours at 15-minute intervals (97 snapshots) on an EPSG:5179 grid. The model outputs are converted with `backend/app/evaluation/convert_seorak_demo.py`, which verifies the manifest SHA-256 hashes and config signature first. The find location is used only for evaluation. This demonstrates domestic terrain integration, not validated predictive performance.

In **Yosemite radio case · 20km**, **20km ABM demo** loads the ABM prior for the Yosemite case used in the radio experiment (YOSAR-2000-20003861, run edf12fc37fbda4c01257c5d6). 500 agents are shown from 0 to 36 hours at 30-minute intervals (73 snapshots) on an EPSG:32611 10m grid. The same conversion script copies only the probability map and grid; the find location in the outputs (`exports/evaluation_only/` and the `truth` fields of the manifest and config) is not included. The reference clock is a demonstration time, not the actual incident time.

Heatmaps (ABM and Ring) add cells from the highest probability down and color the areas that hold the top **25% / 50% / 75% / 95%** of the probability in four steps; anything outside 95% is left uncolored. Splitting by raw probability would make everything fade as probability spreads over time, so the bands are recomputed for each snapshot. The legend's **상위 확률 영역** (top probability area) means searching from the darkest color covers 25/50/75/95% of the probability. ABM bands use the smoothed display density; Ring bands use the original cell probabilities. Only the display changes: cell and search-area probabilities are still computed from the original cells. In Seoraksan, the frontend sends the zone-name gazetteer (`data/samples/radio-gazetteer-seorak.json`) with each radio extraction request.

Aligned analysis DEMs and access packages for the new 20km regions are not yet prepared. Legacy terrain and elevation images are not stretched or marked as connected for the larger area. Ring, distance ranks and imported timelines are available; live single-strategy ABM experiments remain available in the legacy regions. Live execution of the new mixed-PMF model, searched-report probability updates and comparisons against legacy runs are outside this integration.

The map owner should download each new grid definition and prepare DEM/access data with matching CRS, origin, dimensions and resolution. Numerical DEM paths can be configured with `FINDWISE_YOSEMITE_20KM_DEM_NPZ` and `FINDWISE_BUKHANSAN_20KM_DEM_NPZ`, and `FINDWISE_SEORAK_20KM_DEM_NPZ`. Regions are currently fixed; changing the LKP does not recenter them. Find locations must not determine prediction bounds. A 20km square does not contain every possible location; inspect Ring's reported in-grid mass.

The paper-reproduction defaults (20km, 3000² cells, approximately 6.67m) differ from the service/demo grid (10m). Matching extent alone does not reproduce paper results. Exported timeline JSON includes `grid` and `abm_simulation` with geometry, agent count, seed, run ID and behavior PMF. Import validates geometry and full snapshot mass while retaining existing checks for older JSON. Explicitly register other result grids in `frontend/src/map/regions.ts`.

## Status and getting started

The region selector includes the new 20km regions described above and the original legacy regions. Both regions display a base map and satellite imagery with independent contours and hillshade. Legacy Yosemite uses 6 m cells in a 6 × 6 km development area; legacy Bukhansan uses 10 m cells in a 9.8 × 15.84 km development area. You can show the boundary, inspect visible grid lines at zoom 16 or higher, and download the grid definition as JSON from Region Info. In **Case → Last seen**, select the last known point (LKP) on the map or type `latitude, longitude`, confirm it, then choose **Today** or **Yesterday** or enter the date directly. Enter the 24-hour time (typing digits inserts the colon, for example `14:30`), confirm it, and press **분석으로** (go to analysis) to choose a model in **Analysis → Conditions**. Ring runs on the web and the development server; single-strategy ABM runs only on the development server in legacy regions. You can also open **Get results · other tools** for distance ranks. Distance ranks are relative to cells in the development grid. Export the distance run settings as JSON to reproduce it. If a map request reports an error, the warning stays visible until you select Retry.

From the repository root, use the Node.js version pinned in [.nvmrc](.nvmrc) (22.21.1).

```bash
nvm install
nvm use
cd frontend
npm ci
npm run dev
```

Open the Local URL printed by Vite in a WebGL-capable browser with internet access. From `frontend/`, run `npm run lint`, `npm test`, and `npm run build`. GitHub Actions runs the same frontend checks on pull requests. The `Backend checks` workflow also runs the Python 3.13 unit tests in `backend/tests`. See the [backend README](backend/README.md) for the local setup and test command. Docker is optional for local development.

In the development server, **Analysis → Conditions** and **Data / Settings** show separate readiness for access data, linear terrain used by route traveling, and numerical elevation/slope data. The server checks the configured region DEM against the selected grid, metre units, and validity mask using the same validation as the model. Missing or incompatible DEMs block view enhancing (VE) and slope restrictions while leaving Ring and behaviors without DEM requirements available. Route traveling requires linear features in the terrain package; actual coverage inside the grid is checked during execution. Select **Check data again** after preparing data. Display contours and hillshade do not supply the numerical DEM.

To run Ring from **Analysis → Conditions**, first set up Python 3.13 from the repository root:

```bash
python3.13 -m venv backend/.venv
backend/.venv/bin/python -m pip install -r backend/requirements.txt
```

Then start Vite locally, confirm the LKP and last-seen time, choose **Ring** under the analysis model in **Analysis → Conditions**, and press **Run Ring** at the bottom of the panel. The backend uses the temperate mountain hiker profile and returns one distance-based probability map. It does not use terrain, travel restrictions, or elapsed time. The map shows the probability as top 25/50/75/95% bands. The underlying probabilities are conditional on the development grid, and the result panel reports how much of the model's mass falls inside it. On Vercel, the serverless function `/api/ring` (`api/ring.py`) runs the same `app.ring_preview` computation, so Ring also runs on the web for new locations that are not in any dataset. The request is `{grid, point}` (grid definition and projected location); for 20km grids the cell indices are zlib-compressed into `cell_indices_zlib` to stay under Vercel's 4.5MB response limit. Grids are limited to 4 million cells. The web build does not run ABM; it loads stored results (20km ABM demo, timeline JSON), and live single-strategy ABM runs and analysis data checks stay on the local development server.

Use **Measure** in the left rail to place points and sum the horizontal distances between them. Switch tools or hide the measurement line without losing the current measurement. Each measurement lists its segments and total. **Start a new measurement** keeps previous lines available in the selector. Distances are horizontal, and measurements are retained until the page is reloaded.

The bottom of the map shows latitude and longitude while the pointer is over the map.

In a legacy region on the local development server, choose **ABM** under the analysis model in **Analysis → Conditions**. Choose a movement behavior, one or two hours, whether to apply the map's reviewed travel restrictions, and a slope limit, then press the run button at the bottom of the panel. The six options are random walking (RW), route traveling (RT), direction traveling (DT), staying put (SP), moving to higher ground (VE), and backtracking (BT). RT uses the active region's terrain data, prioritizing linear features such as trails and roads in the forward cells and falling back to random walking when there is no forward match. BT first simulates 30 minutes of random walking, then retraces that simulated path. SP stays at the last known position. The simulator runs 512 paths with a fixed seed and reports a snapshot every 30 minutes. Results first show the selected calculation endpoint. Move the slider or use **Play time changes** to review the snapshots. While a timeline heatmap is visible, the last known point marker has a transparent center so it does not obscure the probabilities beneath it. The average straight-line distance from the last known point uses the displayed cell probabilities. The soft map glow is for display only. Higher-ground behavior and optional slope limits require an aligned numerical DEM. Results record the terrain revision when the run uses terrain for routes or access restrictions and warn when the revision changes. If the starting cell is isolated under the selected conditions, Results shows that the simulation stayed at its starting point.

The time slider under Results displays precomputed model snapshots with probability bands recomputed for each snapshot. Load a timeline JSON with its last known point (LKP) and timestamp, or open the labeled synthetic example (local development server only; hidden in deployed builds). See the [timeline format](frontend/README.md#시간별-결과-형식).

**Field reports → Write report** sends a radio report. Choose a report type (**자동** (auto, the default; the server decides), search completed, clue found, no access, or hazard). Hold **누르고 말하기** (push to talk) to record, or attach an audio file; the transcript appears under **변환 결과** and can be corrected right away. You can also type the message without recording. Check the reporter, radius, time (defaults to when it was received) and location (leave it empty if unknown), then press **올리기** (upload) at the bottom of the panel. The server (`/api/radio`) extracts the report and adds it to **승인 기록** (approval log) as pending. Nothing on the map or in the probabilities changes at this step.

Each pending card in the approval log shows the original message, type, location, radius, time and confidence. Enter the reviewer and reason, then choose **승인** (approve), **수정** (edit type, location, radius, time or confidence, then **수정해서 승인**), **거절** (reject) or **기록만** (log only: keep the record without changing the map or probabilities). A report without a location shows "위치를 정해야 지도에 반영됩니다" and its location is set by clicking the map in edit mode. Search completed needs a location and a search radius; clue found needs a location. Search completed and clue found apply to the ABM snapshot currently shown (an ABM run or the 20km ABM demo); search completed uses an 80/50/30% detection probability for thorough/normal/rough confidence. Processed reports stay in a log that can be filtered by status, and when search areas exist the largest change is shown, such as "구역 1 32.0% → 18.0%". Received reports, decisions and search area boundaries are stored per case in this browser. Correcting the last-known location or time retains the case records. Use **새 사건 시작** to open a blank case and **저장된 사건** to reopen a previous case. The approval log shows whether the report was applied to the current ABM run and snapshot. A report applied to an earlier run can be approved for the current snapshot after entering a reviewer and reason. The ABM demo can be closed from the Case panel to return to the saved working case.

Under **Case → Incident timeline**, or **Case → Last seen → Add clue**, add tip, CCTV, GPS signal and search markers from the map. Select a marker to open its details and delete it if needed. The last known point has its own remove action in the point details. The timeline lists the last known point, markers, field observations and approvals by time. Selecting an item opens its location or record. A search marker can prefill the report form with its point, observation time and note. After checking the radius and uploading it, approve it in the approval log to update the selected ABM snapshot. Markers can be saved anywhere on the map in this browser. Before the last known point and time are set, markers are saved as unassigned and can be attached to the case from the timeline. Search reports use points inside the analysis area.

GPS markers accept a signal source and optional accuracy in meters. A reviewer records a decision and reason before an in-grid signal can be adopted as the last known point and time. The incident timeline records the adoption and retains earlier case records. The analysis panel opens with the adopted values for an explicit ABM rerun.

Ring and ABM runs are listed under **Analysis → Compare → Recent runs** (up to 8, cleared on reload). To compare ABM runs, run ABM again for the same last known location, time, seed, and path count, then select **Compare** on an earlier run. Both maps pan and zoom together and share overlapping time steps; each map computes its own probability bands.

**Which model to check first**, at the top of **Analysis → Compare**, summarizes the Ring vs ABM evaluation. Pick the elapsed time (1, 3, 6, 12, or 24 hours) to compare, as a line chart and bars, the share of cases found when 250m cells are searched from the highest probability down, for searched areas from 0.1 to 25km², with a one-line conclusion. Values are means over the 118 real Yosemite cases whose find location falls inside the 20km grid (Ring `isrid-ring-v1`, ABM 24-hour run); only the summary is copied into `frontend/src/map/evaluationSummary.ts`. The raw evaluation CSVs and per-case values are not committed, and these results are not used for prediction, area selection, or map computation.

Under **Search areas → Draw area**, click two corners inside the analysis grid. FindWise snaps the rectangle to whole cells. After the first corner a dashed preview follows the pointer; press **Esc** or the banner's **Esc 취소** to stop. Each area on the map is labelled above its top-left corner with its name and probability, such as "구역 1 32%". The list shows each area’s rank, summed model probability from the current Ring result or selected ABM frame, and a bar. Sort by probability, area, or drawing order. Select a row to locate the area on the map and open the area detail on the right (probability, size, applied report), where you can also delete the area. Ring percentages are conditional on the grid. After a case or applied terrain change makes the result stale, rerun the analysis to see probability totals. Search areas and their linked clues are saved per case in the current browser. For a frame with approved search-completed reports, the list also shows the change immediately before and after that approval (▲/▼ percentage points). Open the applied report in the area detail to see the report and approval details. **Approved records** links back to that report’s frame. **Write report** at the bottom of the panel opens the field report form.

Select a marker in **Case → Timeline** (사건 → 사건 흐름) and open **Related clues** (관련 단서 연결) to record its relationship to another clue, the reason, and its confirmation status. **Search areas → Search rationale** (수색 판단 근거) shows the model time, linked clues, and approved reports that overlap the area or affect the displayed result. **Case → Situation briefing** (상황 브리핑) uses the same evidence and links back to the clues and approval records. Clue relationships are review notes and leave model inputs and probabilities unchanged.

Approved no-access and hazard reports mark their area on the map when they have a location. Movement settings for the model remain separate.

Approval details and adjusted cells are displayed together only after the browser storage transaction completes. Duplicate reports and stale updates from another tab stop the approval and require a fresh review. Recovery rejects duplicate records, missing or repeated sequence numbers, and changed cell support instead of applying an inconsistent snapshot. Backend radio history also commits review and map entries together and permits retry after a failed save. Browser records and backend radio history remain separate stores without automatic synchronization.

Field reports can also be extracted from Korean radio text and approved through serverless functions (`/api/radio`, `/api/transcribe`; Ring uses `/api/ring`). Speech transcription needs the `SONIOX_API_KEY` environment variable. The local development server (`npm run dev`) serves the same endpoints; keys are read from the shell environment or `frontend/.env.local` (not committed) and passed only to the backend Python process. Relative positions without a clear anchor and retraction or correction sentences do not produce fixed coordinates or events. A clue update changes only cells that already carry probability (the ABM cell list). Place matching treats "두 번째" and "2번째" as the same. Negation ("not A but B"), already-resolved hazards and broken speech are handled by the rules. The extract response lists each event's missing fields (`missing`: location, radius), and a search radius above 3,000 m is rejected.

An optional AI-assisted interpretation for sentences the rules cannot read turns on when `OPENAI_API_KEY` is set; its results always wait for human approval.

## Data and evaluation

The optional backend terrain CLI aligns a numerical DEM to the grid exported by the map and derives slope and a validity mask. See the [terrain CLI](backend/README.md), [Yosemite data catalog](data/catalog/yosemite.md), and [evaluation draft](docs/evaluation.md).

The backend also reproduces the agent-based lost person behavior model of Hashimoto et al. (2022, 2026) in `backend/app/abm_reproduction/`. Random walking, staying put, view enhancing, backtracking, route traveling, and direction traveling are implemented as backend strategies. Decision-point behavior switching and contouring are not implemented yet. Contouring waits for the paper's supplementary definition because the main text gives no threshold. See the [behavior strategy package](backend/app/abm_reproduction/strategies/README.md).

`backend/app/evaluation/compare_ring_abm.py` runs the Ring baseline on every case of the Yosemite ABM experiment and scores both models with the same metrics (recall at fixed search areas, area searched before the find, probability near the find), writing tables and figures. Found points are used only for scoring, and results stay in `data/evaluation/`, which is not committed. See the [backend README](backend/README.md) for the command and metric definitions.

Yosemite start–find location pairs may be used after validating usage terms and usable case matches. Without actual radio records, report-processing and map-update experiments remain separate synthetic scenarios. Results from overseas data must not be presented as validated domestic performance. The radio test sets are split into development and final sets; the final set is measured once after the rules are frozen, with the result and SHA-256 hashes kept. A development gazetteer for Bukhansan is in `data/samples/radio-gazetteer-bukhansan.json`.

Region and grid settings live in `frontend/src/map/regions.ts`. The Bukhansan team demo uses a 10 m grid and prepared trails, waterways, and elevation/slope display images. Place the supplied `trails.geojson`, `waterways.geojson`, `elevation.png`, and `slope.png` in `data/raw/bukhansan-demo/`. ABM modes that use numerical elevation or slope require a separate Bukhansan DEM aligned to this grid at `data/processed/bukhansan-terrain.npz`. Computational cell size and source elevation resolution are separate. Contours are a display layer. Terrain analysis uses numerical elevation data. Keep evaluation targets, including find locations, out of prediction inputs and search extent selection.

Keep raw data, processed results, caches, evaluation data, and secrets out of Git. Keep public synthetic examples in `data/samples/` and record provenance and usage conditions in `data/catalog/`. Code licensing will be agreed by the team.

A case-evaluation tool (`backend/app/radio/case_eval.py`) applies reports in order on top of a model result and measures distance to the find point; its rules are fixed before running and input file SHA-256 hashes are recorded. It is applied to Yosemite case YOSAR-2000-20003861; results are recorded separately after the final measurement.

## Documentation

- [Frontend: running, data sources, and grid conventions](frontend/README.md)
- [Setup](docs/setup.md)
- [Contributing](CONTRIBUTING.md)
- [Shared development rules](AGENTS.md)

Import terrain features as GeoJSON or edit them on the map. In the movement panel, place two corners to draw a rectangle or add at least three vertices and select **Finish polygon** (다각형 완료). Undo the last vertex or cancel before reviewing the access state and saving. Rerun ABM with map access conditions enabled to apply your edits. The result shows whether access conditions were used and the terrain version when available. Export edits as part of the shared model grid package. See the [terrain workflow](backend/README.md#지형과-이동-조건).

Water multipolygons now retain islands and split boundaries. Models can use the shared eight-neighbor movement check with an explicit policy for unknown cells.


Default terrain layers load automatically from the prepared local OSM snapshot. Toggle trails, roads, rivers and water independently. Click a visible feature to block or allow passage, add a reason and apply. Changes and undo history are saved in this browser. Display toggles do not change model inputs. LKP and last-seen time are saved separately. Map display reset preserves these inputs and applied edits.

Prepare `data/raw/yosemite-terrain-v2.geojson` once using the [terrain workflow](backend/README.md#지형과-이동-조건). The dev server serves this file and builds include it as a separate asset when present. Source datasets stay excluded from Git. If it is unavailable, use Retry or advanced data import. A clean checkout needs this preparation. Browser storage is scoped to the site origin and device.

Timeline JSON can include `terrain_revision`. Results missing this value are shown with unverified terrain settings. Changed case inputs or a mismatched terrain revision produce a visible result warning. The distance baseline continues to rank by distance, and the synthetic timeline is available for interface checks.

The screen has a top bar (case summary, work region, map connection), a left rail (Case, Analysis, Search Areas, Field Reports, Access, Measure, Access History, Settings), and a work panel floating over the left of the map. Data imports are in Settings. The top right of the map holds the base map switch and zoom, north-up, home, layers, and display-reset buttons; the legend sits bottom right, and the result status and time slider sit bottom center. Click or keyboard-activate the map marker to inspect last-seen time, elapsed time, result status, and nearby mapped trails and roads. Distances are straight-line measurements to loaded features, not travel times.
