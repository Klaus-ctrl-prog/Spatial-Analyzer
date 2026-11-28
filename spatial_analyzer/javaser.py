"""Lesender Parser fuer den Java Object Serialization Stream (Protokoll 2).

Eigene Implementierung nach der oeffentlichen Grammatik der Java Object
Serialization Specification, Kapitel 6 ("Object Serialization Stream
Protocol"). Es wird kein Java-Code ausgefuehrt und keine Klasse
instanziiert: das Ergebnis sind reine Daten (`JavaObject`, Strings,
numpy-Arrays, Listen, `BlockData`).

Haertung gegen korrupte oder praeparierte Dateien:
- jeder Lesezugriff ist bereichsgeprueft (`JavaStreamError` statt
  `struct.error`/IndexError);
- Array-Laengen werden gegen die verbleibenden Bytes geprueft, bevor
  Speicher angelegt wird (keine Allokation ueber die Dateigroesse hinaus);
- die Verschachtelungstiefe ist begrenzt (`MAX_DEPTH`), damit ein
  praepariertes Objektgeflecht keinen RecursionError ausloest;
- unbekannte Tags, ungueltige Handles und Exceptions im Stream brechen ab.

Grundlage fuer `mdat.py` (`parse_bytes`), siehe docs/SPECIFICATION.md
Abschnitt 3.G, Punkt 4 (Validierung des .mdat-Parsers, Issue #7).

Belegt am 29.11.2026 gegen 38 echte REW-`.mdat`-Dateien (REW 5.20/5.30/5.40,
372 Messungen, keine Fehler).
"""

from __future__ import annotations

import struct
from dataclasses import dataclass, field
from typing import Any

import numpy as np

STREAM_MAGIC = b"\xac\xed\x00\x05"

TC_NULL = 0x70
TC_REFERENCE = 0x71
TC_CLASSDESC = 0x72
TC_OBJECT = 0x73
TC_STRING = 0x74
TC_ARRAY = 0x75
TC_CLASS = 0x76
TC_BLOCKDATA = 0x77
TC_ENDBLOCKDATA = 0x78
TC_RESET = 0x79
TC_BLOCKDATALONG = 0x7A
TC_EXCEPTION = 0x7B
TC_LONGSTRING = 0x7C
TC_PROXYCLASSDESC = 0x7D
TC_ENUM = 0x7E
BASE_WIRE_HANDLE = 0x7E0000

SC_WRITE_METHOD = 0x01
SC_SERIALIZABLE = 0x02
SC_EXTERNALIZABLE = 0x04
SC_BLOCK_DATA = 0x08

MAX_DEPTH = 64
# Obergrenze fuer Handles (Objekte, Arrays, Strings, Klassen). Echte REW-
# Dateien brauchen <= 134 (gemessen 29.11.2026); begrenzt den Speicher bei
# vielen kleinen Objekten, bevor ein nachgelagertes Budget greifen kann.
MAX_HANDLES = 100_000

# Typcode -> (struct-Format, Groesse, numpy-dtype)
_PRIMITIVES: dict[str, tuple[str, int, str]] = {
    "B": (">b", 1, ">i1"),
    "C": (">H", 2, ">u2"),
    "D": (">d", 8, ">f8"),
    "F": (">f", 4, ">f4"),
    "I": (">i", 4, ">i4"),
    "J": (">q", 8, ">i8"),
    "S": (">h", 2, ">i2"),
    "Z": (">?", 1, "?"),
}


class JavaStreamError(ValueError):
    """Der Byte-Stream ist kein gueltiger/unterstuetzter Java-Serialisierungsstrom."""


@dataclass
class ClassDesc:
    name: str
    flags: int
    fields: list[tuple[str, str]]  # (Typcode, Feldname)
    superclass: ClassDesc | None


@dataclass
class JavaObject:
    class_name: str
    fields: dict[str, Any] = field(default_factory=dict)
    # Daten aus writeObject/writeExternal je Klasse der Hierarchie
    annotations: dict[str, list[Any]] = field(default_factory=dict)

    def __repr__(self) -> str:  # pragma: no cover - nur Diagnose
        return f"JavaObject({self.class_name})"


class BlockData(bytes):
    """Rohdaten eines TC_BLOCKDATA/TC_BLOCKDATALONG-Abschnitts."""


def unwrap(value: Any) -> Any:
    """Liefert den Wert eines Java-Wrapper-Objekts (Boolean, Integer, Double, ...)
    oder den Wert selbst. Nur der Feldname `value` wird ausgelesen."""
    if isinstance(value, JavaObject) and set(value.fields) == {"value"}:
        return value.fields["value"]
    return value


def _decode_modified_utf8(raw: bytes) -> str:
    """Javas "modified UTF-8": NUL als C0 80, Zeichen ausserhalb der BMP als
    zwei 3-Byte-Surrogate. Ungueltige Folgen werden zu U+FFFD (kein Abbruch,
    Texte sind nur Metadaten)."""
    try:
        text = raw.replace(b"\xc0\x80", b"\x00").decode("utf-8", "surrogatepass")
        return text.encode("utf-16-le", "surrogatepass").decode("utf-16-le", "replace")
    except UnicodeError:
        return raw.decode("utf-8", "replace")


