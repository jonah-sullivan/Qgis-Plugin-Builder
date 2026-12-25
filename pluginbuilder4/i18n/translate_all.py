#!/usr/bin/env python3
"""Translate all .ts files using Google Translate free API."""

import http.client
import json
import re
import time
import urllib.parse
from pathlib import Path

import defusedxml.ElementTree as ET  # noqa: N817

# File suffix -> Google Translate target language code
LANG_MAP = {
    "de": "de",
    "fr": "fr",
    "es": "es",
    "it": "it",
    "pt": "pt",
    "pt_BR": "pt-BR",
    "nl": "nl",
    "pl": "pl",
    "ru": "ru",
    "ja": "ja",
    "zh": "zh-CN",
    "da": "da",
    "sv": "sv",
    "fi": "fi",
    "cs": "cs",
    "sk": "sk",
    "sl": "sl",
    "bg": "bg",
    "ro": "ro",
    "el": "el",
    "he": "iw",
    "tr": "tr",
    "hu": "hu",
    "et": "et",
    "lt": "lt",
    "lv": "lv",
    "uk": "uk",
}

VERSION_RE = re.compile(r"^\d+[\.\d]*$")


def should_skip(src: str) -> bool:
    """Return True for strings that must be copied verbatim."""
    s = src.strip()
    # HTML blocks containing CSS (translating CSS property names breaks rendering)
    if s.startswith("<!DOCTYPE"):
        return True
    # Pure version/number literals used as field defaults or examples
    if VERSION_RE.match(s):
        return True
    # Ellipsis placeholder
    if s == "...":
        return True
    # Lowercase 'python' is a tag value, keep it as-is
    return s == "python"


def translate(text: str, target: str, retries: int = 3) -> str:
    """Machine-translate English text into the target language.

    Uses Google Translate's free, unofficial web endpoint, which needs no API
    key but can rate-limit or change without notice.

    :param target: A Google Translate language code, such as "fr" or "pt-BR".
    :param retries: Attempts before giving up. The last failure is raised.
    """
    params = urllib.parse.urlencode(
        {"client": "gtx", "sl": "en", "tl": target, "dt": "t", "q": text}
    )
    path = f"/translate_a/single?{params}"
    for attempt in range(retries):
        conn = http.client.HTTPSConnection("translate.googleapis.com", timeout=15)
        try:
            conn.request("GET", path, headers={"User-Agent": "Mozilla/5.0"})
            data = json.loads(conn.getresponse().read())
            return "".join(part[0] for part in data[0] if part[0])
        except Exception as exc:
            if attempt == retries - 1:
                raise
            print(f"    Retry {attempt + 1} after error: {exc}")
            time.sleep(0.3)
        finally:
            conn.close()
    return text


def process_file(ts_path: Path, target: str) -> None:
    """Fill in the empty messages of a Qt .ts file, in place.

    Messages that have any text are left alone, even if marked unfinished:
    that is how Qt Linguist saves a translator's unconfirmed draft. Strings
    that must stay verbatim (see should_skip()) are copied unchanged. A string
    that fails to translate is reported and left untranslated. The file is
    only written if something was filled in.
    """
    print(f"  {ts_path.name} -> {target}", flush=True)
    tree = ET.parse(ts_path)
    root = tree.getroot()
    if root is None:
        raise ValueError(f"{ts_path} has no root element")

    count = 0
    for context in root.findall("context"):
        for message in context.findall("message"):
            source = message.find("source")
            translation = message.find("translation")
            if source is None or translation is None:
                continue

            src_text = source.text or ""

            # Skip finished translations and drafts
            if translation.text:
                continue

            if should_skip(src_text):
                translation.text = src_text
            else:
                try:
                    translation.text = translate(src_text, target)
                    time.sleep(0.25)
                except Exception as exc:
                    print(f"    ERROR on '{src_text[:50]}': {exc}")
                    continue

            translation.attrib.pop("type", None)
            count += 1

    if count == 0:
        print("    Nothing to translate", flush=True)
        return

    tree.write(ts_path, encoding="unicode", xml_declaration=False)

    # Prepend standard XML declaration manually to match Qt Linguist format
    content = ts_path.read_text(encoding="utf-8")
    ts_path.write_text(
        '<?xml version="1.0" encoding="utf-8"?>\n<!DOCTYPE TS>\n' + content + "\n",
        encoding="utf-8",
    )

    print(f"    {count} strings translated", flush=True)


def main() -> None:
    """Translate every <suffix>.ts file in this folder listed in LANG_MAP."""
    i18n_dir = Path(__file__).parent

    for suffix, target in LANG_MAP.items():
        ts_file = i18n_dir / f"{suffix}.ts"
        if not ts_file.exists():
            print(f"  Missing: {ts_file.name}")
            continue
        process_file(ts_file, target)

    print("\nDone.")


if __name__ == "__main__":
    main()
