"""Raw store: documents kept as received, under their SHA-256, never rewritten.

``<root>/<aa>/<sha256>.<ext>`` holds the body, ``<root>/<aa>/<sha256>.meta.json`` its metadata.
The folder is local data: it is never versioned nor published.
"""
from __future__ import annotations

import codecs
import hashlib
import io
import json
import os
import re
import tempfile
import zipfile
import zlib
from pathlib import Path

_SHA = re.compile(r"[0-9a-f]{64}")
_EXT = re.compile(r"[a-z0-9]{1,8}")
_CHARSET = re.compile(r"charset\s*=\s*\"?([\w.:-]+)", re.IGNORECASE)
_XML_ENCODING = re.compile(rb"^<\?xml[^>]*encoding=[\"']([\w.:-]+)[\"']")
_META = ".meta.json"
_ZIP = b"PK\x03\x04"
_NESTED, _READABLE = (".zip", ".xlsx"), (".xml", ".csv", ".txt", ".json")
MAX_MEMBER, MAX_ARCHIVE = 16_000_000, 64_000_000


# --- archives -----------------------------------------------------------------------

def read_member(archive, name):
    """Bytes of a member of an open ZIP, refused when it is absent, unreadable or too large."""
    try:
        with archive.open(name) as member:
            data = member.read(MAX_MEMBER + 1)
    except KeyError as exc:
        raise ValueError("fichier absent de l'archive : " + name) from exc
    except (zipfile.BadZipFile, zlib.error, OSError, EOFError, RuntimeError, NotImplementedError) as exc:
        raise ValueError("fichier illisible dans l'archive : " + name) from exc
    if len(data) > MAX_MEMBER:
        raise ValueError("fichier trop volumineux dans l'archive : " + name)
    return data


def _archive_texts(body, depth):
    """Texts of the readable members of a ZIP, one level of workbooks included."""
    with zipfile.ZipFile(io.BytesIO(body)) as archive:
        for name in archive.namelist():
            if name.lower().endswith(_NESTED) and depth:
                yield from _archive_texts(read_member(archive, name), depth - 1)
            elif name.lower().endswith(_READABLE):
                yield decode(read_member(archive, name))


def _archive_text(body):
    parts, size = [], 0
    for text in _archive_texts(body, 1):
        size += len(text)
        if size > MAX_ARCHIVE:
            raise ValueError("archive trop volumineuse")
        parts.append(text)
    return "\n".join(parts)


# --- text -----------------------------------------------------------------------------

def _known_codec(name):
    try:
        return codecs.lookup(name).name
    except LookupError:
        return None


def decode(body, content_type=""):
    """Text of a document: BOM, then declared charset, then XML declaration, then UTF-8.

    Undecodable bytes become U+FFFD: the text stays usable and the body stays untouched. The text of an
    archive is the text of its members, in order.
    """
    if body.startswith(_ZIP):
        try:
            return _archive_text(body)
        except zipfile.BadZipFile:
            pass                        # not an archive after all: read as text below
    if body.startswith(codecs.BOM_UTF8):
        return body.decode("utf-8-sig", errors="replace")
    declared = _CHARSET.search(content_type or "")
    inside = _XML_ENCODING.match(body)
    name = declared.group(1) if declared else inside.group(1).decode("ascii") if inside else "utf-8"
    return body.decode(_known_codec(name) or "utf-8", errors="replace")


# --- store ----------------------------------------------------------------------------

def _write(path, data):
    """Write a new file in one step, so that a reader never sees half of it."""
    handle, tmp = tempfile.mkstemp(dir=path.parent, prefix=".tmp-")
    try:
        with os.fdopen(handle, "wb") as out:
            out.write(data)
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


class RawStore:
    """Append-only store of raw documents."""

    def __init__(self, root):
        self.root = Path(root)

    def _folder(self, sha256):
        if not isinstance(sha256, str) or not _SHA.fullmatch(sha256):
            raise ValueError("Empreinte SHA-256 invalide : " + str(sha256))
        return self.root / sha256[:2]

    def _body_path(self, sha256):
        """The stored body, or None."""
        folder = self._folder(sha256)
        found = [p for p in folder.glob(sha256 + ".*") if not p.name.endswith(_META)]
        return found[0] if found else None

    def put(self, body, meta, ext):
        """Store ``body`` with its metadata; the SHA-256 (hex). A known content is never rewritten."""
        if not _EXT.fullmatch(ext or ""):
            raise ValueError("Extension de document invalide : " + str(ext))
        sha256 = hashlib.sha256(body).hexdigest()
        folder = self._folder(sha256)
        folder.mkdir(parents=True, exist_ok=True)
        if self._body_path(sha256) is None:
            _write(folder / (sha256 + "." + ext), bytes(body))
        path = folder / (sha256 + _META)
        if not path.exists():
            record = dict(meta, sha256=sha256, size=len(body))
            _write(path, json.dumps(record, ensure_ascii=False, indent=1, sort_keys=True).encode("utf-8"))
        return sha256

    def has(self, sha256):
        """True when the body and its metadata are stored."""
        try:
            return self._body_path(sha256) is not None and (self._folder(sha256) / (sha256 + _META)).is_file()
        except ValueError:
            return False

    def get(self, sha256):
        """The body, checked against its digest."""
        path = self._body_path(sha256)
        if path is None:
            raise ValueError("Document absent du magasin brut : " + sha256)
        body = path.read_bytes()
        if hashlib.sha256(body).hexdigest() != sha256:
            raise ValueError("Document altéré dans le magasin brut : " + sha256)
        return body

    def meta(self, sha256):
        path = self._folder(sha256) / (sha256 + _META)
        if not path.is_file():
            raise ValueError("Métadonnées absentes du magasin brut : " + sha256)
        return json.loads(path.read_text(encoding="utf-8"))

    def text(self, sha256):
        """The document as text (see ``decode``)."""
        return decode(self.get(sha256), self.meta(sha256).get("content_type", ""))
