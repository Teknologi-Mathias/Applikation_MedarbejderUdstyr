"""Pakkenavn og version fra en APK – uden Android-værktøjer.

AndroidManifest.xml ligger i APK'en (en ZIP-fil) som binær XML (AXML): en strengtabel og
derefter elementer med attributter. Kun <manifest>-elementets package, versionCode og
versionName læses – det, der skal til for at udgive en app til telefonerne, så de selv kan
afgøre, om de skal installere den.
"""
import struct
import zipfile
from dataclasses import dataclass
from pathlib import Path

from app.repositories.fejl import ValideringsFejl

_STRENGTABEL, _START_ELEMENT = 0x0001, 0x0102
_UTF8 = 0x100
_TYPE_STRENG, _TYPE_INT_DEC, _TYPE_INT_HEX = 0x03, 0x10, 0x11
# Androids ressource-id'er for attributterne (bruges, hvis navnene mangler i strengtabellen).
_VERSION_CODE_ID, _VERSION_NAME_ID = 0x0101021B, 0x0101021C


@dataclass(frozen=True)
class ApkInfo:
    pakke: str
    version_kode: int
    version: str


def _laengde8(data: bytes, pos: int) -> tuple[int, int]:
    n = data[pos]
    if n & 0x80:
        return ((n & 0x7F) << 8) | data[pos + 1], pos + 2
    return n, pos + 1


def _laengde16(data: bytes, pos: int) -> tuple[int, int]:
    n = struct.unpack_from("<H", data, pos)[0]
    if n & 0x8000:
        return ((n & 0x7FFF) << 16) | struct.unpack_from("<H", data, pos + 2)[0], pos + 4
    return n, pos + 2


def _strenge(data: bytes, start: int) -> list[str]:
    antal, _stile, flag, strenge_start = struct.unpack_from("<IIII", data, start + 8)
    offsets = struct.unpack_from(f"<{antal}I", data, start + 28)
    resultat = []
    for offset in offsets:
        pos = start + strenge_start + offset
        if flag & _UTF8:
            _tegn, pos = _laengde8(data, pos)
            n, pos = _laengde8(data, pos)
            resultat.append(data[pos:pos + n].decode("utf-8", "replace"))
        else:
            n, pos = _laengde16(data, pos)
            resultat.append(data[pos:pos + 2 * n].decode("utf-16-le", "replace"))
    return resultat


def laes_manifest(axml: bytes) -> ApkInfo:
    """ApkInfo fra en binær AndroidManifest.xml. ValueError, hvis den ikke kan læses."""
    if len(axml) < 8 or struct.unpack_from("<H", axml, 0)[0] != 0x0003:
        raise ValueError("ikke en binær AndroidManifest.xml")
    strenge, ressourcer = [], []
    pos = struct.unpack_from("<H", axml, 2)[0]
    while pos + 8 <= len(axml):
        typ, hoved, stoerrelse = struct.unpack_from("<HHI", axml, pos)
        if stoerrelse < 8:
            break
        if typ == _STRENGTABEL:
            strenge = _strenge(axml, pos)
        elif typ == 0x0180:   # ressource-id pr. attributnavn (samme indeks som strengene)
            ressourcer = list(struct.unpack_from(f"<{(stoerrelse - hoved) // 4}I", axml, pos + hoved))
        elif typ == _START_ELEMENT:
            navn = struct.unpack_from("<I", axml, pos + 20)[0]
            if strenge and strenge[navn] == "manifest":
                attr_start, attr_stoerrelse, attr_antal = struct.unpack_from("<HHH", axml, pos + 24)
                vaerdier = {}
                for i in range(attr_antal):
                    a = pos + hoved + attr_start + i * attr_stoerrelse
                    _ns, attr_navn, raa, _s, _r, datatype, data = struct.unpack_from(
                        "<IIIHBBI", axml, a)
                    noegle = strenge[attr_navn] if attr_navn < len(strenge) else ""
                    rid = ressourcer[attr_navn] if attr_navn < len(ressourcer) else 0
                    if rid == _VERSION_CODE_ID:
                        noegle = "versionCode"
                    elif rid == _VERSION_NAME_ID:
                        noegle = "versionName"
                    if datatype in (_TYPE_INT_DEC, _TYPE_INT_HEX):
                        vaerdier[noegle] = data
                    elif raa != 0xFFFFFFFF:
                        vaerdier[noegle] = strenge[raa]
                    elif datatype == _TYPE_STRENG:
                        vaerdier[noegle] = strenge[data]
                if not vaerdier.get("package") or "versionCode" not in vaerdier:
                    raise ValueError("manifestet mangler package eller versionCode")
                return ApkInfo(str(vaerdier["package"]), int(vaerdier["versionCode"]),
                               str(vaerdier.get("versionName", vaerdier["versionCode"])))
        pos += stoerrelse
    raise ValueError("intet <manifest>-element")


def apk_info(sti: Path) -> ApkInfo:
    """Pakkenavn og version fra APK-filen. ValideringsFejl, hvis den ikke er en gyldig APK."""
    try:
        with zipfile.ZipFile(sti) as apk:
            return laes_manifest(apk.read("AndroidManifest.xml"))
    except (OSError, KeyError, zipfile.BadZipFile, ValueError, struct.error, IndexError) as fejl:
        raise ValideringsFejl(f"{Path(sti).name} kan ikke læses som en Android-app ({fejl}).") \
            from fejl
