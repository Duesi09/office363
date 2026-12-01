#!/usr/bin/env python3
"""
msi-register.py -- register Office's Click-to-Run products with Wine's Windows Installer.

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
import glob
import os
import re
import sys
import uuid
import xml.etree.ElementTree as ET

OFFICE = r"C:\Program Files\Microsoft Office"
ROOT = OFFICE + r"\root"

# Candidate locations for each placeholder, most specific first.
PLACES = {
    "SFT_PROGRAM_FILES_X64":        [r"C:\Program Files", ROOT + r"\vfs\ProgramFilesX64"],
    "SFT_PROGRAM_FILES_COMMON_X64": [r"C:\Program Files\Common Files", ROOT + r"\vfs\ProgramFilesCommonX64"],
    "CSIDL_PROGRAM_FILES":          [r"C:\Program Files", r"C:\Program Files (x86)", ROOT + r"\vfs\ProgramFilesX64", ROOT + r"\vfs\ProgramFilesX86"],
    "CSIDL_PROGRAM_FILES_COMMON":   [r"C:\Program Files\Common Files", r"C:\Program Files (x86)\Common Files",
                                     ROOT + r"\vfs\ProgramFilesCommonX64", ROOT + r"\vfs\ProgramFilesCommonX86"],
    "SFT_SYSTEM32_X64":             [r"C:\windows\system32", ROOT + r"\vfs\SystemX64"],
    "CSIDL_SYSTEM":                 [r"C:\windows\system32", ROOT + r"\vfs\SystemX64", ROOT + r"\vfs\System"],
    "CSIDL_FONTS":                  [r"C:\windows\Fonts", ROOT + r"\vfs\Fonts"],
    "SFT_PKG_ROOT":                 [ROOT],
    "CSIDL_WINDOWS":                [r"C:\windows", ROOT + r"\vfs\Windows"],
    "CSIDL_COMMON_APPDATA":         [r"C:\ProgramData", ROOT + r"\vfs\Common AppData"],
}

GUID_RE = re.compile(r"^\{[0-9A-Fa-f]{8}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{12}\}$")


def local_tag(elem):
    return elem.tag.rsplit("}", 1)[-1]


def unix(drive_c, winpath):
    p = winpath[3:] if winpath[:3].upper() == "C:\\" else winpath
    return os.path.join(drive_c, *p.split("\\"))


def exists_ci(drive_c, winpath):
    """Case-insensitive existence check (Wine paths are case-insensitive)."""
    parts = (winpath[3:] if winpath[:3].upper() == "C:\\" else winpath).split("\\")
    cur = drive_c
    for part in parts:
        if not part:
            continue
        nxt = os.path.join(cur, part)
        if os.path.exists(nxt):
            cur = nxt
            continue
        try:
            m = [e for e in os.listdir(cur) if e.lower() == part.lower()]
        except OSError:
            return False
        if not m:
            return False
        cur = os.path.join(cur, m[0])
    return True


def resolve(drive_c, keypath):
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
        if exists_ci(drive_c, c):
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
            out += B85[x % 85]
            x //= 85
    return out


def regstr(s):
    return '"' + s.replace("\\", "\\\\").replace('"', '\\"') + '"'


def multisz(items):
    data = "".join(i + "\0" for i in items) + "\0"
    return "hex(7):" + ",".join(f"{b:02x}" for b in data.encode("cp1252", "replace"))


def decode_manifest(raw):
    if raw[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return raw.decode("utf-16")
    return raw.decode("utf-8-sig", "replace")


def parse_manifest(path, products):
    with open(path, "rb") as fh:
        text = decode_manifest(fh.read())
    try:
        tree = ET.fromstring(text)
    except ET.ParseError:
        return

    packages = [tree] if local_tag(tree) == "Package" else [e for e in tree.iter() if local_tag(e) == "Package"]
    for pkg in packages:
        code = (pkg.attrib.get("ProductCode") or "").strip().upper()
        if not GUID_RE.match(code):
            continue
        p = products.setdefault(
            code,
            {"features": {}, "fcomp": {}, "keypath": {}, "publish": [], "name": os.path.basename(path)},
        )

        # Collect features and their component references.
        for feat in (e for e in pkg.iter() if local_tag(e) == "Feature"):
            fid = feat.attrib.get("FeatureId")
            if not fid:
                continue
            p["features"][fid] = feat.attrib.get("Parent", "")
            comps = p["fcomp"].setdefault(fid, [])
            for child in feat.iter():
                if child is feat:
                    continue
                cid = (child.attrib.get("ComponentId") or "").strip().upper()
                if GUID_RE.match(cid) and cid not in comps:
                    comps.append(cid)

        # Collect components (both self-closing <Component ... /> and containers with PublishComponent children).
        for comp_el in (e for e in pkg.iter() if local_tag(e) == "Component"):
            cid = (comp_el.attrib.get("ComponentId") or "").strip().upper()
            keypath = comp_el.attrib.get("KeyPath")
            if not GUID_RE.match(cid) or keypath is None:
                continue
            p["keypath"][cid] = keypath
            for pub in (c for c in comp_el if local_tag(c) == "PublishComponent"):
                pcid = (pub.attrib.get("PublishComponentId") or "").strip().upper()
                if not GUID_RE.match(pcid):
                    continue
                p["publish"].append((
                    pcid,
                    pub.attrib.get("Qualifier", ""),
                    pub.attrib.get("AppData", ""),
                    pub.attrib.get("Feature", ""),
                    cid,
                ))

        # Collect standalone PublishComponent entries carrying their own ComponentId and KeyFile.
        for pub in (e for e in pkg.iter() if local_tag(e) == "PublishComponent"):
            pcid = (pub.attrib.get("PublishComponentId") or "").strip().upper()
            cid = (pub.attrib.get("ComponentId") or "").strip().upper()
            keyfile = pub.attrib.get("KeyFile")
            if not GUID_RE.match(pcid) or not GUID_RE.match(cid) or keyfile is None:
                continue
            p["keypath"].setdefault(cid, keyfile)
            p["publish"].append((
                pcid,
                pub.attrib.get("Qualifier", ""),
                pub.attrib.get("AppData", ""),
                pub.attrib.get("Feature", ""),
                cid,
            ))


def generate_registry(prefix):
    drive_c = os.path.join(prefix, "pfx", "drive_c")
    products = {}
    mdir = unix(drive_c, ROOT + r"\Integration")
    for f in sorted(glob.glob(os.path.join(mdir, "C2RManifest.*.xml"))):
        parse_manifest(f, products)

    hklm = "HKEY_LOCAL_MACHINE\\Software"
    ud = hklm + "\\Microsoft\\Windows\\CurrentVersion\\Installer\\UserData\\S-1-5-18"
    out = ["REGEDIT4", ""]
    published = {}   # pcid -> {qualifier: [descriptors]}
    stats = {"products": 0, "components": 0, "published": 0}

    for code, p in products.items():
        sq = squash(code)
        paths = {c: resolve(drive_c, k) for c, k in p["keypath"].items()}
        present = {c: v for c, v in paths.items() if v}
        if not present:
            continue
        stats["products"] += 1
        out += [
            f"[{hklm}\\Classes\\Installer\\Products\\{sq}]",
            f'"ProductName"={regstr("Microsoft Office Click-to-Run " + p["name"])}',
            f'"PackageCode"={regstr(sq)}',
            '"Language"=dword:00000409',
            '"Version"=dword:10000000',
            '"Assignment"=dword:00000001',
            '"AdvertiseFlags"=dword:00000184',
            "",
        ]
        out += [f"[{hklm}\\Classes\\Installer\\Features\\{sq}]"]
        for feat, parent in p["features"].items():
            out.append(f"{regstr(feat)}={regstr(parent)}")
        out += [
            "",
            f"[{ud}\\Products\\{sq}\\InstallProperties]",
            f'"DisplayName"={regstr("Microsoft Office Click-to-Run " + p["name"])}',
            '"DisplayVersion"="16.0"',
            '"WindowsInstaller"=dword:00000001',
            f'"InstallLocation"={regstr(ROOT)}',
            '"LocalPackage"=""',
            "",
        ]
        out += [f"[{ud}\\Products\\{sq}\\Features]"]
        for feat, comps in p["fcomp"].items():
            enc = "".join(base85(c) for c in comps if c in present)
            out.append(f"{regstr(feat)}={regstr(enc)}")
        out.append("")
        for comp, path in present.items():
            stats["components"] += 1
            out += [f"[{ud}\\Components\\{squash(comp)}]", f"{regstr(sq)}={regstr(path)}", ""]
        for pcid, qual, appdata, feat, comp in p["publish"]:
            if comp in present and feat in p["features"]:
                desc = base85(code) + feat + ">" + base85(comp) + appdata
                descs = published.setdefault(pcid, {}).setdefault(qual, [])
                if desc not in descs:
                    descs.append(desc)

    for pcid, quals in published.items():
        out.append(f"[{hklm}\\Classes\\Installer\\Components\\{squash(pcid)}]")
        for qual, descs in quals.items():
            stats["published"] += 1
            out.append(f"{regstr(qual)}={multisz(descs)}")
        out.append("")

    return "\r\n".join(out), stats


def main():
    if len(sys.argv) < 2:
        print("Usage: msi-register.py <compat dir>", file=sys.stderr)
        sys.exit(2)
    reg_text, stats = generate_registry(sys.argv[1])
    print(reg_text)
    print(
        f"products={stats['products']} components={stats['components']} published={stats['published']}",
        file=sys.stderr,
    )


if __name__ == "__main__":
    main()
