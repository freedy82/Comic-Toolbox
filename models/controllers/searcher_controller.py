from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QAbstractItemView, QHeaderView, QTableWidgetItem

from models.const import TRSM, WEB_BOT
from models.site import Site
from models.workers.search_worker import SearchWorker


class SearcherController:
    def __init__(self, app, ui, main_controller):
        self.app = app
        self.ui = ui
        self.main_controller = main_controller
        self.worker = None
        self.results = []
        self.seen = set()
        self.keyword = ""
        self.errors = []
        self.status = "idle"
        self.searching_site = ""
        profiles = sorted(
            (profile for profile in Site.get_all_sites_class() if profile.SEARCH_CONFIG),
            key=lambda profile: profile.SEARCH_CONFIG["name"].casefold(),
        )
        self.sites = {profile.__name__: profile(WEB_BOT) for profile in profiles}
        self.ui.cbx_searcher_site.addItem("", "")
        for key, site in self.sites.items():
            self.ui.cbx_searcher_site.addItem(site.get_search_name(), key)
        table = self.ui.table_searcher_results
        table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        table.verticalHeader().setVisible(False)
        self.ui.lbl_searcher_status.setTextFormat(Qt.TextFormat.PlainText)
        self.ui.btn_searcher_search.clicked.connect(self.start_search)
        self.ui.txt_searcher_keyword.returnPressed.connect(self.start_search)
        self.ui.txt_searcher_keyword.textChanged.connect(self._update_actions)
        self.ui.btn_searcher_cancel.clicked.connect(self.cancel_search)
        self.ui.btn_searcher_download.clicked.connect(self.add_to_downloader)
        self.ui.cbx_searcher_site.currentIndexChanged.connect(self._show_results)
        table.itemSelectionChanged.connect(self._update_actions)
        table.itemDoubleClicked.connect(self.add_to_downloader)
        self.app.aboutToQuit.connect(self.shutdown)
        self.retranslateUi()

    def retranslateUi(self):
        self.ui.tabMainWidget.setTabText(self.ui.tabMainWidget.indexOf(self.ui.tab_searcher), TRSM("Searcher"))
        self.ui.lbl_searcher_keyword.setText(TRSM("Keyword"))
        self.ui.txt_searcher_keyword.setPlaceholderText(TRSM("Enter a comic title or keyword"))
        self.ui.lbl_searcher_site.setText(TRSM("Site"))
        self.ui.btn_searcher_search.setText(TRSM("Search"))
        self.ui.btn_searcher_cancel.setText(TRSM("Cancel"))
        self.ui.btn_searcher_download.setText(TRSM("Add to Downloader"))
        self.ui.table_searcher_results.setHorizontalHeaderLabels([TRSM("Title"), TRSM("Site")])
        self._update_site_counts()
        self._update_status()
        self._update_actions()

    def start_search(self):
        keyword = self.ui.txt_searcher_keyword.text().strip()
        if self.worker is not None or not keyword:
            return
        self.keyword = keyword
        self.results.clear()
        self.seen.clear()
        self.errors.clear()
        self.sites = {key: type(site)(WEB_BOT) for key, site in self.sites.items()}
        selected = self.ui.cbx_searcher_site.currentData()
        requests = [(site, 1) for key, site in self.sites.items() if not selected or key == selected]
        self._show_results()
        self._start_worker(requests)

    def _start_worker(self, requests):
        if not requests:
            return
        self.status = "searching"
        self.searching_site = ""
        self.worker = SearchWorker(self.keyword, requests, parent=self.main_controller)
        self.worker.results_ready.connect(self._receive_results)
        self.worker.site_started.connect(self._site_started)
        self.worker.search_error.connect(self._search_error)
        self.worker.finished.connect(self._worker_finished, Qt.ConnectionType.QueuedConnection)
        self.worker.finished.connect(self.worker.deleteLater)
        self._update_status()
        self._update_actions()
        self.worker.start()

    def _site_started(self, name):
        self.searching_site = name
        self._update_status()

    def _receive_results(self, site_key, batch):
        for result in batch["results"]:
            key = (site_key, result["url"])
            if key not in self.seen:
                self.seen.add(key)
                self.results.append(dict(result, site_key=site_key))
        self._show_results()

    def _search_error(self, name, message):
        self.errors.append(f"{name}: {message}")
        self._update_status()

    def _worker_finished(self):
        self.status = "canceled" if self.worker.isInterruptionRequested() else "complete"
        self.worker = None
        self._update_status()
        self._update_actions()

    def _selected_result(self):
        row = self.ui.table_searcher_results.currentRow()
        item = self.ui.table_searcher_results.item(row, 0) if row >= 0 else None
        return item.data(Qt.ItemDataRole.UserRole) if item is not None else None

    def _show_results(self):
        selected_result = self._selected_result()
        selected_site = self.ui.cbx_searcher_site.currentData()
        visible = [result for result in self.results if not selected_site or result["site_key"] == selected_site]
        table = self.ui.table_searcher_results
        table.blockSignals(True)
        table.setRowCount(len(visible))
        selected_row = 0
        for row, result in enumerate(visible):
            title = QTableWidgetItem(result["title"])
            title.setData(Qt.ItemDataRole.UserRole, result)
            title.setToolTip(result["url"])
            table.setItem(row, 0, title)
            table.setItem(row, 1, QTableWidgetItem(result["site"]))
            if selected_result and result["url"] == selected_result["url"]:
                selected_row = row
        if visible:
            table.selectRow(selected_row)
        table.blockSignals(False)
        self._update_site_counts()
        self._update_status()
        self._update_actions()

    def _update_site_counts(self):
        counts = {key: 0 for key in self.sites}
        for result in self.results:
            counts[result["site_key"]] += 1
        combo = self.ui.cbx_searcher_site
        blocked = combo.blockSignals(True)
        try:
            combo.setItemText(0, f"{TRSM('All supported sites')} ({len(self.results)})")
            for index in range(1, combo.count()):
                key = combo.itemData(index)
                combo.setItemText(index, f"{self.sites[key].get_search_name()} ({counts[key]})")
        finally:
            combo.blockSignals(blocked)

    def _update_actions(self):
        idle = self.worker is None
        self.ui.btn_searcher_search.setEnabled(idle and bool(self.ui.txt_searcher_keyword.text().strip()))
        self.ui.btn_searcher_cancel.setEnabled(not idle)
        self.ui.btn_searcher_download.setEnabled(self._selected_result() is not None)

    def _update_status(self):
        if self.status == "searching":
            text = TRSM("Searching %s...") % self.searching_site if self.searching_site else TRSM("Searching...")
        elif self.status == "canceled":
            text = TRSM("Search canceled.")
        elif self.status == "complete":
            text = TRSM("Search complete: %d result(s).") % self.ui.table_searcher_results.rowCount()
        elif self.status == "busy":
            text = TRSM("Downloader is busy. Wait for the current operation to finish.")
        else:
            text = TRSM("Enter a keyword to search supported sites.")
        if self.errors:
            text += "\n" + "\n".join(self.errors)
        self.ui.lbl_searcher_status.setText(text)

    def add_to_downloader(self):
        result = self._selected_result()
        if result is None:
            return
        downloader = self.main_controller.downloader_controller
        if downloader.parse_worker is not None or downloader.chapter_download_worker is not None:
            self.status = "busy"
            self._update_status()
            return
        self.ui.tabMainWidget.setCurrentWidget(self.ui.tab_downloader)
        downloader.load_url(result["url"])

    def cancel_search(self):
        if self.worker is not None:
            self.worker.stop()
            self.ui.btn_searcher_cancel.setEnabled(False)

    def shutdown(self):
        if self.worker is not None:
            self.worker.stop()
            self.worker.wait()
