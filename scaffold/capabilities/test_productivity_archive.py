"""P0 Word, Excel and data packages share the same bounded, static ZIP subset."""
from __future__ import annotations

import stat
import zipfile

import pytest

from scaffold.capabilities.office_tools_files import _unpack
from scaffold.capabilities.productivity_archive import ArchiveError, check_entry, read_archive
from scaffold.capabilities.productivity_xlsx import read_book, write_book
from scaffold.docs_pipeline.office_studio import UnsafeArchiveError, read_docx_text


def make_package(root, name, method=zipfile.ZIP_STORED):
    path = root / name
    with zipfile.ZipFile(path, "x", compression=method) as book:
        book.writestr("word/document.xml", '<document><body/></document>')
        book.writestr("notes.txt", b"Small review")
    return path


@pytest.mark.parametrize("method", [zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED])
def test_static_plain_packages_only(tmp_path, method):
    target = make_package(tmp_path, "x.zip", method)
    data = read_archive(target, max_files=2, max_total=512)
    assert data["notes.txt"] == b"Small review"
    with pytest.raises(ArchiveError, match="count"):
        read_archive(target, max_files=1, max_total=512)
    with pytest.raises(ArchiveError, match="exceeds"):
        read_archive(target, max_files=2, max_total=36, max_input=512)
    with pytest.raises(ArchiveError, match="exceeds"):
        read_archive(target, max_files=2, max_total=512, max_member=16)
    with pytest.raises(ArchiveError, match="exceeds"):
        read_archive(target, max_files=2, max_total=512, max_input=16)


@pytest.mark.parametrize("method", [zipfile.ZIP_BZIP2, zipfile.ZIP_LZMA])
def test_other_methods_declined_before_any_member_is_opened(tmp_path, monkeypatch, method):
    write_book(tmp_path, "prices.xlsx", {"Data": [["label"], ["code"]]})
    doc = make_package(tmp_path, "notes.docx")
    with zipfile.ZipFile(tmp_path / "data.zip", "x", compression=method) as archive:
        archive.writestr("note.txt", "Selected note")
    for file in (tmp_path / "prices.xlsx", doc):
        with zipfile.ZipFile(file, "a", compression=method) as archive:
            archive.writestr("another.txt", "Unread but still must pass the same check")
    monkeypatch.setattr(zipfile.ZipFile, "open", lambda *_: pytest.fail("No member may open before validation"))
    with pytest.raises(ArchiveError):
        read_book(tmp_path, "prices.xlsx")
    with pytest.raises(UnsafeArchiveError):
        read_docx_text(doc, tmp_path)
    with pytest.raises(ArchiveError):
        _unpack(tmp_path, "data.zip")


@pytest.mark.parametrize("bad", ["extra", "comment", "archive_comment", "link", "case", "directory",
                                  "parent", "drive", "backslash", "empty", "reserved", "reparse"])
def test_all_file_readers_refuse_ambiguous_names_or_metadata(tmp_path, bad):
    names = {"case": "NOTES.txt", "parent": "../note.txt", "drive": "D:note.txt",
             "backslash": r"work\note.txt", "empty": "a//b.txt", "reserved": "nul.txt", "directory": "notes/"}
    write_book(tmp_path, "prices.xlsx", {"Data": [["label"], ["code"]]})
    doc = make_package(tmp_path, "notes.docx")
    for item in (doc, tmp_path / "prices.xlsx"):
        with zipfile.ZipFile(item, "a") as z:
            if item.suffix == ".xlsx" and bad == "case":
                z.writestr("notes.txt", "Text")
            info = zipfile.ZipInfo(names.get(bad, "extra.txt"))
            if bad == "backslash":
                # Windows normally normalizes separators before writing the test file.
                info.filename = names[bad]
            if bad == "link":
                info.external_attr = stat.S_IFLNK << 16
            if bad == "reparse":
                info.external_attr = 0x400
            if bad == "comment":
                info.comment = b"annotation"
            if bad == "archive_comment":
                z.comment = b"annotation"
            if bad == "extra":
                info.extra = b"\x55\x54\x00\x00"
            z.writestr(info, b"text")
    with pytest.raises(ArchiveError):
        read_book(tmp_path, "prices.xlsx")
    with pytest.raises(UnsafeArchiveError):
        read_docx_text(doc, tmp_path)


def test_original_filename_and_integrity_are_validated(tmp_path):
    info = zipfile.ZipInfo("one.txt")
    info.orig_filename = "other.txt"
    with pytest.raises(ArchiveError, match="Zip-Slip"):
        check_entry(info)
    path = make_package(tmp_path, "notes.zip")
    source = path.read_bytes()
    path.write_bytes(source.replace(b"Small review", b"Large review"))
    with pytest.raises(ArchiveError, match="integrity"):
        read_archive(path, max_files=2, max_total=512)
    path.write_bytes(source[:-3])
    with pytest.raises(ArchiveError):
        read_archive(path, max_files=2, max_total=512)
