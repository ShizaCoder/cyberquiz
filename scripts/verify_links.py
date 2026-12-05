#!/usr/bin/env python3
"""
Скрипт комплексной проверки целостности конспектов в папке notes/:
1. Наличие всех 27 модулей (module-01.md .. module-27.md), README.md и glossary.md.
2. Проверка всех путей к изображениям ![...](...) — существование файла и ненулевой размер.
3. Проверка всех относительных ссылок [...](./file.md), [...](./file.md#anchor) и [...](#anchor).
4. Проверка отсутствия дублирующихся <a id="..."> внутри одного файла и битой разметки [[...]].
"""

import glob
import os
import re
import sys
import unicodedata

NOTES_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "notes")


def gfm_heading_slug(heading_line: str) -> str:
    """Генерирует GitHub-совместимый якорь заголовка на случай ссылок без <a id>."""
    text = re.sub(r"^#+\s*", "", heading_line.strip())
    text = re.sub(r"<[^>]+>", "", text)
    text = re.sub(r"`([^`]+)`", r"\1", text)
    text = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", text)
    text = text.lower()
    cleaned = []
    for ch in text:
        cat = unicodedata.category(ch)
        if ch == " " or ch == "-":
            cleaned.append("-")
        elif cat.startswith("L") or cat.startswith("N") or ch == "_":
            cleaned.append(ch)
    return "".join(cleaned).strip("-")


def collect_anchors(filepath: str):
    """Возвращает множество всех валидных якорей файла и список дубликатов <a id>."""
    anchors = set()
    explicit_seen = set()
    duplicates = []
    in_code = False

    with open(filepath, encoding="utf-8") as f:
        for lineno, line in enumerate(f, 1):
            if line.strip().startswith("```"):
                in_code = not in_code
                continue
            if in_code:
                continue
            for m in re.finditer(r'<a\s+(?:id|name)="([^"]+)"\s*>', line):
                aid = m.group(1)
                if aid in explicit_seen:
                    duplicates.append((lineno, aid))
                explicit_seen.add(aid)
                anchors.add(aid)
            if line.startswith("#"):
                slug = gfm_heading_slug(line)
                if slug:
                    anchors.add(slug)

    return anchors, duplicates


def main():
    errors = []
    warnings = []

    # 1. Проверка наличия всех обязательных файлов
    expected_files = ["README.md", "glossary.md"] + [f"module-{i:02d}.md" for i in range(1, 28)]
    for fname in expected_files:
        fpath = os.path.join(NOTES_DIR, fname)
        if not os.path.isfile(fpath):
            errors.append(f"ОТСУТСТВУЕТ ОБЯЗАТЕЛЬНЫЙ ФАЙЛ: notes/{fname}")
        elif os.path.getsize(fpath) < 500:
            errors.append(f"ФАЙЛ ПОДОЗРИТЕЛЬНО МАЛ (<500 байт): notes/{fname}")

    md_files = sorted(glob.glob(os.path.join(NOTES_DIR, "*.md")))
    anchors_by_file = {}
    for fpath in md_files:
        fname = os.path.basename(fpath)
        anchors, dups = collect_anchors(fpath)
        anchors_by_file[os.path.abspath(fpath)] = anchors
        for lineno, aid in dups:
            warnings.append(f"Дубликат <a id=\"{aid}\"> в {fname}:{lineno}")

    total_images = 0
    total_links = 0

    for fpath in md_files:
        fname = os.path.basename(fpath)
        base_dir = os.path.dirname(os.path.abspath(fpath))
        in_code = False

        with open(fpath, encoding="utf-8") as f:
            for lineno, line in enumerate(f, 1):
                if line.strip().startswith("```"):
                    in_code = not in_code
                    continue
                if in_code:
                    continue

                # Убираем инлайновый код перед проверкой ссылок
                line_nocode = re.sub(r"`[^`]+`", "", line)

                # Проверка вложенных квадратных скобок вида [[текст](./...)]
                if re.search(r"\[\[[^\]]+\]\([^)]+\)\]", line_nocode):
                    errors.append(f"Вложенная битая ссылка в {fname}:{lineno}: {line.strip()[:100]}")

                # 2. Проверка изображений ![alt](target)
                for m in re.finditer(r"!\[([^\]]*)\]\(([^)]+)\)", line_nocode):
                    total_images += 1
                    img_target = m.group(2).strip()
                    if img_target.startswith(("http://", "https://")):
                        continue
                    img_path = os.path.abspath(os.path.join(base_dir, img_target))
                    if not os.path.isfile(img_path):
                        errors.append(f"БИТАЯ КАРТИНКА в {fname}:{lineno} -> {img_target}")
                    elif os.path.getsize(img_path) == 0:
                        errors.append(f"ПУСТОЙ ФАЙЛ КАРТИНКИ в {fname}:{lineno} -> {img_target}")

                # 3. Проверка обычных ссылок [label](target) (исключая картинки с !)
                for m in re.finditer(r"(?<!!)\[([^\]]+)\]\(([^)]+)\)", line_nocode):
                    total_links += 1
                    target = m.group(2).strip()
                    if target.startswith(("http://", "https://", "mailto:")):
                        continue

                    if "#" in target:
                        file_part, anchor_part = target.split("#", 1)
                    else:
                        file_part, anchor_part = target, ""

                    target_fpath = os.path.abspath(fpath) if not file_part else os.path.abspath(os.path.join(base_dir, file_part))

                    if not os.path.isfile(target_fpath):
                        errors.append(f"БИТАЯ ССЫЛКА НА ФАЙЛ в {fname}:{lineno} -> {target}")
                        continue

                    if anchor_part:
                        valid_anchors = anchors_by_file.get(target_fpath)
                        if valid_anchors is None:
                            valid_anchors, _ = collect_anchors(target_fpath)
                            anchors_by_file[target_fpath] = valid_anchors
                        if anchor_part not in valid_anchors:
                            errors.append(
                                f"БИТЫЙ ЯКОРЬ в {fname}:{lineno} -> {target} (якорь #{anchor_part} не найден в {os.path.basename(target_fpath)})"
                            )

    print(f"Проверено файлов Markdown: {len(md_files)}")
    print(f"Проверено вложений схем/изображений: {total_images}")
    print(f"Проверено внутренних ссылок и якорей: {total_links}")
    if warnings:
        print(f"Предупреждения (дубликаты id внутри одного файла): {len(warnings)}")
        for w in warnings[:20]:
            print("  WARN:", w)
    if errors:
        print(f"ОШИБКИ ({len(errors)}):")
        for e in errors[:50]:
            print("  ERR:", e)
        sys.exit(1)
    else:
        print("УСПЕХ: Ни одной битой ссылки, битого якоря или отсутствующей схемы не обнаружено!")


if __name__ == "__main__":
    main()