class _Reader:
    def __init__(self, data: bytes) -> None:
        self._d = data
        self._p = 0
        self._handles: list[Any] = []
        self._depth = 0

    # --- Grundzugriffe -------------------------------------------------
    def _need(self, n: int) -> None:
        if n < 0 or self._p + n > len(self._d):
            raise JavaStreamError(f"Stream endet unerwartet bei Offset {self._p} (benoetigt {n} Bytes)")

    def _unpack(self, fmt: str, n: int) -> Any:
        self._need(n)
        value = struct.unpack_from(fmt, self._d, self._p)[0]
        self._p += n
        return value

    def _peek(self) -> int:
        self._need(1)
        return self._d[self._p]

    def _bytes(self, n: int) -> bytes:
        self._need(n)
        out = self._d[self._p : self._p + n]
        self._p += n
        return out

    def _utf(self) -> str:
        return _decode_modified_utf8(self._bytes(self._unpack(">H", 2)))

    def _new_handle(self, obj: Any) -> int:
        if len(self._handles) >= MAX_HANDLES:
            raise JavaStreamError(f"Mehr als {MAX_HANDLES} Objekte im Stream")
        self._handles.append(obj)
        return len(self._handles) - 1

    def _resolve(self) -> Any:
        idx = self._unpack(">i", 4) - BASE_WIRE_HANDLE
        if not 0 <= idx < len(self._handles):
            raise JavaStreamError(f"Ungueltiges Handle {idx} bei Offset {self._p - 4}")
        return self._handles[idx]

    # --- Grammatik -----------------------------------------------------
    def read_stream(self) -> list[Any]:
        if self._bytes(4) != STREAM_MAGIC:
            raise JavaStreamError("Kein Java-Serialisierungsstrom (Magic/Version passt nicht)")
        out = []
        while self._p < len(self._d):
            if self._peek() == TC_RESET:
                self._p += 1
                self._handles.clear()
                continue
            out.append(self._content())
        return out

    def _content(self) -> Any:
        tc = self._peek()
        if tc == TC_BLOCKDATA:
            self._p += 1
            return BlockData(self._bytes(self._unpack(">B", 1)))
        if tc == TC_BLOCKDATALONG:
            self._p += 1
            return BlockData(self._bytes(self._unpack(">i", 4)))
        return self._object()

    def _object(self) -> Any:
        self._depth += 1
        if self._depth > MAX_DEPTH:
            raise JavaStreamError(f"Verschachtelungstiefe > {MAX_DEPTH}")
        try:
            return self._object_inner()
        finally:
            self._depth -= 1

    def _object_inner(self) -> Any:
        tc = self._unpack(">B", 1)
        if tc == TC_NULL:
            return None
        if tc == TC_REFERENCE:
            return self._resolve()
        if tc == TC_STRING:
            s = self._utf()
            self._new_handle(s)
            return s
        if tc == TC_LONGSTRING:
            s = _decode_modified_utf8(self._bytes(self._unpack(">q", 8)))
            self._new_handle(s)
            return s
        if tc in (TC_CLASSDESC, TC_PROXYCLASSDESC):
            self._p -= 1
            return self._class_desc()
        if tc == TC_CLASS:
            desc = self._class_desc()
            self._new_handle(desc)
            return desc
        if tc == TC_ARRAY:
            return self._array()
        if tc == TC_ENUM:
            desc = self._class_desc()
            handle = self._new_handle(None)
            name = self._object()
            if not isinstance(name, str):
                raise JavaStreamError("Enum-Konstante ohne String-Namen")
            value = f"{desc.name if desc else '?'}.{name}"
            self._handles[handle] = value
            return value
        if tc == TC_OBJECT:
            return self._new_object()
        if tc == TC_EXCEPTION:
            raise JavaStreamError("Stream enthaelt eine serialisierte Exception (TC_EXCEPTION)")
        raise JavaStreamError(f"Unbekanntes Tag 0x{tc:02x} bei Offset {self._p - 1}")

    def _array(self) -> Any:
        desc = self._class_desc()
        if desc is None or not desc.name.startswith("[") or len(desc.name) < 2:
            raise JavaStreamError("Array ohne gueltige Array-Klassenbeschreibung")
        handle = self._new_handle(None)
        n = self._unpack(">i", 4)
        if n < 0:
            raise JavaStreamError(f"Negative Array-Laenge {n}")
        remaining = len(self._d) - self._p
        elem = desc.name[1]
        if elem in _PRIMITIVES:
            _, size, dtype = _PRIMITIVES[elem]
            if n * size > remaining:
                raise JavaStreamError(f"Array-Laenge {n} uebersteigt die verbleibenden {remaining} Bytes")
            arr = np.frombuffer(self._d, dtype=dtype, count=n, offset=self._p).copy()
            self._p += n * size
            value: Any = arr
        else:
            if n > remaining:  # jedes Element braucht mindestens 1 Byte
                raise JavaStreamError(f"Array-Laenge {n} uebersteigt die verbleibenden {remaining} Bytes")
            value = []
            self._handles[handle] = value
            for _ in range(n):
                value.append(self._object())
        self._handles[handle] = value
        return value

    def _new_object(self) -> JavaObject:
        desc = self._class_desc()
        if desc is None:
            raise JavaStreamError("Objekt ohne Klassenbeschreibung")
        obj = JavaObject(desc.name)
        self._new_handle(obj)
        if desc.flags & SC_EXTERNALIZABLE:
            if not desc.flags & SC_BLOCK_DATA:
                raise JavaStreamError(f"{desc.name}: Externalizable ohne Block-Daten (Protokoll 1) nicht unterstuetzt")
            obj.annotations[desc.name] = self._annotation()
            return obj
        chain = []
        current: ClassDesc | None = desc
        while current is not None:
            chain.append(current)
            current = current.superclass
        for cls in reversed(chain):
            for typecode, name in cls.fields:
                if typecode in _PRIMITIVES:
                    fmt, size, _ = _PRIMITIVES[typecode]
                    obj.fields[name] = self._unpack(fmt, size)
                else:
                    obj.fields[name] = self._object()
            if cls.flags & SC_WRITE_METHOD:
                obj.annotations[cls.name] = self._annotation()
        return obj

    def _annotation(self) -> list[Any]:
        out = []
        while self._peek() != TC_ENDBLOCKDATA:
            out.append(self._content())
        self._p += 1
        return out

    def _class_desc(self) -> ClassDesc | None:
        self._depth += 1
        if self._depth > MAX_DEPTH:
            raise JavaStreamError(f"Verschachtelungstiefe > {MAX_DEPTH}")
        try:
            desc = self._class_desc_inner()
        finally:
            self._depth -= 1
        _check_superclass_chain(desc)
        return desc

    def _class_desc_inner(self) -> ClassDesc | None:
        tc = self._unpack(">B", 1)
        if tc == TC_NULL:
            return None
        if tc == TC_REFERENCE:
            desc = self._resolve()
            if not isinstance(desc, ClassDesc):
                raise JavaStreamError("Referenz zeigt nicht auf eine Klassenbeschreibung")
            return desc
        if tc == TC_PROXYCLASSDESC:
            handle = self._new_handle(None)
            count = self._unpack(">i", 4)
            if count < 0 or count > len(self._d) - self._p:
                raise JavaStreamError(f"Ungueltige Interface-Anzahl {count}")
            for _ in range(count):
                self._utf()
            self._annotation()
            proxy = ClassDesc("<proxy>", SC_SERIALIZABLE, [], self._class_desc())
            self._handles[handle] = proxy
            return proxy
        if tc != TC_CLASSDESC:
            raise JavaStreamError(f"Klassenbeschreibung erwartet, Tag 0x{tc:02x} bei Offset {self._p - 1}")
        name = self._utf()
        self._bytes(8)  # serialVersionUID
        desc = ClassDesc(name, 0, [], None)
        self._new_handle(desc)  # Handle laut Spezifikation vor classDescInfo
        desc.flags = self._unpack(">B", 1)
        n_fields = self._unpack(">H", 2)
        fields = desc.fields
        for _ in range(n_fields):
            typecode = chr(self._unpack(">B", 1))
            fname = self._utf()
            if typecode in "[L":
                self._object()  # Typ-String (className1)
            elif typecode not in _PRIMITIVES:
                raise JavaStreamError(f"Unbekannter Feldtyp {typecode!r} in {name}")
            fields.append((typecode, fname))
        self._annotation()
        desc.superclass = self._class_desc()
        return desc


