# Replay telemetry degradation and recovery offline

Use four tools to review a stale collector, follow its incident through recovery, and export the evidence that remains usable. The exercise uses fictional observations in a temporary directory. The replay uses temporary SQLite. The tools make no live collector or service calls.

## Download and verify the release ZIPs

Put these four ZIPs in an `archives` directory beside [exercise.py](exercise.py). Compare each SHA‑256 before extracting. Use `Get-FileHash -Algorithm SHA256 <zip-path>` in PowerShell or `sha256sum <zip-path>` on Ubuntu.

| Tool | Release ZIP and SHA‑256 |
| --- | --- |
| [Telemetry Refresh Recovery Preview](https://theoutlandsdev.github.io/outlands-public-tools/?tool=telemetry-refresh-recovery-preview) | [telemetry-refresh-recovery-preview-0.1.0.zip](https://github.com/TheOutlandsDev/outlands-public-tools/releases/download/telemetry-refresh-recovery-preview-v0.1.0/telemetry-refresh-recovery-preview-0.1.0.zip)<br>`db3b9631ffeab7cee97ccb8a95ca51a7bb5870366f14f7e34b0cc0509db50a07` |
| [Telemetry Source Freshness Classifier](https://theoutlandsdev.github.io/outlands-public-tools/?tool=telemetry-source-freshness-classifier) | [telemetry-source-freshness-classifier-0.1.0.zip](https://github.com/TheOutlandsDev/outlands-public-tools/releases/download/telemetry-source-freshness-classifier-v0.1.0/telemetry-source-freshness-classifier-0.1.0.zip)<br>`f401b97a8281fcf62bcd542c44271f24df479bc75f87a48d82cd445707204357` |
| [Telemetry Incident Lifecycle Replay](https://theoutlandsdev.github.io/outlands-public-tools/?tool=telemetry-incident-lifecycle-replay) | [telemetry-incident-lifecycle-replay-0.1.0.zip](https://github.com/TheOutlandsDev/outlands-public-tools/releases/download/telemetry-incident-lifecycle-replay-v0.1.0/telemetry-incident-lifecycle-replay-0.1.0.zip)<br>`55bed3bc9fd02e708e5dc91225fc6ec075239dbb539dc128f68e377b8153c943` |
| [Availability Evidence Exporter](https://theoutlandsdev.github.io/outlands-public-tools/?tool=availability-evidence-exporter) | [availability-evidence-exporter-0.1.0.zip](https://github.com/TheOutlandsDev/outlands-public-tools/releases/download/availability-evidence-exporter-v0.1.0/availability-evidence-exporter-0.1.0.zip)<br>`8e395a6bdeb9ed18d32ae2fd15fbfc6944854b2de05684c2d587f58eb6a3491e` |

## Run the exercise

Use x64 CPython **3.12.16 or 3.15.2** on Windows or Ubuntu. All four tools use the Python standard library, including SQLite for the incident replay.

From the directory containing `exercise.py`, run the command using your selected Python interpreter.

~~~text
python -B exercise.py --archives archives
~~~

On Ubuntu, substitute `python3` if that selects the intended interpreter. The exercise verifies every ZIP hash before opening any archive and prints JSON with `"status": "PASS"` when these checks succeed.

- **Refresh preview.** The saved timeout retains the last good sample, shows a warning, and previews a retry after 10 seconds. The first failure shows a critical status. A closed dashboard has no retry delay.
- **Freshness and replay.** The stale system collector and the unavailable storage collector emit distinct warnings. The exercise passes the five saved candidate fields into the replay and acknowledges the system warning using the classifier's fingerprint. The system incident moves from active to monitoring to resolved after two observations where that warning is absent. Clearing resolved incidents removes it and preserves the active storage warning. Non-increasing timestamps are rejected.
- **Evidence export.** The stale system snapshot produces null disk and temperature readings, an unavailable quarantine state, and an empty hardware-event category list. Reordering the check result's object keys preserves its SHA‑256 digest. Changing a metric value changes the digest. The signal report carries the digest without the raw result.

The preview describes what a dashboard would display. The replay uses saved observations and highlights the effect of acknowledgement and cleanup. The export summarizes evidence from the supplied snapshot.

## Call each tool on its own

Run from the corresponding extracted ZIP folder. The machine-readable install plan contains the same asset hashes, CLI arguments, and expected results. [Install plan](../install-plan.json)

| Tool | Bundled example | Expected result |
| --- | --- | --- |
| Refresh Recovery Preview | `python -B telemetry_refresh_recovery.py examples/refresh-timeout.json` | Exit 0, a retained sample, and a 10-second retry preview. |
| Source Freshness Classifier | `python -B telemetry_source_freshness.py examples/source-health.json` | Exit 0 and warnings for the stale inventory and unavailable storage collectors. |
| Incident Lifecycle Replay | `python -B telemetry_incident_replay.py examples/incident-lifecycle.json` | Exit 0, SQLite integrity check `ok`, and resolved-only cleanup in the recorded sequence. |
| Availability Evidence Exporter | `python -B -m availability_evidence --input examples/availability.json` | Exit 0, fresh safety measurements, and a hash for the fictional check result. |
