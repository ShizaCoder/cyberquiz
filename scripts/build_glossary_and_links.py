#!/usr/bin/env python3
"""
Скрипт сборки общего оглавления курса (notes/README.md),
единого глоссария терминов (notes/glossary.md) и высокоточной
перелинковки терминов между конспектами модулей (notes/module-01.md .. module-27.md).

Скрипт идемпотентен: при повторном запуске ранее проставленные автоссылки
корректно очищаются и пересобираются без дублирования и вложенных скобок.
"""

import glob
import os
import re
import unicodedata
from collections import OrderedDict, defaultdict

NOTES_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "notes")

# Однословные заимствованные/специальные русские ИБ-термины, которые однозначны даже из одного слова
ALLOWED_SINGLE_RU_TERMS = {
    "фишинг", "вишинг", "смишинг", "фарминг", "уэйлинг", "претекстинг",
    "тайпосквоттинг", "пиггибэкинг", "тейлгейтинг", "шоулдерсёрфинг",
    "дампстер-дайвинг", "имперсонация", "руткит", "руткиты", "бэкдор", "бэкдоры",
    "ботнет", "ботнеты", "кейлоггер", "кейлоггеры", "шифровальщик", "шифровальщики",
    "криптоджекинг", "токенизация", "обфускация", "микросегментация",
    "гиперсегрегация", "контейнеризация", "джейлбрейк", "рутирование",
    "сайдлоадинг", "болларды", "стеганография", "неотказуемость",
    "хактивисты", "скрипт-кидди", "эксплойт", "эксплойты", "гипервизор",
    "песочница", "спуфинг", "сниффинг", "хэширование", "хеширование",
    "блюджекинг", "блюснарфинг", "грейвар", "сникернет",
}

# Общие английские одиночные слова и слишком частые базовые сокращения, которые не нужно автолинковать
AMBIGUOUS_EN_WORDS = {
    "ip", "it", "os", "is", "in", "at", "or", "and", "not", "for", "the", "all",
    "any", "ack", "syn", "fin", "rst", "urg", "psh", "lan", "wan", "man", "pan",
    "tcp", "udp", "mac", "ram", "rom", "cpu", "gpu", "gui", "cli", "api", "url",
    "uri", "usb", "pin", "isp", "dns", "http", "https", "ftp", "ssh", "tls", "ssl",
    "vpn", "dos", "soc", "cia", "iot", "byod", "acl", "acls", "ace", "aces", "nat",
    "pat", "arp", "icmp", "dhcp", "pii", "phi", "log", "logs", "host", "hosts",
    "port", "ports", "data", "risk", "user", "users", "root", "file", "files",
    "web", "net", "key", "keys", "hash", "code", "spam", "worm", "virus",
    "group", "groups", "service", "services", "process", "processes", "thread",
    "threads", "handle", "handles", "client", "clients", "server", "servers",
    "router", "routers", "switch", "switches", "firewall", "firewalls", "packet",
    "packets", "frame", "frames", "segment", "segments", "header", "headers",
    "threat", "threats", "attack", "attacks", "hacker", "hackers", "policy",
    "policies", "standard", "standards", "guideline", "guidelines", "control",
    "controls", "compliance", "governance", "baseline", "sandbox", "containers",
    "container", "cluster", "clustering", "mirroring", "striping", "parity",
    "checksum", "backups", "backup", "windows", "linux", "macos", "android",
    "apple", "cisco", "microsoft", "google", "internet", "ethernet", "wireless",
    "bluetooth", "infrared", "biometrics", "surveillance", "fencing", "power",
    "input", "output", "scope", "discover", "assess", "report", "verify",
    "remediate", "analyze", "investigate", "ava", "high", "low", "medium", "none",
    "critical", "type", "mode", "tree", "shell", "kernel", "registry",
}

# Собственные однословные латинские названия инструментов/протоколов в TitleCase
ALLOWED_TITLECASE_EN_TOOLS = {
    "Snort", "Zeek", "Sguil", "Kibana", "Wireshark", "Stuxnet", "Shodan",
    "Zigbee", "Metasploit", "Tripwire", "Kerberos", "Teredo", "Docker",
    "Kubernetes", "Ansible", "Puppet", "Telnet", "Syslog", "BitTorrent",
    "Tor", "Gatekeeper",
}

