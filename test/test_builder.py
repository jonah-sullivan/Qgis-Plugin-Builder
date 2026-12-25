"""Tests for the plugin builder."""

import configparser
import importlib.util
import os
import platform
import re
import shutil
import subprocess
import sys
from pathlib import Path
from unittest.mock import patch

import pytest
from plugin_builder import PluginBuilder, copy
from plugin_builder_dialog import PluginBuilderDialog
from plugin_templates.plugin_template import PluginTemplate
from qgis.core import QgsApplication, QgsProviderRegistry
from qgis.PyQt.QtCore import QCoreApplication
from qgis_dirs import (
    _qgis_dir_location,
    deployment_dir,
    makefile_deployment_dir,
)
from result_dialog import ResultDialog


class FakePluginSpecification:
    """A fake of PluginSpecification for testing."""

    def __init__(self):
        self.class_name = "FakePlugin"
        self.author = "Fake Author"
        self.description = "Fake Description"
        self.module_name = "fake_module"
        self.email_address = "fake@mail.com"
        self.menu_text = "Fake Menu"
        self.qgis_minimum_version = "4.0.0"
        self.qgis_maximum_version = "4.99"
        self.title = "A fake plugin"
        self.plugin_version = "1.0.0"
        self.homepage = "https://fakeqgisplugin.com"
        self.tracker = "https://github.com/timlinux/fakeplugin/issues"
        self.repository = "https://github.com/timlinux/fakeplugin/"
        self.about = "Fake about text"
        self.tags = "fake, qgis, plugin"
        self.icon = "icon.png"
        self.experimental = False
        self.gen_i18n = True
        self.gen_help = True
        self.gen_tests = True
        self.gen_mypy = True
        self.gen_makefile = True
        self.gen_pb_tool = True
        self.gen_qgis_plugin_ci = False
        self.gen_gitlab_ci = False
        self.github_org_slug = ""
        self.gitlab_namespace = ""
        self.project_slug = ""
        self.deprecated = False
        self.build_year = 2001
        self.build_date = "31-01-2014"
        self.vcs_format = "$Format:" + "%H$"
        self.template_map = {
            "TemplateClass": self.class_name,
            "TemplateTitle": self.title,
            "TemplateDescription": self.description,
            "TemplateModuleName": self.module_name,
            "TemplateVersion": self.plugin_version,
            "TemplateQgisMinVersion": self.qgis_minimum_version,
            "TemplateQgisMaxVersion": self.qgis_maximum_version,
            "TemplateAuthor": self.author,
            "TemplateEmail": self.email_address,
            "PluginDirectoryName": self.class_name.lower(),
            "TemplateBuildDate": self.build_date,
            "TemplateYear": self.build_year,
            "TemplateVCSFormat": self.vcs_format,
            "TemplatePyFiles": f"{self.module_name}_dialog.py",
            "TemplateUiFiles": f"{self.module_name}_dialog_base.ui",
            "TemplateExtraFiles": "icon.png",
            "TemplateQrcFiles": "resources.qrc",
            "TemplateRcFiles": "resources.py",
            "TemplateMenuText": self.menu_text,
            "TemplateMenuAddMethod": "addPluginToMenu",
            "TemplateMenuRemoveMethod": "removePluginMenu",
            "TemplateMenuGetter": "pluginMenu",
            "TemplateHasProcessingProvider": False,
            "TemplateGitHubOrg": "",
            "TemplateGitLabNamespace": "",
            "TemplateProjectSlug": "",
            "TemplateQgisPluginCiSteps": "",
        }


@pytest.fixture
def spec():
    return FakePluginSpecification()


@pytest.fixture
def builder(qgis_app, qgis_iface, tmp_path):
    _templates = Path(__file__).parent.parent / "pluginbuilder4" / "plugin_templates"
    b = PluginBuilder(qgis_iface)
    b.shared_dir = _templates / "shared"
    b.template_dir = _templates / "toolbutton_with_dialog" / "template"
    b.plugin_path = tmp_path
    return b


