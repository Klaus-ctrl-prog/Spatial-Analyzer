"""Tests fuer javaser.py und MdatParser.parse_bytes*/ (Issue #7).

Synthetische Java-Serialisierungsstroeme werden hier mit einem kleinen
Schreiber erzeugt (keine echten REW-Dateien im Repo, AGENTS.md 3.4). Der
Abgleich mit echten Dateien laeuft nur lokal: Umgebungsvariable
SPATIAL_ANALYZER_MDAT_DIR auf einen Ordner mit .mdat-Dateien setzen.
"""

import os
import struct
import uuid as _uuid
from pathlib import Path

import numpy as np
import pytest

from spatial_analyzer import javaser
from spatial_analyzer.javaser import JavaStreamError, read_stream, unwrap
from spatial_analyzer.mdat import MdatParser, MdatValidationError

HEADER = "REW Measurement Data File V2"


class W:
    """Minimaler Java-Serialisierungs-Schreiber fuer Testvektoren."""

    def __init__(self):
        self.b = bytearray(javaser.STREAM_MAGIC)
        self.handles = 0
        self.descs = {}
        self.obj_handles = {}

    def _h(self):
        self.handles += 1
        return self.handles - 1

    def utf(self, s):
        e = s.encode()
        self.b += struct.pack(">H", len(e)) + e

    def string(self, s):
        self.b += bytes([javaser.TC_STRING])
        self.utf(s)
        return self._h()

    def ref(self, h):
        self.b += bytes([javaser.TC_REFERENCE]) + struct.pack(">i", javaser.BASE_WIRE_HANDLE + h)

    def null(self):
        self.b += bytes([javaser.TC_NULL])

    def block(self, data):
        self.b += bytes([javaser.TC_BLOCKDATA, len(data)]) + data

    def classdesc(self, name, fields, flags=javaser.SC_SERIALIZABLE):
        if name in self.descs:
            self.ref(self.descs[name])
            return
        self.b += bytes([javaser.TC_CLASSDESC])
        self.utf(name)
        self.b += b"\x00" * 8
        self.descs[name] = self._h()
        self.b += bytes([flags]) + struct.pack(">H", len(fields))
        for code, fname, ftype in fields:
            self.b += code.encode()
            self.utf(fname)
            if code in "L[":
                self.string(ftype)
        self.b += bytes([javaser.TC_ENDBLOCKDATA])
        self.null()  # keine Superklasse

    def float_array(self, values, code="F"):
        self.b += bytes([javaser.TC_ARRAY])
        self.classdesc("[" + code, [])
        self._h()
        fmt = {"F": ">f", "D": ">d", "I": ">i", "J": ">q"}[code]
        self.b += struct.pack(">i", len(values)) + b"".join(struct.pack(fmt, v) for v in values)

    def obj(self, name, fields, values, flags=javaser.SC_SERIALIZABLE, annotation=None):
        """fields: [(code, name, type)], values: dict name -> Wert oder Callable(self)."""
        self.b += bytes([javaser.TC_OBJECT])
        self.classdesc(name, fields, flags)
        self.obj_handles[name] = self._h()
        for code, fname, _ in fields:
            v = values.get(fname)
            if code in javaser._PRIMITIVES:
                self.b += struct.pack(javaser._PRIMITIVES[code][0], v)
            elif v is None:
                self.null()
            elif callable(v):
                v(self)
            elif isinstance(v, str):
                self.string(v)
        if flags & javaser.SC_WRITE_METHOD:
            for item in annotation or []:
                item(self)
            self.b += bytes([javaser.TC_ENDBLOCKDATA])

    def wrapper(self, name, code, value):
        self.obj(name, [(code, "value", None)], {"value": value})


def _bool(v):
    return lambda w: w.wrapper("java.lang.Boolean", "Z", v)


