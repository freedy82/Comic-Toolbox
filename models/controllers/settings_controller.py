import json
import re

from PyQt6 import QtCore
from PyQt6.QtGui import QColor
from PyQt6.QtWidgets import QColorDialog, QFileDialog, QListWidgetItem

from models import util
from models.const import MY_CONFIG, TRSM, WEB_BOT, set_download_workers
from models.controllers.colorize_settings import ColorizeSettings
from models.controllers.realesrgan_settings import RealESRGANSettings
from uis.main_window import Ui_MainWindow


class SettingsController(object):
    def __init__(self, app=None, ui: Ui_MainWindow = None, main_controller=None):
        self.app = app
        self.ui = ui
        self.main_controller = main_controller
        self.esrgan_settings = RealESRGANSettings(app, self.ui.tab_settings_inner)
        self.colorize_settings = ColorizeSettings(app, self.ui.tab_settings_inner)
        self.setup_control()

    def setup_control(self):
        self.ui.cbx_settings_reader_auto_play_pgb.addItems([TRSM("No"), TRSM("Yes")])
        self.ui.cbx_settings_proxy_mode.addItems(
            [TRSM("Disable proxy"), TRSM("Use proxy and not proxy same time"), TRSM("Only use proxy")]
        )
        self.ui.cbx_settings_proxy_type.addItems([TRSM("https"), TRSM("http")])
        self.ui.cbx_settings_cugan_denoise.addItems(
            [TRSM("No effect"), TRSM("Level 0"), TRSM("Level 1"), TRSM("Level 2"), TRSM("Level 3")]
        )
        self.ui.cbx_settings_cugan_resize.addItems([TRSM("No"), TRSM("Yes")])
        self.ui.cbx_settings_when_close_window.addItems([TRSM("Minimize to system tray"), TRSM("Close window")])

        # UI Display
        self.retranslateUi()
        self.load_config()

        # action
        self.ui.btn_settings_save.clicked.connect(self.btn_settings_save_clicked)
        self.ui.btn_settings_reset.clicked.connect(self.btn_settings_reset_clicked)
        self.ui.btn_settings_general_folder.clicked.connect(self.btn_settings_general_folder_clicked)
        self.ui.btn_settings_rar_executable.clicked.connect(self.btn_settings_rar_executable_clicked)
        self.ui.btn_settings_proxy_add.clicked.connect(self.btn_settings_proxy_add_clicked)
        self.ui.btn_settings_proxy_delete.clicked.connect(self.btn_settings_proxy_delete_clicked)
        self.ui.btn_settings_cugan_browser.clicked.connect(self.btn_settings_cugan_browser_clicked)
        self.ui.btn_settings_reader_background.clicked.connect(self.btn_settings_reader_background_clicked)
        self.ui.txt_settings_reader_background.textChanged.connect(self.txt_settings_reader_background_text_changed)
        self.ui.btn_settings_reader_auto_play_pgb_color.clicked.connect(
            self.btn_settings_reader_auto_play_pgb_color_clicked
        )
        self.ui.txt_settings_reader_auto_play_pgb_color.textChanged.connect(
            self.txt_settings_reader_auto_play_pgb_color_text_changed
        )

    def retranslateUi(self):
        self.ui.lbl_settings_rar_executable.setText(TRSM("RAR executable"))
        self.ui.btn_settings_rar_executable.setText(TRSM("Browse"))
        self.ui.txt_settings_rar_executable.setToolTip(
            TRSM("Used to create CBR archives. Select Rar.exe installed with WinRAR.")
        )
        self.ui.lbl_settings_ascii_comic_names.setText(TRSM("ASCII comic folder names"))
        self.ui.chk_settings_ascii_comic_names.setText(TRSM("Enable"))
        self.ui.chk_settings_ascii_comic_names.setToolTip(
            TRSM(
                "Chinese names use Pinyin; other non-ASCII characters use code labels. Applies to new download folders only. The download path must also use ASCII for AI tools."
            )
        )
        self.ui.lbl_settings_reader_auto_play_pgb_color.setText(TRSM("Auto-play progress bar color"))
        self.ui.btn_settings_reader_auto_play_pgb_color.setText(TRSM("Pick a color"))
        self.ui.cbx_settings_reader_auto_play_pgb.setItemText(0, TRSM("No"))
        self.ui.cbx_settings_reader_auto_play_pgb.setItemText(1, TRSM("Yes"))

        self.ui.cbx_settings_proxy_mode.setItemText(0, TRSM("Disable proxy"))
        self.ui.cbx_settings_proxy_mode.setItemText(1, TRSM("Use proxy and not proxy same time"))
        self.ui.cbx_settings_proxy_mode.setItemText(2, TRSM("Only use proxy"))

        self.ui.cbx_settings_cugan_denoise.setItemText(0, TRSM("No effect"))
        self.ui.cbx_settings_cugan_denoise.setItemText(1, TRSM("Level 0"))
        self.ui.cbx_settings_cugan_denoise.setItemText(2, TRSM("Level 1"))
        self.ui.cbx_settings_cugan_denoise.setItemText(3, TRSM("Level 2"))
        self.ui.cbx_settings_cugan_denoise.setItemText(4, TRSM("Level 3"))

        self.ui.cbx_settings_cugan_resize.setItemText(0, TRSM("No"))
        self.ui.cbx_settings_cugan_resize.setItemText(1, TRSM("Yes"))

        self.ui.cbx_settings_when_close_window.setItemText(0, TRSM("Minimize to system tray"))
        self.ui.cbx_settings_when_close_window.setItemText(1, TRSM("Close window"))
        self.esrgan_settings.retranslateUi()
        self.colorize_settings.retranslateUi()

    # action
    def btn_settings_general_folder_clicked(self):
        old_folder_path = self.ui.txt_settings_general_folder.text()
        if old_folder_path == "":
            old_folder_path = "./"
        folder_path = QFileDialog.getExistingDirectory(self.main_controller, TRSM("Open folder"), old_folder_path)
        if folder_path != "":
            self.ui.txt_settings_general_folder.setText(folder_path)

    def btn_settings_rar_executable_clicked(self):
        executable, _ = QFileDialog.getOpenFileName(
            self.main_controller,
            TRSM("Select Rar.exe"),
            self.ui.txt_settings_rar_executable.text(),
            TRSM("RAR executable") + " (rar.exe);;" + TRSM("All files") + " (*)",
        )
        if executable:
            self.ui.txt_settings_rar_executable.setText(executable)

    def btn_settings_reader_background_clicked(self):
        old_color = QColor(self.ui.txt_settings_reader_background.text())
        color = QColorDialog.getColor(old_color, self.main_controller, TRSM("Pick a color"))
        if color.isValid():
            color_name = color.name()
            self.ui.txt_settings_reader_background.setText(color_name)
            self.ui.lbl_settings_reader_background_preview.setStyleSheet("background-color: " + color_name + ";")

    def btn_settings_reader_auto_play_pgb_color_clicked(self):
        old_color = QColor(self.ui.txt_settings_reader_auto_play_pgb_color.text())
        color = QColorDialog.getColor(old_color, self.main_controller, TRSM("Pick a color"))
        if color.isValid():
            self.ui.txt_settings_reader_auto_play_pgb_color.setText(color.name())

    def btn_settings_cugan_browser_clicked(self):
        old_file_path = self.ui.txt_settings_cugan_location.text()
        if old_file_path == "":
            old_file_path = "./"
        file_path = QFileDialog.getOpenFileName(self.main_controller, TRSM("EXE location"), old_file_path)
        if len(file_path) >= 2 and file_path[0] != "":
            self.ui.txt_settings_cugan_location.setText(file_path[0])

    def btn_settings_proxy_add_clicked(self):
        if self.ui.txt_settings_proxy_ip.text() != "":
            proxy = self.ui.cbx_settings_proxy_type.currentText() + "://" + self.ui.txt_settings_proxy_ip.text()
            if not self.check_proxy_format(proxy):
                util.msg_box(TRSM("Please enter a proxy with ip:port format"), self.main_controller)
            elif self.check_proxy_exist_in_list(proxy):
                util.msg_box(TRSM("Proxy already exist in list"), self.main_controller)
            else:
                self.try_add_proxy(proxy)
                self.ui.txt_settings_proxy_ip.setText("")
        else:
            util.msg_box(TRSM("Please enter a proxy with ip:port format"), self.main_controller)

    def btn_settings_proxy_delete_clicked(self):
        if len(self.ui.list_settings_proxy.selectedItems()) > 0:
            if util.confirm_box(TRSM("Confirm delete these proxy?"), self.main_controller):
                for item in self.ui.list_settings_proxy.selectedItems():
                    self.ui.list_settings_proxy.takeItem(self.ui.list_settings_proxy.row(item))
        else:
            util.msg_box(TRSM("Please select at least one proxy"), self.main_controller)

    def btn_settings_save_clicked(self):
        try:
            self.save_config()
        except Exception as error:
            # An exception escaping a Qt slot can terminate the application.
            util.msg_box(TRSM("Could not save settings: %s") % str(error), self.main_controller)

    def btn_settings_reset_clicked(self):
        self.ui.spin_settings_max_retry.setValue(5)
        self.ui.spin_settings_timeout.setValue(30)

        self.ui.spin_settings_book_padding.setValue(2)
        self.ui.spin_settings_chapter_padding.setValue(3)
        self.ui.spin_settings_image_padding.setValue(3)
        self.ui.spin_settings_jpg_quality.setValue(90)
        self.ui.spin_settings_check_is_2_page.setValue(1.0)
        self.ui.chk_settings_ascii_comic_names.setChecked(False)
        self.ui.txt_settings_reader_background.setText("#000000")
        self.ui.txt_settings_reader_auto_play_pgb_color.setText("#888888")
        self.ui.spin_settings_reader_auto_play_interval.setValue(5.0)
        self.ui.cbx_settings_reader_auto_play_pgb.setCurrentIndex(1)
        self.ui.spin_settings_reader_page_gap.setValue(0)

        self.ui.spin_settings_page_sleep.setValue(10)
        self.ui.spin_settings_image_sleep.setValue(1)
        self.ui.spin_settings_download_worker.setValue(2)
        self.ui.cbx_settings_proxy_mode.setCurrentIndex(0)

        self.ui.spin_settings_cugan_scale.setValue(2)
        self.ui.cbx_settings_cugan_denoise.setCurrentIndex(4)
        self.ui.cbx_settings_cugan_resize.setCurrentIndex(0)
        self.esrgan_settings.reset_defaults()
        self.colorize_settings.reset_defaults()
        self.ui.txt_settings_rar_executable.clear()

        self.ui.cbx_settings_when_close_window.setCurrentIndex(0)

    def txt_settings_reader_background_text_changed(self):
        color_str = self.ui.txt_settings_reader_background.text()
        q_color = QColor(color_str)
        if q_color.isValid():
            self.ui.lbl_settings_reader_background_preview.setStyleSheet("background-color: " + color_str)

    def txt_settings_reader_auto_play_pgb_color_text_changed(self):
        color = QColor(self.ui.txt_settings_reader_auto_play_pgb_color.text())
        if color.isValid():
            self.ui.lbl_settings_reader_auto_play_pgb_color_preview.setStyleSheet(
                "background-color: " + color.name() + ";"
            )

    # internal
    def load_config(self):
        # general
        download_folder = MY_CONFIG.get("general", "download_folder")
        self.ui.txt_settings_general_folder.setText(download_folder)
        self.ui.txt_settings_rar_executable.setText(MY_CONFIG.get("general", "rar_executable"))
        self.ui.chk_settings_ascii_comic_names.setChecked(MY_CONFIG.getboolean("general", "ascii_comic_names"))
        max_retry = MY_CONFIG.get("general", "max_retry")
        self.ui.spin_settings_max_retry.setValue(int(max_retry))
        timeout = MY_CONFIG.get("general", "timeout")
        self.ui.spin_settings_timeout.setValue(float(timeout))

        self.ui.cbx_settings_user_agent.addItems(
            [
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:98.0) Gecko/20100101 Firefox/98.0",
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/100.0.4896.60 Safari/537.36",
            ]
        )

        agent = MY_CONFIG.get("general", "agent")
        self.ui.cbx_settings_user_agent.setCurrentText(agent)

        book_padding = MY_CONFIG.get("general", "book_padding")
        self.ui.spin_settings_book_padding.setValue(int(book_padding))
        chapter_padding = MY_CONFIG.get("general", "chapter_padding")
        self.ui.spin_settings_chapter_padding.setValue(int(chapter_padding))
        image_padding = MY_CONFIG.get("general", "image_padding")
        self.ui.spin_settings_image_padding.setValue(int(image_padding))
        jpg_quality = MY_CONFIG.get("general", "jpg_quality")
        self.ui.spin_settings_jpg_quality.setValue(int(jpg_quality))
        check_is_2_page = MY_CONFIG.get("general", "check_is_2_page")
        self.ui.spin_settings_check_is_2_page.setValue(float(check_is_2_page))

        reader_background = MY_CONFIG.get("reader", "background")
        self.ui.txt_settings_reader_background.setText(reader_background)
        self.ui.lbl_settings_reader_background_preview.setStyleSheet("background-color:" + reader_background + ";")
        self.ui.txt_settings_reader_auto_play_pgb_color.setText(MY_CONFIG.get("reader", "auto_play_pgb_color"))
        self.txt_settings_reader_auto_play_pgb_color_text_changed()
        reader_auto_play_interval = MY_CONFIG.get("reader", "auto_play_interval")
        self.ui.spin_settings_reader_auto_play_interval.setValue(float(reader_auto_play_interval))
        reader_auto_play_pgb = MY_CONFIG.get("reader", "auto_play_pgb")
        self.ui.cbx_settings_reader_auto_play_pgb.setCurrentIndex(int(reader_auto_play_pgb))
        reader_page_gap = MY_CONFIG.get("reader", "page_gap")
        self.ui.spin_settings_reader_page_gap.setValue(int(reader_page_gap))

        # anti ban
        page_sleep = MY_CONFIG.get("anti-ban", "page_sleep")
        self.ui.spin_settings_page_sleep.setValue(float(page_sleep))
        image_sleep = MY_CONFIG.get("anti-ban", "image_sleep")
        self.ui.spin_settings_image_sleep.setValue(float(image_sleep))
        download_worker = MY_CONFIG.get("anti-ban", "download_worker")
        self.ui.spin_settings_download_worker.setValue(int(download_worker))
        proxy_mode = MY_CONFIG.get("anti-ban", "proxy_mode")
        self.ui.cbx_settings_proxy_mode.setCurrentIndex(int(proxy_mode))
        proxy_list = MY_CONFIG.get("anti-ban", "proxy_list")
        if proxy_list != "":
            proxy_list = json.loads(proxy_list)
            for proxy in proxy_list:
                item = QListWidgetItem()
                item.setText(proxy["url"])
                item.setFlags(item.flags() | QtCore.Qt.ItemFlag.ItemIsUserCheckable)
                if proxy["enable"]:
                    item.setCheckState(QtCore.Qt.CheckState.Checked)
                else:
                    item.setCheckState(QtCore.Qt.CheckState.Unchecked)
                self.ui.list_settings_proxy.addItem(item)

        # real-cugan
        exe_location = MY_CONFIG.get("real-cugan", "exe_location")
        self.ui.txt_settings_cugan_location.setText(exe_location)

        scale = int(MY_CONFIG.get("real-cugan", "scale"))
        self.ui.spin_settings_cugan_scale.setValue(scale)

        denoise_level = int(MY_CONFIG.get("real-cugan", "denoise_level"))
        self.ui.cbx_settings_cugan_denoise.setCurrentIndex(denoise_level + 1)

        resize = int(MY_CONFIG.get("real-cugan", "resize"))
        self.ui.cbx_settings_cugan_resize.setCurrentIndex(resize)
        self.esrgan_settings.load_config()
        self.colorize_settings.load_config()

        # misc
        display_message = MY_CONFIG.get("misc", "display_message")
        if display_message == "False":
            self.ui.radio_settings_message_no.setChecked(True)
        else:
            self.ui.radio_settings_message_yes.setChecked(True)
        play_sound = MY_CONFIG.get("misc", "play_sound")
        if play_sound == "False":
            self.ui.radio_settings_sound_no.setChecked(True)
        else:
            self.ui.radio_settings_sound_yes.setChecked(True)
        when_close_window = MY_CONFIG.get("misc", "when_close_window")
        self.ui.cbx_settings_when_close_window.setCurrentIndex(int(when_close_window))

    def save_config(self):
        progress_color = QColor(self.ui.txt_settings_reader_auto_play_pgb_color.text())
        if not progress_color.isValid():
            util.msg_box(TRSM("Please enter a valid color."), self.main_controller)
            self.ui.txt_settings_reader_auto_play_pgb_color.setFocus()
            return
        # general
        MY_CONFIG.set("general", "download_folder", self.ui.txt_settings_general_folder.text())
        MY_CONFIG.set("general", "rar_executable", self.ui.txt_settings_rar_executable.text().strip())
        MY_CONFIG.set("general", "ascii_comic_names", str(self.ui.chk_settings_ascii_comic_names.isChecked()))
        MY_CONFIG.set("general", "max_retry", str(self.ui.spin_settings_max_retry.value()))
        MY_CONFIG.set("general", "timeout", str(self.ui.spin_settings_timeout.value()))
        MY_CONFIG.set("general", "agent", self.ui.cbx_settings_user_agent.currentText())
        MY_CONFIG.set("general", "book_padding", str(self.ui.spin_settings_book_padding.value()))
        MY_CONFIG.set("general", "chapter_padding", str(self.ui.spin_settings_chapter_padding.value()))
        MY_CONFIG.set("general", "image_padding", str(self.ui.spin_settings_image_padding.value()))
        MY_CONFIG.set("general", "jpg_quality", str(self.ui.spin_settings_jpg_quality.value()))
        MY_CONFIG.set("general", "check_is_2_page", str(self.ui.spin_settings_check_is_2_page.value()))
        MY_CONFIG.set("reader", "background", self.ui.txt_settings_reader_background.text())
        MY_CONFIG.set("reader", "auto_play_pgb_color", progress_color.name())
        MY_CONFIG.set("reader", "auto_play_interval", str(self.ui.spin_settings_reader_auto_play_interval.value()))
        MY_CONFIG.set("reader", "auto_play_pgb", str(self.ui.cbx_settings_reader_auto_play_pgb.currentIndex()))
        MY_CONFIG.set("reader", "page_gap", str(self.ui.spin_settings_reader_page_gap.value()))

        # anti ban
        MY_CONFIG.set("anti-ban", "page_sleep", str(self.ui.spin_settings_page_sleep.value()))
        MY_CONFIG.set("anti-ban", "image_sleep", str(self.ui.spin_settings_image_sleep.value()))
        MY_CONFIG.set("anti-ban", "download_worker", str(self.ui.spin_settings_download_worker.value()))
        MY_CONFIG.set("anti-ban", "proxy_mode", str(self.ui.cbx_settings_proxy_mode.currentIndex()))
        MY_CONFIG.set("anti-ban", "proxy_list", json.dumps(self.proxy_list_to_json()))

        # real-cugan
        MY_CONFIG.set("real-cugan", "exe_location", self.ui.txt_settings_cugan_location.text())
        MY_CONFIG.set("real-cugan", "scale", str(self.ui.spin_settings_cugan_scale.value()))
        MY_CONFIG.set("real-cugan", "denoise_level", str(self.ui.cbx_settings_cugan_denoise.currentIndex() - 1))
        MY_CONFIG.set("real-cugan", "resize", str(self.ui.cbx_settings_cugan_resize.currentIndex()))
        self.esrgan_settings.save_config()
        self.colorize_settings.save_config()

        # misc
        MY_CONFIG.set("misc", "display_message", str(self.ui.radio_settings_message_yes.isChecked()))
        MY_CONFIG.set("misc", "play_sound", str(self.ui.radio_settings_sound_yes.isChecked()))
        MY_CONFIG.set("misc", "when_close_window", str(self.ui.cbx_settings_when_close_window.currentIndex()))

        MY_CONFIG.save()
        self.main_controller.reader_controller.update_auto_play_progress_color()

        WEB_BOT.set_agent(MY_CONFIG.get("general", "agent"))
        WEB_BOT.set_time_out(float(MY_CONFIG.get("general", "timeout")))
        WEB_BOT.set_max_retry(int(MY_CONFIG.get("general", "max_retry")))
        WEB_BOT.set_proxy_mode(int(MY_CONFIG.get("anti-ban", "proxy_mode")))
        WEB_BOT.set_proxy_list(MY_CONFIG.get("anti-ban", "proxy_list"))

        set_download_workers(MY_CONFIG.getint("anti-ban", "download_worker"))

    def try_add_proxy(self, proxy):
        if self.check_proxy_exist_in_list(proxy):
            return False
        item = QListWidgetItem()
        item.setText(proxy)
        item.setFlags(item.flags() | QtCore.Qt.ItemFlag.ItemIsUserCheckable)
        item.setCheckState(QtCore.Qt.CheckState.Checked)
        self.ui.list_settings_proxy.addItem(item)
        return True

    def check_proxy_format(self, proxy):
        pattern_proxy = re.compile(r"http([s]?)://(.*?):([0-9]*)")
        proxy_info = re.findall(pattern_proxy, proxy)
        if len(proxy_info) == 1 and len(proxy_info[0]) == 3:
            return True
        return False

    def check_proxy_exist_in_list(self, proxy):
        for i in range(self.ui.list_settings_proxy.count()):
            item = self.ui.list_settings_proxy.item(i)
            if item.text() == proxy:
                return True
        return False

    def proxy_list_to_json(self):
        result = []
        for i in range(self.ui.list_settings_proxy.count()):
            item = self.ui.list_settings_proxy.item(i)
            result.append(
                {
                    "enable": item.checkState() == QtCore.Qt.CheckState.Checked,
                    "url": item.text(),
                }
            )
        return result
