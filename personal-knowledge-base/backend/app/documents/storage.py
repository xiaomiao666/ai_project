import hashlib
import os
from pathlib import Path
from uuid import uuid4

from fastapi import HTTPException, UploadFile

from app.core.config import Settings

ALLOWED_EXTENSIONS = {".docx": "docx", ".md": "markdown", ".pdf": "pdf"}


async def store_upload(upload: UploadFile, settings: Settings) -> tuple[str, int, str]:
    original_name = Path(upload.filename or "document").name
    suffix = Path(original_name).suffix.lower()
    if suffix not in ALLOWED_EXTENSIONS:
        raise HTTPException(status_code=415, detail="仅支持 DOCX、Markdown 和 PDF 文件")
    settings.files_dir.mkdir(parents=True, exist_ok=True)
    key = f"{uuid4()}{suffix}"
    target = settings.files_dir / key
    temp = settings.files_dir / f".{key}.tmp"
    digest = hashlib.sha256()
    size = 0
    try:
        with temp.open("wb") as output:
            while block := await upload.read(1024 * 1024):
                size += len(block)
                if size > settings.upload_max_bytes:
                    raise HTTPException(status_code=413, detail="文件超过上传大小限制")
                digest.update(block)
                output.write(block)
        if size == 0:
            raise HTTPException(status_code=400, detail="不能上传空文件")
        os.replace(temp, target)
    except Exception:
        temp.unlink(missing_ok=True)
        raise
    return key, size, digest.hexdigest()