def _meas(
    w,
    title="P01_L",
    log=True,
    with_ir=True,
    spl=(80.0, 81.0, 82.0),
    timing_ref=False,
    peak=2,
    interval=1 / 48000,
    start_freq=20.0,
    ir_override=None,
    step=0.5,
    title_writer=None,
    uuid=None,
    uuid2=None,
    uuid2_writer=None,
):
    ir = ir_override
    if with_ir and ir_override is None:
        def sampled(w):
            w.obj(
                "roomeqwizard.SampledData",
                [("D", "T", None), ("D", "startTime", None), ("I", "absMaxIndex", None),
                 ("[", "data", "[F")],
                {"T": interval, "startTime": -0.001, "absMaxIndex": peak,
                 "data": lambda w: w.float_array([0.0, 0.1, 1.0, -0.3, 0.05])},
            )

        def ir(w):
            w.obj(
                "roomeqwizard.IRData",
                [("D", "measurementDelay", None), ("D", "splOffset", None),
                 ("L", "fdwEnabled", "Ljava/lang/Boolean;"), ("L", "ir", "Lroomeqwizard/SampledData;"),
                 ("L", "usedTimingRef", "Ljava/lang/Boolean;")],
                {"measurementDelay": 0.0, "splOffset": 125.6, "fdwEnabled": _bool(False),
                 "ir": sampled, "usedTimingRef": _bool(timing_ref)},
            )

    w.obj(
        "roomeqwizard.MeasData",
        [("F", "endFreq", None), ("D", "freqStep", None), ("Z", "isFromRTA", None),
         ("Z", "isLogSpaced", None), ("I", "ppo", None), ("F", "startFreq", None),
         ("L", "irData", "Lroomeqwizard/IRData;"), ("L", "measNotes", "Ljava/lang/String;"),
         ("L", "rewSubVersion", "Ljava/lang/Integer;"), ("L", "rewVersion", "Ljava/lang/Integer;"),
         ("L", "shortDesc", "Ljava/lang/String;"), ("[", "splValues", "[F"),
         ("L", "uuid", "Ljava/util/UUID;"), ("L", "uuid2", "Lroomeqwizard/UUID;")],
        {"endFreq": 22000.0, "freqStep": step, "isFromRTA": not with_ir, "isLogSpaced": log, "ppo": 96,
         "startFreq": start_freq, "irData": ir, "measNotes": "Sofa", "shortDesc": title_writer or title,
         "rewSubVersion": lambda w: w.wrapper("java.lang.Integer", "I", 40),
         "rewVersion": lambda w: w.wrapper("java.lang.Integer", "I", 5),
         "splValues": lambda w: w.float_array(list(spl)),
         "uuid": _java_util_uuid(uuid) if uuid else None,
         "uuid2": uuid2_writer or (_rew_uuid(uuid2) if uuid2 else None)},
    )


def _msb_lsb(text):
    n = _uuid.UUID(text).int
    return _signed64(n >> 64), _signed64(n & (2**64 - 1))


def _signed64(v):
    return v - 2**64 if v >= 2**63 else v


def _java_util_uuid(text):
    msb, lsb = _msb_lsb(text)
    return lambda w: w.obj("java.util.UUID", [("J", "leastSigBits", None), ("J", "mostSigBits", None)],
                           {"leastSigBits": lsb, "mostSigBits": msb})


def _rew_uuid(text):
    msb, lsb = _msb_lsb(text)
    return lambda w: w.obj("roomeqwizard.UUID", [("[", "value", "[J")],
                           {"value": lambda w: w.float_array([msb, lsb], code="J")})


def _file(*measurements):
    w = W()
    w.string(HEADER)
    w.block(struct.pack(">ii", 5, len(measurements)))
    for kwargs in measurements:
        _meas(w, **kwargs)
    return bytes(w.b)