def test_qgis_environment(qgis_app):
    """QGIS environment has the expected providers."""
    r = QgsProviderRegistry.instance()
    assert "gdal" in r.providerList()
    assert "ogr" in r.providerList()


def test_dir_copy(builder, tmp_path):
    """Copying a template sub-directory produces the expected files."""
    dest = tmp_path / "plugin_builder_test"
    copy(Path(builder.shared_dir) / "test", dest)
    assert (dest / "test_init.py.tmpl").exists()


def test_prepare_code(builder, spec):
    """_prepare_code writes the expected output files."""
    builder._prepare_code(spec)
    for expected in ["Makefile", "pb_tool.cfg", "__init__.py", "fake_module.py"]:
        assert (Path(builder.plugin_path) / Path(expected)).exists(), (
            f"{expected} was not created"
        )


def test_prepare_results_html(builder, spec):
    """_prepare_results_html returns the expected content and module name."""
    results_popped, template_module_name = builder._prepare_results_html(spec)
    assert "You just built a plugin for QGIS!" in results_popped
    assert template_module_name == "fake_module"


def test_results_html_shows_paths_only_in_dialog(builder, spec):
    """The dialog links to the local folders; README.html leaves them out."""
    builder.template = PluginTemplate()
    results, _ = builder._prepare_results_html(spec)
    readme = (builder.plugin_path / "README.html").read_text(encoding="utf-8")

    ui_file = "fake_module_dialog_base.ui"
    assert f'href="file:///{builder.plugin_path}"' in results
    assert f'href="file:///{builder.user_plugin_dir}"' in results
    assert f'href="file:///{builder.plugin_path}/{ui_file}"' in results

    assert str(builder.plugin_path) not in readme
    assert builder.user_plugin_dir not in readme
    assert "file:" not in readme
    assert f'href="{ui_file}"' in readme


def test_results_html_escapes_values(builder, spec, tmp_path):
    """Markup in the class name or a folder name is shown as text."""
    markup = '"><img src=x onerror=alert(1)>'
    spec.template_map["TemplateClass"] = f"Fake{markup}"
    builder.template = PluginTemplate()
    builder.plugin_path = tmp_path / f"out{markup}"
    builder.plugin_path.mkdir()
    builder.user_plugin_dir = f"/profile{markup}"
    results, _ = builder._prepare_results_html(spec)
    readme = (builder.plugin_path / "README.html").read_text(encoding="utf-8")

    for page in (results, readme):
        assert "<img" not in page
        assert "Fake&quot;&gt;&lt;img" in page
    assert "out&quot;&gt;&lt;img" in results
    assert "/profile&quot;&gt;&lt;img" in results


def test_prepare_readme(builder, spec):
    """_prepare_readme writes README.txt with substituted plugin names."""
    builder._prepare_readme(spec, "fake_module")
    readme_path = Path(builder.plugin_path) / "README.txt"
    assert readme_path.exists()
    content = Path(readme_path).read_text()
    assert "FakePlugin" in content
    assert "fake_module" in content
    assert str(builder.plugin_path) not in content
    assert builder.user_plugin_dir not in content


def test_prepare_metadata(builder, spec):
    """_prepare_metadata writes metadata.txt with required fields."""

    class FakeTemplate:
        category = "Raster"

    builder.template = FakeTemplate()
    builder._prepare_metadata(spec)
    metadata_path = Path(builder.plugin_path) / "metadata.txt"
    assert metadata_path.exists()
    content = Path(metadata_path).read_text()
    assert "name=A fake plugin" in content
    assert "author=Fake Author" in content
    assert "email=fake@mail.com" in content
    assert "qgisMinimumVersion=4.0.0" in content
    assert "qgisMaximumVersion=4.99" in content
    assert "[general]" in content


