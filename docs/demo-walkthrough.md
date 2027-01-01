# Reproduce a sensor investigation

Run the [README commands](../README.md). No PDF download or model is required for the following first pass. [sensor.xml](../demo/sensor.xml) and [sensor.png](../demo/sensor.png) are the existing illustrative project example. The board is not a manufactured reference design.

1. Open Visual studio and load the sensor demo. The browser uploads the XML and original PNG, loads an explicitly fixture-approved [reference transcription](../demo/reference.png), imports [BOM roles](../demo/sensor-bom.csv) and [samples](../demo/samples.csv), and requests the hash-locked fixture provider. Only the bundled demonstration uses automatic fixture approval. The initial review queue has three proposed identities.
2. Read each highlighted reference. Confirm U7, VDD and U9 against their respective boxes. The order depends on region ID. A repeated launch retains corrections. Select a pending or rejected entry to reconsider it. To fix a box, select it, choose Draw box, drag over the correct bounds, set Link to and confirm. Use New region first to add an independent box. A repeated part or a box containing multiple reference tokens requires a manual choice. Reject a spurious detection.
3. Select U9. Inspect pin 2 V+ on VDD, pin 3 ALERT on /ALERT and the measurement history. Zoom in, drag the background to pan and click the percentage to reset. Ask “Highlight all voltage regulators” or “Show every component connected to VDD”. U7 is identified by the imported role. Ask “What could be affected if U7 loses power?” to see U7 → VDD → U9.
4. Ask “Which components are outside their voltage ranges?” after selecting each reading. Expand verify_voltage in Execution trace and inspect its input ID, limits and result. The demo uses a transcription of [TI TMP116 SBOS740A §6.3, p.4](https://www.ti.com/lit/ds/symlink/tmp116.pdf#page=4). The displayed limits apply to free-air temperature.

| Sample | U9 | Interpretation |
|---|---|---|
| A · Nominal | [PASS](screens/PASS.png) | 2 V at 25 °C is inside 1.9–5.5 V |
| B · Droop | [FAIL](screens/FAIL.png) | 1800 mV at 85 °C is 100 mV below the lower limit |
| C · No ambient | [UNKNOWN](screens/UNKNOWN.png) | 2 V lacks an applicability temperature |

5. Click the [highlighted citation](screens/citation.png), return to the diagram, then Export JSON. FAIL means the supplied reading violates the reviewed window. It cannot prove damage or explain a thermal root cause.

## Use the manufacturer's actual page

Download the linked PDF separately. In Sources upload it with the original HTTPS URL, focus page 4 and automatic revision detection. Verify document revision SBOS740A, V+ bounds, free-air conditions and page box against the original. Enter a reviewer and approve. In Visual studio change Spec revision from DEMO-A to SBOS740A. Select U9 or rerun the question. Clicking the new citation opens the original rasterized page and centers its region. Playwright exercises both sources. A changed revision must be checked independently.

## Use your own project

Upload and approve an XML D/E export with clear pin functions and roles. Upload a PNG or JPEG under the same board revision. Choose both and Open pair. Use Locate with OCR or a configured visual provider, or draw manually. PCB photos can be inspected as images. No copper tracing is implied. Use Import CSV for BOM and measurements following the example headers. Accepted BOM roles are regulator, converter, load and other. Correct mismatches before import. Approve the relevant PDF and select a rail and sample before running checks.

## Investigating an Intermittent Power Rail Failure

1. Run `make demo` and open [Live Testing](http://127.0.0.1:8000/workbench/#live). Leave Offline demo selected. **Load live demo** loads the reviewed example board and page-one DEMO-A transcription. It creates a synthetic session. No hardware participates.
2. Inspect U7 → VDD → U9 on the right. Click U9 to narrow the display to TMP116 V+ pin 2. The XML supplies topology. The simulator supplies the voltages. The design window is unknown.
3. **Start** and observe three traces. Normal readings pass the direct load check. **Freeze view** holds the display while acquisition continues. Drag a frozen trace to pan. **Jump to latest** returns to acquisition.
4. **Trigger droop**. Red markers show failed frames below the applicable minimum. After debounce the incident opens and an automatic investigation runs. **Inspect** freezes around its first failure. **Evidence** opens the exact source page. Return via **Live Testing**. The potential load is U9. Its failure has not been established.
5. **Acknowledge**, then ask “Did temperature rise before the drop?” Open **Engineer notes** first to add test context. The next finding lists it as not measured. Expand Tool results to inspect arguments, measurements, review context and retrieval. **Pause auto AI** only affects automatic analysis. During a running job choose **Cancel AI** or type another question and **Redirect**. Offline jobs often finish too quickly for manual interruption. To see a real model request, set RAIL_LENS_CHAT_MODEL to an installed Ollama model before server startup, select local processing before creating a fresh session and repeat. The model chooses extra read-only tools and the next check. Tool results marks those calls as chosen by model. The provider line reports fallback.
6. **Recover** restores normal input. Wait for RECOVERED and **Resolve**. Select intermittent for repeated faults or missing to see UNKNOWN. **Stop** acquisition. **Replay incident** starts just before its first event. **Exit replay** returns to the stored session. Export HTML for reading or JSON for the complete timeline. Both include only events committed at export start.

![Live voltage droop and investigation](screens/live.png)
