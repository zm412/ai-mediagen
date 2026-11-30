import os
import time
import uuid
from pathlib import Path
from gradio_client import Client as Client_hug

from flask import Flask, jsonify, request, send_from_directory
from flask_cors import CORS
from magic_hour import Client

app = Flask("mediagen1")
CORS(app)

OUTPUT_DIR = Path("/code/outputs")
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)


client = Client(token=os.environ["MAGIC_HOUR_API_KEY"])
client_hug = Client_hug("Efficient-Large-Model/SanaSprint")


def _resolve_local_image() -> tuple[Path | None, str, str | None]:
    """Return (local image path, prompt, error). Accepts multipart 'file' or JSON 'image_url'."""
    if "file" in request.files and request.files["file"].filename:
        f = request.files["file"]
        path = OUTPUT_DIR / f"input_{uuid.uuid4().hex}_{f.filename}"
        f.save(path)
        return path, request.form.get("prompt", "Slow orbit, moving studio light and mist."), None

    payload = request.get_json(silent=True) or {}
    url = payload.get("image_url")
    prompt = payload.get("prompt", "Slow orbit, moving studio light and mist.")
    if not url:
        return None, prompt, "send multipart 'file' or JSON 'image_url'"
    r = requests.get(url, timeout=30)
    if r.status_code != 200:
        return None, prompt, f"failed to download image: HTTP {r.status_code}"
    path = OUTPUT_DIR / f"input_{uuid.uuid4().hex}.png"
    path.write_bytes(r.content)
    return path, prompt, None


@app.route("/health", methods=["GET"])
def health():
    return jsonify({
        "status": "ok",
        "api": client_hug.view_api(),
        "api_key_set": bool(os.environ.get("MAGIC_HOUR_API_KEY")),
    })


@app.route("/generate", methods=["POST"])
def generate():
    image_path, prompt, err = _resolve_local_image()
    if err:
        return jsonify({"error": err}), 400

    # Step 1: upload the local image to Magic Hour, get a file id
    try:
        file_id = client.v1.files.upload_file(str(image_path))
    except Exception as e:  # noqa: BLE001
        return jsonify({"error": f"upload failed: {e}"}), 500

    # Step 2: create the image-to-video job
    try:
        res = client.v1.image_to_video.create(
            style={"prompt": prompt},
            assets={"image_file_path": file_id},
            end_seconds=3.0,
            audio=False,
            model="wan-2.2",
            name=f"mediagen1-{uuid.uuid4().hex[:8]}",
            resolution="480p",
        )
    except Exception as e:  # noqa: BLE001
        return jsonify({"error": f"create failed: {e}"}), 500

    project_id = res.id

    # Step 3: poll until done
    deadline = time.time() + 600  # wan-2.2 can take a few minutes; be generous
    while time.time() < deadline:
        try:
            project = client.v1.video_projects.get(id=project_id)
        except Exception as e:  # noqa: BLE001
            return jsonify({"error": f"poll failed: {e}"}), 500

        status = getattr(project, "status", None)
        if status == "complete":
            downloads = getattr(project, "downloads", None) or []
            url = downloads[0].url if downloads else None
            return jsonify({
                "status": "ok",
                "project_id": project_id,
                "video_url": url,
            })
        if status in ("error", "canceled"):
            return jsonify({"error": f"project {status}", "project_id": project_id}), 500

        time.sleep(5)

    return jsonify({"error": "timeout waiting for render", "project_id": project_id}), 504



@app.route("/outputs/<path:filename>", methods=["GET"])
def serve_output(filename: str):
    return send_from_directory(OUTPUT_DIR, filename, as_attachment=False)
