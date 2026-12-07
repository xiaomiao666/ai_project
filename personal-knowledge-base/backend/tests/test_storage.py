from pathlib import Path

import pytest
from fastapi import HTTPException, UploadFile

from app.core.config import Settings
from app.documents.storage import store_upload


@pytest.mark.asyncio
async def test_store_upload_writes_under_configured_root(tmp_path: Path) -> None:
    upload = UploadFile(filename="notes.md", file=__import__("io").BytesIO(b"# note"))
    settings = Settings(files_dir=tmp_path)

    key, size, digest = await store_upload(upload, settings)

    assert (tmp_path / key).read_bytes() == b"# note"
    assert size == 6
    assert len(digest) == 64
    assert Path(key).name == key


@pytest.mark.asyncio
async def test_store_upload_rejects_unsupported_type(tmp_path: Path) -> None:
    upload = UploadFile(filename="image.png", file=__import__("io").BytesIO(b"bytes"))
    with pytest.raises(HTTPException) as error:
        await store_upload(upload, Settings(files_dir=tmp_path))
    assert error.value.status_code == 415
    assert not list(tmp_path.glob("*")) if tmp_path.exists() else True


@pytest.mark.asyncio
async def test_store_upload_removes_partial_file_after_size_limit(tmp_path: Path) -> None:
    upload = UploadFile(filename="large.md", file=__import__("io").BytesIO(b"12345"))
    with pytest.raises(HTTPException) as error:
        await store_upload(upload, Settings(files_dir=tmp_path, upload_max_bytes=4))
    assert error.value.status_code == 413
    assert not list(tmp_path.iterdir())