def test_deployment_dir():
    """deployment_dir points to the QGIS4 plugins directory for the current OS."""
    expected_suffix = _qgis_dir_location[platform.system()]
    assert deployment_dir == Path.home() / expected_suffix
    assert "QGIS4" in str(deployment_dir)
    assert deployment_dir.is_absolute()


def test_makefile_deployment_dir():
    """The Makefile's path is deployment_dir with the home folder as a variable."""
    variable = "USERPROFILE" if platform.system() == "Windows" else "HOME"
    assert makefile_deployment_dir.startswith(f"$({variable})")
    expanded = makefile_deployment_dir.replace(f"$({variable})", str(Path.home()))
    assert expanded == str(deployment_dir)


def test_copy_single_file(tmp_path):
    """copy() copies a single file, creating missing parent folders."""
    src = tmp_path / "source.txt"
    src.write_text("hello")
    dest = tmp_path / "new" / "dir" / "dest.txt"
    copy(src, dest)
    assert dest.read_text() == "hello"


def test_copy_directory(tmp_path):
    """copy() copies a directory tree into an existing destination."""
    src = tmp_path / "src"
    (src / "sub").mkdir(parents=True)
    (src / "sub" / "a.txt").write_text("a")
    dest = tmp_path / "dest"
    dest.mkdir()
    copy(src, dest)
    assert (dest / "sub" / "a.txt").read_text() == "a"


def test_copy_directory_skips_pycache(tmp_path):
    """copy() leaves out cached bytecode, which contains local paths."""
    src = tmp_path / "src"
    (src / "sub" / "__pycache__").mkdir(parents=True)
    (src / "sub" / "__pycache__" / "a.pyc").write_bytes(b"cached")
    (src / "sub" / "a.py").write_text("a")
    dest = tmp_path / "dest"
    copy(src, dest)
    assert (dest / "sub" / "a.py").is_file()
    assert not (dest / "sub" / "__pycache__").exists()


def test_copy_missing_source_raises(tmp_path):
    """copy() raises instead of silently skipping a missing source."""
    with pytest.raises(FileNotFoundError):
        copy(tmp_path / "missing.txt", tmp_path / "dest.txt")


def test_prepare_i18n(builder):
    """_prepare_i18n copies the i18n directory into plugin_path."""
    builder._prepare_i18n()
    assert (Path(builder.plugin_path) / "i18n").is_dir()


def test_prepare_tests(builder, spec):
    """_prepare_tests copies test files and renders lifecycle and pyproject
    templates."""
    builder._prepare_tests(spec)
    test_dir = Path(builder.plugin_path) / "test"
    assert test_dir.is_dir()
    assert (test_dir / "test_plugin_lifecycle.py").exists()
    # .py.tmpl files are restored to .py, not .py.py
    for name in ["test_init", "test_qgis_environment", "test_translations"]:
        assert (test_dir / f"{name}.py").exists()
    assert list(test_dir.glob("*.tmpl")) == []
    assert list(test_dir.glob("*.py.py")) == []
    assert (Path(builder.plugin_path) / "pyproject.toml").exists()
    gitattributes_path = Path(builder.plugin_path) / ".gitattributes"
    assert gitattributes_path.exists()
    assert "test/ export-ignore" in gitattributes_path.read_text()


def test_prepare_help(builder):
    """_prepare_help creates the expected help directory structure."""
    builder._prepare_help()
    for subdir in [
        "help",
        Path("help") / "build",
        Path("help") / "build" / "html",
        Path("help") / "source",
        Path("help") / "source" / "_static",
        Path("help") / "source" / "_templates",
    ]:
        assert (builder.plugin_path / subdir).is_dir()
        assert (builder.plugin_path / "help" / "make.py").is_file()
        assert (builder.plugin_path / "help" / "Makefile").is_file()


