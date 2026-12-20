#!/usr/bin/env bash
# ALBW.exe's resources (windows/resources.sh, linked by windows/build_windows.sh): the application manifest
# says UTF-8 for the ANSI code page (every narrow Win32 / C-library call then takes and returns UTF-8 paths,
# as the game's Linux code and SDL3 expect), and nothing that changes how the window is scaled
# (no dpiAware / dpiAwareness: SDL3 manages that), how files are written (no requestedExecutionLevel: it would
# turn off UAC file virtualization, which older installs in protected folders rely on), what version checks
# report to SDL3.dll and Mesa in the same process (no supportedOS / compatibility section: untested) or how
# GetTempPath behaves (no longPathAware: with it, GetTempPathA / GetTempPathW / GetTempPath2W never return on
# Windows 11 when TMP is longer than MAX_PATH; checked by a probe, windows/README.md).
# It also carries a VERSIONINFO filled from the VERSION file (product, versions, GPL licence).
# Needs i686-w64-mingw32-windres (MinGW-w64 binutils); skipped without it.
set -euo pipefail
cd "$(dirname "$0")/../.."
command -v i686-w64-mingw32-windres >/dev/null || { echo "[SKIP] win_resources_test: no i686-w64-mingw32-windres"; exit 0; }
TMP=$(mktemp -d)
trap 'rm -rf "$TMP"' EXIT

[[ -f windows/albw.manifest ]] || { echo "win_resources_test: windows/albw.manifest missing" >&2; exit 1; }
[[ -f windows/resources.sh ]] || { echo "win_resources_test: windows/resources.sh missing" >&2; exit 1; }
printf '1.2.3\n' > "$TMP/VERSION"
bash windows/resources.sh "$TMP/res.o" "$TMP/VERSION" >/dev/null

python3 - windows/albw.manifest "$TMP/res.o" <<'PY'
import sys
import xml.etree.ElementTree as ET

manifest_path, obj_path = sys.argv[1], sys.argv[2]
raw = open(manifest_path, 'rb').read()
fail = []
root = ET.fromstring(raw)


def local(tag):
    return tag.rsplit('}', 1)[-1]


found = {}
for el in root.iter():
    found.setdefault(local(el.tag), []).append(el)
acp = [e.text for e in found.get('activeCodePage', [])]
if acp != ['UTF-8']:
    fail.append(f'activeCodePage is {acp}, want [UTF-8]')
# longPathAware is left out: with it (and LongPathsEnabled), GetTempPathA / W / 2W hang when TMP is longer than
# MAX_PATH (Windows 11 10.0.26300), and lx_fmemopen and DLLs in the process ask for the temp path
for bad in ('dpiAware', 'dpiAwareness', 'requestedExecutionLevel', 'trustInfo', 'compatibility', 'supportedOS',
            'maxversiontested', 'longPathAware'):
    if bad in found:
        fail.append(f'{bad} must not be in the manifest')
# only the setting asked for: anything else in windowsSettings changes the process too
extra = sorted({local(c.tag) for ws in found.get('windowsSettings', []) for c in ws} - {'activeCodePage'})
if extra:
    fail.append(f'windowsSettings has {extra}: only activeCodePage')
# the namespace Windows looks the setting up in (a wrong one is silently ignored)
ns = {
    'activeCodePage': 'http://schemas.microsoft.com/SMI/2019/WindowsSettings',
}
for name, uri in ns.items():
    for e in found.get(name, []):
        if not e.tag.startswith('{' + uri + '}'):
            fail.append(f'{name} is in {e.tag.split("}")[0][1:]}, want {uri}')

obj = open(obj_path, 'rb').read()
if raw not in obj:
    fail.append('the manifest is not embedded byte for byte in the resource object')
if fail:
    sys.exit('win_resources_test: ' + '; '.join(fail))
print('win_resources_test: manifest ok (UTF-8 code page; no longPathAware, supportedOS, DPI or execution level)')
PY

# the resource object is a manifest resource (type 24 = RT_MANIFEST, id 1 = the process manifest)
i686-w64-mingw32-windres -J coff -O rc -i "$TMP/res.o" -o "$TMP/res.rc"
grep -qE '^1 24\b' "$TMP/res.rc" || { echo "win_resources_test: no RT_MANIFEST resource with id 1:" >&2; head -5 "$TMP/res.rc" >&2; exit 1; }