def _check_superclass_chain(desc: ClassDesc | None) -> None:
    """Superklassen-Kette muss endlich und zyklenfrei sein (ein Handle wird
    vor classDescInfo vergeben, eine Klasse kann also auf sich selbst zeigen)."""
    seen: set[int] = set()
    current = desc
    while current is not None:
        if id(current) in seen:
            raise JavaStreamError(f"Zyklische Superklassen-Kette bei {current.name}")
        if len(seen) >= MAX_DEPTH:
            raise JavaStreamError(f"Superklassen-Kette laenger als {MAX_DEPTH}")
        seen.add(id(current))
        current = current.superclass


def read_stream(data: bytes) -> list[Any]:
    """Liest alle Top-Level-Inhalte eines Java-Serialisierungsstroms."""
    return _Reader(bytes(data)).read_stream()


def iter_objects(value: Any, class_name: str, _seen: set[int] | None = None) -> list[JavaObject]:
    """Sammelt alle `JavaObject`s einer Klasse (Tiefensuche, zyklenfest)."""
    seen = _seen if _seen is not None else set()
    found: list[JavaObject] = []
    stack = [value]
    while stack:
        item = stack.pop()
        if id(item) in seen:
            continue
        if isinstance(item, JavaObject):
            seen.add(id(item))
            if item.class_name == class_name:
                found.append(item)
                continue
            stack.extend(reversed(list(item.fields.values())))
            for ann in item.annotations.values():
                stack.extend(reversed(ann))
        elif isinstance(item, list):
            seen.add(id(item))
            stack.extend(reversed(item))
    return found