def test_prepare_qgis_plugin_ci(builder, spec):
    """_prepare_qgis_plugin_ci writes
    .qgis-plugin-ci, .github/workflows/qgis-plugin-ci.yml,
    release.yml, and .gitattributes."""
    spec.gen_qgis_plugin_ci = True
    spec.github_org_slug = "myorg"
    spec.project_slug = "my-plugin"
    builder._prepare_qgis_plugin_ci(spec)
    assert (builder.plugin_path / ".qgis-plugin-ci").exists()
    assert (builder.plugin_path / ".github" / "workflows" / "release.yml").exists()
    assert (builder.plugin_path / ".gitattributes").exists()
    content = (builder.plugin_path / ".qgis-plugin-ci").read_text()
    assert "myorg" in content
    assert "my-plugin" in content
    assert "fake_module" in content


def test_github_release_workflow_has_no_expressions_in_script(builder, spec):
    """The deploy script reads the tag and secrets from env, not from ${{ }}.

    GitHub pastes ${{ }} values into a script before the shell parses it, so a
    tag name written that way could run commands.
    """
    builder._prepare_qgis_plugin_ci(spec)
    workflow = builder.plugin_path / ".github" / "workflows" / "release.yml"
    script = workflow.read_text(encoding="utf-8").split("run: |", 1)[1]
    assert 'qgis-plugin-ci release "$RELEASE_TAG"' in script
    assert "${{" not in script


def test_prepare_results_html_with_qgis_plugin_ci(builder, spec):
    """_prepare_results_html includes CI/CD steps when gen_qgis_plugin_ci is True."""
    spec.gen_qgis_plugin_ci = True
    results_popped, _ = builder._prepare_results_html(spec)
    assert "QGIS_PLUGIN_TOKEN" in results_popped
    assert "GitHub Release" in results_popped


def test_prepare_gitlab_ci(builder, spec):
    """_prepare_gitlab_ci writes .gitlab-ci.yml, .qgis-plugin-ci, and .gitattributes."""
    spec.gen_gitlab_ci = True
    spec.gitlab_namespace = "mygroup"
    spec.project_slug = "my-plugin"
    builder._prepare_gitlab_ci(spec)
    assert (builder.plugin_path / ".gitlab-ci.yml").exists()
    assert (builder.plugin_path / ".qgis-plugin-ci").exists()
    assert (builder.plugin_path / ".gitattributes").exists()
    content = (builder.plugin_path / ".qgis-plugin-ci").read_text()
    assert "mygroup" in content
    assert "my-plugin" in content
    assert "fake_module" in content


def test_write_qgis_plugin_ci_config_both_platforms(builder, spec):
    """Config includes both slugs when both GitHub and GitLab CI are enabled."""
    spec.gen_qgis_plugin_ci = True
    spec.github_org_slug = "ghorg"
    spec.gen_gitlab_ci = True
    spec.gitlab_namespace = "glgroup"
    spec.project_slug = "my-plugin"
    builder._write_qgis_plugin_ci_config(spec)
    content = (builder.plugin_path / ".qgis-plugin-ci").read_text()
    assert "github_organization_slug: ghorg" in content
    assert "gitlab_organization_slug: glgroup" in content
    assert "project_slug: my-plugin" in content


def test_prepare_results_html_with_gitlab_ci(builder, spec):
    """_prepare_results_html includes GitLab steps when gen_gitlab_ci is True."""
    spec.gen_gitlab_ci = True
    spec.gitlab_namespace = "mygroup"
    spec.project_slug = "my-plugin"
    results_popped, _ = builder._prepare_results_html(spec)
    assert "QGIS_PLUGIN_TOKEN" in results_popped
    assert (
        "git tag" in results_popped.lower()
        or "CI_COMMIT_TAG" in results_popped
        or "GitLab" in results_popped
    )