SKIP_ANCHOR_PREFIXES = (
    "section-",
    "summary",
    "module-",
    "mitigating-",
    "defending-",
    "establishing-",
    "configuring-",
    "implement-",
    "modify-",
    "intro-",
)


def gfm_heading_slug(heading_line: str) -> str:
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


def strip_md_formatting(s: str) -> str:
    """Удаляет HTML-якоря и внешние ссылки, оставляя чистый читаемый текст."""
    s = re.sub(r'<a\s+id="[^"]+"\s*>\s*</a>', "", s)
    s = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s


def clean_term_name(t: str) -> str:
    """Очищает заголовок термина от ведущей нумерации разделов/списков вида '4. ' или '8.7.2. '."""
    t = strip_md_formatting(t).rstrip(":—–- ")
    t = re.sub(r"^\d+\.\d+(?:\.\d+)*(?:[–-]\d+(?:\.\d+)*)*\.?\s+", "", t)
    t = re.sub(r"^\d+\.\s+", "", t)
    t = re.sub(r"^Шаг\s+\d+\s*[—–:-]\s*", "", t, flags=re.IGNORECASE)
    return t.strip()


def truncate_sentence(text: str, max_len: int = 320) -> str:
    """Берёт первое осмысленное предложение и аккуратно очищает краевую пунктуацию."""
    text = strip_md_formatting(text)
    text = re.sub(r"^[-*•]\s*", "", text)
    text = re.sub(r"^\d+\.\s*", "", text)
    text = re.sub(r"^>\s*(\*\*[^*]+\*\*:?\s*)?", "", text)
    text = re.sub(r"^[,.;:—–\s-]+", "", text).strip()
    if len(text) <= max_len:
        res = text
    else:
        m = re.search(r"^(.{80," + str(max_len) + r"}?[.!?])(?:\s|$)", text)
        if m:
            res = m.group(1).strip()
        else:
            cut = text[:max_len].rsplit(" ", 1)[0]
            res = cut.rstrip(",;:") + "…"
    if res.endswith(":"):
        res = res[:-1].rstrip() + "."
    return res


def has_meaningful_text(s: str, min_alnum: int = 12) -> bool:
    return sum(1 for ch in s if ch.isalnum()) >= min_alnum


def parse_module_metadata(filepath: str):
    """Извлекает номер модуля, главный заголовок и разделы H2 с их якорями."""
    filename = os.path.basename(filepath)
    mod_num = int(re.search(r"module-(\d+)\.md", filename).group(1))
    with open(filepath, encoding="utf-8") as f:
        text = f.read()

    lines = text.splitlines()
    title = f"Модуль {mod_num}"
    for line in lines:
        if line.startswith("# "):
            title = line[2:].strip()
            break

    sections = []
    for i, line in enumerate(lines):
        if line.startswith("## ") and "О чём эта лекция" not in line and "Итоги модуля" not in line:
            sec_title = strip_md_formatting(line[3:].strip())
            sec_anchor = None
            for back in range(1, 7):
                if i - back >= 0:
                    prev = lines[i - back].strip()
                    m = re.match(r'^<a\s+id="([^"]+)"\s*>\s*</a>$', prev)
                    if m:
                        sec_anchor = m.group(1)
                        break
                    elif prev != "" and prev != "---":
                        break
            if not sec_anchor:
                sec_anchor = gfm_heading_slug(line)
            sections.append((sec_title, sec_anchor))

    return {
        "num": mod_num,
        "filename": filename,
        "title": strip_md_formatting(title),
        "sections": sections,
    }


