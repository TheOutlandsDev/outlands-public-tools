# Triage saved hardware incidents offline

Replay a saved Windows event batch, normalize only the newly selected payloads, and follow a fictional driver incident through recovery. Then check CPU, storage, and GPU readings from a separate fictional sensor snapshot. The exercise uses temporary files and makes no live event log or hardware calls.

## Download and verify the release ZIPs

Put these four ZIPs in an `archives` directory beside [exercise.py](exercise.py). Compare each SHA‑256 before extracting. Use `Get-FileHash -Algorithm SHA256 <zip-path>` in PowerShell or `sha256sum <zip-path>` on Ubuntu.

| Tool | Release ZIP and SHA‑256 |
| --- | --- |
| [Windows Event Cursor Replay](https://theoutlandsdev.github.io/outlands-public-tools/?tool=windows-event-cursor-replay) | [windows-event-cursor-replay-0.1.0.zip](https://github.com/TheOutlandsDev/outlands-public-tools/releases/download/windows-event-cursor-replay-v0.1.0/windows-event-cursor-replay-0.1.0.zip)<br>`c18dbcc1e866a78a0a3ff4b506918ea30f801ee05fba7e1d6037f6a3be2efd03` |
| [Windows Hardware Event Payload Parser](https://theoutlandsdev.github.io/outlands-public-tools/?tool=windows-hardware-event-payload-parser) | [windows-hardware-event-payload-parser-0.1.0.zip](https://github.com/TheOutlandsDev/outlands-public-tools/releases/download/windows-hardware-event-payload-parser-v0.1.0/windows-hardware-event-payload-parser-0.1.0.zip)<br>`c2ad7e263c2441db75885cb65e312cdd87cd7782be9e7a2c39c05f494239d0f7` |
| [Hardware Event Diagnostic Assessor](https://theoutlandsdev.github.io/outlands-public-tools/?tool=hardware-event-diagnostic-assessor) | [hardware-event-diagnostic-assessor-0.1.0.zip](https://github.com/TheOutlandsDev/outlands-public-tools/releases/download/hardware-event-diagnostic-assessor-v0.1.0/hardware-event-diagnostic-assessor-0.1.0.zip)<br>`e0f9841029832f7f4e80be9b855446d960f21af5022b0b5ba32848d175b59f70` |
| [Thermal Incident Classifier](https://theoutlandsdev.github.io/outlands-public-tools/?tool=thermal-incident-classifier) | [thermal-incident-classifier-0.1.0.zip](https://github.com/TheOutlandsDev/outlands-public-tools/releases/download/thermal-incident-classifier-v0.1.0/thermal-incident-classifier-0.1.0.zip)<br>`82cd14600e60e54f4cac581ca32363515a11dbceb993ee5c6db7c6e0af13c647` |

## Run the exercise

Use x64 CPython **3.12.16 or 3.15.2** on Windows or Ubuntu. All four tools use the Python standard library.

From the directory containing `exercise.py`, run this command with your chosen interpreter.

~~~text
python -B exercise.py --archives archives
~~~

On Ubuntu, substitute `python3` if it selects the intended interpreter. The exercise verifies all four ZIP hashes before opening any archive. It prints JSON with `"status": "PASS"` when these checks succeed.

- **Replay and normalize.** The cursor skips System record 101 and admits Application record 101, which has the same record number in a different channel. It also admits System records 102 and 103. The exercise joins the selected identities back to the saved payloads by channel and record ID, then normalizes the driver, storage, and application events. Replaying the same batch with the returned cursor yields zero new records.
- **Assess the driver event.** The exercise passes the normalized driver event into `DiagnosticEngine` with a two-sample recovery threshold. Its assessment goes from active to monitoring to resolved, and the report records that no automatic action was taken.
- **Check thermal boundaries.** The sensor fixture reports a CPU warning at 75 °C, a storage critical incident at its configured 60 °C boundary, and a GPU critical incident at 88 °C. It skips the static `TjMax` value. Readings just below the boundaries have lower severity or no incident, and the classifier rejects inverted thresholds.

The cursor report contains event identities and timestamps. The original saved payload supplies the provider and message fields needed for normalization. Run the parser and assessor in their respective extracted directories, since both provide a separate `sentinel_monitor` package.

## Call each tool on its own

Run commands from the corresponding extracted ZIP directory. The machine-readable install plan has the release hashes, exact arguments, and expected results for each card. [Install plan](../install-plan.json)

| Tool | Bundled example | Expected result |
| --- | --- | --- |
| Windows Event Cursor Replay | `python -B windows_event_cursor_replay.py --cursor examples/cursor.json --events examples/events.json --observed-at 2020-01-02T08:00:00Z` | Exit 0 and two previously unseen records in time order. |
| Windows Hardware Event Payload Parser | `python -B -m sentinel_monitor --input examples/events.json` | Exit 0 and four normalized events, including the cleaned corrected-hardware message. |
| Hardware Event Diagnostic Assessor | Run the Python API example on the project card. | The fictional driver event resolves after two clean samples. |
| Thermal Incident Classifier | `python -B thermal_incidents.py examples/thermal-snapshot.json --thresholds examples/thresholds.json` | Exit 0 and three incidents at the specified boundaries. |
