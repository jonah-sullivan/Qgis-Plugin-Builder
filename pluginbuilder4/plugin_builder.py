"""
/***************************************************************************
    PluginBuilder
                                 A QGIS plugin
    Creates a skeleton QGIS plugin for use as a starting point
                             -------------------
        begin                : 2011-01-20
        git sha              : $Format:%H$
        copyright            : (C) 2011-2026 by Gary Sherman, 2026 Jonah Sullivan
        email                : gsherman@geoapt.com
 ***************************************************************************/

/***************************************************************************
 *                                                                         *
 *   This program is free software; you can redistribute it and/or modify  *
 *   it under the terms of the GNU General Public License as published by  *
 *   the Free Software Foundation; either version 2 of the License, or     *
 *   (at your option) any later version.                                   *
 *                                                                         *
 ***************************************************************************/
"""

# Import Python stuff
import configparser
import html
import shutil
from pathlib import Path
from string import Template

from qgis.core import QgsApplication
from qgis.gui import QgisInterface

# Import the PyQt and QGIS libraries
from qgis.PyQt.QtCore import (
    QCoreApplication,
    QFileInfo,
    QLocale,
    QSettings,
    QTranslator,
    QUrl,
)
from qgis.PyQt.QtGui import (
    QAction,
    QDesktopServices,
    QIcon,
    QStandardItem,
    QStandardItemModel,
)
from qgis.PyQt.QtWidgets import QMenu, QMessageBox

# Import the code for the dialog
from .plugin_builder_dialog import PluginBuilderDialog
from .plugin_specification import PluginSpecification
from .plugin_templates.plugin_template import PluginTemplate
from .result_dialog import ResultDialog
from .select_tags_dialog import SelectTagsDialog