def extract_terms_from_module(filepath: str):
    """Извлекает определения терминов с якорями <a id="..."></a> из файла модуля."""
    filename = os.path.basename(filepath)
    mod_num = int(re.search(r"module-(\d+)\.md", filename).group(1))
    with open(filepath, encoding="utf-8") as f:
        text = f.read()

    intro = text.split("\n---\n")[0]
    toc_ids = set(re.findall(r"\(#([^)]+)\)", intro))
    lines = text.splitlines()
    extracted = []

    for i, line in enumerate(lines):
        for m in re.finditer(r'<a\s+id="([^"]+)"\s*>\s*</a>', line):
            aid = m.group(1).strip()
            if any(aid.startswith(p) for p in SKIP_ANCHOR_PREFIXES) or aid.endswith("-summary") or aid.endswith("-section"):
                continue

            after = line[m.end():].strip()

            # Случай 1: строка таблицы
            if line.lstrip().startswith("|"):
                cells = [c.strip() for c in line.strip().strip("|").split("|")]
                cell_idx = 0
                for idx, c in enumerate(cells):
                    if f'id="{aid}"' in c:
                        cell_idx = idx
                        break
                cell_clean = strip_md_formatting(cells[cell_idx])
                bm = re.search(r"\*\*([^*]+)\*\*", cell_clean)
                term_name = bm.group(1).strip() if bm else cell_clean.strip("* ")
                other_cells = [strip_md_formatting(c).replace("**", "") for idx, c in enumerate(cells) if idx != cell_idx and strip_md_formatting(c)]
                definition = " — ".join(other_cells) if other_cells else cell_clean.replace("**", "")
                definition = truncate_sentence(definition)
                if term_name and len(term_name) >= 2:
                    extracted.append({
                        "id": aid,
                        "term": term_name.rstrip(":—–- "),
                        "definition": definition if has_meaningful_text(definition, 5) else term_name,
                        "mod_num": mod_num,
                        "filename": filename,
                    })
                continue

            # Случай 2: якорь прямо перед **Термин** в списке или абзаце
            if after.startswith("**"):
                bm = re.match(r"^\*\*([^*]+)\*\*(.*)$", after)
                if bm:
                    term_name = strip_md_formatting(bm.group(1)).rstrip(":—–- ")
                    rest = bm.group(2).strip()
                    rest_clean = truncate_sentence(rest)
                    if not has_meaningful_text(rest_clean):
                        # Фолбэк на полное предложение строки
                        full_line_clean = truncate_sentence(line.replace("**", ""))
                        definition = full_line_clean if has_meaningful_text(full_line_clean) else term_name
                    else:
                        definition = rest_clean
                    extracted.append({
                        "id": aid,
                        "term": term_name,
                        "definition": definition,
                        "mod_num": mod_num,
                        "filename": filename,
                    })
                    continue

            # Случай 3: якорь внутри **жирного текста** или посреди строки
            if after != "":
                line_clean = strip_md_formatting(line)
                prefix_with_anchor = line[:m.end()]
                after_raw = line[m.end():]
                bm_inside = re.match(r"^([^*]+)\*\*(.*)$", after_raw)
                if bm_inside and "**" in prefix_with_anchor:
                    left_bold = strip_md_formatting(prefix_with_anchor.rsplit("**", 1)[-1])
                    term_name = (left_bold + strip_md_formatting(bm_inside.group(1))).strip().rstrip(":—–- ")
                    rest_try = truncate_sentence(bm_inside.group(2))
                    definition = rest_try if has_meaningful_text(rest_try, 20) else truncate_sentence(line_clean.replace("**", ""))
                else:
                    bms = re.findall(r"\*\*([^*]+)\*\*", after_raw)
                    if bms:
                        term_name = strip_md_formatting(bms[0]).rstrip(":—–- ")
                    else:
                        bms_all = re.findall(r"\*\*([^*]+)\*\*", line_clean)
                        term_name = bms_all[0].rstrip(":—–- ") if bms_all else aid
                    definition = truncate_sentence(line_clean.replace("**", ""))
                if term_name and len(term_name) >= 2:
                    extracted.append({
                        "id": aid,
                        "term": term_name,
                        "definition": definition if has_meaningful_text(definition, 5) else term_name,
                        "mod_num": mod_num,
                        "filename": filename,
                    })
                continue

            # Случай 4: отдельный якорь <a id="..."></a> перед заголовком или абзацем
            j = i + 1
            while j < len(lines) and (not lines[j].strip() or re.match(r'^<a\s+id="[^"]+"\s*>\s*</a>$', lines[j].strip())):
                j += 1
            if j >= len(lines):
                continue
            target_line = lines[j].strip()
            if target_line.startswith("# ") or target_line.startswith("## "):
                continue
            if aid in toc_ids and target_line.startswith("### "):
                k = j + 1
                while k < len(lines) and not lines[k].strip():
                    k += 1
                first_para = lines[k].strip() if k < len(lines) else ""
                if not re.match(r"^[-*]?\s*\*\*[^*]+\*\*\s*[—–-]", first_para):
                    continue

            if target_line.startswith("###"):
                heading_title = clean_term_name(re.sub(r"^#+\s*", "", target_line))
                k = j + 1
                while k < len(lines) and not lines[k].strip():
                    k += 1
                first_para = lines[k].strip() if k < len(lines) else ""
                bm_para = re.match(r"^[-*]?\s*(?:<a[^>]+></a>)?\*\*([^*]+)\*\*\s*[—–:-]\s*(.+)$", first_para)
                if bm_para:
                    term_name = strip_md_formatting(bm_para.group(1)).rstrip(":—–- ")
                    definition = truncate_sentence(bm_para.group(2))
                else:
                    term_name = heading_title
                    definition = truncate_sentence(first_para.replace("**", "")) if first_para and not first_para.startswith("|") and not first_para.startswith("!") else heading_title
                if term_name and len(term_name) >= 2:
                    extracted.append({
                        "id": aid,
                        "term": term_name,
                        "definition": definition if has_meaningful_text(definition, 5) else term_name,
                        "mod_num": mod_num,
                        "filename": filename,
                    })
            else:
                bm_para = re.search(r"\*\*([^*]+)\*\*", target_line)
                term_name = strip_md_formatting(bm_para.group(1)).rstrip(":—–- ") if bm_para else aid
                definition = truncate_sentence(target_line.replace("**", ""))
                extracted.append({
                    "id": aid,
                    "term": term_name,
                    "definition": definition if has_meaningful_text(definition, 5) else term_name,
                    "mod_num": mod_num,
                    "filename": filename,
                })

    return extracted


