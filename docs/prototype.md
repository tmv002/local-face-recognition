# Diagnostic preview 0.1.0

Use an isolated Home Assistant Container test instance. CI targets 2026.12.2.
Verify the downloaded lfr.zip checksum, inspect its members and place the
local_face_recognition directory under config/custom_components. Restart HA.
Under Settings → Devices & services → Add integration select Local Face
Recognition and an existing camera or image. One entry per source. Select a
binary sensor or input boolean and explicitly enable motion to scan two
seconds after an off-to-on edge. Configure changes motion options.
Reload the entry after renaming a motion trigger.

Press the scan button or use the administrator action below. The status
sensor reports diagnostic_only, dimensions, count and elapsed milliseconds
on success. Busy requests return busy. Errors replace prior measurements.
Images are decoded in memory (JPEG/PNG up to 8 MiB and 12 MP). The source
integration may access its own network. LFR stores no snapshots, performs
no identification and sends no data externally. HA can record sensor history.

```yaml
action: local_face_recognition.scan
data:
  source: camera.example
response_variable: diagnostic
```

Remove all entries before removing the component directory and restarting.
There is no gallery or recognition model in this build.

## LFR Preview

After adding a source, administrators can open LFR Preview from the sidebar.
Use synthetic JPEG or PNG files only. The panel decodes the selected file
in the browser, checks dimensions after decoding, and lets you drag and
compare up to eleven manual regions. No file is submitted to Home Assistant.
This interaction study does not detect faces or apply the crop to scans.
Use Clear to discard the image. Check touch input and desktop pointer input.

## 0.1.1 engine feasibility

A manual or motion scan makes one frame attempt. The service response and
local_face_recognition_scan_completed event share schema_version 1, source,
series_id, frame_id, frame_number, request_id, observed_at (UTC request
start), count, elapsed_ms and status. Errors identify attempts, not stored
images. No biometric decisions, pictures, remote requests or access actions.
The engine protocol accepts immutable request metadata and separate bytes.
The HA container runs offline. A separate CI host checks latest PyPI wheel
tags only. Compatibility still needs dependency and runtime testing.
