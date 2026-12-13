import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

MODEL = ("urchade/gliner_multi-v2.1", "443d26d654e0324125a96bebd8e796c14ff2efe6")
ENCODER = ("microsoft/mdeberta-v3-base", "a0484667b22365f84929a935b5e50a51f71f159d")


def sha256(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def smoke_test(directory):
    from gliner import GLiNER

    model = GLiNER.from_pretrained(str(directory), local_files_only=True)
    result = model.predict_entities(
        "Cristiano Ronaldo was born in Funchal.", ["person", "location"], threshold=0.3
    )
    if not any("Ronaldo" in item["text"] for item in result):
        raise RuntimeError("GLiNER не прошёл проверку извлечения сущностей")
    return result


def prepare():
    root = Path("/models")
    destination = root / "gliner"
    manifest_path = root / "manifest.json"
    if manifest_path.exists():
        manifest = json.loads(manifest_path.read_text())
        if manifest.get("model") != list(MODEL) or manifest.get("encoder") != list(ENCODER):
            raise RuntimeError(
                "В томе другая ревизия модели. Сохраните её; требуется отдельный том для новой версии"
            )
        for name, digest in manifest["files"].items():
            path = root / name
            if not path.is_file() or sha256(path) != digest:
                raise RuntimeError(f"Повреждён файл модели: {name}")
        print("Сохранённая ревизия GLiNER проверена", flush=True)
    else:
        if destination.exists():
            raise RuntimeError("Найдена модель без манифеста. Не перезаписываем существующие файлы")
        from huggingface_hub import snapshot_download

        encoder = root / "encoder"
        staging = root / ".gliner-download"
        snapshot_download(
            *MODEL[:1],
            revision=MODEL[1],
            local_dir=staging,
            allow_patterns=["gliner_config.json", "model.safetensors"],
            max_workers=2,
        )
        snapshot_download(
            *ENCODER[:1],
            revision=ENCODER[1],
            local_dir=encoder,
            allow_patterns=[
                "config.json",
                "tokenizer*",
                "special_tokens_map.json",
                "*.model",
                "pytorch_model.bin",
            ],
            max_workers=2,
        )
        config_path = staging / "gliner_config.json"
        config = json.loads(config_path.read_text())
        config["model_name"] = str(encoder)
        config_path.write_text(json.dumps(config))
        staging.replace(destination)
        files = {}
        for folder in (destination, encoder):
            for path in folder.rglob("*"):
                if path.is_file() and ".cache" not in path.parts:
                    path.chmod(0o644)
                    files[str(path.relative_to(root))] = sha256(path)
                elif path.is_dir():
                    path.chmod(0o755)
            folder.chmod(0o755)
        manifest_path.write_text(json.dumps({"model": MODEL, "encoder": ENCODER, "files": files}, indent=2))
        manifest_path.chmod(0o644)
    env = dict(os.environ, HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1")
    subprocess.run([sys.executable, __file__, "--check"], env=env, check=True)


if __name__ == "__main__":
    if "--check" in sys.argv:
        result = smoke_test(Path(os.getenv("GLINER_MODEL_DIR", "/models/gliner")))
        print(json.dumps(result, ensure_ascii=False))
    else:
        prepare()