def extract_aliases(term_str: str):
    """
    Генерирует высокоточные однозначные поисковые фразы из заголовка термина:
    - Латинские аббревиатуры и собственные технические названия (AES, DNSSEC, BitLocker, CVSS, Snort...)
    - Многословные англоязычные и русскоязычные ИБ-термины (Zero Trust, социальная инженерия, переполнение буфера...)
    - Узкоспециальные заимствованные однословные русские термины из белого списка (фишинг, руткит, ботнет, токенизация...)
    """
    aliases = set()
    paren_parts = re.findall(r"\(([^)]+)\)", term_str)
    outside = re.sub(r"\([^)]*\)", "", term_str).strip()

    candidates = []
    for chunk in [outside] + paren_parts:
        for sub in re.split(r"\s*/\s*|\s*,\s*|\s+—\s+|\s+–\s+", chunk):
            sub = sub.strip(" «»\"'`*.:;—–-")
            if sub:
                candidates.append(sub)

    for c in candidates:
        c_clean = re.sub(r"\s+", " ", c).strip()
        low = c_clean.lower()
        if len(c_clean) < 3 or len(c_clean) > 52:
            continue

        # Чисто латинские термины / аббревиатуры
        if re.match(r"^[A-Za-z0-9][A-Za-z0-9/.+& -]+$", c_clean):
            if low in AMBIGUOUS_EN_WORDS:
                continue
            words = c_clean.split()
            if len(words) == 1:
                # Однословный латинский термин: только аббревиатуры в ВЕРХНЕМ регистре, с цифрами, CamelCase или из списка инструментов
                if (
                    c_clean.isupper()
                    or any(ch.isdigit() for ch in c_clean)
                    or any(ch.isupper() for ch in c_clean[1:])
                    or c_clean in ALLOWED_TITLECASE_EN_TOOLS
                ):
                    aliases.add((c_clean, True))
            else:
                # Многословный английский термин (например, Zero Trust, Cyber Kill Chain, DNS Sinkhole, SQL Injection)
                if len(c_clean) >= 8 and not low.startswith(("what ", "how ", "the ", "other ")):
                    aliases.add((c_clean, False))
        else:
            # Кириллический или смешанный (русско-английский, напр. SQL-инъекция, DNS-спуфинг) термин
            if re.search(r"\b(что|зачем|как|виды|типы|методы|обзор|введение|основы|этапы|шаг|часть|правила|другие|причины|защита)\b", low):
                continue
            words = c_clean.split()
            has_latin_hyphen = bool(re.match(r"^[A-Za-z0-9]+-[а-яА-ЯёЁ]+$", c_clean))
            if len(words) >= 2 and len(c_clean) >= 10:
                aliases.add((c_clean, False))
            elif has_latin_hyphen and len(c_clean) >= 7:
                aliases.add((c_clean, False))
            elif len(words) == 1 and low in ALLOWED_SINGLE_RU_TERMS:
                aliases.add((c_clean, False))

    return aliases