class TestJavaStreamReader:
    def test_primitives_strings_references_and_writeobject(self):
        w = W()
        h = w.string("hallo")
        w.ref(h)
        w.obj("x.A", [("I", "n", None), ("L", "s", "Ljava/lang/String;")], {"n": -7, "s": "t"},
              flags=javaser.SC_SERIALIZABLE | javaser.SC_WRITE_METHOD,
              annotation=[lambda w: w.block(b"\x01\x02"), lambda w: w.float_array([1.5], "D")])
        w.b += bytes([javaser.TC_RESET])
        w.string("nach reset")
        items = read_stream(bytes(w.b))
        assert items[0] == items[1] == "hallo"
        obj = items[2]
        assert obj.class_name == "x.A" and obj.fields == {"n": -7, "s": "t"}
        block, arr = obj.annotations["x.A"]
        assert block == b"\x01\x02" and arr.tolist() == [1.5]
        assert items[3] == "nach reset"

    def test_class_desc_reuse_and_wrapper_unwrap(self):
        w = W()
        w.wrapper("java.lang.Boolean", "Z", True)
        w.wrapper("java.lang.Boolean", "Z", False)
        a, b = read_stream(bytes(w.b))
        assert unwrap(a) is True and unwrap(b) is False

    @pytest.mark.parametrize(
        "data",
        [
            b"",
            b"\x00\x01\x02\x03",
            javaser.STREAM_MAGIC + bytes([javaser.TC_STRING, 0, 10]) + b"abc",  # abgeschnitten
            javaser.STREAM_MAGIC + bytes([0x42]),  # unbekanntes Tag
            javaser.STREAM_MAGIC + bytes([javaser.TC_REFERENCE]) + struct.pack(">i", javaser.BASE_WIRE_HANDLE + 5),
            javaser.STREAM_MAGIC + bytes([javaser.TC_EXCEPTION]),
        ],
    )
    def test_malformed_streams_raise_java_stream_error(self, data):
        with pytest.raises(JavaStreamError):
            read_stream(data)

    def test_huge_array_length_rejected_before_allocation(self):
        w = W()
        w.b += bytes([javaser.TC_ARRAY])
        w.classdesc("[F", [])
        w.b += struct.pack(">i", 2**31 - 1)
        with pytest.raises(JavaStreamError, match="uebersteigt"):
            read_stream(bytes(w.b))

    def test_negative_array_length_rejected(self):
        w = W()
        w.b += bytes([javaser.TC_ARRAY])
        w.classdesc("[F", [])
        w.b += struct.pack(">i", -1)
        with pytest.raises(JavaStreamError, match="Negative"):
            read_stream(bytes(w.b))

    def test_deep_nesting_rejected_without_recursion_error(self):
        w = W()
        for _ in range(javaser.MAX_DEPTH + 5):
            w.b += bytes([javaser.TC_OBJECT])
            w.classdesc("x.Node", [("L", "next", "Lx/Node;")])
        w.null()
        with pytest.raises(JavaStreamError, match="Verschachtelungstiefe"):
            read_stream(bytes(w.b))


class TestParseBytes:
    def test_log_spaced_measurement_keeps_ir_only(self):
        rec = MdatParser().parse_bytes(_file({}))
        assert rec.frequency_response is None  # log = geglaettete Anzeigekurve
        ir = rec.impulse_response
        assert ir.samples.tolist() == pytest.approx([0.0, 0.1, 1.0, -0.3, 0.05])
        assert ir.sample_interval_s == pytest.approx(1 / 48000)
        assert ir.start_time_s == pytest.approx(-0.001)
        assert ir.peak_index == 2 and ir.spl_offset_db == pytest.approx(125.6)
        assert rec.rew_version == "5.40" and rec.notes == "Sofa"
        meta = rec.unknown_fields["rew_measurement"]
        assert meta["title"] == "P01_L" and meta["used_timing_reference"] is False
        assert meta["fdw_enabled"] is False and meta["file_header"] == HEADER
        assert rec.is_sweep

    def test_linear_measurement_gets_frequency_axis(self):
        rec = MdatParser().parse_bytes(_file({"log": False}))
        fr = rec.frequency_response
        assert fr.frequency_hz.tolist() == pytest.approx([20.0, 20.5, 21.0])
        assert fr.spl_db.tolist() == pytest.approx([80.0, 81.0, 82.0])
        assert rec.frequency_spacing.ppo is None

    def test_timing_reference_flag_is_passed_through(self):
        rec = MdatParser().parse_bytes(_file({"timing_ref": True}))
        assert rec.unknown_fields["rew_measurement"]["used_timing_reference"] is True

    def test_rta_measurement_is_skipped_with_reason(self):
        result = MdatParser().parse_bytes_all(_file({"title": "rta", "with_ir": False}, {"title": "sweep"}))
        assert [r.unknown_fields["rew_measurement"]["title"] for r in result.records] == ["sweep"]
        assert result.skipped[0][0] == "rta"
        assert "Weder frequency_response noch impulse_response" in result.skipped[0][1]

    def test_parse_bytes_requires_exactly_one_record(self):
        data = _file({"title": "a"}, {"title": "b"})
        with pytest.raises(MdatValidationError, match="2 verwertbare"):
            MdatParser().parse_bytes(data)
        assert len(MdatParser().parse_bytes_all(data).records) == 2

    def test_wrong_header_rejected(self):
        w = W()
        w.string("Something else")
        with pytest.raises(MdatValidationError, match="Kopfzeile"):
            MdatParser().parse_bytes_all(bytes(w.b))

    def test_truncated_file_rejected(self):
        data = _file({})
        with pytest.raises(MdatValidationError, match="Kein gueltiger"):
            MdatParser().parse_bytes_all(data[:-10])


