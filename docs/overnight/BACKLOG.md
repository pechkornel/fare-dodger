# Backlog

Low findings and follow-ups from the overnight run, 2026-11-29.
- compose.yaml still says image fare-dodger:0.2.0 while the repo is at 0.3.0 (found in feature 0).

## From the feature 0 security review (low)

- `ratelimit.py`: when the limiter is full (4096 keys) it evicts the oldest window, so an
  attacker with many keys can reset a victim's counter. Resume tokens are 128 bits, so this
  is only a limiter bypass. Option: refuse new keys when full.
- `address_key()` does not unwrap NAT64 (`64:ff9b::/96`) or 6to4 (`2002::/16`); unparsable
  peers all share the key `"?"`. Only matters if the server sees those addresses directly.
- Resume and leave share 30 tries a minute per address, so many phones behind one carrier
  NAT can hit "Too many tries" after a network blip. Option: count only failed attempts.
- compose.yaml: no `cap_drop: [ALL]` or `security_opt: [no-new-privileges:true]` for the
  game container.

## From the feature 0 code review (low)

- CHANGELOG links for `[0.3.0]` and `[Unreleased]` compare against `v0.3.0` and `v0.2.0`,
  which are not tagged yet (only `v0.1.0` exists). They work once the owner pushes the tags.
- The `[0.3.0]` section repeats its headings (`### Changed` 5 times, `### Added` 4, `### Fixed`
  3, plus `### Changed (balance)`), carried over from `[Unreleased]`. Could be merged into one
  heading per type.
- No server-level test for an untrusted IPv4-mapped peer (`::ffff:198.51.100.20`); only the
  `address_key` unit test covers that mapping.