def unwrap_previous_autolinks(line: str) -> str:
    """
    Удаляет ранее сгенерированные внутритекстовые ссылки вида [Термин](./module-XX.md#anchor),
    сохраняя намеренные ссылки вида [Модуль X](./module-XX.md...)!
    """
    def repl(m):
        label = m.group(1)
        if re.match(r"^[←→\s]*Модуль\s+\d+", label) or "Оглавление" in label or "Глоссарий" in label:
            return m.group(0)
        return label

    return re.sub(r"\[([^\]]+)\]\((\./module-\d+\.md#[a-zA-Z0-9_-]+)\)", repl, line)


def interlink_modules(module_files, canonical_terms):
    """
    Проставляет перекрёстные ссылки на термины между модулями (не более 1 раза на термин в модуле).
    """
    alias_map = {}
    for entry in canonical_terms.values():
        mod_num = entry["mod_num"]
        fname = entry["filename"]
        aid = entry["id"]
        for alias_text, case_sens in extract_aliases(entry["term"]):
            key = alias_text if case_sens else alias_text.lower()
            if key not in alias_map:
                alias_map[key] = (alias_text, case_sens, mod_num, fname, aid)

    sorted_aliases = sorted(alias_map.values(), key=lambda x: len(x[0]), reverse=True)

    compiled_aliases = []
    for alias_text, case_sens, mod_num, fname, aid in sorted_aliases:
        flags = 0 if case_sens else re.IGNORECASE
        pat = re.compile(r"(?<![\w./#-])" + re.escape(alias_text) + r"(?![\w./#-])", flags)
        compiled_aliases.append((pat, mod_num, fname, aid))

    PROTECTED_RE = re.compile(
        r'(<a\s+id="[^"]+"\s*>\s*</a>\s*\*\*[^*]+\*\*|`[^`]+`|!\[[^\]]*\]\([^)]*\)|\[[^\]]+\]\([^)]*\)|<[^>]+>|https?://\S+)'
    )

    total_links_added = 0

    for fpath in module_files:
        fname = os.path.basename(fpath)
        cur_mod = int(re.search(r"module-(\d+)\.md", fname).group(1))
        with open(fpath, encoding="utf-8") as f:
            lines = f.read().splitlines()

        local_ids = set()
        for ln in lines:
            for m in re.finditer(r'<a\s+id="([^"]+)"\s*>\s*</a>', ln):
                local_ids.add(m.group(1))

        in_code_block = False
        in_toc = True
        linked_targets_in_module = set()
        new_lines = []

        for idx, raw_line in enumerate(lines):
            s = raw_line.strip()
            if s.startswith("```"):
                in_code_block = not in_code_block
                new_lines.append(raw_line)
                continue

            if in_toc and s == "---":
                in_toc = False
                new_lines.append(raw_line)
                continue

            if (
                in_code_block
                or in_toc
                or idx == 0
                or not s
                or s.startswith("#")
                or s.startswith("![")
                or s.startswith("*Рис.")
                or ("./README.md" in raw_line and "./glossary.md" in raw_line)
                or re.match(r'^<a\s+id="[^"]+"\s*>\s*</a>$', s)
            ):
                new_lines.append(raw_line)
                continue

            line = unwrap_previous_autolinks(raw_line)

            for _pass in range(2):
                parts = PROTECTED_RE.split(line)
                changed = False
                for p_idx in range(0, len(parts), 2):
                    segment = parts[p_idx]
                    if not segment.strip():
                        continue
                    for pat, target_mod, target_fname, target_aid in compiled_aliases:
                        if target_mod == cur_mod or target_aid in local_ids:
                            continue
                        target_key = (target_fname, target_aid)
                        if target_key in linked_targets_in_module:
                            continue
                        m = pat.search(segment)
                        if m:
                            matched_word = m.group(0)
                            link_md = f"[{matched_word}](./{target_fname}#{target_aid})"
                            segment = segment[:m.start()] + link_md + segment[m.end():]
                            linked_targets_in_module.add(target_key)
                            total_links_added += 1
                            changed = True
                            break
                    parts[p_idx] = segment
                line = "".join(parts)
                if not changed:
                    break

            new_lines.append(line)

        with open(fpath, "w", encoding="utf-8") as f:
            f.write("\n".join(new_lines) + "\n")

    return total_links_added


