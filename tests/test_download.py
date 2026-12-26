import zipfile

import httpx
import pytest

from regridiq.data.download import DownloadError, download, target_path, unpack
from regridiq.data.sources import ALL_SOURCES, DEFAULT_GROUPS, GROUPS, Source, select

BODY = b"time,usage\n" * 100


def make_source(**changes) -> Source:
    fields = {
        "key": "test",
        "group": "test",
        "title": "Test file",
        "url": "https://example.org/data.csv",
        "filename": "data.csv",
        "licence": "CC0-1.0",
        "size_bytes": len(BODY),
    }
    return Source(**{**fields, **changes})


def client_returning(content: bytes, status: int = 200) -> httpx.Client:
    return httpx.Client(
        transport=httpx.MockTransport(lambda _: httpx.Response(status, content=content))
    )


def test_download_saves_the_file(tmp_path):
    with client_returning(BODY) as client:
        path = download(make_source(), tmp_path, client=client)
    assert path == tmp_path / "test" / "data.csv"
    assert path.read_bytes() == BODY


def test_download_keeps_a_file_already_there(tmp_path):
    source = make_source()
    existing = target_path(source, tmp_path)
    existing.parent.mkdir(parents=True)
    existing.write_bytes(b"already here")

    def refuse(_: httpx.Request) -> httpx.Response:
        raise AssertionError("should not download again")

    with httpx.Client(transport=httpx.MockTransport(refuse)) as client:
        assert download(source, tmp_path, client=client).read_bytes() == b"already here"


def test_a_wrong_size_is_refused_and_leaves_nothing(tmp_path):
    with client_returning(BODY[:-1]) as client, pytest.raises(DownloadError, match="expected"):
        download(make_source(), tmp_path, client=client)
    assert not any((tmp_path / "test").iterdir())


def test_a_wrong_checksum_is_refused(tmp_path):
    with client_returning(BODY) as client, pytest.raises(DownloadError, match="SHA-256"):
        download(make_source(sha256="0" * 64), tmp_path, client=client)


def test_http_errors_leave_nothing_behind(tmp_path):
    with client_returning(b"gone", status=404) as client, pytest.raises(httpx.HTTPStatusError):
        download(make_source(size_bytes=None), tmp_path, client=client)
    assert not any((tmp_path / "test").iterdir())


def test_a_zip_unpacks_into_its_folder(tmp_path):
    archive = tmp_path / "homes.zip"
    with zipfile.ZipFile(archive, "w") as zf:
        zf.writestr("homes/House 1.csv", "a,b\n1,2\n")
    dest = unpack(archive, tmp_path / "homes")
    assert (dest / "homes" / "House 1.csv").read_text() == "a,b\n1,2\n"


def test_unpacking_refuses_entries_outside_the_folder(tmp_path):
    archive = tmp_path / "evil.zip"
    with zipfile.ZipFile(archive, "w") as zf:
        zf.writestr("../evil.txt", "gotcha")
    with pytest.raises(DownloadError, match="outside"):
        unpack(archive, tmp_path / "out")
    assert not (tmp_path / "evil.txt").exists()


def test_sources_have_unique_keys_and_https_links():
    keys = [source.key for source in ALL_SOURCES]
    assert len(keys) == len(set(keys))
    assert all(source.url.startswith("https://") for source in ALL_SOURCES)
    assert {source.group for source in ALL_SOURCES} == set(GROUPS)


def test_the_default_download_is_precon_and_weather():
    assert {source.group for source in select()} == set(DEFAULT_GROUPS)
    with pytest.raises(ValueError, match="Unknown data group"):
        select(["nope"])
