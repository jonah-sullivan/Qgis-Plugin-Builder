"""Tests for the wizard's translations."""

import importlib.util
import xml.etree.ElementTree as ET
from pathlib import Path
from unittest.mock import patch

import pytest
from plugin_builder import PluginBuilder
from plugin_builder_dialog import PluginBuilderDialog
from qgis.core import QgsApplication
from qgis.PyQt.QtCore import QCoreApplication, QTranslator

_I18N_DIR = Path(__file__).parent.parent / "pluginbuilder4" / "i18n"
# English is the source language, so en.ts is left empty
_LANGUAGES = sorted(p.stem for p in _I18N_DIR.glob("*.ts") if p.stem != "en")


@pytest.fixture
def translated_dialog(qgis_app, request):
    """The wizard with the .qm file named by the test's parameter loaded."""
    translator = QTranslator()
    assert translator.load(str(_I18N_DIR / f"{request.param}.qm"))
    QCoreApplication.installTranslator(translator)
    yield PluginBuilderDialog()
    QCoreApplication.removeTranslator(translator)


@pytest.mark.parametrize("language", _LANGUAGES)
def test_ts_is_complete(language):
    """Every string is translated and keeps its {} placeholders."""
    for message in ET.parse(_I18N_DIR / f"{language}.ts").getroot().iter("message"):
        source = message.findtext("source")
        translation = message.find("translation")
        if translation.get("type") == "vanished":
            continue
        assert translation.get("type") is None, source
        assert translation.text, source
        assert translation.text.count("{}") == source.count("{}"), source


@pytest.mark.parametrize("translated_dialog", _LANGUAGES, indirect=True)
def test_drop_downs_stay_english(translated_dialog):
    """The templates build code from these entries, so they aren't translated."""
    translated_dialog.template_cbox.setCurrentIndex(1)
    frame = translated_dialog.template_subframe
    menus = [frame.menu_location.itemText(i) for i in range(5)]
    areas = [frame.dockwidget_area.itemText(i) for i in range(4)]
    assert menus == ["Plugins", "Database", "Raster", "Vector", "Web"]
    assert areas == ["Left", "Right", "Top", "Bottom"]


@pytest.mark.parametrize("translated_dialog", ["de"], indirect=True)
def test_wizard_is_translated(translated_dialog):
    """Main form, template sub-form and warnings all use the translation."""
    dialog = translated_dialog
    assert dialog.mypy_cb.text() == "Typprüfung"
    assert dialog.template_subframe.menu_text_label.text() == "Text für den Menüeintrag"
    dialog.tracker.setText("http://example.com/issues")
    dialog.repository.setText("https://example.com/repo")
    with patch("plugin_builder_dialog.QMessageBox.warning") as warn:
        assert dialog.validate_publication() is False
    assert warn.call_args.args[1] == "Ungültige URL(s)"


@pytest.mark.parametrize(
    "locale, expected",
    [
        ("da_DK", "da"),
        ("pt_BR", "pt_BR"),
        ("pt_PT", "pt"),
        ("de_AT", "de"),
        ("br_FR", None),  # Breton, not Brazilian
        ("fil_PH", None),  # Filipino, not Finnish
    ],
)
def test_locale_loads_matching_file(
    qgis_app, qgis_iface, monkeypatch, locale, expected
):
    """The full locale is tried first, then the language alone."""
    monkeypatch.setattr(QgsApplication, "locale", lambda: locale)
    translator = getattr(PluginBuilder(qgis_iface), "translator", None)
    if translator is not None:
        QCoreApplication.removeTranslator(translator)
    loaded = Path(translator.filePath()).stem if translator else None
    assert loaded == expected


@pytest.fixture
def translate_all(monkeypatch):
    """The translate_all.py script, with a stand-in for Google Translate."""
    pytest.importorskip("defusedxml")
    spec = importlib.util.spec_from_file_location(
        "translate_all", _I18N_DIR / "translate_all.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    monkeypatch.setattr(module, "translate", lambda text, target: f"{target}:{text}")
    monkeypatch.setattr(module.time, "sleep", lambda seconds: None)
    return module


def test_translate_all_covers_every_language(translate_all):
    """Every .ts file except the English one is in the script's list."""
    assert sorted(translate_all.LANG_MAP) == _LANGUAGES


def test_translate_all_only_fills_empty_strings(translate_all, tmp_path):
    """Finished translations and unconfirmed drafts are both kept."""
    ts_file = tmp_path / "fr.ts"
    ts_file.write_text(
        '<?xml version="1.0" encoding="utf-8"?>\n<!DOCTYPE TS>\n'
        '<TS version="2.1"><context><name>C</name>'
        "<message><source>Done</source><translation>Fini</translation></message>"
        "<message><source>Draft</source>"
        '<translation type="unfinished">Brouillon</translation></message>'
        "<message><source>Empty</source>"
        '<translation type="unfinished" /></message>'
        "</context></TS>\n",
        encoding="utf-8",
    )

    translate_all.process_file(ts_file, "fr")

    translations = ET.parse(ts_file).getroot().findall(".//translation")
    assert [(t.text, t.get("type")) for t in translations] == [
        ("Fini", None),
        ("Brouillon", "unfinished"),
        ("fr:Empty", None),
    ]
    assert ts_file.read_text(encoding="utf-8").endswith("</TS>\n")


def test_translate_all_leaves_complete_file_untouched(translate_all, tmp_path):
    """A file with nothing to translate isn't rewritten."""
    ts_file = tmp_path / "de.ts"
    original = (_I18N_DIR / "de.ts").read_bytes()
    ts_file.write_bytes(original)
    translate_all.process_file(ts_file, "de")
    assert ts_file.read_bytes() == original