def build_readme(modules_meta, total_glossary_terms: int):
    """Формирует главный индексный файл курса notes/README.md."""
    thematic_blocks = [
        ("Часть I. Ландшафт киберугроз, сетевые протоколы и архитектура защиты (Модули 1–6)", range(1, 7)),
        ("Часть II. Администрирование и защита операционных систем и конечных точек (Модули 7–9)", range(7, 10)),
        ("Часть III. Принципы ИБ, контроль доступа AAA, межсетевые экраны и облака (Модули 10–17)", range(10, 18)),
        ("Часть IV. Криптография, PKI и мониторинг сетевой безопасности в SOC (Модули 18–21)", range(18, 22)),
        ("Часть V. Управление ИБ, тестирование, оценка уязвимостей и реагирование на инциденты (Модули 22–27)", range(22, 28)),
    ]

    meta_by_num = {m["num"]: m for m in modules_meta}

    out = [
        "[Глоссарий терминов курса →](./glossary.md) | [Начать с Модуля 1 →](./module-01.md)",
        "",
        "# Cisco Cybersecurity Essentials 3.0 — Полный курс конспектов (Модули 1–27)",
        "",
        "Добро пожаловать в полную базу структурированных русскоязычных конспектов по курсу **Cisco Cybersecurity Essentials 3.0**. Материалы охватывают все **27 лекционных модулей** со схемами, таблицами, примерами команд Cisco IOS / Windows / Linux, разбором сетевых протоколов, криптографии, облачной безопасности, стандартов комплаенса и процедур центра мониторинга кибербезопасности (**SOC**).",
        "",
        f"- **Всего модулей:** 27 ([Модуль 1](./module-01.md) — [Модуль 27](./module-27.md))",
        f"- **Единый справочник:** [Глоссарий терминов ({total_glossary_terms} понятий с определениями и ссылками)](./glossary.md)",
        "",
        "---",
        "",
        "## Быстрая навигация по тематическим блокам",
        "",
    ]

    for idx, (block_title, _) in enumerate(thematic_blocks, 1):
        out.append(f"{idx}. [{block_title}](#part-{idx})")
    out.append("")
    out.append("---")
    out.append("")

    for idx, (block_title, num_range) in enumerate(thematic_blocks, 1):
        out.append(f'<a id="part-{idx}"></a>')
        out.append("")
        out.append(f"## {block_title}")
        out.append("")
        for mnum in num_range:
            m = meta_by_num[mnum]
            clean_title = re.sub(r"^Модуль\s+\d+:\s*", "", m["title"])
            out.append(f"### [Модуль {mnum}: {clean_title}](./{m['filename']})")
            if m["sections"]:
                for sec_title, sec_anchor in m["sections"]:
                    if sec_anchor:
                        out.append(f"- [{sec_title}](./{m['filename']}#{sec_anchor})")
                    else:
                        out.append(f"- {sec_title}")
            out.append("")
        out.append("---")
        out.append("")

    out.append("[Глоссарий терминов курса →](./glossary.md) | [Перейти к Модулю 1 →](./module-01.md)")
    readme_path = os.path.join(NOTES_DIR, "README.md")
    with open(readme_path, "w", encoding="utf-8") as f:
        f.write("\n".join(out) + "\n")
    return readme_path


def get_index_letter(term: str) -> str:
    s = term.lstrip("«\"'`([+-/@._ ")
    if not s:
        return "#"
    ch = s[0].upper()
    if ch == "Ё":
        return "Е"
    if "A" <= ch <= "Z" or "А" <= ch <= "Я":
        return ch
    if ch.isdigit():
        return "0–9"
    return "#"


