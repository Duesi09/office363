#!/usr/bin/env python3
"""
msi-register.py — register Office's Click-to-Run products with Wine's Windows Installer.

On Windows, Click-to-Run (App-V) answers Office's Windows Installer queries
(MsiQueryFeatureState, MsiGetComponentPath, MsiProvideQualifiedComponent) virtually.
Under Wine nothing does, so Office finds no spell checker ("MISSING PROOFING TOOLS",
no red underlines) and other optional parts. Office363's ole32 shim already resolves
the empty product code Office passes ("") against *registered* products; this script
registers them, from the manifests Click-to-Run ships in root\\Integration
(C2RManifest.*.xml: product code, features -> components, component key paths and
published/qualified components).

Writes a REGEDIT4 .reg file to stdout (REG_MULTI_SZ as 8-bit hex(7): Wine regedit reads
hex(7) bytes in the encoding of the .reg file). Usage: msi-register.py <compat dir> > out.reg
Embedded in the installer (wine_installer.rs) and run after install/repair.
"""
import glob, os, re, sys, uuid

prefix = sys.argv[1]
drive_c = os.path.join(prefix, "pfx", "drive_c")
office = r"C:\Program Files\Microsoft Office"
root = office + r"\root"

# Candidate locations for each placeholder, most specific first.
PLACES = {
    "SFT_PROGRAM_FILES_X64":        [r"C:\Program Files", root + r"\vfs\ProgramFilesX64"],
    "SFT_PROGRAM_FILES_COMMON_X64": [r"C:\Program Files\Common Files", root + r"\vfs\ProgramFilesCommonX64"],
    "CSIDL_PROGRAM_FILES":          [r"C:\Program Files", r"C:\Program Files (x86)", root + r"\vfs\ProgramFilesX64", root + r"\vfs\ProgramFilesX86"],
    "CSIDL_PROGRAM_FILES_COMMON":   [r"C:\Program Files\Common Files", r"C:\Program Files (x86)\Common Files",
                                     root + r"\vfs\ProgramFilesCommonX64", root + r"\vfs\ProgramFilesCommonX86"],
    "SFT_SYSTEM32_X64":             [r"C:\windows\system32", root + r"\vfs\SystemX64"],
    "CSIDL_SYSTEM":                 [r"C:\windows\system32", root + r"\vfs\SystemX64", root + r"\vfs\System"],
    "CSIDL_FONTS":                  [r"C:\windows\Fonts", root + r"\vfs\Fonts"],
    "SFT_PKG_ROOT":                 [root],
    "CSIDL_WINDOWS":                [r"C:\windows", root + r"\vfs\Windows"],
    "CSIDL_COMMON_APPDATA":         [r"C:\ProgramData", root + r"\vfs\Common AppData"],
}

def unix(winpath):
    p = winpath[3:] if winpath[:3].upper() == "C:\\" else winpath
    return os.path.join(drive_c, *p.split("\\"))

def exists_ci(winpath):
    """Case-insensitive existence check (Wine paths are case-insensitive)."""
    parts = (winpath[3:] if winpath[:3].upper() == "C:\\" else winpath).split("\\")
    cur = drive_c
    for part in parts:
        if not part:
            continue
        nxt = os.path.join(cur, part)
        if os.path.exists(nxt):
            cur = nxt; continue
        try:
            m = [e for e in os.listdir(cur) if e.lower() == part.lower()]
        except OSError:
            return False
        if not m:
            return False
        cur = os.path.join(cur, m[0])
    return True

def resolve(keypath):
    m = re.match(r"%([A-Z0-9_]+)%(.*)", keypath)
    if not m or m.group(1) not in PLACES:
        return None
    rest = m.group(2)
    cands = []
    for base in PLACES[m.group(1)]:
        cands.append(base + rest)
        # Click-to-Run keeps "Microsoft Office\OfficeNN" under "Microsoft Office\root"
        if re.match(r"\\Microsoft Office\\", rest, re.I) and not re.match(r"\\Microsoft Office\\root\\", rest, re.I):
            cands.append(base + re.sub(r"^\\Microsoft Office\\", r"\\Microsoft Office\\root\\", rest, flags=re.I))
    for c in cands:
        if exists_ci(c):
            return c
    return None          # not installed (e.g. an excluded app): leave unregistered

def squash(g):
    h = g.strip("{}").replace("-", "").upper()
    return h[7::-1] + h[11:7:-1] + h[15:11:-1] + "".join(h[i + 1] + h[i] for i in range(16, 32, 2))

B85 = "!$%&'()*+,-.0123456789=?@ABCDEFGHIJKLMNOPQRSTUVWXYZ[]^_`abcdefghijklmnopqrstuvwxyz{}~"
def base85(g):
    b = uuid.UUID(g.strip("{}")).bytes_le
    out = ""
    for i in range(0, 16, 4):
        x = int.from_bytes(b[i:i + 4], "little")
        for _ in range(5):
            out += B85[x % 85]; x //= 85
    return out

def regstr(s):
    return '"' + s.replace("\\", "\\\\").replace('"', '\\"') + '"'