class PluginBuilder:
    """A QGIS plugin that allows you to build QGIS plugins."""

    def tr(self, message: str) -> str:
        """Get the translation for a string using Qt translation API.

        We implement this ourselves since we do not inherit QObject.
        """
        return QCoreApplication.translate("PluginBuilder", message)

    def __init__(self, iface: QgisInterface) -> None:
        """Constructor

        :param iface: An interface instance that will be passed to this class
            which provides the hook by which you can manipulate the QGIS
            application at run time.
        :type iface: QgisInterface

        """
        # Save reference to the QGIS interface
        self.iface = iface
        # noinspection PyArgumentList
        self.user_plugin_dir = (
            QFileInfo(QgsApplication.qgisUserDatabaseFilePath()).path()
            + "/python/plugins"
        )
        self.plugin_builder_path = Path(__file__).parent

        # Try the full locale first (pt_BR), then the language alone (pt)
        locale_name = QLocale(QgsApplication.locale()).name()
        for name in (locale_name, locale_name.split("_")[0]):
            locale_path = self.plugin_builder_path / "i18n" / f"{name}.qm"
            if locale_path.exists():
                # Kept on self: installTranslator() doesn't keep the translator
                # alive, so a local variable would be garbage collected and the
                # translations would silently disappear
                self.translator = QTranslator()
                self.translator.load(str(locale_path))
                QCoreApplication.installTranslator(self.translator)
                break

        # class members
        self.action: QAction | None = None
        self.menu: QMenu | None = None
        self.dialog: PluginBuilderDialog | None = None
        self.plugin_path: Path = Path()
        self.template: PluginTemplate | None = None
        self.shared_dir: Path = Path()
        self.template_dir: Path = Path()

    def initGui(self) -> None:  # QGIS API override - camelCase required
        """Create the menu entries and toolbar icons inside the QGIS GUI."""
        icon = QIcon(str(self.plugin_builder_path / "icon.png"))
        plugin_menu = self.iface.pluginMenu()
        if plugin_menu is None:
            raise RuntimeError("QGIS plugin menu is not available")
        menu = plugin_menu.addMenu(icon, self.tr("&Plugin Builder"))
        if menu is None:
            raise RuntimeError("Could not create the Plugin Builder menu")
        action = QAction(
            icon,
            self.tr("Plugin Builder"),
            self.iface.mainWindow(),
        )
        action.triggered.connect(self.run)
        menu.addAction(action)

        self.iface.addToolBarIcon(action)
        self.menu = menu
        self.action = action

    def unload(self) -> None:
        """Removes the plugin menu item and icon from QGIS GUI."""
        plugin_menu = self.iface.pluginMenu()
        if self.menu is not None and plugin_menu is not None:
            plugin_menu.removeAction(self.menu.menuAction())
        if self.action is not None:
            self.iface.removeToolBarIcon(self.action)

    def _require_dialog(self) -> PluginBuilderDialog:
        """Return the builder dialog, which run() creates.

        Narrows self.dialog from "PluginBuilderDialog | None" for mypy. It
        raises rather than using assert, because Bandit's B101 check flags
        assert and blocks uploads to plugins.qgis.org.
        """
        if self.dialog is None:
            raise RuntimeError("Plugin Builder dialog has not been created")
        return self.dialog

    def _require_template(self) -> PluginTemplate:
        """Return the selected plugin template, which run() sets.

        Narrows self.template for mypy, like _require_dialog().
        """
        if self.template is None:
            raise RuntimeError("No plugin template has been selected")
        return self.template

    def _prepare_tests(self, specification: PluginSpecification) -> None:
        """Write the new plugin's test suite and test tooling.

        Copies the shared test/ folder and .gitattributes, renders the
        lifecycle test (for plugins with a toolbar button) and pyproject.toml,
        and copies requirements-dev.txt.
        """
        test_source = self.shared_dir / "test"
        test_destination = self.plugin_path / "test"
        copy(test_source, test_destination)

        # Templates that use `assert` are stored as .tmpl so Bandit's B101
        # rule doesn't flag Plugin Builder's own packaged .py files when it
        # is scanned for upload; restore the .py extension here.
        for entry in test_destination.iterdir():
            if entry.suffix == ".tmpl":
                # test_init.py.tmpl -> test_init.py
                entry.replace(entry.with_name(entry.name.removesuffix(".tmpl")))

        # Exclude test/ from packaged zips (tests use assert, which trips
        # Bandit's B101 rule on the QGIS Plugins website's upload scanner).
        # The CI steps copy the same file, so whichever runs last wins.
        copy(self.shared_dir / "gitattributes", self.plugin_path / ".gitattributes")

        # Render lifecycle test for iface-based plugin types
        is_processing = specification.template_map.get(
            "TemplateHasProcessingProvider", False
        )
        if not is_processing:
            self.populate_template(
                specification,
                self.shared_dir,
                "test_plugin_lifecycle.tmpl",
                "test/test_plugin_lifecycle.py",
            )

        # Render pyproject.toml at plugin root
        self.populate_template(
            specification, self.shared_dir, "pyproject.toml.tmpl", "pyproject.toml"
        )

        # Copy requirements-dev.txt to plugin root
        copy(
            self.shared_dir / "requirements-dev.txt",
            self.plugin_path / "requirements-dev.txt",
        )

    def _prepare_i18n(self) -> None:
        """Copy the i18n folder."""
        copy(self.shared_dir / "i18n", self.plugin_path / "i18n")

    def _prepare_mypy(self, specification: PluginSpecification) -> None:
        """Set up mypy type checking in the new plugin.

        Writes mypy.ini, appends a mypy hook to .pre-commit-config.yaml, and
        adds mypy to requirements-dev.txt.

        Must run after .pre-commit-config.yaml has been copied, because the
        hook is appended to it. requirements-dev.txt is only changed when
        tests are generated, since only _prepare_tests() creates that file.
        """

        # Render mypy.ini at plugin root
        self.populate_template(
            specification, self.shared_dir, "mypy.ini.tmpl", "mypy.ini"
        )
        # add mypy to pre-commit hook
        mypy_hook = (self.shared_dir / "pre-commit-mypy.yaml").read_text(
            encoding="utf-8"
        )
        with (self.plugin_path / ".pre-commit-config.yaml").open(
            "a", encoding="utf-8"
        ) as f:
            f.write(mypy_hook)

        # add mypy to requirements-dev.txt if tests are generated
        if specification.gen_tests:
            mypy_pkg = "mypy>=2.4\n"
            with (self.plugin_path / "requirements-dev.txt").open(
                "a", encoding="utf-8"
            ) as f:
                f.write(mypy_pkg)

    def _write_qgis_plugin_ci_config(self, specification: PluginSpecification) -> None:
        """Write .qgis-plugin-ci, including whichever platform slugs are enabled."""
        lines = [
            "# qgis-plugin-ci configuration",
            "# See https://opengisch.github.io/qgis-plugin-ci/",
            f"plugin_path: {specification.module_name}",
        ]
        if specification.gen_qgis_plugin_ci:
            lines.append(f"github_organization_slug: {specification.github_org_slug}")
        if specification.gen_gitlab_ci:
            lines.append(f"gitlab_organization_slug: {specification.gitlab_namespace}")
        lines.append(f"project_slug: {specification.project_slug}")
        config_path = self.plugin_path / ".qgis-plugin-ci"
        config_path.write_text("\n".join(lines) + "\n", encoding="utf-8")

    def _prepare_qgis_plugin_ci(self, specification: PluginSpecification) -> None:
        """Generate .qgis-plugin-ci config and GitHub Actions release workflow.

        qgis-plugin-ci is a tool that packages a plugin and uploads releases
        to plugins.qgis.org; the workflow runs it when a GitHub release is
        created.
        """
        self._write_qgis_plugin_ci_config(specification)
        copy(
            self.shared_dir / "github_release.yml",
            self.plugin_path / ".github" / "workflows" / "release.yml",
        )
        copy(self.shared_dir / "gitattributes", self.plugin_path / ".gitattributes")

    def _prepare_gitlab_ci(self, specification: PluginSpecification) -> None:
        """Generate .qgis-plugin-ci config and GitLab CI release pipeline.

        Like _prepare_qgis_plugin_ci(), but the pipeline runs qgis-plugin-ci
        when a git tag is pushed.
        """
        if not specification.gen_qgis_plugin_ci:
            # Only write the config if GitHub CI hasn't already written it
            self._write_qgis_plugin_ci_config(specification)
        copy(
            self.shared_dir / "gitlab_release.yml",
            self.plugin_path / ".gitlab-ci.yml",
        )
        copy(self.shared_dir / "gitattributes", self.plugin_path / ".gitattributes")

    def _prepare_help(self) -> None:
        """Prepare the help directory."""
        # Create sphinx default project for help
        help_dir = self.plugin_path / "help"
        for subdir in ("build/html", "source/_static", "source/_templates"):
            (help_dir / subdir).mkdir(parents=True, exist_ok=True)
        # copy doc makefiles
        copy(self.shared_dir / "help" / "make.py", help_dir / "make.py")
        copy(self.shared_dir / "help" / "Makefile", help_dir / "Makefile")

    def _prepare_code(self, specification: PluginSpecification) -> None:
        """Write the files every plugin type has.

        Renders __init__.py and <module_name>.py from the chosen template,
        copies LICENSE, and renders the Makefile and pb_tool.cfg if the user
        asked for them.

        :param specification: Specification instance containing template
            replacement keys/values.
        :type specification: PluginSpecification
        """
        # process the user entries
        if specification.gen_makefile:
            self.populate_template(
                specification, self.shared_dir, "Makefile.tmpl", "Makefile"
            )
        if specification.gen_pb_tool:
            self.populate_template(
                specification, self.shared_dir, "pb_tool.tmpl", "pb_tool.cfg"
            )

        # Copy LICENSE to plugin root
        copy(self.shared_dir / "LICENSE", self.plugin_path / "LICENSE")

        self.populate_template(
            specification, self.template_dir, "__init__.tmpl", "__init__.py"
        )
        self.populate_template(
            specification,
            self.template_dir,
            "module_name.tmpl",
            f"{specification.module_name}.py",
        )

    def _prepare_specific_files(self, specification: PluginSpecification) -> None:
        """Write the files specific to the chosen plugin type.

        Renders the files listed by the template's template_files() and copies
        those listed by its copy_files().

        :param specification: Specification instance containing template
            replacement keys/values.
        :type specification: PluginSpecification
        """
        template = self._require_template()
        for template_name, output_name in template.template_files(
            specification
        ).items():
            self.populate_template(
                specification, self.template_dir, template_name, output_name
            )

        # copy the non-generated files to the new plugin dir
        for template_file, output_name in template.copy_files(specification).items():
            copy(self.template_dir / template_file, self.plugin_path / output_name)

    def _prepare_readme(
        self, specification: PluginSpecification, template_module_name: str
    ) -> None:
        """Prepare the README file.

        :param specification: Specification instance containing template
            replacement keys/values.
        :type specification: PluginSpecification

        :param template_module_name: Base name of the module for the new
            plugin.
        :type template_module_name: str
        """
        # populate the results readme text template
        content = (self.shared_dir / "readme.tmpl").read_text(encoding="utf-8")
        template = Template(content)
        result_map = {
            **specification.template_map,
            "TemplateModuleName": template_module_name,
        }
        popped = template.safe_substitute(result_map)
        # write the results info to the README txt file
        (self.plugin_path / "README.txt").write_text(popped, encoding="utf-8")

    def _prepare_metadata(self, specification: PluginSpecification) -> None:
        """Write metadata.txt.

        The QGIS Plugin Manager and plugins.qgis.org read this file for the
        plugin's name, version, author, supported QGIS versions and so on.

        :param specification: Specification instance containing template
            replacement keys/values.
        :type specification: PluginSpecification
        """
        template = self._require_template()
        processing_provider = specification.template_map[
            "TemplateHasProcessingProvider"
        ]
        with (self.plugin_path / "metadata.txt").open(
            "w", encoding="utf-8"
        ) as metadata_file:
            metadata_comment = (
                "# This file contains metadata for your plugin.\n\n"
                "# This file should be included when you package your plugin.\n"
                "# Mandatory items:\n\n"
            )
            metadata_file.write(metadata_comment)
            metadata_file.write("[general]\n")
            metadata_file.write(f"name={specification.title}\n")
            metadata_file.write(
                f"qgisMinimumVersion={specification.qgis_minimum_version}\n"
            )
            metadata_file.write(
                f"qgisMaximumVersion={specification.qgis_maximum_version}\n"
            )
            metadata_file.write(f"description={specification.description}\n")
            metadata_file.write(f"version={specification.plugin_version}\n")
            metadata_file.write(f"author={specification.author}\n")
            metadata_file.write(f"email={specification.email_address}\n\n")
            metadata_file.write(f"about={specification.about}\n\n")
            metadata_file.write(f"tracker={specification.tracker}\n")
            metadata_file.write(f"repository={specification.repository}\n")
            metadata_file.write("license=GNU GPL v2\n")
            metadata_file.write("# End of mandatory metadata\n\n")
            metadata_file.write("# Recommended items:\n\n")
            metadata_file.write(
                "hasProcessingProvider={}\n".format(
                    "yes" if processing_provider else "no"
                )
            )
            metadata_file.write(
                "# Uncomment the following line and add your changelog:\n"
            )
            metadata_file.write("# changelog=\n\n")
            metadata_file.write("# Tags are comma separated with spaces allowed\n")
            metadata_file.write(f"tags={specification.tags}\n\n")
            metadata_file.write(f"homepage={specification.homepage}\n")
            metadata_file.write(f"category={template.category}\n")
            metadata_file.write(f"icon={specification.icon}\n")
            metadata_file.write("# experimental flag\n")
            metadata_file.write(f"experimental={specification.experimental}\n\n")
            metadata_file.write(
                "# deprecated flag (applies to the whole plugin, not "
                "just a single version)\n"
            )
            metadata_file.write(f"deprecated={specification.deprecated}\n\n")
            metadata_file.write(
                "# Since QGIS 3.8, a comma separated list of plugins to be installed\n"
            )
            metadata_file.write("# (or upgraded) can be specified.\n")
            metadata_file.write("# Check the documentation for more information.\n")
            metadata_file.write("# plugin_dependencies=\n\n")
            metadata_file.write(
                "# Category of the plugin: Raster, Vector, Database or Web\n"
            )
            metadata_file.write("# category=\n\n")
            metadata_file.write("# If the plugin can run on QGIS Server.\n")
            metadata_file.write("server=False\n\n")

    def _prepare_results_html(
        self, specification: PluginSpecification
    ) -> tuple[str, str]:
        """Write README.html and return the HTML for the results dialog.

        Both are rendered from results.tmpl. Only the dialog shows where the
        plugin and the QGIS plugin directory are: README.html is usually
        committed and published with the plugin, and those paths normally
        contain the user's account name.

        :param specification: Specification instance containing template
            replacement keys/values.
        :type specification: PluginSpecification

        :returns: A tuple of the HTML that run() shows in the results dialog,
            and the plugin's module name.
        """
        template_module_name = str(specification.template_map["TemplateModuleName"])
        content = (self.shared_dir / "results.tmpl").read_text(encoding="utf-8")
        template = Template(content)
        # Everything filled into the HTML is escaped, so that markup in the
        # class name or in a folder name is shown as text
        values = {
            key: html.escape(str(value))
            for key, value in specification.template_map.items()
        }
        module_name = values["TemplateModuleName"]
        ui_file = values.get("TemplateUiFiles", "")
        qpci_steps = ""
        if specification.gen_qgis_plugin_ci:
            qpci_steps += (
                "    <li>Initialize a git repository and push to GitHub: "
                "<code>git init &amp;&amp; git add . &amp;&amp; git commit -m"
                " 'initial commit' &amp;&amp; git push</code>\n"
                "    <li>Upload your first release manually using username/password"
                " (the token API requires the plugin to already exist on"
                " plugins.qgis.org)\n"
                "    <li>Add <b>QGIS_PLUGIN_TOKEN</b> as a repository secret"
                " (get it at plugins.qgis.org/plugins/"
                + module_name
                + "/tokens/create/): "
                "GitHub &rarr; Settings &rarr; Secrets and variables &rarr; Actions\n"
                "    <li>Create a GitHub Release to trigger the automated"
                " deployment workflow\n"
            )
        if specification.gen_gitlab_ci:
            qpci_steps += (
                "    <li>Initialize a git repository and push to GitLab: "
                "<code>git init &amp;&amp; git add . &amp;&amp; git commit -m"
                " 'initial commit' &amp;&amp; git push</code>\n"
                "    <li>Upload your first release manually using username/password"
                " (the token API requires the plugin to already exist on"
                " plugins.qgis.org)\n"
                "    <li>Add <b>QGIS_PLUGIN_TOKEN</b> as a CI/CD variable"
                " (get it at plugins.qgis.org/plugins/"
                + module_name
                + "/tokens/create/): "
                "GitLab &rarr; Settings &rarr; CI/CD &rarr; Variables\n"
                "    <li>Push a git tag to trigger the release pipeline\n"
            )

        def render(
            plugin_location: str, user_plugin_location: str, link_prefix: str
        ) -> str:
            what_next = (
                self.template.what_next_items_html(link_prefix, module_name, ui_file)
                if self.template is not None
                else ""
            )
            return template.safe_substitute(
                {
                    **values,
                    "PluginLocation": plugin_location,
                    "UserPluginLocation": user_plugin_location,
                    "TemplateWhatNextItems": what_next,
                    "TemplateQgisPluginCiSteps": qpci_steps,
                }
            )

        # write the results info to the README HTML file, without local paths
        readme = render(
            "<b>the folder that contains this file</b>",
            "<b>the python/plugins folder in your QGIS user profile</b>",
            link_prefix="",
        )
        (self.plugin_path / "README.html").write_text(readme, encoding="utf-8")

        results_popped = render(
            folder_link(self.plugin_path),
            folder_link(self.user_plugin_dir),
            link_prefix=html.escape(f"file:///{self.plugin_path}/"),
        )
        return results_popped, template_module_name

    def _create_plugin_directory(self) -> bool:
        """Create the folder for the new plugin, named after its module name.

        Note that this changes self.plugin_path: on entry it holds the output
        directory the user chose, and the module name is appended to it, so
        afterwards it points at the new plugin folder.

        :returns: True if the folder was created. False if it couldn't be,
            for example because it already exists, after showing an error.
        """
        raw_name = self._require_dialog().module_name.text().lower()
        module_name = "".join(c for c in raw_name if c.isalnum() or c == "_")
        self.plugin_path = self.plugin_path / module_name
        try:
            # Fails if the folder already exists, so a plugin the user may
            # have edited is never overwritten
            self.plugin_path.mkdir()
        except OSError as error:
            QMessageBox.critical(
                None,
                self.tr("Error"),
                self.tr("Could not create plugin directory:\n{}\n\n{}").format(
                    self.plugin_path, error.strerror
                ),
            )
            return False
        return True

    def _last_used_path(self) -> str:
        """Return the last used plugin path from settings"""
        return str(QSettings().value("PluginBuilder/last_path", "."))

    def _set_last_used_path(self, value: str) -> None:
        """Set the last used plugin path for future use"""
        QSettings().setValue("PluginBuilder/last_path", value)

    def _select_tags(self) -> None:
        """Let the user pick tags from a list, and put them in the tags field.

        The list comes from taglist.txt, unless the user has their own list
        in ~/.plugin_tags.txt (one tag per line).
        """
        tag_dialog = SelectTagsDialog()
        # if the user has their own taglist, use it
        user_tag_list = Path.home() / ".plugin_tags.txt"
        if user_tag_list.exists():
            tag_file = user_tag_list
        else:
            tag_file = self.plugin_builder_path / "taglist.txt"
        tags = tag_file.read_text(encoding="utf-8").splitlines()

        model = QStandardItemModel()

        for tag in tags:
            item = QStandardItem(tag)
            model.appendRow(item)

        tag_dialog.listView.setModel(model)
        tag_dialog.show()
        ok = tag_dialog.exec()
        if ok:
            selected = tag_dialog.listView.selectedIndexes()
            seltags: list[str] = [str(index.data()) for index in selected]
            taglist = ", ".join(seltags)
            self._require_dialog().tags.setText(taglist)

    def run(self) -> None:
        """Run the wizard and generate the plugin the user describes.

        QGIS calls this when the user clicks Plugin Builder's menu item or
        toolbar button. It shows the wizard, creates the plugin folder,
        writes the files (_generate_plugin()), then shows the results.
        """
        # create and show the dialog
        dialog = PluginBuilderDialog(stored_output_path=self._last_used_path())
        self.dialog = dialog

        # get version
        cfg = configparser.ConfigParser()
        cfg.read(self.plugin_builder_path / "metadata.txt")
        version = cfg.get("general", "version")
        dialog.setWindowTitle(self.tr("QGIS Plugin Builder - {}").format(version))

        # connect the ok button to our method
        dialog.button_box.helpRequested.connect(self.show_help)
        dialog.select_tags.clicked.connect(self._select_tags)

        # show the dialog
        dialog.show()
        dialog.adjustSize()
        result = dialog.exec()
        if not result:
            return

        specification = PluginSpecification(dialog)
        # get the location for the plugin
        # noinspection PyCallByClass,PyTypeChecker
        self.plugin_path = Path(dialog.output_directory.text())
        self._set_last_used_path(str(self.plugin_path))
        if not self._create_plugin_directory():
            return
        try:
            results_popped = self._generate_plugin(dialog, specification)
        except OSError as error:
            QMessageBox.critical(
                None,
                self.tr("Error"),
                self.tr(
                    "Plugin generation failed, so the plugin in\n{}\n"
                    "is incomplete. Delete that folder and try again.\n\n{}"
                ).format(self.plugin_path, error),
            )
            return

        # show the results
        results_dialog = ResultDialog()
        results_dialog.web_view.setHtml(results_popped)
        results_dialog.show()
        results_dialog.exec()

    def _generate_plugin(
        self, dialog: PluginBuilderDialog, specification: PluginSpecification
    ) -> str:
        """Write every file of the new plugin into self.plugin_path.

        :returns: The HTML for the results dialog.
        :raises OSError: If any file or folder can't be read or written.
        """
        template = dialog.template()
        self.template = template
        self.template_dir = template.subdir() / "template"
        self.shared_dir = self.plugin_builder_path / "plugin_templates" / "shared"

        template_map = template.template_map(specification, dialog)
        specification.template_map.update(template_map)

        deps = []
        if specification.gen_i18n:
            deps.append("transcompile")
        test_deps = " ".join(deps)
        if specification.gen_help:
            deps.append("doc")
        deploy_deps = " ".join(deps)
        specification.template_map["TemplateTestDeps"] = test_deps
        specification.template_map["TemplateDeployDeps"] = deploy_deps
        specification.template_map["TemplateDeployCopyI18n"] = (
            "\tcp -vfr i18n $(QGISDIR)/$(PLUGINNAME)" if specification.gen_i18n else ""
        )
        specification.template_map["TemplateDeployCopyHelp"] = (
            "\tcp -vfr $(HELP) $(QGISDIR)/$(PLUGINNAME)/help"
            if specification.gen_help
            else ""
        )

        self._prepare_code(specification)
        if specification.gen_help:
            self._prepare_help()
            # create the sphinx config file and sample index.rst file
            self.populate_template(
                specification,
                self.shared_dir,
                "help/source/conf.py.tmpl",
                "help/source/conf.py",
            )
            self.populate_template(
                specification,
                self.shared_dir,
                "help/source/index.rst.tmpl",
                "help/source/index.rst",
            )
        if specification.gen_tests:
            self._prepare_tests(specification)

        if specification.gen_i18n:
            self._prepare_i18n()

        copy(
            self.shared_dir / "pre-commit-config.yaml",
            self.plugin_path / ".pre-commit-config.yaml",
        )

        if specification.gen_mypy:
            self._prepare_mypy(specification)

        if specification.gen_qgis_plugin_ci:
            self._prepare_qgis_plugin_ci(specification)

        if specification.gen_gitlab_ci:
            self._prepare_gitlab_ci(specification)

        self._prepare_specific_files(specification)

        results_popped, template_module_name = self._prepare_results_html(specification)

        self._prepare_readme(specification, template_module_name)
        self._prepare_metadata(specification)
        return results_popped

    def populate_template(
        self,
        specification: PluginSpecification,
        template_dir: Path,
        template_name: str,
        output_name: str,
    ) -> None:
        """Render a template file into the new plugin, filling in placeholders.

        Templates use string.Template syntax: $Name or ${Name} is replaced
        with specification.template_map["Name"].

        safe_substitute() is used rather than substitute() so that anything
        it can't fill in is left as it is instead of raising an error. That
        covers Makefile syntax such as $(QGISDIR), which substitute() rejects
        as an invalid placeholder, and any $Name with no value in the map.

        :param specification: Descriptive data that will be used to create
            the plugin.
        :type specification: PluginSpecification

        :param template_dir: Directory where template is.
        :type template_dir: Path

        :param template_name: Name for the template.
        :type template_name: str

        :param output_name: Path of the output file to create, relative to
            the new plugin's folder (self.plugin_path).
        :type output_name: str
        """
        template_file_path = template_dir / template_name
        output_name_path = self.plugin_path / output_name
        content = template_file_path.read_text(encoding="utf-8")
        template = Template(content)
        popped = template.safe_substitute(specification.template_map)
        output_name_path.write_text(popped, encoding="utf-8")

    def show_help(self) -> None:
        """Display application help to the user."""
        help_file = self.plugin_builder_path / "help" / "index.html"
        if help_file.exists():
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(help_file)))
        else:
            QDesktopServices.openUrl(
                QUrl("https://jonah-sullivan.github.io/Qgis-Plugin-Builder/")
            )


def folder_link(folder: Path | str) -> str:
    """Return an HTML link that shows a local folder's path and opens it."""
    path = html.escape(str(folder))
    return f'<a href="file:///{path}"><b>{path}</b></a>'


def copy(source: Path, destination: Path) -> None:
    """Copy a file or a whole directory tree, overwriting existing files.

    The parent folders of destination are created if needed. __pycache__
    folders are skipped: their files contain the absolute path of the source.

    :param source: Source file or directory.
    :type source: Path

    :param destination: Destination file or directory.
    :type destination: Path

    :raises OSError: If the source is missing or the copy fails.
    """
    if source.is_dir():
        shutil.copytree(
            source,
            destination,
            ignore=shutil.ignore_patterns("__pycache__"),
            dirs_exist_ok=True,
        )
    else:
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, destination)
