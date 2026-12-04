import asyncio
import base64

import pytest
from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer

from chromatica.images import ImageLibrary, add_image_routes, MAX_BODY
from chromatica.settings import Settings


def payload():
    # The API stores normalized client JPEG bytes; browser decoding is tested in WebGL.
    return {"name": "../../test.jpg", "jpeg": base64.b64encode(b"\xff\xd8\xfftest\xff\xd9").decode(),
            "colors": [[0.1, 0.3, 0.8]] * 6}


def test_collection_survives_restart_and_repairs_deleted_selection(tmp_path):
    library = ImageLibrary(Settings(tmp_path / "settings.json"))
    first, second = library.add(payload()), library.add(payload())
    assert library.path(first["id"]).parent == tmp_path / "images"
    library.update({"selected": second["id"], "fit": 1, "interval": 30})
    restored = ImageLibrary(Settings(tmp_path / "settings.json"))
    assert restored.options["selected"] == second["id"]
    assert restored.options["fit"] == 1 and restored.options["interval"] == 30
    restored.delete(second["id"])
    assert restored.options["selected"] == first["id"]
    assert not restored.path(second["id"]).exists()
    restored.delete(first["id"])
    assert restored.options["selected"] == ""


@pytest.mark.parametrize("change", [{"fit": 0.5}, {"focus_x": float("nan")}, {"focus_x": 2}, {"fit": 3},
                                     {"interval": 1}, {"focus_y": -1}, {"selected": "missing"}, {"selected": []}])
def test_invalid_settings_do_not_partially_apply(tmp_path, change):
    library = ImageLibrary(Settings(tmp_path / "settings.json"))
    with pytest.raises(ValueError):
        library.update({"focus_x": 0.1, **change})
    assert library.options["focus_x"] == 0.5


def test_old_effect_options_are_dropped(tmp_path):
    settings = Settings(tmp_path / "settings.json")
    settings.set("images", {"items": [], "options": {"effect": 2, "strength": 0.3, "accent": 0.9, "focus_x": 0.8}})
    library = ImageLibrary(settings)
    assert "effect" not in library.options and "accent" not in library.options and library.options["focus_x"] == 0.8


def test_image_api_upload_read_delete_and_bounds(tmp_path):
    async def scenario():
        app = web.Application(client_max_size=8 * 1024 * 1024)
        add_image_routes(app, Settings(tmp_path / "settings.json"))
        async with TestClient(TestServer(app)) as client:
            response = await client.post("/api/images", json=payload())
            assert response.status == 200
            image_id = (await response.json())["items"][0]["id"]
            response = await client.get(f"/api/images/{image_id}.jpg")
            assert response.status == 200 and response.content_type == "image/jpeg"
            assert (await response.read()).startswith(b"\xff\xd8\xff")
            assert (await client.patch("/api/images", json={"selected": image_id, "fit": 1})).status == 200
            assert (await client.post("/api/images", json={**payload(), "jpeg": "<svg>"})).status == 400
            assert (await client.post("/api/images", json=[])).status == 400
            assert (await client.post("/api/images", data=b" " * (MAX_BODY + 1))).status == 413
            assert (await client.get("/api/images/not-an-id.jpg")).status == 404
            assert (await client.delete(f"/api/images/{image_id}")).status == 200
            assert (await client.get(f"/api/images/{image_id}.jpg")).status == 404
            assert (await (await client.get("/api/images")).json())["items"] == []
    asyncio.run(scenario())
