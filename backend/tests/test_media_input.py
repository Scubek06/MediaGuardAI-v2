import hashlib
from io import BytesIO
from pathlib import Path

import pytest
from fastapi import UploadFile
from PIL import Image

from app.core.exceptions import ValidationAppError
from app.utils.validation import MEDIA_EXTENSIONS, validate_and_save_upload
from test_media_visual_summary import MockVisionGateway, agent, provider_result


async def test_upload_is_bounded_and_partial_files_removed(tmp_path: Path) -> None:
    data = b"ID3" + b"x" * 2_100_000

    async def save(payload: bytes, limit: int):
        return await validate_and_save_upload(
            UploadFile(BytesIO(payload), filename="demo.mp3"),
            project_id="p",
            storage_root=tmp_path,
            subdir="media",
            allowed=MEDIA_EXTENSIONS,
            max_size_bytes=limit,
        )

    for payload, limit in [(b"", 10), (b"bad!", 10), (data, 1_100_000)]:
        with pytest.raises(ValidationAppError):
            await save(payload, limit)
    assert not list(tmp_path.rglob("*.mp3"))
    saved = await save(data, len(data))
    assert saved.checksum_sha256 == hashlib.sha256(data).hexdigest()
    assert saved.file_path.read_bytes() == data


async def test_logo_and_reference_are_separate(tmp_path: Path) -> None:
    image = tmp_path / "label.png"
    Image.new("RGB", (16, 16), "blue").save(image)
    media = agent()
    res = provider_result()
    res.data = {
        "summary": "A blue mark",
        "detected_elements": [
            {"asset_type": "logo", "description": "Blue mark", "source_module": "frame"}
        ],
    }
    media.gateway = MockVisionGateway(res)
    state = dict(
        asset_id="a",
        title="Label",
        file_type="image",
        file_path=str(image),
        frames_dir=str(tmp_path / "frames"),
        reference_assets=[
            dict(
                id="photo",
                asset_type="image",
                perceptual_hash=media.similarity.compute_image_phash(image),
            )
        ],
    )
    state.update(await media._node_similarity(state))
    result = await media._node_synthesize_inventory(state)
    logo, match = result["content_profile"]["detected_elements"]
    assert logo["asset_type"] == "logo" and not logo["similarity_matches"]
    assert match["similarity_matches"][0]["indicator_only"]
    assert match["similarity_matches"][0]["reference_asset_id"] == "photo"