def test_prepare_specific_files(builder, spec):
    """_prepare_specific_files renders
    template files and copies static files."""

    class FakeTemplate:
        def template_files(self, specification):
            return {
                "module_name_dialog.tmpl": (f"{specification.module_name}_dialog.py"),
                "module_name_dialog_base.ui.tmpl": (
                    f"{specification.module_name}_dialog_base.ui"
                ),
            }

        def copy_files(self, specification):
            return {"icon.png": "icon.png"}

    builder.template = FakeTemplate()
    builder._prepare_specific_files(spec)
    assert (builder.plugin_path / "fake_module_dialog.py").exists()
    assert (builder.plugin_path / "fake_module_dialog_base.ui").exists()
    assert (builder.plugin_path / "icon.png").exists()


# ---------------------------------------------------------------------------
# End-to-end run()
# ---------------------------------------------------------------------------

# Files every template must produce with the default dialog options.
_COMMON_FILES = [
    "__init__.py",
    "test_plugin.py",
    "metadata.txt",
    "icon.png",
    "LICENSE",
    "Makefile",
    "pb_tool.cfg",
    "mypy.ini",
    "pyproject.toml",
    "requirements-dev.txt",
    "README.txt",
    ".pre-commit-config.yaml",
    ".gitattributes",
    "help/source/conf.py",
    "help/source/index.rst",
    "i18n/af.ts",
    "test/test_init.py",
    "test/test_plugin_lifecycle.py",
]

# A $Template... placeholder that safe_substitute() left in place.
_UNREPLACED = re.compile(r"\$\{?Template\w+")


@pytest.fixture
def run_env(monkeypatch):
    """Patch everything run() would show or persist, so it runs headless.

    The test still has to patch PluginBuilderDialog.exec. Returns the list
    of ResultDialogs that run() showed.
    """
    results = []
    monkeypatch.setattr(PluginBuilderDialog, "show", lambda self: None)
    monkeypatch.setattr(ResultDialog, "show", lambda self: None)
    monkeypatch.setattr(ResultDialog, "exec", lambda self: results.append(self) or 0)
    # Keep the tests from reading or writing the user's real QGIS settings
    monkeypatch.setattr(PluginBuilder, "_last_used_path", lambda self: "")
    monkeypatch.setattr(PluginBuilder, "_set_last_used_path", lambda self, v: None)
    return results


# Template sub-form entries, by position in the template combo box.
_SUBFORMS = {
    0: {"menu_text": "Test Plugin"},
    1: {"menu_text": "Test Plugin"},
    2: {
        "algo_name_text": "copylayer",
        "algo_group_text": "examples",
        "provider_name_text": "Test Provider",
        "provider_descr_text": "Test provider description",
    },
}
_TEMPLATE_IDS = ["dialog", "dockwidget", "processing"]


@pytest.fixture
def generate_plugin(qgis_app, qgis_iface, fill_dialog, run_env, tmp_path, monkeypatch):
    """Return a function that runs the wizard for a template and returns the
    generated plugin folder.

    module_name replaces the default module name. Other keyword arguments name
    dialog checkboxes to set, e.g. mypy_cb=False.
    """

    def generate(template_index, module_name="test_plugin", **checkboxes):
        def fake_exec(dlg):
            # Stand in for the user clicking through the wizard and pressing
            # Generate
            dlg.template_cbox.setCurrentIndex(template_index)
            fill_dialog(dlg)
            dlg.module_name.setText(module_name)
            for widget, text in _SUBFORMS[template_index].items():
                getattr(dlg.template_subframe, widget).setText(text)
            for checkbox, checked in checkboxes.items():
                getattr(dlg, checkbox).setChecked(checked)
            dlg.output_directory.setText(str(tmp_path))
            return 1

        monkeypatch.setattr(PluginBuilderDialog, "exec", fake_exec)
        PluginBuilder(qgis_iface).run()
        return tmp_path / module_name.lower()

    return generate


