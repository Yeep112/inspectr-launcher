"""The version number appears in several files (the Python launcher, the exe and its .rc,
the macOS app, the user guide) plus the newest section of CHANGELOG.md. This keeps them in step.

  python tools/versions.py                  show every place and whether they agree
  python tools/versions.py --check [X.Y.Z]  exit 1 unless all agree (and equal X.Y.Z if given)
  python tools/versions.py X.Y.Z            write X.Y.Z everywhere (CHANGELOG.md needs its own
                                            "## vX.Y.Z" section with notes; it is checked, not invented)
  python tools/versions.py --notes X.Y.Z    print the CHANGELOG.md notes of that version

Which files and patterns: tools/release.json -> "version_spots".
"""
import json
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
CONFIG = json.loads((ROOT / "tools" / "release.json").read_text(encoding="utf-8"))
SEMVER = re.compile(r"^\d+\.\d+\.\d+$")


def _read(path):
    with open(path, encoding="utf-8", newline="") as f:     # keeps CRLF and a BOM exactly as they are
        return f.read()


def _write(path, text):
    with open(path, "w", encoding="utf-8", newline="") as f:
        f.write(text)


def spots():
    """[(file, pattern, version found or None)]; versions written with commas (the .rc) come back with dots."""
    out = []
    for rel, pattern in CONFIG["version_spots"]:
        m = re.search(pattern, _read(ROOT / rel), re.M)
        out.append((rel, pattern, m.group(1).replace(",", ".") if m else None))
    return out


def changelog_sections():
    """[(version, notes)] newest first, from the '## vX.Y.Z' headings of CHANGELOG.md."""
    text = _read(ROOT / "CHANGELOG.md").replace("\r\n", "\n")
    parts = re.split(r"(?m)^## v(\d+\.\d+\.\d+)[^\n]*\n", text)
    return [(parts[i], parts[i + 1].strip()) for i in range(1, len(parts) - 1, 2)]


def notes(version):
    version = version.strip().lstrip("vV")          # the release workflow passes the tag, e.g. "v1.5.4"
    return next((body for v, body in changelog_sections() if v == version), "")


def problems(expected=None):
    found = spots()
    versions = {v for _, _, v in found}
    errs = [f"{rel}: 找不到版本號（{pat}）" for rel, pat, v in found if v is None]
    want = expected or (found[0][2] if found else None)
    errs += [f"{rel}: {v}（應該是 {want}）" for rel, _, v in found if v is not None and v != want]
    sections = changelog_sections()
    if not sections:
        errs.append("CHANGELOG.md: 沒有任何「## vX.Y.Z」段落")
    else:
        top, body = sections[0]
        if top != want:
            errs.append(f"CHANGELOG.md: 最新一段是 v{top}（應該是 v{want}）")
        if not body or "（寫上" in body:
            errs.append(f"CHANGELOG.md: v{top} 還沒有寫這一版改了什麼")
    if len(versions - {None}) > 1 and not expected:
        errs.insert(0, "版本號不一致：" + "、".join(sorted(v for v in versions if v)))
    return errs


def bump(new):
    if not SEMVER.match(new):
        raise SystemExit(f"版本號要像 1.5.4：{new}")
    for rel, pattern in CONFIG["version_spots"]:
        path = ROOT / rel
        text = _read(path)
        m = re.search(pattern, text, re.M)
        if not m:
            raise SystemExit(f"{rel}: 找不到版本號（{pattern}）")
        value = new.replace(".", ",") if "," in m.group(1) else new
        _write(path, text[:m.start(1)] + value + text[m.end(1):])


def main(argv):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")      # a Windows console may not be UTF-8
    if argv[:1] == ["--notes"]:
        print(notes(argv[1]))
        return 0
    if argv[:1] == ["--check"]:
        errs = problems(argv[1].lstrip("v") if len(argv) > 1 else None)
        for e in errs:
            print("✗", e)
        if not errs:
            print("✓ 版本號一致：", spots()[0][2])
        return 1 if errs else 0
    if argv:
        bump(argv[0].lstrip("v"))
        errs = problems(argv[0].lstrip("v"))
        for e in errs:
            print("✗", e)
        return 1 if errs else 0
    for rel, _, v in spots():
        print(f"{v or '?':>8}  {rel}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
