# Buildfile Doctor

A Linux host tool that checks a QNX OS image buildfile (the mkifs `.build`
format used to assemble a QNX boot image) for mistakes that otherwise only
show up at boot time. Built for the QNX Global Hackathon, Developer Tooling
& Host Tools category.

## What it catches

- Duplicate target paths in the image (E002)
- Targets that are not absolute paths (E003)
- `perms` values that are not valid octal modes (E004)
- `uid` / `gid` values outside 0..65535 (E005)
- Script or content blocks that are never closed, or a stray `}` (E006)
- Unterminated attribute blocks and malformed `+script` lines (E001)
- No `procnto` binary in the image, so it cannot boot (W001)
- Source files named in the buildfile that are missing on disk (W002)

It understands the parts of the buildfile grammar that make it QNX-specific:
attribute blocks such as `[uid=0 gid=0 perms=0755 type=link]`, section headers
such as `[virtual=x86_64,bios +compress]`, startup scripts written as
`+script = { ... }`, and inline content blocks such as `.bootstrap = { ... }`.

## Run it

Python 3, standard library only. No install step.

```shell
python3 buildfile_doctor.py examples/valid.build --no-source-check
python3 buildfile_doctor.py examples/broken.build --no-source-check
python3 buildfile_doctor.py path/to/image.build --root /path/to/sysroot --json
```

Exit codes: 0 = no errors, 1 = errors found, 2 = buildfile unreadable.
Relative source paths resolve against the buildfile's own directory unless
`--root` says otherwise. `--no-source-check` skips the on-disk source check.

## Tests

```shell
python3 -m unittest
```

## QNX connection and build notes

- Target platform: QNX SDP 8.0 (QNX Everywhere) buildfiles, as consumed by
  `mkifs`. The tool itself runs on the Linux host, which the hackathon rules
  allow for the Developer Tooling & Host Tools category: a host tool that
  analyzes software targeting QNX 8.0.
- Still to verify before submission: run `mkifs` from QNX SDP 8.0 over the
  example buildfiles to confirm the parser agrees with the real tool, and
  boot the valid example image under QEMU. Both need a myQNX account for the
  free SDP 8.0 download.
- License: MIT (see LICENSE).
