"""Generate a new, independent repository in a fresh directory. No network access."""
import argparse
import re
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description="Подготовка проекта для одного VPS")
    parser.add_argument("--repo", required=True, help="owner/repository")
    parser.add_argument("--domain", required=True, help="app.example.com")
    parser.add_argument("--out", type=Path, required=True, help="Новая папка проекта")
    args = parser.parse_args()
    if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9-]{0,38}/[a-zA-Z0-9_][a-zA-Z0-9_.-]{0,99}", args.repo):
        parser.error("Укажи OWNER/REPO без URL")
    domain = args.domain.lower()
    labels = domain.split(".")
    if len(labels) < 2 or len(domain) > 220 or not labels[-1].isalpha() or not all(
        re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", label) for label in labels
    ):
        parser.error("Укажи DNS-имя в ASCII без https://, пути и порта")
    source = Path(__file__).resolve().with_name("template")
    out = args.out.resolve()
    if out.exists() or source in out.parents:
        parser.error("Нужна новая папка вне template. Существующие файлы не изменены.")
    files = [p for p in source.rglob("*") if p.is_file() and
             not set(p.parts).intersection({".git", "__pycache__", ".pytest_cache", ".venv"})]
    if not (source / ".github/workflows/release.yml").is_file():
        parser.error("Нет template/.github/workflows/release.yml. Распакуй архив целиком.")
    out.mkdir(parents=True)
    for path in files:
        dest = out / path.relative_to(source)
        dest.parent.mkdir(parents=True, exist_ok=True)
        text = path.read_text(encoding="utf-8").replace("example-owner/example-app", args.repo)
        text = text.replace("app.example.com", domain)
        dest.write_text(text, encoding="utf-8", newline="\n")
    print(f"Проект: {out}\nProduction: https://{domain}/\nPreview (release-002): https://release-002.{domain}/")


if __name__ == "__main__":
    main()
