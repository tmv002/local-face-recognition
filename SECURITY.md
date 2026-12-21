# Security Policy

## Reporting a vulnerability

If you discover a security issue, please **do not** open a public issue.

Report it privately to the project owner through a secure channel (for
example, the GitHub "Report a vulnerability" flow once enabled, or a direct
message). Provide a clear description, reproduction steps and, if possible,
a patch.

## What we consider sensitive

- Credentials, tokens, private keys, `secrets.yaml`, `fr.conf`, `config.py`.
- Real photos, biometric data, face encodings, gallery/archive contents.
- Production host names, IP addresses, entity IDs, MQTT topics and internal
  paths.
- Any material that could compromise a Home Assistant deployment, a camera,
  a lock or an MQTT broker.

## Security principles

- The integration runs locally and must not send photos or biometrics to any
  remote service.
- Logs, state, diagnostics and events must not contain person names, photos,
  biometric vectors or secrets.
- MQTT compatibility mode must not publish retained door-trigger messages and
  must reject retained or malformed commands.
- Credentials and configuration are never stored in the repository.

## Supported versions

Only the latest released version is supported until the first stable release
is published.