_REAL_DIR = os.environ.get("SPATIAL_ANALYZER_MDAT_DIR")


@pytest.mark.skipif(not _REAL_DIR, reason="SPATIAL_ANALYZER_MDAT_DIR nicht gesetzt (echte .mdat nur lokal)")
def test_real_rew_files_parse_without_errors():
    files = sorted(Path(_REAL_DIR).glob("*.mdat"))
    assert files, "keine .mdat-Dateien im Ordner"
    total = 0
    for path in files:
        result = MdatParser().parse_bytes_all(path.read_bytes())
        total += len(result.records)
        for rec in result.records:
            assert rec.impulse_response is not None or rec.frequency_response is not None
            assert np.all(np.isfinite(rec.impulse_response.samples)) if rec.impulse_response else True
    assert total > 0


class TestReviewFindingsPr39:
    """Regressionstests zum Review von PR #39 (Befunde 1-7)."""

    def test_self_referencing_superclass_is_rejected(self):
        # Befund 1: Handle wird vor classDescInfo vergeben -> A extends A.
        data = bytearray(javaser.STREAM_MAGIC)
        data += bytes([javaser.TC_OBJECT, javaser.TC_CLASSDESC]) + struct.pack(">H", 1) + b"A" + bytes(8)
        data += bytes([javaser.SC_SERIALIZABLE]) + struct.pack(">H", 0) + bytes([javaser.TC_ENDBLOCKDATA])
        data += bytes([javaser.TC_REFERENCE]) + struct.pack(">i", javaser.BASE_WIRE_HANDLE)
        with pytest.raises(JavaStreamError, match="Zyklische"):
            read_stream(bytes(data))

    def test_deep_superclass_chain_raises_stream_error_not_recursion_error(self):
        # Befund 2
        data = bytearray(javaser.STREAM_MAGIC) + bytes([javaser.TC_OBJECT])
        for i in range(3000):
            name = f"C{i}".encode()
            data += bytes([javaser.TC_CLASSDESC]) + struct.pack(">H", len(name)) + name + bytes(8)
            data += bytes([javaser.SC_SERIALIZABLE]) + struct.pack(">H", 0) + bytes([javaser.TC_ENDBLOCKDATA])
        data += bytes([javaser.TC_NULL])
        with pytest.raises(JavaStreamError, match="Verschachtelungstiefe"):
            read_stream(bytes(data))

    def test_shared_ir_reference_is_not_copied_per_record(self):
        # Befund 3: zweite Messung zeigt per TC_REFERENCE auf dieselben IR-Daten.
        w = W()
        w.string(HEADER)
        _meas(w, title="a")
        _meas(w, title="b", ir_override=lambda w: w.ref(w.obj_handles["roomeqwizard.IRData"]))
        result = MdatParser().parse_bytes_all(bytes(w.b))
        assert len(result.records) == 1
        assert result.skipped[0][0] == "b" and "mehreren Messungen" in result.skipped[0][1]

    def test_file_level_budget_applies_across_records(self):
        from spatial_analyzer.mdat import AllocationBudgetExceeded

        data = _file({"title": "a"}, {"title": "b"})
        # 5 Samples * 8 Byte je Record: einer passt, zwei nicht.
        with pytest.raises(AllocationBudgetExceeded):
            MdatParser(max_allocation_bytes=60).parse_bytes_all(data)

    @pytest.mark.parametrize("peak", [99, -1, 5])
    def test_peak_index_out_of_range_is_skipped(self, peak):
        # Befund 4
        result = MdatParser().parse_bytes_all(_file({"peak": peak}))
        assert not result.records and "peak_index" in result.skipped[0][1]

    @pytest.mark.parametrize("interval", [0.0, -1.0, float("nan"), float("inf")])
    def test_invalid_sample_interval_is_skipped(self, interval):
        # Befund 5
        result = MdatParser().parse_bytes_all(_file({"interval": interval}))
        assert not result.records and "sample_interval_s" in result.skipped[0][1]

    def test_nan_frequency_is_skipped(self):
        result = MdatParser().parse_bytes_all(_file({"start_freq": float("nan")}))
        assert not result.records and "endlich" in result.skipped[0][1]

    def test_modified_utf8_nul_and_supplementary_characters(self):
        # Befund 6: NUL als C0 80, U+1F600 als Surrogatpaar (je 3 Byte, CESU-8).
        raw = b"a\xc0\x80b" + b"\xed\xa0\xbd\xed\xb8\x80"
        data = javaser.STREAM_MAGIC + bytes([javaser.TC_STRING]) + struct.pack(">H", len(raw)) + raw
        assert read_stream(data) == ["a\x00b\U0001F600"]

    def test_externalizable_reads_only_external_contents(self):
        # Befund 7: Felder einer serialisierbaren Superklasse werden nicht gelesen.
        w = W()
        w.b += bytes([javaser.TC_OBJECT, javaser.TC_CLASSDESC])
        w.utf("x.Ext")
        w.b += bytes(8) + bytes([javaser.SC_EXTERNALIZABLE | javaser.SC_BLOCK_DATA]) + struct.pack(">H", 0)
        w.b += bytes([javaser.TC_ENDBLOCKDATA])
        w.b += bytes([javaser.TC_CLASSDESC])
        w.utf("x.Base")
        w.b += bytes(8) + bytes([javaser.SC_SERIALIZABLE]) + struct.pack(">H", 1) + b"I"
        w.utf("n")
        w.b += bytes([javaser.TC_ENDBLOCKDATA, javaser.TC_NULL])
        w.block(b"\x07")
        w.b += bytes([javaser.TC_ENDBLOCKDATA])
        w.string("danach")
        obj, after = read_stream(bytes(w.b))
        assert obj.fields == {} and obj.annotations["x.Ext"] == [b"\x07"]
        assert after == "danach"


