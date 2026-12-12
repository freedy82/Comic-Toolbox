import math
import os
from pathlib import Path
from tempfile import NamedTemporaryFile

from PIL import Image
from PyQt6.QtCore import QThread, pyqtSignal

from models import util
from models.const import IMAGE_EXTS, MY_CONFIG, TRSM


class CropperWorker(QThread):
    trigger = pyqtSignal(str, int, int)

    def __init__(self, from_folder, methods, is_overwrite, is_remove_source, sub_folders, parent=None):
        super().__init__(parent)
        self.stop_flag = False
        self.was_canceled = False
        self.error_message = ""
        self.from_folder = from_folder
        self.is_overwrite = is_overwrite
        self.methods = methods
        self.current_action_count = 0
        self.total_action_count = 0
        self.folders_need_crop = []
        self.is_only_get_list = False
        self.is_remove_source = is_remove_source
        self.sub_folders = sub_folders
        self.crop_mode = 1
        self.process_list = []
        self.image_sizes = {}

    def run(self):
        try:
            self._crop_files()
        except Exception as error:
            self.error_message = TRSM("Crop failed: %s") % str(error)
        finally:
            self.was_canceled = self.stop_flag

    def _crop_files(self):
        self.process_list = []
        self.image_sizes = {}
        self.trigger.emit(TRSM("Start checking, please wait"), 0, 0)
        self.current_action_count = 0
        self.total_action_count = 0

        self.folders_need_crop = self.sub_folders

        if not self.is_only_get_list:
            message = TRSM("Starting two-page split") if self.crop_mode == 2 else TRSM("Starting crop cover")
            self.trigger.emit(message, 0, len(self.folders_need_crop))

        if len(self.folders_need_crop) > 0:
            self.total_action_count = len(self.folders_need_crop)
            for idx, folder_info in enumerate(self.folders_need_crop, start=1):
                if self.stop_flag:
                    break
                if self.crop_mode == 1:
                    self._start_crop_in_folder(folder_info)
                elif self.crop_mode == 2:
                    if self.is_only_get_list:
                        self._start_scan_2_page_in_folder(folder_info)
                    else:
                        self._start_auto_split_in_folder(folder_info)
                elif self.crop_mode == 3:
                    self._start_scan_un_crop_page_in_folder(folder_info)
                self.current_action_count += 1
                if not self.stop_flag and not self.is_only_get_list:
                    message = TRSM("Finish %s") % folder_info
                    self.trigger.emit(message, self.current_action_count, self.total_action_count)

    def set_is_only_get_list(self, is_only_get_list):
        self.is_only_get_list = is_only_get_list

    def get_is_only_get_list(self):
        return self.is_only_get_list

    def set_crop_mode(self, crop_mode):
        self.crop_mode = crop_mode

    def get_crop_mode(self):
        return self.crop_mode

    def get_process_list(self):
        return self.process_list

    def stop(self):
        self.stop_flag = True
        self.requestInterruption()

    def _start_scan_un_crop_page_in_folder(self, folder):
        full_folder, filtered_files = self._get_all_image(folder)
        un_cropped_image_files = [x for x in filtered_files if not x.startswith("resized_")]

        max_width = 0
        image_sizes = []
        for file in un_cropped_image_files:
            from_file_full = os.path.join(full_folder, file)
            from_file_full = Path(from_file_full).as_posix()
            img_width, img_height = self.image_sizes[from_file_full]
            image_sizes.append([img_width, img_height])
            max_width = max(max_width, img_width)

        if max_width > 0:
            if "force_width" in self.methods["rules"][0]:
                max_width = self.methods["rules"][0]["force_width"]
            ratio = self.methods["rules"][0]["fix_w_h_ratio"]
            page_height = int(max_width / ratio)
            total_height = 0
            for image_size in image_sizes:
                total_height += math.floor(max_width / image_size[0] * image_size[1])
            total_height = int(total_height)

            # create all images into board
            final_all_image = Image.new("RGB", (max_width, total_height))
            current_y = 0
            for idx, file in enumerate(un_cropped_image_files, start=1):
                from_file_full = os.path.join(full_folder, file)
                from_file_full = Path(from_file_full).as_posix()
                with Image.open(from_file_full) as tmp_img:
                    target_height = math.floor(max_width / tmp_img.size[0] * tmp_img.size[1])
                    if tmp_img.size[0] != max_width:
                        with tmp_img.resize((max_width, target_height)) as resized:
                            final_all_image.paste(resized, box=(0, current_y, max_width, current_y + target_height))
                    else:
                        final_all_image.paste(tmp_img, box=(0, current_y, max_width, current_y + target_height))
                message = TRSM("Loaded page %s (%d/%d)") % (from_file_full, idx, len(un_cropped_image_files))
                self.trigger.emit(message, self.current_action_count, self.total_action_count)
                current_y += target_height
            current_y = 0
            current_index = 1
            total_pages = math.ceil(total_height / page_height)
            while current_y < total_height:
                tmp_img = final_all_image.crop((0, current_y, max_width, current_y + page_height))
                tmp_file_name = (
                    "resized_" + str(current_index).zfill(int(MY_CONFIG.get("general", "image_padding"))) + ".jpg"
                )
                tmp_full_file_name = os.path.join(full_folder, tmp_file_name)
                tmp_full_file_name = Path(tmp_full_file_name).as_posix()
                if os.path.isfile(tmp_full_file_name) and not self.is_overwrite:
                    message = TRSM("File already exist %s") % tmp_full_file_name
                    self.trigger.emit(message, self.current_action_count, self.total_action_count)
                else:
                    tmp_img.save(tmp_full_file_name, quality=int(MY_CONFIG.get("general", "jpg_quality")))
                    message = TRSM("Generated page %s (%d/%d)") % (tmp_full_file_name, current_index, total_pages)
                    self.trigger.emit(message, self.current_action_count, self.total_action_count)
                current_y += page_height
                current_index += 1

            if self.is_remove_source:
                for file in un_cropped_image_files:
                    from_file_full = os.path.join(full_folder, file)
                    from_file_full = Path(from_file_full).as_posix()
                    os.remove(from_file_full)
        else:
            message = TRSM("Can not find file to re-page in %s") % full_folder
            self.trigger.emit(message, self.current_action_count, self.total_action_count)

    def _start_scan_2_page_in_folder(self, folder):
        #
        full_folder, filtered_files = self._get_all_image(folder)

        pages_ratio_require = float(MY_CONFIG.get("general", "check_is_2_page"))
        for file in filtered_files:
            tmp_ext = util.get_ext(file)
            tmp_name = file.replace("." + tmp_ext, "")
            if tmp_name.endswith((".1", ".2")):
                continue
            else:
                target1 = tmp_name + ".1." + tmp_ext
                target2 = tmp_name + ".2." + tmp_ext
                if (target1 in filtered_files or target2 in filtered_files) and not self.is_overwrite:
                    message = TRSM("%s already have split sub page!") % file
                    self.trigger.emit(message, self.current_action_count, self.total_action_count)
                else:
                    # check image ratio
                    from_file_full = os.path.join(self.from_folder, folder, file)
                    from_file_full = Path(from_file_full).as_posix()

                    img_width, img_height = self.image_sizes[from_file_full]
                    if img_width / img_height >= pages_ratio_require:
                        to_file_1_full = os.path.join(self.from_folder, folder, target1)
                        to_file_2_full = os.path.join(self.from_folder, folder, target2)
                        to_file_1_full = Path(to_file_1_full).as_posix()
                        to_file_2_full = Path(to_file_2_full).as_posix()

                        task = {"from": from_file_full, "to": [to_file_1_full, to_file_2_full]}
                        self.process_list.append(task)

    def _start_auto_split_in_folder(self, folder):
        full_folder, filtered_files = self._get_all_image(folder)
        for file in filtered_files:
            if self.stop_flag:
                return
            source = Path(full_folder) / file
            if source.stem.endswith((".1", ".2")):
                continue
            right_file = source.with_name(source.stem + ".1" + source.suffix)
            left_file = source.with_name(source.stem + ".2" + source.suffix)
            if not self.is_overwrite and (right_file.exists() or left_file.exists()):
                self.trigger.emit(
                    TRSM("%s already have split sub page!") % file, self.current_action_count, self.total_action_count
                )
                continue

            temporary_files = []
            try:
                with Image.open(source) as image:
                    width, height = image.size
                    if width <= height:
                        continue
                    self.trigger.emit(
                        TRSM("Splitting %s") % source.as_posix(), self.current_action_count, self.total_action_count
                    )
                    middle = width // 2
                    # Use a shared edge so odd widths lose no pixels. Japanese
                    # reading order puts the right-hand page in .1, left in .2.
                    boxes = ((middle, 0, width, height), (0, 0, middle, height))
                    save_options = {}
                    if source.suffix.lower() in (".jpg", ".jpeg"):
                        save_options["quality"] = int(MY_CONFIG.get("general", "jpg_quality"))
                    elif source.suffix.lower() == ".webp":
                        save_options["lossless"] = True
                    for box in boxes:
                        if self.stop_flag:
                            return
                        with NamedTemporaryFile(
                            dir=source.parent, prefix=".comic-toolbox-split-", suffix=source.suffix, delete=False
                        ) as temporary:
                            temporary_path = Path(temporary.name)
                        temporary_files.append(temporary_path)
                        with image.crop(box) as page:
                            page.save(temporary_path, **save_options)
                if self.stop_flag:
                    return
                # Finish writing both pages and close the source before publishing
                # or honoring Remove source, which is important on Windows.
                os.replace(temporary_files[0], right_file)
                os.replace(temporary_files[1], left_file)
                if self.is_remove_source:
                    source.unlink()
                self.trigger.emit(
                    TRSM("Split %s into %s and %s") % (source.as_posix(), right_file.name, left_file.name),
                    self.current_action_count,
                    self.total_action_count,
                )
            except Exception as error:
                self.trigger.emit(
                    TRSM("Could not split %s: %s") % (source.as_posix(), str(error)),
                    self.current_action_count,
                    self.total_action_count,
                )
            finally:
                for temporary_path in temporary_files:
                    try:
                        temporary_path.unlink(missing_ok=True)
                    except OSError:
                        pass

    def _start_crop_in_folder(self, folder):
        #
        full_folder, filtered_files = self._get_all_image(folder)

        # get the first file not start with "0"
        from_file = ""
        to_file = ""
        for file in filtered_files:
            tmp_ext = util.get_ext(file)
            tmp_name = file.replace("." + tmp_ext, "")
            if tmp_name != "0".zfill(len(tmp_name)):
                from_file = file
                to_file = "0".zfill(len(tmp_name)) + "." + tmp_ext
                break

        if from_file != "" and to_file != "":
            full_from_file = os.path.join(self.from_folder, folder, from_file)
            full_to_file = os.path.join(self.from_folder, folder, to_file)
            full_from_file = Path(full_from_file).as_posix()
            full_to_file = Path(full_to_file).as_posix()
            if to_file not in filtered_files or self.is_overwrite:
                # take crop
                is_cropped = self._start_crop_image(full_from_file, full_to_file)
                if is_cropped:
                    message = TRSM("Finish crop to %s") % full_to_file
                    self.trigger.emit(message, self.current_action_count, self.total_action_count)
                else:
                    if not self.is_only_get_list:
                        message = TRSM("Not match rule to crop %s") % full_from_file
                        self.trigger.emit(message, self.current_action_count, self.total_action_count)
            elif to_file in filtered_files:
                message = TRSM("Cover file already exist %s") % full_to_file
                self.trigger.emit(message, self.current_action_count, self.total_action_count)
        else:
            message = TRSM("Can not find file to crop in %s") % full_folder
            self.trigger.emit(message, self.current_action_count, self.total_action_count)

    def _get_all_image(self, folder):
        full_folder = os.path.join(self.from_folder, folder)
        full_folder = Path(full_folder).as_posix()

        files = sorted(os.listdir(full_folder))
        filtered_files = []
        for file in files:
            if self.stop_flag:
                break
            full_file = Path(full_folder, file)
            if not full_file.is_file() or util.get_ext(file) not in IMAGE_EXTS:
                continue
            size = util.get_readable_image_size(full_file)
            if size is None:
                self.trigger.emit(
                    TRSM("Skipped invalid image: %s") % full_file.as_posix(),
                    self.current_action_count,
                    self.total_action_count,
                )
                continue
            self.image_sizes[full_file.as_posix()] = size
            filtered_files.append(file)
        return full_folder, filtered_files

    def _start_crop_image(self, from_file, to_file):
        if self.is_only_get_list:
            self.process_list.append({"from": from_file, "to": [to_file]})
            return False
        cropped = False
        with Image.open(from_file) as img:
            width, height = img.size
            ratio = width / height
            for rule in self.methods["rules"]:
                if rule["wh_ratio_from"] <= ratio <= rule["wh_ratio_to"]:
                    ext = util.get_ext(to_file)
                    with img.crop(
                        (
                            int(rule["crop_x1"] * width),
                            int(rule["crop_y1"] * height),
                            int(rule["crop_x2"] * width),
                            int(rule["crop_y2"] * height),
                        )
                    ) as page:
                        if ext in ("jpg", "jpeg"):
                            page.save(to_file, quality=int(MY_CONFIG.get("general", "jpg_quality")))
                        else:
                            page.save(to_file)
                    cropped = True
                    break
        if cropped and self.is_remove_source:
            os.remove(from_file)
        return cropped
