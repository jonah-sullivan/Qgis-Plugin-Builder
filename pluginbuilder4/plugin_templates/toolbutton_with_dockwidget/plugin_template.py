"""
/***************************************************************************
 PluginTemplate
                                 A QGIS plugin
 plugin_template
                              -------------------
        begin                : 2015-03-17
        git sha              : $Format:%H$
        copyright            : (C) 2015 by Pirmin Kalberer
        email                : pka@sourcepole.ch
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

from pathlib import Path
from typing import TYPE_CHECKING

from ...qgis_dirs import makefile_deployment_dir
from ..plugin_template import PluginTemplate

if TYPE_CHECKING:
    from ...plugin_builder_dialog import PluginBuilderDialog
    from ...plugin_specification import PluginSpecification, TemplateMap


class ToolbuttonWithDockWidgetPluginTemplate(PluginTemplate):
    """A plugin with a toolbar button and menu entry that open a dock widget."""

    def descr(self) -> str:
        return "Tool button with dock widget"

    def subdir(self) -> Path:
        return Path(__file__).parent

    def template_map(
        self, specification: "PluginSpecification", dialog: "PluginBuilderDialog"
    ) -> "TemplateMap":
        # template_subframe is built from this template's wizard_form_base.ui
        menu_text: str = dialog.template_subframe.menu_text.text()
        menu: str = dialog.template_subframe.menu_location.currentText()
        # QGIS has a separate add/remove method and getter for each menu,
        # named after it: addPluginToVectorMenu, removePluginVectorMenu and
        # vectorMenu for the Vector menu, and so on. The Plugins menu breaks
        # the pattern, so it is handled separately.
        if menu == "Plugins":
            add_method = "addPluginToMenu"
            remove_method = "removePluginMenu"
            menu_getter = "pluginMenu"
        else:
            add_method = f"addPluginTo{menu}Menu"
            remove_method = f"removePlugin{menu}Menu"
            menu_getter = f"{menu.lower()}Menu"
        self.category = menu

        dockwidget_area: str = dialog.template_subframe.dockwidget_area.currentText()

        dock_area_map = {
            "Left": "Qt.DockWidgetArea.LeftDockWidgetArea",
            "Right": "Qt.DockWidgetArea.RightDockWidgetArea",
            "Top": "Qt.DockWidgetArea.TopDockWidgetArea",
            "Bottom": "Qt.DockWidgetArea.BottomDockWidgetArea",
        }
        area = dock_area_map[dockwidget_area]

        if dialog.tabify_dockwidget.isChecked():
            add_dock_call = (
                "addTabifiedDockWidget(area, self.dockwidget, raiseTab=True)"
            )
        else:
            add_dock_call = "addDockWidget(area, self.dockwidget)"

        m = specification.module_name
        ui_file = f"{m}_dockwidget_base.ui"
        return {
            # Makefile
            "TemplatePyFiles": f"{m}_dockwidget.py",
            "TemplateUiFiles": ui_file,
            "TemplateExtraFiles": "icon.png",
            "TemplateQGISDir": makefile_deployment_dir,
            # Metadata
            "TemplateHasProcessingProvider": False,
            # Menu
            "TemplateMenuText": menu_text,
            "TemplateMenuAddMethod": add_method,
            "TemplateMenuRemoveMethod": remove_method,
            "TemplateMenuGetter": menu_getter,
            # DockWidget
            "TemplateDockWidgetArea": area,
            "TemplateAddDockWidgetCall": add_dock_call,
            # readme.tmpl extras
            "TemplateCompileResourcesStep": (
                "\n\n  * Compile the resources file using pyrcc6"
            ),
            "TemplateUiDesignerLine": (
                f"\n\n  * Create your own custom icon, replacing the default icon.png"
                f"\n\n  * Modify your user interface by opening {ui_file} in Qt Designer"  # noqa: E501
            ),
        }

    def template_files(self, specification: "PluginSpecification") -> dict[str, str]:
        result = {
            "module_name_dockwidget.tmpl": (
                f"{specification.module_name}_dockwidget.py"
            ),
            "module_name_dockwidget_base.ui.tmpl": (
                f"{specification.module_name}_dockwidget_base.ui"
            ),
        }
        if specification.gen_tests:
            result.update(
                {
                    str(Path("test") / Path("test_module_name_dockwidget.templ")): str(
                        Path("test")
                        / Path(f"test_{specification.module_name}_dockwidget.py")
                    ),
                    str(Path("test") / Path("test_resources.templ")): str(
                        Path("test") / Path("test_resources.py")
                    ),
                }
            )
        return result

    def copy_files(self, specification: "PluginSpecification") -> dict[str, str]:
        return {"icon.png": "icon.png"}
