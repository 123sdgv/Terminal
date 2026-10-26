"""Strict single-file unified-diff validation and application for M34.

The parser intentionally supports only UTF-8 text files and ordinary unified
hunks. Binary patches, rename metadata, mode changes, combined diffs and fuzzy
matching are rejected. This keeps formal workspace writes deterministic and
hash-verifiable.
"""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
import re
from pathlib import PurePosixPath


_HUNK_RE = re.compile(
    r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@(?: .*)?$"
)


class UnifiedPatchError(ValueError):
    """Raised when a patch is malformed, ambiguous, or does not match baseline."""


@dataclass(frozen=True, slots=True)
class UnifiedPatchResult:
    operation: str
    relative_path: str
    before_bytes: bytes | None
    after_bytes: bytes | None
    before_sha256: str | None
    after_sha256: str | None


def sha256_bytes(value: bytes | None) -> str | None:
    if value is None:
        return None
    return hashlib.sha256(value).hexdigest()


def _header_name(line: str, prefix: str) -> str:
    if not line.startswith(prefix):
        raise UnifiedPatchError(f"Unified diff is missing {prefix.strip()} header.")
    raw = line[len(prefix) :].split("\t", 1)[0].strip().replace("\\", "/")
    if raw == "/dev/null":
        return raw
    if raw.startswith(("a/", "b/")):
        raw = raw[2:]
    raw = raw.lstrip("./")
    path = PurePosixPath(raw)
    if not raw or path.is_absolute() or ".." in path.parts:
        raise UnifiedPatchError("Unified-diff header escaped the authorized workspace.")
    return raw


def _decode_utf8(value: bytes, *, label: str) -> str:
    try:
        return value.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise UnifiedPatchError(f"{label} is not valid UTF-8 text.") from exc


def _line_ending(original: bytes | None, diff_text: str) -> str:
    if original:
        if b"\r\n" in original:
            return "\r\n"
        if b"\r" in original and b"\n" not in original:
            return "\r"
    if "\r\n" in diff_text:
        return "\r\n"
    return "\n"


def apply_single_file_unified_diff(
    *,
    relative_path: str,
    original_bytes: bytes | None,
    unified_diff: str,
) -> UnifiedPatchResult:
    """Apply one exact unified diff without fuzzing or implicit path changes."""

    if not unified_diff or len(unified_diff.encode("utf-8")) > 1_048_576:
        raise UnifiedPatchError("Unified diff must contain 1..=1048576 UTF-8 bytes.")

    normalized_target = relative_path.replace("\\", "/").lstrip("./")
    target = PurePosixPath(normalized_target)
    if not normalized_target or target.is_absolute() or ".." in target.parts:
        raise UnifiedPatchError("Patch target must stay inside the authorized workspace.")

    raw_lines = unified_diff.splitlines()
    if len(raw_lines) < 3:
        raise UnifiedPatchError("Unified diff is incomplete.")
    old_name = _header_name(raw_lines[0], "--- ")
    new_name = _header_name(raw_lines[1], "+++ ")
    for name in (old_name, new_name):
        if name != "/dev/null" and name != normalized_target:
            raise UnifiedPatchError("Unified-diff headers do not match the selected file.")
    if old_name == "/dev/null" and new_name == "/dev/null":
        raise UnifiedPatchError("A patch cannot create and delete /dev/null.")

    operation = "create" if old_name == "/dev/null" else "delete" if new_name == "/dev/null" else "modify"
    if operation == "create" and original_bytes is not None:
        raise UnifiedPatchError("Create patch conflicts because the target already exists.")
    if operation in {"modify", "delete"} and original_bytes is None:
        raise UnifiedPatchError("Modify/delete patch conflicts because the target is missing.")

    original_text = "" if original_bytes is None else _decode_utf8(original_bytes, label="Target file")
    # Work with logical lines. Newline style is restored after exact hunk matching.
    original_lines = original_text.replace("\r\n", "\n").replace("\r", "\n").splitlines()
    original_has_final_newline = original_text.endswith(("\n", "\r"))

    output: list[str] = []
    cursor = 0
    index = 2
    new_has_final_newline = True
    saw_hunk = False

    while index < len(raw_lines):
        line = raw_lines[index]
        if not line:
            raise UnifiedPatchError("Unexpected blank line outside a unified-diff hunk.")
        match = _HUNK_RE.match(line)
        if match is None:
            raise UnifiedPatchError(f"Unsupported unified-diff metadata or malformed hunk: {line[:120]}")
        saw_hunk = True
        old_start = int(match.group(1))
        old_count = int(match.group(2) or "1")
        new_count = int(match.group(4) or "1")
        old_index = 0 if old_start == 0 else old_start - 1
        if old_index < cursor or old_index > len(original_lines):
            raise UnifiedPatchError("Unified-diff hunk position does not match the baseline.")
        output.extend(original_lines[cursor:old_index])
        cursor = old_index
        index += 1
        consumed_old = 0
        produced_new = 0
        last_prefix: str | None = None

        while index < len(raw_lines) and not raw_lines[index].startswith("@@ "):
            item = raw_lines[index]
            if item.startswith(("--- ", "+++ ")):
                raise UnifiedPatchError("M34 accepts exactly one file pair per patch.")
            if item == r"\ No newline at end of file":
                if last_prefix is None:
                    raise UnifiedPatchError("No-newline marker does not follow a hunk line.")
                if last_prefix in {" ", "+"}:
                    new_has_final_newline = False
                index += 1
                continue
            if not item or item[0] not in {" ", "+", "-"}:
                raise UnifiedPatchError("Malformed unified-diff hunk line.")
            prefix, content = item[0], item[1:]
            last_prefix = prefix
            if prefix == " ":
                if cursor >= len(original_lines) or original_lines[cursor] != content:
                    raise UnifiedPatchError("Patch context does not match the current baseline.")
                output.append(content)
                cursor += 1
                consumed_old += 1
                produced_new += 1
            elif prefix == "-":
                if cursor >= len(original_lines) or original_lines[cursor] != content:
                    raise UnifiedPatchError("Patch removal does not match the current baseline.")
                cursor += 1
                consumed_old += 1
            else:
                output.append(content)
                produced_new += 1
            index += 1

        if consumed_old != old_count or produced_new != new_count:
            raise UnifiedPatchError("Unified-diff hunk counts do not match its content.")

    if not saw_hunk:
        raise UnifiedPatchError("Unified diff contains no hunks.")
    output.extend(original_lines[cursor:])

    if operation == "delete":
        after_bytes = None
    else:
        ending = _line_ending(original_bytes, unified_diff)
        result_text = ending.join(output)
        # If a diff does not explicitly remove the final newline, preserve/create it.
        if output and new_has_final_newline:
            result_text += ending
        elif not output:
            result_text = ""
        after_bytes = result_text.encode("utf-8")

    return UnifiedPatchResult(
        operation=operation,
        relative_path=normalized_target,
        before_bytes=original_bytes,
        after_bytes=after_bytes,
        before_sha256=sha256_bytes(original_bytes),
        after_sha256=sha256_bytes(after_bytes),
    )