def multisz(items):
    data = "".join(i + "\0" for i in items) + "\0"
    return "hex(7):" + ",".join(f"{b:02x}" for b in data.encode("ascii"))

# ---- read manifests -------------------------------------------------------------------------
products = {}   # code -> {"features": {name: parent}, "fcomp": {feature: [comp]}, "keypath": {comp: path}, "publish": [(pcid, qual, appdata, feature, comp)]}
mdir = unix(root + r"\Integration")
for f in sorted(glob.glob(os.path.join(mdir, "C2RManifest.*.xml"))):
    raw = open(f, "rb").read()
    s = raw.decode("utf-16") if raw[:2] in (b"\xff\xfe", b"\xfe\xff") else raw.decode("utf-8", "replace")
    m = re.search(r'<Package ProductCode="(\{[0-9A-Fa-f-]+\})"', s)
    if not m:
        continue
    p = products.setdefault(m.group(1).upper(), {"features": {}, "fcomp": {}, "keypath": {}, "publish": [], "name": os.path.basename(f)})
    for fm in re.finditer(r'<Feature FeatureId="([^"]+)" Parent="([^"]*)">(.*?)</Feature>', s, re.S):
        p["features"][fm.group(1)] = fm.group(2)
        p["fcomp"].setdefault(fm.group(1), []).extend(c.upper() for c in re.findall(r'ComponentId="(\{[^"]+\})"', fm.group(3)))
    for cm in re.finditer(r'<Component ComponentId="(\{[^"]+\})" KeyPath="([^"]*)"\s*>(.*?)</Component>', s, re.S):
        comp = cm.group(1).upper(); p["keypath"][comp] = cm.group(2)
        for pm in re.finditer(r'<PublishComponent PublishComponentId="(\{[^"]+\})" Qualifier="([^"]*)" AppData="([^"]*)" Feature="([^"]*)"', cm.group(3)):
            p["publish"].append((pm.group(1).upper(), pm.group(2), pm.group(3), pm.group(4), comp))
    for pm in re.finditer(r'<PublishComponent PublishComponentId="(\{[^"]+\})" Qualifier="([^"]*)" AppData="([^"]*)" ComponentId="(\{[^"]+\})"[^>]*?Feature="([^"]*)" KeyFile="([^"]*)"', s):
        comp = pm.group(4).upper()
        p["keypath"].setdefault(comp, pm.group(6))
        p["publish"].append((pm.group(1).upper(), pm.group(2), pm.group(3), pm.group(5), comp))

# ---- emit registry ---------------------------------------------------------------------------
HKLM = "HKEY_LOCAL_MACHINE\\Software"
UD = HKLM + "\\Microsoft\\Windows\\CurrentVersion\\Installer\\UserData\\S-1-5-18"
out = ["REGEDIT4", ""]
published = {}   # pcid -> {qualifier: [descriptors]}
stats = {"products": 0, "components": 0, "published": 0}
for code, p in products.items():
    sq = squash(code)
    paths = {c: resolve(k) for c, k in p["keypath"].items()}
    present = {c: v for c, v in paths.items() if v}
    if not present:
        continue
    stats["products"] += 1
    out += [f"[{HKLM}\\Classes\\Installer\\Products\\{sq}]",
            f'"ProductName"={regstr("Microsoft Office Click-to-Run " + p["name"])}',
            f'"PackageCode"={regstr(squash(code))}', '"Language"=dword:00000409',
            '"Version"=dword:10000000', '"Assignment"=dword:00000001', '"AdvertiseFlags"=dword:00000184', ""]
    out += [f"[{HKLM}\\Classes\\Installer\\Features\\{sq}]"]
    for feat, parent in p["features"].items():
        out.append(f"{regstr(feat)}={regstr(parent)}")
    out += ["", f"[{UD}\\Products\\{sq}\\InstallProperties]",
            f'"DisplayName"={regstr("Microsoft Office Click-to-Run " + p["name"])}', '"DisplayVersion"="16.0"',
            '"WindowsInstaller"=dword:00000001', f'"InstallLocation"={regstr(root)}', '"LocalPackage"=""', ""]
    out += [f"[{UD}\\Products\\{sq}\\Features]"]
    for feat, comps in p["fcomp"].items():
        enc = "".join(base85(c) for c in comps if c in present)
        out.append(f"{regstr(feat)}={regstr(enc)}")
    out.append("")
    for comp, path in present.items():
        stats["components"] += 1
        out += [f"[{UD}\\Components\\{squash(comp)}]", f"{regstr(sq)}={regstr(path)}", ""]
    for pcid, qual, appdata, feat, comp in p["publish"]:
        if comp in present and feat in p["features"]:
            published.setdefault(pcid, {}).setdefault(qual, []).append(base85(code) + feat + ">" + base85(comp) + appdata)
for pcid, quals in published.items():
    out.append(f"[{HKLM}\\Classes\\Installer\\Components\\{squash(pcid)}]")
    for qual, descs in quals.items():
        stats["published"] += 1
        out.append(f"{regstr(qual)}={multisz(descs)}")
    out.append("")
print("\r\n".join(out))
print(f"products={stats['products']} components={stats['components']} published={stats['published']}", file=sys.stderr)
