"""
A sub-tab of the Rebuilder tab that holds a workshop (Ammo Workshop, Weapon Workshop) of the open project.

The workshop is created the first time its tab is shown with a project open and stays bound to that project; it is
closed (after asking about an unsaved mod) before another project takes its place.
"""
import os

from PySide6.QtCore import Qt


class WorkshopTab:
    """``page`` is the widget the workshop goes into, ``placeholder`` what it shows until then."""

    def __init__(self, window, title: str, load, tab, page, placeholder):
        """``load`` imports and returns the workshop class, with an import statement: PyInstaller (deca_gui.spec)
        only puts in the executable the modules it sees imported that way."""
        self.window = window                 # MainWindow
        self.title = title
        self.load = load
        self.tab, self.page, self.placeholder = tab, page, placeholder
        self.workshop = None

    def current(self) -> bool:
        """True when this tab is the one shown."""
        ui = self.window.ui
        return ui.tabs_main.currentWidget() is ui.tab_rebuilder and ui.tabs_rebuilder.currentWidget() is self.tab

    def ensure(self):
        """Put the workshop of the open project in the tab (the one of another project is closed first)."""
        window = self.window
        if window.vfs is None or window.task_running():
            return
        project_dir = window.vfs.working_dir
        if self.workshop is not None and \
                os.path.normpath(self.workshop.project_dir) != os.path.normpath(project_dir):
            if not self.close():
                return
        if self.workshop is not None:
            return
        factory = self.load()                # imported on demand: DECA starts without the COTW tools
        try:
            workshop = factory(project_dir, self.page)
        except RuntimeError as exc:
            window.error_dialog(str(exc))
            return
        workshop.setWindowFlags(Qt.Widget)   # a page of the Rebuilder tab, not a window of its own
        self.workshop = workshop
        self.placeholder.hide()
        self.page.layout().addWidget(workshop)
        workshop.windowTitleChanged.connect(self.title_changed)
        self.title_changed(workshop.windowTitle())
        workshop.show()

    def title_changed(self, title: str):
        """The workshop's title (mod, file, project) goes to the tooltip of its tab, its unsaved mark to the tab."""
        tabs = self.window.ui.tabs_rebuilder
        index = tabs.indexOf(self.tab)
        dirty = self.workshop is not None and self.workshop.dirty
        tabs.setTabText(index, self.title + ' *' if dirty else self.title)
        tabs.setTabToolTip(index, title)

    def close(self) -> bool:
        """Close the workshop and empty the tab; False if it refused (task running, unsaved mod kept)."""
        if self.workshop is None:
            return True
        # close() even when the tab is not shown: closeEvent asks about the unsaved mod
        if not self.workshop.close():
            return False
        workshop = self.workshop
        self.workshop = None
        self.page.layout().removeWidget(workshop)
        workshop.deleteLater()
        self.placeholder.show()
        self.title_changed('')
        return True
