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

## 0.2.0 functional private prototype

Version 0.2.0 keeps the diagnostic mode as the safe default for existing and
new entries and adds an explicit native mode for a separately assembled private
runtime. The public repository contains no model weights or native binary.
Without `runtime/runtime.json` and its verified runtime files, native mode
loads the config entry with an explicit `runtime_missing`/`unsupported_abi`
status and keeps all settings; it never downloads a model silently.

### Configuration

The config and options flows configure:

- camera or image source, optional motion trigger (`binary_sensor` or
  `input_boolean`) and explicit automatic opt-in;
- engine mode `diagnostic` (default) or `native`;
- YuNet detector resolution `640` (default) or explicit `1280`; there is no
  automatic resolution retry;
- worker mode `economy` (default) or `performance`;
- optional ROI percentages (left/top/right/bottom; full frame by default);
- experimental similarity threshold and candidate margin. They are
  configurable model-specific test controls, not validated production
  defaults; similarity is a cosine score, not a probability. Native mode
  requires an explicitly entered threshold.

Options changes reload the entry and restart its worker between series.
Existing v0.1.x entries migrate to version 2 with source and motion identity
preserved and diagnostic mode, full-frame ROI, YuNet 640 and economy defaults.

### Local gallery

The administrator-only **LFR Gallery** panel (or the
`local_face_recognition/gallery/*` websocket commands) creates people with a
display name and Known or Well Known category, uploads JPEG/PNG reference
photographs, stores multiple references, enables/disables people, removes
references and deletes people. Uploaded photographs are validated and only a
local normalized embedding is stored; raw photographs are not retained by
this prototype. Reference images with zero or multiple detected faces are
rejected (explicit multi-face selection is not implemented yet). No vectors
are returned by gallery listings, entities or events.

The gallery is stored atomically at
`/config/.storage/local_face_recognition/gallery.json`, outside `www` and
outside the integration directory, and is bound to the runtime engine/model
digest and preprocessing metadata. Single-reference recognition uses the
reference vector; multiple references use their normalized centroid.
Deleting a reference or person scrubs the associated active and backup index
records and writes the next generation atomically. Existing gallery data is
retained across HA restart, component update/rollback and HACS removal.

### Recognition and results

Manual `local_face_recognition.scan` and authorized motion rising edges acquire
one frame (5-second acquisition timeout, 8 MiB/12 MP decode limit), apply the
ROI, run YuNet once, align five landmarks, compute a Retail 0095 embedding and
compare against all enabled profiles. Categories never affect ranking;
disabled profiles and candidates below the threshold or margin never expose
an identity. Multiple detected faces are processed without discarding valid
detections; accepted profiles are deduplicated in the result while
`faces_count` and `unknown_count` retain face counts.

Results use the existing metadata fields plus `status` in
`recognized|unknown|nofaces|busy|unavailable|error|diagnostic_only`,
`faces_count`, `unknown_count`, allowed `matches`, processing duration,
`correlation_id` (the request ID) and an optional `reason`. `scan_completed`
fires once per accepted attempt; accepted faces also fire
`person_recognized` and visible unknown faces fire `unknown_detected`.
Entities expose last status, accepted person/category, allowed similarity
score, faces count, processing time, last successful scan and the manual scan
button. Unknown, nofaces and error results clear the visible identity.

Native worker lifecycle:

- economy starts lazily on the first frame and releases the process after the
  series; performance reuses one worker until options/source unload or error;
- one active attempt per source, with explicit `busy` rejection for a second
  request;
- every worker request echoes the 64-byte LFR2 header with series, request
  and frame UUIDs; mismatched, stale or invalid replies are rejected, the
  worker is terminated and the next request recovers;
- runtime checksum, ABI, model digest and execute-bit checks run before the
  worker starts; corrupt or incompatible artifacts never launch inference;
- HA runs worker I/O in an executor while the event loop remains responsive.

Recognition is local and offline, never sends data externally, and is not
physical access control. Do not use a single recognition result as the sole
condition for a lock, call or other access action. MQTT, archives, unknown
grouping, multi-frame K>1 confirmation, remote/cloud modes and full stage 07
gallery UX remain future work.

## 0.1.1 engine feasibility

A manual or motion scan makes one frame attempt. The service response and
local_face_recognition_scan_completed event share schema_version 1, source,
series_id, frame_id, frame_number, request_id, observed_at (UTC request
start), count, elapsed_ms and status. Errors identify attempts, not stored
images. No biometric decisions, pictures, remote requests or access actions.
The engine protocol accepts immutable request metadata and separate bytes.
The HA container runs offline. A separate CI host checks latest PyPI wheel
tags only. Compatibility still needs dependency and runtime testing.

## 0.3.0 Recognition test

With a ready native source, open LFR Gallery → Recognition test. Select JPEG/PNG files,
a folder (including subfolders in supported browsers), paste an image or select a camera
frame. Start sends one image at a time to the connected HA server. Use a trusted connection.
The selected source supplies defaults. ROI is opt-in. Temporary settings apply only to this run.
A separate economy worker reads the current gallery per frame. Avoid changing profiles during
comparisons. No live sensors, scan events or enrollment are updated. Pause and cancel stop
at frame boundaries. Start again repeats the selection. Clear releases the selection and results.
Limits are 8 MiB and 12 MP per image, subject to HA transport limits.
Blue indicates Known, green Well Known and orange unknown. Similarity is not a probability.
Filters select whole images. CSV includes all faces of matching images and may contain names
and basenames. Keep it private. No runtime or weights are included in the public archive.

## 0.3.1 Runtime review

One inference slot per source remains reserved until its executor future ends,
including after cancellation. Native I/O uses a shared detector and embedding
budget of 15 seconds. The budget does not guarantee end-to-end latency for
decoding, process startup, scheduling or shutdown. Enrollment and photo tests
share an administrator slot. A changed gallery generation during inference
invalidates the result. An incompatible model requires compatible references.
The source archive alone still has no native runtime or models.

## 0.4.0 Local history

Open the integration options for each source and enable scan history. All
history and photo switches default to off. Enable recognized, unknown or
no-face pictures separately. A mixed frame requires both recognized and
unknown permissions. An annotated JPEG shows the entire oriented frame,
including bystanders and areas outside the detection ROI. Only detected
boxes are marked. Blue means Known, green Well Known and orange unknown.
Box numbers correspond to the administrator view in LFR Gallery → History.
An unknown score is the closest candidate similarity, never a confirmed name.
Similarity is not a probability. No rejected profile identifiers or templates
are saved. The public scan event contract is unchanged.

The local database per entry lives under /config/.lfr_history. It stores
manual and motion scans including errors. Gallery tests and enrollment do
not enter it. Defaults are 90 days for records, 7 days for images and
1024 MiB of JPEG payload per source. Oldest photos expire first. The DB
also needs space for metadata, indexes and temporary transactions.
Cleanup runs at setup, on access, on writes and hourly while loaded.
Photo revocation removes matching frames. Turning off history or removing
the entry clears the entry archive. Removing a profile does not delete
historical images. Its stored ID is no longer resolved to a name.
Disable history to purge before uninstall. Secure all backups separately.
HA Recorder and automation traces have independent retention policies.

A bounded background queue drops archive jobs under pressure. Check the
status sensor history_errors attribute. Photo encoding and space failures
appear on the record. Neither snapshots nor ranking details are added to
events or sensor states. History is not an audit-grade record of every
motion trigger and does not measure identity accuracy without ground truth.