class TestReReviewFindingsPr39:
    """Regressionstests zum Nach-Review von PR #39 (Befunde A-C, freqStep)."""

    @pytest.mark.parametrize("value", [float("inf"), float("-inf"), float("nan")])
    def test_non_finite_peak_index_is_validation_error(self, value):
        # Befund A: int(inf) -> OverflowError darf nicht durchschlagen.
        with pytest.raises(MdatValidationError):
            MdatParser._to_int_or_none(value, "impulse_response.peak_index")

    def test_self_referencing_title_arrays_do_not_explode(self):
        # Befund B: L_k = [L_{k-1}, ref L_{k-1}] -> str() waere 2^k.
        import time

        def nested(w, depth):
            w.b += bytes([javaser.TC_ARRAY])
            w.classdesc("[Ljava.lang.Object;", [])
            handle = w._h()
            w.b += struct.pack(">i", 2)
            if depth == 0:
                w.null()
                w.null()
            else:
                inner = nested(w, depth - 1)
                w.ref(inner)
            return handle

        w = W()
        w.string(HEADER)
        _meas(w, title_writer=lambda w: nested(w, 40))
        start = time.perf_counter()
        result = MdatParser().parse_bytes_all(bytes(w.b))
        assert time.perf_counter() - start < 2.0
        meta = result.records[0].unknown_fields["rew_measurement"]
        assert meta["title"] is None

    def test_enum_with_non_string_name_rejected(self):
        w = W()
        w.b += bytes([javaser.TC_ENUM])
        w.classdesc("x.E", [])
        w._h()
        w.null()
        with pytest.raises(JavaStreamError, match="Enum"):
            read_stream(bytes(w.b))

    def test_handle_limit(self, monkeypatch):
        # Befund C: Speicher durch viele kleine Objekte begrenzen.
        monkeypatch.setattr(javaser, "MAX_HANDLES", 10)
        w = W()
        for i in range(11):
            w.string(f"s{i}")
        with pytest.raises(JavaStreamError, match="Mehr als 10"):
            read_stream(bytes(w.b))

    def test_wrong_header_type_message_stays_small(self):
        w = W()
        w.float_array([1.0] * 1000)
        with pytest.raises(MdatValidationError) as exc:
            MdatParser().parse_bytes_all(bytes(w.b))
        assert len(str(exc.value)) < 200

    @pytest.mark.parametrize("step", [float("inf"), float("nan")])
    def test_non_finite_frequency_step_gives_no_frequency_response(self, step):
        rec = MdatParser().parse_bytes(_file({"log": False, "step": step}))
        assert rec.frequency_response is None and rec.impulse_response is not None


