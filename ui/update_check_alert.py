from PySide6.QtCore import QThread, Signal

from core.update_checker import check_for_updates


class UpdateCheckWorker(QThread):
    update_found = Signal(dict)

    def __init__(self, current_version: str, parent=None):
        super().__init__(parent)
        self.current_version = current_version

    def run(self):
        result = check_for_updates(self.current_version)
        if result:
            self.update_found.emit(result)