def build_glossary(all_raw_terms):
    grouped = OrderedDict()
    for item in all_raw_terms:
        item["term"] = clean_term_name(item["term"])
        if not item["term"] or len(item["term"]) < 2:
            continue
        key = item["id"].lower()
        if key not in grouped:
            grouped[key] = {
                "id": item["id"],
                "term": item["term"],
                "definition": item["definition"],
                "mod_num": item["mod_num"],
                "filename": item["filename"],
                "locations": [(item["mod_num"], item["filename"], item["id"])],
            }
        else:
            loc = (item["mod_num"], item["filename"], item["id"])
            if loc not in grouped[key]["locations"]:
                grouped[key]["locations"].append(loc)
            if len(item["definition"]) > len(grouped[key]["definition"]) and len(grouped[key]["definition"]) < 45:
                grouped[key]["definition"] = item["definition"]

    by_letter = defaultdict(list)
    for entry in grouped.values():
        letter = get_index_letter(entry["term"])
        by_letter[letter].append(entry)

    def letter_sort_key(ltr):
        if ltr == "0–9":
            return (0, ltr)
        if "A" <= ltr <= "Z":
            return (1, ltr)
        if "А" <= ltr <= "Я":
            return (2, ltr)
        return (3, ltr)

    sorted_letters = sorted(by_letter.keys(), key=letter_sort_key)

    out = [
        "[← Оглавление курса](./README.md) | [Модуль 1 →](./module-01.md)",
        "",
        "# Глоссарий терминов курса (Cisco Cybersecurity Essentials 3.0)",
        "",
        f"Единый алфавитный справочник включает **{len(grouped)} ключевых терминов, протоколов, стандартов, утилит и типов кибератак** из всех 27 модулей курса. Каждая запись снабжена кратким определением и прямой ссылкой на раздел конспекта, где понятие разбирается подробно.",
        "",
        "### Алфавитный указатель",
        "",
    ]

    nav_links = []
    for ltr in sorted_letters:
        slug = "num" if ltr == "0–9" else f"letter-{ltr.lower()}"
        nav_links.append(f"[{ltr}](#{slug})")
    out.append(" · ".join(nav_links))
    out.append("")
    out.append("---")
    out.append("")

    for ltr in sorted_letters:
        slug = "num" if ltr == "0–9" else f"letter-{ltr.lower()}"
        out.append(f'<a id="{slug}"></a>')
        out.append("")
        out.append(f"## {ltr}")
        out.append("")
        entries = sorted(by_letter[ltr], key=lambda e: e["term"].lstrip("«\"'`([+-/@._ ").lower())
        for e in entries:
            locs_md = ", ".join(
                f"[Модуль {mnum}](./{fname}#{aid})"
                for mnum, fname, aid in sorted(e["locations"], key=lambda x: x[0])
            )
            defn = e["definition"]
            if defn.lower() == e["term"].lower():
                out.append(f'- <a id="{e["id"]}"></a>**{e["term"]}** *(см. {locs_md})*')
            else:
                out.append(f'- <a id="{e["id"]}"></a>**{e["term"]}** — {defn} *({locs_md})*')
        out.append("")
        out.append("---")
        out.append("")

    out.append("[← Оглавление курса](./README.md) | [Модуль 1 →](./module-01.md)")

    glossary_path = os.path.join(NOTES_DIR, "glossary.md")
    with open(glossary_path, "w", encoding="utf-8") as f:
        f.write("\n".join(out) + "\n")

    return grouped, glossary_path


def main():
    module_files = sorted(glob.glob(os.path.join(NOTES_DIR, "module-*.md")))
    print(f"Найдено файлов модулей: {len(module_files)}")

    modules_meta = []
    all_raw_terms = []
    for fpath in module_files:
        # Перед извлечением метаданных и терминов очищаем прежние автоссылки в памяти,
        # чтобы в заголовки терминов глоссария не попадала разметка [..](..)
        with open(fpath, encoding="utf-8") as f:
            cleaned_lines = [unwrap_previous_autolinks(ln) for ln in f.read().splitlines()]
        with open(fpath, "w", encoding="utf-8") as f:
            f.write("\n".join(cleaned_lines) + "\n")
        modules_meta.append(parse_module_metadata(fpath))
        all_raw_terms.extend(extract_terms_from_module(fpath))

    canonical_terms, glossary_path = build_glossary(all_raw_terms)
    print(f"Собран глоссарий: {glossary_path} (уникальных терминов: {len(canonical_terms)}, всего вхождений якорей: {len(all_raw_terms)})")

    readme_path = build_readme(modules_meta, len(canonical_terms))
    print(f"Собрано оглавление курса: {readme_path}")

    links_count = interlink_modules(module_files, canonical_terms)
    print(f"Перелинковка модулей завершена: проставлено {links_count} перекрёстных ссылок на термины.")


if __name__ == "__main__":
    main()