# the VERSIONINFO (Properties > Details): numbers and strings from the VERSION file, the GPL named, and no word
# that makes Windows' installer detection ask for administrator rights (the manifest has no execution level)
python3 - "$TMP/res.rc" <<'PY'
import re
import sys

rc = open(sys.argv[1], encoding='utf-8', errors='replace').read()
fail = []
if not re.search(r'^\S+ VERSIONINFO\b', rc, re.M):
    sys.exit('win_resources_test: no VERSIONINFO resource in:\n' + rc[:400])
for key in ('FILEVERSION', 'PRODUCTVERSION'):
    m = re.search(rf'^\s*{key}\s+(\d+),\s*(\d+),\s*(\d+),\s*(\d+)', rc, re.M)
    if not m or m.groups() != ('1', '2', '3', '0'):
        fail.append(f'{key} is {m.groups() if m else None}, want 1,2,3,0')
values = dict(re.findall(r'VALUE\s+"([^"]+)",\s*"([^"]*)"', rc))
for key in ('FileVersion', 'ProductVersion'):
    if values.get(key) != '1.2.3':
        fail.append(f'{key} is {values.get(key)!r}, want 1.2.3')
for key in ('ProductName', 'FileDescription', 'OriginalFilename', 'InternalName', 'CompanyName'):
    if not values.get(key):
        fail.append(f'{key} missing')
if values.get('OriginalFilename') != 'ALBW.exe':
    fail.append(f"OriginalFilename is {values.get('OriginalFilename')!r}, want ALBW.exe")
legal = values.get('LegalCopyright', '')
if not re.search(r'GPL version 2|GPL-2\.0|GPLv2', legal) or 'MIT' in legal:
    fail.append(f'LegalCopyright {legal!r} must name the GNU GPL version 2 (and not MIT)')
for key, val in values.items():
    if key != 'LegalCopyright' and re.search(r'instal|setup|updat|patch', val, re.I):
        fail.append(f'{key} {val!r} has an installer-detection keyword')
if fail:
    sys.exit('win_resources_test: ' + '; '.join(fail))
print('win_resources_test: VERSIONINFO ok (' + ', '.join(f'{k}={v!r}' for k, v in sorted(values.items())) + ')')
PY
# Codex F8 (PR #180): VERSION numbers go into 16-bit FILEVERSION fields as written. A component past 65535 (windres
# keeps its low 16 bits) or with a leading zero (windres reads it as octal: 010 is 8), or a suffix with an
# installer-detection keyword, is refused instead of giving numbers or strings that differ from VERSION
accepted=""
for bad in 1.2 1.2.3.4 1.2.65536 1.010.3 01.2.3 1.2.3-patch 1.2.3+Setup x1.2.3; do
    printf '%s\n' "$bad" > "$TMP/VERSION"
    if bash windows/resources.sh "$TMP/bad.o" "$TMP/VERSION" >/dev/null 2>&1; then accepted+=" $bad"; fi
done
[[ -z $accepted ]] || { echo "win_resources_test: windows/resources.sh accepted VERSION$accepted" >&2; exit 1; }
# the real VERSION: accepted, and its numbers are the ones in the resource
real=$(head -n1 VERSION | tr -d '\r[:space:]')
bash windows/resources.sh "$TMP/real.o" VERSION >/dev/null
i686-w64-mingw32-windres -J coff -O rc -i "$TMP/real.o" -o "$TMP/real.rc"
want=$(printf '%s' "$real" | sed -E 's/^([0-9]+)\.([0-9]+)\.([0-9]+).*/\1,\2,\3,0/')
got=$(sed -nE 's/^[[:space:]]*FILEVERSION[[:space:]]+([0-9]+),[[:space:]]*([0-9]+),[[:space:]]*([0-9]+),[[:space:]]*([0-9]+).*/\1,\2,\3,\4/p' "$TMP/real.rc")
[[ $got == "$want" ]] || { echo "win_resources_test: VERSION $real gives FILEVERSION $got, want $want" >&2; exit 1; }
grep -q "\"FileVersion\", \"$real\"" "$TMP/real.rc" || { echo "win_resources_test: FileVersion string is not $real" >&2; exit 1; }
echo "win_resources_test: ok"
