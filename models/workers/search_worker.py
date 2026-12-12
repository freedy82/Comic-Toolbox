from PyQt6.QtCore import QThread, pyqtSignal


class SearchWorker(QThread):
    results_ready = pyqtSignal(str, object)
    site_started = pyqtSignal(str)
    search_error = pyqtSignal(str, str)

    def __init__(self, keyword, requests, parent=None):
        super().__init__(parent)
        self.keyword = keyword
        self.requests = requests

    def run(self):
        for site, page in self.requests:
            seen_pages = set()
            while page is not None and page not in seen_pages:
                if self.isInterruptionRequested():
                    return
                seen_pages.add(page)
                self.site_started.emit(site.get_search_name())
                try:
                    result = site.search(self.keyword, page)
                except Exception as error:
                    if not self.isInterruptionRequested():
                        self.search_error.emit(site.get_search_name(), str(error))
                    break
                if self.isInterruptionRequested():
                    return
                self.results_ready.emit(type(site).__name__, result)
                page = result["next_page"]

    def stop(self):
        self.requestInterruption()
        for site, _ in self.requests:
            site.stop()
