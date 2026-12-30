# Read-only diagnostic project

Keep Windows reader tools and the dashboard in sibling directories.
Use Ubuntu WSL for development. Follow the [reader guide](e46modern/docs/vehicle/ms43-reader.md)
and [cable checklist](e46modern/docs/vehicle/first-contact-checklist.md).

- Only the human operator may open a serial port, perform first contact or
  run a live mode. Agents must never operate the car or launch live UI actions.
  Use synthetic tests, help and offline reports only.
- Keep IDENT first, fixed read plans, interactive confirmations and stop
  conditions. No arbitrary requests, retries, fault clearing, adaptations,
  actuator tests, coding, programming or flashing.
- Never commit or upload private reports, vehicle records, credentials,
  VINs, screenshots, owner information, proprietary software or firmware.
- Preserve the verified checksums. Investigate differences before updating
  the inventory. See the [root guide](README.md) for offline tests.
