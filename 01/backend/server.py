import os
import time
import uuid
import random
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
client_hug = Client_hug("akhaliq/Z-Image-Turbo", token=os.environ["HF_API_KEY"])

@app.route("/generate-hw1-magic", methods=["POST"])
def generate_hw1_magic():
    payload = request.get_json(silent=True) or {}
    prompt = payload.get("prompt", "A vibrant, fun, and colorful birthday gift card for a 10-year-old boy (white skin, dark hair). Features a playful illustration of a video game controller, glowing stars, and a birthday cake. Digital art style, bright colors, festive atmosphere.")
    cost_per_hour = 0.75 # L40S preemptible reference price
    cost_per_second = cost_per_hour / 3600

    generation_times = []
    image_paths = []

    try:
        for i in range(10):
            t0 = time.perf_counter()

            res = client.v1.ai_image_generator.generate(
                image_count=1,
                style={"prompt": prompt, "tool": "general"},
                aspect_ratio="1:1",
                model="z-image-turbo",
                name=f"gift_card_{uuid.uuid4().hex[:8]}",
                resolution="640px",
                wait_for_completion=True,
                download_outputs=True,
                download_directory=str(OUTPUT_DIR)
            )

            t1 = time.perf_counter()
            generation_times.append(t1 - t0)

            if res.downloaded_paths:
                filename = Path(res.downloaded_paths[0]).name
                image_paths.append(f"http://localhost:9696/outputs/{filename}")

    except Exception as e:
        return jsonify({"error": f"Magic Hour failed: {str(e)}"}), 500

    median_time = sorted(generation_times)[len(generation_times) // 2]
    cost_per_asset = median_time * cost_per_second
    projected_cost_1000 = cost_per_asset * 1000

    return jsonify({
        "status": "success",
        "prompt": prompt,
        "times_seconds": [round(t, 3) for t in generation_times],
        "median_time_seconds": round(median_time, 3),
        "math": {
            "cost_per_hour_assumed": cost_per_hour,
            "cost_per_asset_usd": round(cost_per_asset, 6),
            "projected_cost_at_1000_usd": round(projected_cost_1000, 4)
        },
        "images": image_paths
    })

@app.route("/generate-hw1", methods=["POST"])
def generate_hw1():
    payload = request.get_json(silent=True) or {}
    prompt = payload.get("prompt", "A vibrant, fun, and colorful birthday gift card for a 10-year-old boy (white skin, dark hair). Features a playful illustration of a video game controller, glowing stars, and a birthday cake. Digital art style, bright colors, festive atmosphere.")
    cost_per_hour = 6.0
    cost_per_second = cost_per_hour / 3600
    generation_times = []
    image_urls = []
    
    try:
        for i in range(1):
            current_seed = random.randint(1, 1000000)
            
            t0 = time.perf_counter()
            
            result = client_hug.predict(
                prompt=prompt,
                height=512,
                width=512,
                num_inference_steps=4,
                seed=current_seed,
                randomize_seed=False,
                api_name="/generate_image"
            )
            
            t1 = time.perf_counter()
            generation_times.append(t1 - t0)
            image_urls.append(str(result[0]))                
    except Exception as e:
        return jsonify({"error": f"HF Space failed: {str(e)}"}), 500

    median_time = sorted(generation_times)[len(generation_times) // 2]
    cost_per_asset = median_time * cost_per_second
    projected_cost_1000 = cost_per_asset * 1000

    return jsonify({
        "status": "success",
        "prompt": prompt,
        "times_seconds": [round(t, 3) for t in generation_times],
        "median_time_seconds": round(median_time, 3),
        "math": {
            "cost_per_hour_assumed": cost_per_hour,
            "cost_per_asset_usd": round(cost_per_asset, 6),
            "projected_cost_at_1000_usd": round(projected_cost_1000, 4)
        },
        "images": image_urls
    })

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
        #"api": client_hug.view_api(),
        #"api_key_set": bool(os.environ.get("MAGIC_HOUR_API_KEY")),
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
