"""
/***************************************************************************
    PluginBuilderDialog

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

from collections.abc import Callable
from enum import IntEnum
from keyword import iskeyword
from pathlib import Path
from string import capwords
from typing import Any

from qgis.PyQt import uic
from qgis.PyQt.QtCore import QFileInfo, Qt
from qgis.PyQt.QtGui import QKeyEvent
from qgis.PyQt.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFrame,
    QGridLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QStackedWidget,
    QToolButton,
    QWidget,
)

from .plugin_templates import templates
from .plugin_templates.plugin_template import PluginTemplate

FORM_CLASS: Any
FORM_CLASS, _ = uic.loadUiType(
    str(Path(__file__).parent / "plugin_builder_dialog_base.ui")
)


class Page(IntEnum):
    """Wizard pages, by their index in the .ui file's stacked_widget."""

    REQUIRED_INFO = 0
    ABOUT = 1
    TEMPLATE = 2
    HELPERS = 3
    PUBLICATION = 4
    CI = 5
    OUTPUT = 6


class PluginBuilderDialog(QDialog, FORM_CLASS):
    """Dialog for defining the new plugin properties.

    Note we use multiple inheritance so you can reference any gui elements
    directly from this class without needing to go through self.ui and
    so that qt autoconnect slots work.

    """

    # Widgets created by setupUi() from plugin_builder_dialog_base.ui
    about: QPlainTextEdit
    author: QLineEdit
    btn_select_output: QToolButton
    button_box: QDialogButtonBox
    class_name: QLineEdit
    description: QLineEdit
    email_address: QLineEdit
    experimental: QCheckBox
    frame_layout: QGridLayout
    github_org_slug: QLineEdit
    gitlab_ci_cb: QCheckBox
    gitlab_namespace: QLineEdit
    help_cb: QCheckBox
    mypy_cb: QCheckBox
    homepage: QLineEdit
    i18n_cb: QCheckBox
    lbl_full_output_path: QLabel
    makefile_cb: QCheckBox
    module_name: QLineEdit
    next_button: QPushButton
    output_directory: QLineEdit
    pb_tool_cb: QCheckBox
    plugin_version: QLineEdit
    prev_button: QPushButton
    project_slug: QLineEdit
    qgis_maximum_version: QLineEdit
    qgis_minimum_version: QLineEdit
    qgis_plugin_ci_cb: QCheckBox
    repository: QLineEdit
    select_tags: QToolButton
    stacked_widget: QStackedWidget
    tabify_dockwidget: QCheckBox
    tags: QLineEdit
    template_cbox: QComboBox
    template_frame: QFrame
    tests_cb: QCheckBox
    title: QLineEdit
    tracker: QLineEdit

    def __init__(
        self, parent: QWidget | None = None, stored_output_path: str = ""
    ) -> None:
        """Constructor.

        :param stored_output_path: The output directory used last time,
            pre-filled on the final page.
        """
        super().__init__(parent)
        # Set up the user interface from Designer.
        self.setupUi(self)
        # Built by update_template() from the selected template's own .ui
        # file, so its child widgets are only known at runtime
        self.template_subframe: Any = None
        self.templates: list[PluginTemplate] = templates()
        for templ in self.templates:
            self.template_cbox.addItem(templ.descr())
        self.update_prev_next_buttons()
        self.update_template()
        self.stacked_widget.currentChanged.connect(self.update_prev_next_buttons)
        self.next_button.clicked.connect(self.next_page)
        self.prev_button.clicked.connect(self.prev_page)
        self.template_cbox.currentIndexChanged.connect(self.update_template)
        self.btn_select_output.clicked.connect(self.select_directory)
        self.next_button.setFocus()
        self.output_directory.setText(stored_output_path)
        self.last_path = stored_output_path

    def update_prev_next_buttons(self) -> None:
        """Disable the Previous button on the first page."""
        self.prev_button.setEnabled(self._current_page() != Page.REQUIRED_INFO)

    def _current_page(self) -> Page:
        """Return the wizard page currently shown."""
        return Page(self.stacked_widget.currentIndex())

    def _any_ci_checked(self) -> bool:
        """Return True if GitHub or GitLab release automation is ticked."""
        return self.qgis_plugin_ci_cb.isChecked() or self.gitlab_ci_cb.isChecked()

    def _next_page(self, page: Page) -> Page | None:
        """Return the page after this one, or None on the last page.

        The CI page is skipped unless a CI option is checked.
        """
        if page == Page.PUBLICATION and not self._any_ci_checked():
            return Page.OUTPUT
        if page == Page.OUTPUT:
            return None
        return Page(page + 1)

    def _prev_page(self, page: Page) -> Page:
        """Return the page before this one, skipping CI as _next_page does."""
        if page == Page.OUTPUT and not self._any_ci_checked():
            return Page.PUBLICATION
        return Page(page - 1)

    def _validator(self, page: Page) -> Callable[[], bool] | None:
        """Return the check that must pass before leaving this page, if any."""
        return {
            Page.REQUIRED_INFO: self.validate_entries,
            Page.ABOUT: self.validate_about,
            Page.PUBLICATION: self.validate_publication,
            Page.CI: self.validate_ci_page,
            Page.OUTPUT: self.validate_output_directory,
        }.get(page)

    def next_page(self) -> None:
        """Handle the Next button: validate this page, then move on.

        Stays on the page if its check fails. On the last page, the button
        reads Generate and closes the wizard with Accepted instead.
        """
        page = self._current_page()
        validate = self._validator(page)
        if validate is not None and not validate():
            return
        next_page = self._next_page(page)
        if next_page is None:
            self.accept()
            return
        if next_page == Page.CI:
            self._populate_ci_fields()
        self.stacked_widget.setCurrentIndex(next_page)
        if next_page == Page.OUTPUT:
            self.next_button.setText(self.tr("Generate"))
            if self.output_directory.text() != "":
                self.show_output_info(self._full_output_path())

    def prev_page(self) -> None:
        """Handle the Previous button. Going back needs no validation."""
        prev_page = self._prev_page(self._current_page())
        self.stacked_widget.setCurrentIndex(prev_page)
        if prev_page != Page.OUTPUT:
            self.next_button.setText(self.tr("Next>"))

    def validate_ci_page(self) -> bool:
        """Check the fields that the ticked CI options need are filled in.

        :returns: True if valid, otherwise False after showing a warning.
        """
        if (
            self.qgis_plugin_ci_cb.isChecked()
            and not self.github_org_slug.text().strip()
        ):
            QMessageBox.warning(
                self,
                self.tr("Missing GitHub organisation"),
                self.tr("Please enter your GitHub organisation or username."),
            )
            return False
        if self.gitlab_ci_cb.isChecked() and not self.gitlab_namespace.text().strip():
            QMessageBox.warning(
                self,
                self.tr("Missing GitLab namespace"),
                self.tr("Please enter your GitLab group or username."),
            )
            return False
        if not self.project_slug.text().strip():
            QMessageBox.warning(
                self,
                self.tr("Missing project slug"),
                self.tr("Please enter the repository name (project slug)."),
            )
            return False
        return True

    def _populate_ci_fields(self) -> None:
        """Pre-fill the CI page from the repository URL.

        For example, https://gitlab.example.com/group/sub/repo.git gives the
        GitLab namespace "group/sub" and the project slug "repo". Only fills
        fields that are still empty, and only for github.com or hosts whose
        name starts with "gitlab.".
        """
        url = self.repository.text().strip()
        cleaned = url.removeprefix("https://").rstrip("/")
        if cleaned.endswith(".git"):
            cleaned = cleaned[:-4]
        parts = cleaned.split("/")
        if len(parts) >= 3:
            host = parts[0]
            slug = parts[-1]
            namespace = "/".join(parts[1:-1])
            if host == "github.com":
                if not self.github_org_slug.text():
                    self.github_org_slug.setText(namespace)
                if not self.project_slug.text():
                    self.project_slug.setText(slug)
            elif host == "gitlab.com" or host.startswith("gitlab."):
                if not self.gitlab_namespace.text():
                    self.gitlab_namespace.setText(namespace)
                if not self.project_slug.text():
                    self.project_slug.setText(slug)

    def template(self) -> PluginTemplate:
        """Return the plugin template chosen in the drop-down."""
        return self.templates[self.template_cbox.currentIndex()]

    def update_template(self) -> None:
        """Show the chosen template's own options on the template page.

        Each template has a wizard_form_base.ui with extra fields, such as
        the menu text. Whenever the choice changes, the old sub-form is
        removed and the new one is loaded into self.template_subframe. Its
        widgets only exist at runtime, which is why template_subframe is
        typed Any. The "tabify" checkbox is only shown for dock widgets.
        """
        if self.template_subframe is not None:
            self.template_subframe.setParent(None)
        subframe = QFrame(self.template_frame)
        self.frame_layout.addWidget(subframe, 1, 0, 1, 2)
        self.template_subframe = uic.loadUi(
            str(self.template().subdir() / "wizard_form_base.ui"), subframe
        )
        is_dockwidget = "dock" in self.template().descr().lower()
        self.tabify_dockwidget.setVisible(is_dockwidget)
        if not is_dockwidget:
            self.tabify_dockwidget.setChecked(False)

    def validate_entries(self) -> bool:
        """Check the required-information page before moving on.

        Checks that all required fields are filled in, that the version
        numbers are numeric, and that the minimum QGIS version is below the
        maximum.

        Note that this also edits the form: a class name with non-ASCII
        characters or spaces, or a module name with characters other than
        letters, numbers and underscores, is corrected in place. The check
        still fails in that case, so the user sees the change before going on.

        :returns: True if the page is valid. Otherwise False, after showing a
            warning that lists the problems.
        """
        message = ""
        if (
            self.class_name.text() == ""
            or self.title.text() == ""
            or self.description.text() == ""
            or self.module_name.text() == ""
            or self.plugin_version.text() == ""
            or self.qgis_minimum_version.text() == ""
            or self.qgis_maximum_version.text() == ""
            or self.author.text() == ""
            or self.email_address.text() == ""
        ):
            message = (
                self.tr("Some required fields are missing. Please complete the form.")
                + "\n"
            )

        def is_valid_version(v: str) -> bool:
            """Return True for a dotted number with 2+ parts, like "4.0"."""
            parts = str(v).strip().split(".")
            return len(parts) >= 2 and all(p.isdigit() for p in parts)

        def version_tuple(v: str) -> tuple[int, ...]:
            """Turn "4.10" into (4, 10), so that 4.10 compares above 4.9."""
            return tuple(int(p) for p in str(v).strip().split("."))

        min_ver = self.qgis_minimum_version.text()
        max_ver = self.qgis_maximum_version.text()
        if (
            not is_valid_version(self.plugin_version.text())
            or not is_valid_version(min_ver)
            or (max_ver and not is_valid_version(max_ver))
        ):
            message += self.tr("Version numbers must be numeric.") + "\n"

        elif max_ver and version_tuple(min_ver) >= version_tuple(max_ver):
            message += (
                self.tr("Minimum QGIS version must be less than the maximum version.")
                + "\n"
            )

        # validate plugin name
        # check that we have only ascii char in class name
        if any(ord(c) >= 128 for c in self.class_name.text()):
            self.class_name.setText(
                self.class_name.text().encode("ascii", "ignore").decode("ascii")
            )
            message += (
                self.tr(
                    "The Class name must be ASCII characters only, "
                    "the name has been modified for you."
                )
                + "\n"
            )
        # check space and force CamelCase
        if " " in str(self.class_name.text()):
            class_name = capwords(str(self.class_name.text()))
            self.class_name.setText(class_name.replace(" ", ""))
            message += (
                self.tr(
                    "The Class name must use CamelCase. "
                    "No spaces are allowed; the name has been modified for you."
                )
                + "\n"
            )
        # remove punctuation, which would break the generated class statement
        class_name = self.class_name.text()
        cleaned_class_name = "".join(c for c in class_name if c.isalnum() or c == "_")
        if cleaned_class_name != class_name:
            self.class_name.setText(cleaned_class_name)
            message += (
                self.tr(
                    "The Class name must contain only letters, numbers, and "
                    "underscores; the name has been modified for you."
                )
                + "\n"
            )
        # A leading digit or a keyword is left for the user to fix, here and in
        # the module name: dropping the digit could spoil a name like 3DViewer
        if cleaned_class_name[:1].isdigit():
            message += self.tr("The Class name must not start with a number.") + "\n"
        # validate module name
        mod_name = str(self.module_name.text())
        cleaned_module_name = "".join(
            c for c in mod_name.lower() if c.isalnum() or c == "_"
        )
        # Also applied when only the case changed, which needs no warning
        self.module_name.setText(cleaned_module_name)
        if cleaned_module_name != mod_name.lower():
            message += (
                self.tr(
                    "The module name must contain only letters, numbers, and "
                    "underscores; the name has been modified for you."
                )
                + "\n"
            )
        # Python can't import a module whose name starts with a digit
        if cleaned_module_name[:1].isdigit():
            message += self.tr("The module name must not start with a number.") + "\n"
        for name in (cleaned_class_name, cleaned_module_name):
            if iskeyword(name):
                message += (
                    self.tr(
                        "{} is a Python keyword and cannot be used as a name."
                    ).format(name)
                    + "\n"
                )

        if message != "":
            QMessageBox.warning(
                self, self.tr("Information missing or invalid"), message
            )
            return False
        if self.last_path:
            self.lbl_full_output_path.setText(
                str(Path(self.last_path) / self.module_name.text())
            )
        return True

    def validate_about(self) -> bool:
        """Check the About text is filled in.

        :returns: True if valid, otherwise False after showing a warning.
        """
        if len(self.about.toPlainText()) != 0:
            return True
        QMessageBox.warning(
            self,
            self.tr("Missing About"),
            self.tr(
                "Please enter a bit of detail about your plugin "
                "(purpose, function, requirements, etc.).\n\n"
                "You can modify this later by editing the 'about' tag in the "
                "generated metadata.txt file."
            ),
        )
        return False

    def validate_publication(self) -> bool:
        """Check the bug tracker and repository are full https URLs.

        Both are required by plugins.qgis.org.

        :returns: True if valid, otherwise False after showing a warning.
        """
        url_tracker = self.tracker.text()
        url_repo = self.repository.text()
        if not url_tracker or not url_repo:
            QMessageBox.warning(
                self,
                self.tr("Missing Tracker/Repository"),
                self.tr(
                    "A bug tracker and repository entry are now required. "
                    "You may enter placeholders here, but will need valid "
                    "entries prior to submitting your plugin to the QGIS "
                    "plugin repository."
                ),
            )
            return False
        if not (url_tracker.startswith("https://") and url_repo.startswith("https://")):
            QMessageBox.warning(
                self,
                self.tr("Malformed URL(s)"),
                self.tr(
                    "Your tracker and repository URLs must begin with https://. "
                    "Use a fully qualified URL."
                ),
            )
            return False
        return True

    def select_directory(self) -> None:
        """Let the user browse for the output directory, then show where
        the plugin folder will be created."""
        plugin_path = QFileDialog.getExistingDirectory(
            self, self.tr("Select the Directory for your Plugin"), self.last_path
        )
        self.output_directory.setText(plugin_path)
        full_output = self._full_output_path()
        self.lbl_full_output_path.setText(str(full_output))
        self.show_output_info(full_output)

    def _full_output_path(self) -> Path:
        """The folder the plugin will be generated into."""
        return Path(self.output_directory.text()) / self.module_name.text().lower()

    def show_output_info(self, full_output: Path) -> None:
        """Show the full plugin folder path on the last page.

        Shown in bold red with a warning if the folder already exists, since
        generation would then be refused.
        """
        if QFileInfo(str(full_output)).exists():
            self.lbl_full_output_path.setText(
                str(full_output)
                + "\n"
                + self.tr(
                    "This folder already exists. Choose another "
                    "output directory, or go back and change the module name."
                )
            )
            self.lbl_full_output_path.setStyleSheet(
                "QLabel { color : red;  font-weight : bold;}"
            )
        else:
            self.lbl_full_output_path.setText(str(full_output))
            self.lbl_full_output_path.setStyleSheet("QLabel { color : black; }")

    def validate_output_directory(self) -> bool:
        """Check the plugin can be generated in the chosen directory.

        The directory must exist and be writable, and must not already
        contain a folder with the plugin's module name.

        :returns: True if valid, otherwise False after showing a warning.
        """
        output_dir = self.output_directory.text()
        if not output_dir:
            msg = self.tr("Please select an output directory.")
        elif not QFileInfo(output_dir).exists():
            msg = self.tr("Your output directory does not exist.")
        elif not QFileInfo(output_dir).isWritable():
            msg = self.tr("Your output directory is write-protected.")
        elif QFileInfo(str(self._full_output_path())).exists():
            # Never generate into an existing folder: it may hold a plugin
            # the user has since edited
            msg = self.tr(
                "The folder {} already exists.\n"
                "Choose another output directory, or go back and change "
                "the module name."
            ).format(self._full_output_path())
        else:
            return True

        QMessageBox.warning(None, self.tr("Error"), msg)
        return False

    def keyPressEvent(self, event: QKeyEvent | None) -> None:  # Qt override
        # Don't let Escape close the wizard and discard the user's entries
        if event is not None and event.key() == Qt.Key.Key_Escape:
            return
        super().keyPressEvent(event)