class TestMeasurementUuid:
    """REW 5.40 speichert die UUID nur in `uuid2` (roomeqwizard.UUID, long[2])."""

    U1 = "e7e8b584-50da-4911-b5c3-4357a75a975e"  # echte REW-5.40-UUID (TREF_an, 29.11.2026)
    U2 = "8d8e3649-f985-4794-b8f5-5fa6a09e91df"

    def _uuid(self, **kw):
        rec = MdatParser().parse_bytes(_file(kw))
        return rec.unknown_fields["rew_measurement"]["uuid"]

    def test_uuid2_only_rew_540(self):
        assert self._uuid(uuid2=self.U1) == self.U1

    def test_java_util_uuid_only(self):
        assert self._uuid(uuid=self.U2) == self.U2

    def test_both_fields_identical_rew_520(self):
        assert self._uuid(uuid=self.U1, uuid2=self.U1) == self.U1

    def test_conflicting_fields_give_no_uuid(self):
        assert self._uuid(uuid=self.U1, uuid2=self.U2) is None

    def test_positive_msb_lsb(self):
        u = "12345678-1234-4234-1234-123456789abc"  # Vorzeichenbit in msb und lsb nicht gesetzt
        assert self._uuid(uuid2=u) == u

    def test_invalid_uuid2_falls_back_to_uuid(self):
        bad = lambda w: w.obj("roomeqwizard.UUID", [("[", "value", "[I")],  # noqa: E731
                              {"value": lambda w: w.float_array([1, 2], code="I")})
        # int[2] statt long[2] in uuid2 -> uuid2 ungueltig, uuid gilt
        w2 = W()
        w2.string(HEADER)
        w2.block(struct.pack(">ii", 5, 1))
        _meas(w2, uuid=self.U1, uuid2_writer=bad)
        rec = MdatParser().parse_bytes(bytes(w2.b))
        assert rec.unknown_fields["rew_measurement"]["uuid"] == self.U1

    def test_int_array_uuid2_alone_gives_no_uuid(self):
        bad = lambda w: w.obj("roomeqwizard.UUID", [("[", "value", "[I")],  # noqa: E731
                              {"value": lambda w: w.float_array([1, 2], code="I")})
        w = W()
        w.string(HEADER)
        w.block(struct.pack(">ii", 5, 1))
        _meas(w, uuid2_writer=bad)
        assert MdatParser().parse_bytes(bytes(w.b)).unknown_fields["rew_measurement"]["uuid"] is None

    def test_no_uuid_fields(self):
        assert self._uuid() is None

    def test_timing_probe_matches_uuid2_with_api(self):
        from spatial_analyzer.timing_probe import collect_mdat

        data = _file({"title": "TREF_an", "uuid2": self.U1, "timing_ref": True},
                     {"title": "TREF_aus", "uuid2": self.U2, "timing_ref": False})
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "TREF.mdat"
            path.write_bytes(data)
            mdat, errors = collect_mdat([path])
        assert errors == []
        assert mdat[self.U1]["used_timing_reference"] is True
        assert mdat[self.U2]["used_timing_reference"] is False