@pytest.mark.parametrize(
    "template_index, extra_files",
    [
        (0, ["test_plugin_dialog.py", "test_plugin_dialog_base.ui"]),
        (1, ["test_plugin_dockwidget.py", "test_plugin_dockwidget_base.ui"]),
        (2, ["test_plugin_algorithm.py", "test_plugin_provider.py"]),
    ],
    ids=_TEMPLATE_IDS,
)
def test_run_generates_plugin(generate_plugin, run_env, template_index, extra_files):
    """run() builds a complete plugin for each template from a filled-in wizard."""
    plugin_dir = generate_plugin(template_index)

    missing = [f for f in _COMMON_FILES + extra_files if not (plugin_dir / f).exists()]
    assert missing == []
    assert len(run_env) == 1, "results dialog should be shown once"

    metadata = configparser.ConfigParser()
    metadata.read(plugin_dir / "metadata.txt")
    assert metadata.get("general", "name") == "Test Plugin"
    assert metadata.get("general", "version") == "1.0.0"

    for path in plugin_dir.rglob("*"):
        if path.suffix not in {".py", ".txt", ".cfg", ".ini", ".toml", ".ui", ".rst"}:
            continue
        text = path.read_text(encoding="utf-8")
        leftover = _UNREPLACED.search(text)
        assert leftover is None, f"{leftover.group()} not replaced in {path.name}"
        if path.suffix == ".py":
            compile(text, str(path), "exec")  # raises SyntaxError on bad output


@pytest.mark.parametrize("template_index", [0, 1, 2], ids=_TEMPLATE_IDS)
def test_run_writes_no_local_paths(generate_plugin, run_env, tmp_path, template_index):
    """No generated file holds a path from the user's computer.

    The files are usually committed and published, and such paths normally
    contain the user's account name. Only the results dialog shows them.
    """
    plugin_dir = generate_plugin(
        template_index, qgis_plugin_ci_cb=True, gitlab_ci_cb=True
    )

    makefile = _read_lines(plugin_dir / "Makefile")
    assert f"QGISDIR={makefile_deployment_dir}" in makefile

    local_paths = [str(tmp_path), str(Path.home())]
    leaks = [
        f"{local_path} in {path.relative_to(plugin_dir)}"
        for path in plugin_dir.rglob("*")
        if path.is_file()
        for local_path in local_paths
        if local_path.encode() in path.read_bytes()
    ]
    assert leaks == []
    assert str(plugin_dir) in run_env[0].web_view.toPlainText()


def _read_lines(path):
    return path.read_text(encoding="utf-8").splitlines()


def test_run_mypy_on_by_default(generate_plugin):
    """With type checking ticked, mypy is set up in all three places."""
    plugin_dir = generate_plugin(0)

    assert (plugin_dir / "mypy.ini").exists()

    precommit = (plugin_dir / ".pre-commit-config.yaml").read_text(encoding="utf-8")
    assert "id: ruff" in precommit
    assert "id: mypy" in precommit
    # The hook is appended to the single repos list, not a second document
    assert precommit.count("repos:") == 1
    # Appending to a misspelt path would leave a stray file pre-commit ignores
    assert not (plugin_dir / "pre-commit-config.yaml").exists()

    assert "mypy>=2.4" in _read_lines(plugin_dir / "requirements-dev.txt")


def test_run_without_mypy(generate_plugin):
    """With type checking unticked, no mypy config, hook or requirement."""
    plugin_dir = generate_plugin(0, mypy_cb=False)

    assert not (plugin_dir / "mypy.ini").exists()

    precommit = (plugin_dir / ".pre-commit-config.yaml").read_text(encoding="utf-8")
    assert "id: ruff" in precommit
    assert "mypy" not in precommit

    requirements = _read_lines(plugin_dir / "requirements-dev.txt")
    assert not any(line.startswith("mypy") for line in requirements)


