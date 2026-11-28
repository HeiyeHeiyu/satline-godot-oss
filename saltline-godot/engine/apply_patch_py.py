#!/usr/bin/env python3
"""Pure-Python unified-diff applier (subset) with no external dependencies.

Handles the Godot Saltline patch format:
  --- a/path
  +++ b/path
  @@ -old_start,old_count +new_start,new_count @@
   context / -deleted / +added lines

Applies hunks relative to `base_dir`. Verifies context strictly and fails
loudly on any mismatch. Supports multiple hunks per file and files with no
trailing newline.
"""
import re
import sys
from pathlib import Path


def apply_patch(base_dir: Path, patch_text: str) -> None:
    lines = patch_text.splitlines()
    i = 0
    hunk_re = re.compile(r"@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")

    while i < len(lines):
        line = lines[i]
        if not line.startswith("--- "):
            i += 1
            continue

        # Parse file headers.
        old_header = line[4:]
        if old_header == "/dev/null":
            raise SystemExit("New-file patches (/dev/null) are not supported")
        if not lines[i + 1].startswith("+++ "):
            raise SystemExit(f"Malformed patch near: {line}")

        # --- a/path -> path (strip a/ prefix)
        target = old_header[2:] if old_header.startswith("a/") else old_header
        file_path = base_dir / target
        if not file_path.exists():
            raise SystemExit(f"Patch target does not exist: {file_path}")
        # Preserve original line endings (use newline="" to avoid universal
        # newline translation; manifest hashes were computed on LF bytes).
        with file_path.open("r", encoding="utf-8", newline="") as fh:
            src = fh.read().splitlines(keepends=True)
        i += 2

        result = []
        src_pos = 0  # 0-based index into src

        while i < len(lines) and lines[i].startswith("@@"):
            m = hunk_re.match(lines[i])
            if not m:
                raise SystemExit(f"Bad hunk header: {lines[i]}")
            old_start = int(m.group(1)) - 1
            old_count = int(m.group(2)) if m.group(2) is not None else 1

            if old_start < src_pos:
                raise SystemExit(f"Overlapping/out-of-order hunks in {target}")

            # Copy untouched lines before the hunk.
            result.extend(src[src_pos:old_start])
            src_pos = old_start
            end_pos = old_start + old_count
            i += 1

            hunk_old_seen = 0
            while i < len(lines) and not lines[i].startswith("@@") and not lines[i].startswith("--- "):
                h = lines[i]
                if h == "" or h.startswith("\\ No newline"):
                    i += 1
                    continue
                tag, content = h[0], h[1:]
                if tag == " ":
                    if src_pos >= len(src) or src[src_pos].rstrip("\n\r") != content:
                        raise SystemExit(
                            f"Context mismatch in {target} at source line {src_pos + 1}:\n"
                            f"  expected {content!r}\n  got      {src[src_pos].rstrip() if src_pos < len(src) else '<EOF>'!r}"
                        )
                    result.append(src[src_pos])
                    src_pos += 1
                    hunk_old_seen += 1
                elif tag == "-":
                    if src_pos >= len(src) or src[src_pos].rstrip("\n\r") != content:
                        raise SystemExit(
                            f"Deletion mismatch in {target} at source line {src_pos + 1}:\n"
                            f"  expected {content!r}\n  got      {src[src_pos].rstrip() if src_pos < len(src) else '<EOF>'!r}"
                        )
                    src_pos += 1
                    hunk_old_seen += 1
                elif tag == "+":
                    result.append(content + "\n")
                else:
                    raise SystemExit(f"Unexpected patch line in {target}: {h!r}")
                i += 1

            if hunk_old_seen != old_count:
                raise SystemExit(
                    f"Hunk old-line count mismatch in {target}: "
                    f"expected {old_count}, saw {hunk_old_seen}"
                )

        result.extend(src[src_pos:])
        with file_path.open("w", encoding="utf-8", newline="") as fh:
            fh.write("".join(result))


if __name__ == "__main__":
    if len(sys.argv) != 3:
        print("Usage: apply_patch_py.py <base_dir> <patch_file>", file=sys.stderr)
        raise SystemExit(2)
    apply_patch(Path(sys.argv[1]), Path(sys.argv[2]).read_text(encoding="utf-8"))
    print("patch applied")
