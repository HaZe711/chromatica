"""Коллекция картинок для экранной сцены «Изображение». Браузер присылает уже
уменьшенный JPEG и шесть цветов картинки."""
from __future__ import annotations

import base64
import json
import binascii
import math
import re
import time
import uuid

from aiohttp import web

MAX_BODY = 6 * 1024 * 1024
MAX_IMAGES = 24
# Подача картинки (приглушение, акценты, волны) — ползунки самой сцены
# web/scenes/image.glsl; здесь — коллекция, кадр и смена картинок.
DEFAULTS = {"selected": "",
            "fit": 0, "focus_x": 0.5, "focus_y": 0.5, "interval": 0, "started": 0}


class ImageLibrary:
    def __init__(self, settings):
        self.settings = settings
        self.folder = settings.path.parent / "images"
        saved = settings.get("images")
        self.items = [item for item in saved.get("items", [])
                      if isinstance(item, dict) and self.path(item.get("id", "")).is_file()]
        saved_options = saved.get("options", {})
        self.options = {key: saved_options.get(key, value) for key, value in DEFAULTS.items()}
        self.repair_selection()

    def path(self, image_id):
        if not isinstance(image_id, str) or not re.fullmatch(r"[a-f0-9]{32}", image_id):
            return self.folder / "invalid"
        return self.folder / f"{image_id}.jpg"

    def repair_selection(self):
        if self.options["selected"] not in {item["id"] for item in self.items}:
            self.options["selected"] = self.items[0]["id"] if self.items else ""
            self.options["started"] = time.time()

    def state(self):
        return {"items": self.items, "options": self.options}

    def save(self):
        self.settings.set("images", self.state())

    def add(self, data):
        if len(self.items) >= MAX_IMAGES:
            raise ValueError("В коллекции уже 24 изображения. Удалите ненужные.")
        try:
            content = base64.b64decode(data.get("jpeg", ""), validate=True)
            colors = data["colors"]
            valid_colors = len(colors) == 6 and all(len(c) == 3 and all(
                isinstance(v, (int, float)) and math.isfinite(v) and 0 <= v <= 1 for v in c) for c in colors)
        except (KeyError, TypeError, ValueError, binascii.Error):
            raise ValueError("Не удалось прочитать изображение или палитру.") from None
        if not valid_colors or not content.startswith(b"\xff\xd8\xff") or not content.endswith(b"\xff\xd9"):
            raise ValueError("Нужен JPEG, подготовленный через кнопку загрузки.")
        if len(content) > 4 * 1024 * 1024:
            raise ValueError("Изображение слишком большое.")
        image_id = uuid.uuid4().hex
        self.folder.mkdir(parents=True, exist_ok=True)
        self.path(image_id).write_bytes(content)
        item = {"id": image_id, "name": str(data.get("name", "Изображение"))[:120], "colors": colors}
        self.items.append(item)
        self.repair_selection()
        self.save()
        return item

    def update(self, data):
        options = dict(self.options)
        if "selected" in data:
            if not isinstance(data["selected"], str) or data["selected"] not in {item["id"] for item in self.items}:
                raise ValueError("Изображение уже удалено.")
            options["selected"] = data["selected"]
        for key, low, high in [("fit", 0, 1), ("focus_x", 0, 1), ("focus_y", 0, 1), ("interval", 0, 600)]:
            if key not in data:
                continue
            value = data[key]
            if not isinstance(value, (int, float)) or not math.isfinite(value) or not low <= value <= high:
                raise ValueError("Недопустимое значение настройки.")
            if key == "fit" and value != int(value):
                raise ValueError("Неизвестный режим.")
            if key == "interval" and value != 0 and value < 10:
                raise ValueError("Интервал должен быть не меньше 10 секунд.")
            options[key] = value
        if "selected" in data or "interval" in data:
            options["started"] = time.time()
        self.options = options
        self.save()

    def delete(self, image_id):
        if image_id not in {item["id"] for item in self.items}:
            raise ValueError("Изображение уже удалено.")
        self.path(image_id).unlink(missing_ok=True)
        self.items = [item for item in self.items if item["id"] != image_id]
        self.repair_selection()
        self.options["started"] = time.time()
        self.save()


def add_image_routes(app, settings):
    library = ImageLibrary(settings)

    async def read_json(request):
        body = bytearray()
        async for chunk in request.content.iter_chunked(65536):
            body.extend(chunk)
            if len(body) > MAX_BODY:
                raise web.HTTPRequestEntityTooLarge(max_size=MAX_BODY, actual_size=len(body))
        try:
            data = json.loads(body)
            if not isinstance(data, dict):
                raise ValueError()
            return data
        except (ValueError, UnicodeDecodeError):
            raise web.HTTPBadRequest(text="Некорректные данные.") from None

    async def state(request):
        return web.json_response(library.state(), headers={"Cache-Control": "no-store"})

    async def mutate(request):
        try:
            if request.method == "DELETE":
                library.delete(request.match_info["id"])
            elif request.method == "POST":
                library.add(await read_json(request))
            else:
                library.update(await read_json(request))
        except ValueError as error:
            raise web.HTTPBadRequest(text=str(error)) from None
        return web.json_response(library.state())

    async def image(request):
        image_id = request.match_info["id"]
        if image_id not in {item["id"] for item in library.items} or not library.path(image_id).is_file():
            raise web.HTTPNotFound()
        return web.FileResponse(library.path(image_id), headers={"Content-Type": "image/jpeg", "X-Content-Type-Options": "nosniff"})

    app.router.add_get("/api/images", state)
    app.router.add_post("/api/images", mutate)
    app.router.add_patch("/api/images", mutate)
    app.router.add_delete("/api/images/{id}", mutate)
    app.router.add_get("/api/images/{id}.jpg", image)