def test_run_mypy_without_tests(generate_plugin):
    """mypy without unit tests doesn't create a requirements-dev.txt."""
    plugin_dir = generate_plugin(0, tests_cb=False)

    assert (plugin_dir / "mypy.ini").exists()
    assert "id: mypy" in (plugin_dir / ".pre-commit-config.yaml").read_text(
        encoding="utf-8"
    )
    assert not (plugin_dir / "requirements-dev.txt").exists()


def test_run_processing_algorithm_is_usable(generate_plugin):
    """The generated processing algorithm imports and its methods run.

    Catches errors that only show up at runtime, such as a missing import in
    the algorithm template.
    """
    plugin_dir = generate_plugin(2)

    algo_path = plugin_dir / "test_plugin_algorithm.py"
    spec = importlib.util.spec_from_file_location("generated_algorithm", algo_path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    algo = module.TestPluginAlgorithm()
    assert algo.name() == "copylayer"
    assert algo.groupId() == "examples"
    assert algo.helpUrl().endswith("/help/index.html")
    assert not algo.icon().isNull()
    assert isinstance(algo.createInstance(), module.TestPluginAlgorithm)


@pytest.mark.parametrize("module_name", ["test_plugin", "My_Plugin"])
@pytest.mark.parametrize("template_index", [0, 1, 2], ids=_TEMPLATE_IDS)
def test_generated_plugin_tests_pass(generate_plugin, template_index, module_name):
    """The test suite shipped in each generated plugin passes as generated.

    Runs pytest in a subprocess inside the new plugin, the way a plugin
    author would. Collection warnings are errors, so a template that makes
    pytest mistake a plugin class for a test class fails here too.
    Capitals in the module name must not make the files and imports differ
    from the lowercase plugin folder.
    """
    plugin_dir = generate_plugin(template_index, module_name)

    env = {**os.environ, "QT_QPA_PLATFORM": "offscreen"}
    proc = subprocess.run(
        [
            sys.executable,
            "-m",
            "pytest",
            "-q",
            "-rfEs",
            "-p",
            "no:cacheprovider",
            "-W",
            "error::pytest.PytestCollectionWarning",
        ],
        cwd=plugin_dir,
        env=env,
        capture_output=True,
        text=True,
        timeout=300,
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr


@pytest.mark.skipif(
    importlib.util.find_spec("ruff") is None, reason="ruff is not installed"
)
@pytest.mark.parametrize("module_name", ["abc", "test_plugin"])
@pytest.mark.parametrize("template_index", [0, 1, 2], ids=_TEMPLATE_IDS)
def test_generated_plugin_passes_ruff(generate_plugin, template_index, module_name):
    """A new plugin has no lint errors under its own Ruff configuration.

    "abc" sorts before the third-party imports, which only passes if Ruff is
    told that the plugin's own package is first-party.
    """
    plugin_dir = generate_plugin(template_index, module_name)

    proc = subprocess.run(
        [sys.executable, "-m", "ruff", "check", "--no-cache", "."],
        cwd=plugin_dir,
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr


@pytest.mark.parametrize("template_index", [0, 1, 2], ids=_TEMPLATE_IDS)
def test_generated_plugin_loads_matching_translation(
    generate_plugin, qgis_iface, monkeypatch, template_index
):
    """The full locale is tried first, then the language alone."""
    plugin_dir = generate_plugin(template_index)
    wizard_i18n = Path(__file__).parent.parent / "pluginbuilder4" / "i18n"
    (plugin_dir / "i18n").mkdir(exist_ok=True)
    for name in ("fi", "pt", "pt_BR"):
        shutil.copy(wizard_i18n / f"{name}.qm", plugin_dir / "i18n")

    monkeypatch.syspath_prepend(str(plugin_dir.parent))
    # Forget the imported plugin again, as every test generates the same name
    with patch.dict(sys.modules):
        package = importlib.import_module(plugin_dir.name)

    # Filipino (fil) must not load the Finnish (fi) file
    expected_files = {"pt_BR": "pt_BR", "pt_PT": "pt", "fil_PH": None}
    for locale, expected in expected_files.items():
        monkeypatch.setattr(QgsApplication, "locale", lambda value=locale: value)
        plugin = package.classFactory(qgis_iface)
        translator = getattr(plugin, "translator", None)
        if translator is not None:
            QCoreApplication.removeTranslator(translator)
        loaded = Path(translator.filePath()).stem if translator else None
        assert loaded == expected, locale


# ---------------------------------------------------------------------------
# Plugin directory creation and early exits from run()
# ---------------------------------------------------------------------------


@pytest.fixture
def builder_with_dialog(builder, fill_dialog):
    """A builder whose dialog holds valid entries, as run() leaves it."""
    builder.dialog = PluginBuilderDialog()
    fill_dialog(builder.dialog)
    return builder


def test_create_plugin_directory(builder_with_dialog, tmp_path):
    """The plugin folder is named after the cleaned, lowercased module name."""
    builder_with_dialog.dialog.module_name.setText("My_Plugin")
    assert builder_with_dialog._create_plugin_directory() is True
    assert builder_with_dialog.plugin_path == tmp_path / "my_plugin"
    assert (tmp_path / "my_plugin").is_dir()


def test_create_plugin_directory_missing_parent(builder_with_dialog, tmp_path):
    """If the folder can't be created, the user is told and nothing is made."""
    builder_with_dialog.plugin_path = tmp_path / "missing"
    with patch("plugin_builder.QMessageBox.critical") as critical:
        assert builder_with_dialog._create_plugin_directory() is False
    critical.assert_called_once()
    assert not (tmp_path / "missing").exists()


def test_create_plugin_directory_refuses_existing(builder_with_dialog, tmp_path):
    """An existing plugin folder is never reused, so its files stay untouched."""
    existing = tmp_path / "test_plugin"
    existing.mkdir()
    (existing / "edited.py").write_text("# user's work")
    with patch("plugin_builder.QMessageBox.critical") as critical:
        assert builder_with_dialog._create_plugin_directory() is False
    critical.assert_called_once()
    assert (existing / "edited.py").read_text() == "# user's work"


def test_run_cancelled(qgis_iface, run_env, tmp_path, monkeypatch):
    """Cancelling the wizard writes nothing and shows no results."""
    monkeypatch.setattr(PluginBuilderDialog, "exec", lambda self: 0)
    PluginBuilder(qgis_iface).run()
    assert list(tmp_path.iterdir()) == []
    assert run_env == []


def test_run_stops_if_directory_not_created(
    qgis_iface, fill_dialog, run_env, tmp_path, monkeypatch
):
    """If the plugin folder can't be created, run() generates nothing."""

    def fake_exec(dlg):
        fill_dialog(dlg)
        dlg.output_directory.setText(str(tmp_path))
        return 1

    monkeypatch.setattr(PluginBuilderDialog, "exec", fake_exec)
    monkeypatch.setattr(PluginBuilder, "_create_plugin_directory", lambda self: False)
    PluginBuilder(qgis_iface).run()
    assert list(tmp_path.iterdir()) == []
    assert run_env == []


def test_run_reports_file_error(
    qgis_iface, fill_dialog, run_env, tmp_path, monkeypatch
):
    """A file error during generation is shown to the user, not the results."""

    def fake_exec(dlg):
        fill_dialog(dlg)
        dlg.output_directory.setText(str(tmp_path))
        return 1

    def fail(self, specification):
        raise PermissionError(13, "Permission denied", "LICENSE")

    monkeypatch.setattr(PluginBuilderDialog, "exec", fake_exec)
    monkeypatch.setattr(PluginBuilder, "_prepare_code", fail)
    with patch("plugin_builder.QMessageBox.critical") as critical:
        PluginBuilder(qgis_iface).run()
    critical.assert_called_once()
    assert "Permission denied" in critical.call_args.args[2]
    assert run_env == []
