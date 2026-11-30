## Reproducibility
### Local run

```bash
uv sync --locked
uv run gunicorn --bind=0.0.0.0:9696 predict:app

# Optional: to regenerate pipeline.bin from scratch
uv run python train.py
```
### Container run

```bash
docker build -t ai-medgen1 .
docker run --rm -p 9696:9696 ai-medgen1
```


