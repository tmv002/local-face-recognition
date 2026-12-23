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
