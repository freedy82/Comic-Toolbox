import io
import os
import shutil
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from docx import Document
from docx.image.exceptions import InvalidImageStreamError, UnexpectedEndOfFileError, UnrecognizedImageError
from docx.image.image import Image as DocxImage
from ebooklib import epub
from PIL import Image
from PyQt6.QtCore import QThread, pyqtSignal

from models import util
from models.const import IMAGE_EXTS, TRSM


class ArchiverWorker(QThread):
    trigger = pyqtSignal(str, int, int)
    MIMES = {"jpg": "image/jpeg", "jpeg": "image/jpeg", "png": "image/png", "gif": "image/gif", "webp": "image/webp"}

    def __init__(
        self, folders, from_folder, to_format, is_overwrite, num_pre_archive, title, parent=None, rar_executable=""
    ):
        super().__init__(parent)
        self.stop_flag = False
        self.was_canceled = False
        self.error_message = ""
        self.folders = folders
        self.from_folder = from_folder
        self.to_format = to_format
        self.is_overwrite = is_overwrite
        self.num_pre_archive = num_pre_archive
        self.folders_need_archive = []
        self.current_action_count = 0
        self.total_action_count = 0
        self.title = title
        self.rar_executable = rar_executable
        self.archive_file_lists = {}
        self.archive_image_sizes = {}

    def run(self):
        try:
            self._archive_files()
        except Exception as error:
            self.error_message = TRSM("Archive failed: %s") % str(error)
        finally:
            self.was_canceled = self.stop_flag

    def _archive_files(self):
        self.trigger.emit(TRSM("Start checking, please wait"), 0, 0)
        self.current_action_count = 0
        self.total_action_count = 0
        self.folders_need_archive = self._pre_check_folder(self.folders)
        if len(self.folders_need_archive) > 0:
            self.trigger.emit(TRSM("Starting archive"), 0, len(self.folders_need_archive))
            self.total_action_count = len(self.folders_need_archive)

            for idx, folders_info in enumerate(self.folders_need_archive, start=1):
                if self.stop_flag:
                    break
                archived = self._start_archive(folders_info)
                self.current_action_count += 1
                if not self.stop_flag and archived is not False:
                    message = TRSM("Finish %s") % folders_info["to_file"]
                    self.trigger.emit(message, self.current_action_count, self.total_action_count)

    def stop(self):
        self.stop_flag = True
        self.requestInterruption()

    # internal
    def _pre_check_folder(self, folders):
        results = []
        final_folder_sets = [
            folders[i : i + self.num_pre_archive] for i in range(0, len(folders), self.num_pre_archive)
        ]
        for final_folders in final_folder_sets:
            if len(final_folders) > 1:
                folder1_parts = final_folders[0].split("-", 1)
                folder2_parts = final_folders[-1].split("-", 1)
                if folder1_parts[0] == folder2_parts[0]:
                    target_name = final_folders[0] + "-" + folder2_parts[1]
                else:
                    target_name = final_folders[0] + "-" + final_folders[-1]
                target_name += "." + self.to_format
            else:
                target_name = final_folders[0] + "." + self.to_format

            if self.title:
                target_name = self.title + "-" + target_name

            full_target_file = os.path.join(self.from_folder, target_name)
            full_target_file = Path(full_target_file).as_posix()

            if self.is_overwrite or not os.path.exists(full_target_file):
                results.append({"folders": final_folders, "to_file": target_name})
            else:
                message = TRSM("File exist of %s") % full_target_file
                self.trigger.emit(message, self.current_action_count, self.total_action_count)

        return results

    def _start_archive(self, folder_info):
        # Filter once before opening an output, including formats which would
        # otherwise copy corrupt image bytes without ever decoding them.
        self.archive_file_lists = {}
        self.archive_image_sizes = {}
        for folder in folder_info["folders"]:
            self._get_archive_files(folder)
            if self.stop_flag:
                return False
        if not self.archive_image_sizes and (
            self.to_format != "zip" or not any(self.archive_file_lists.values())
        ):
            self.trigger.emit(
                TRSM("Not images found to create %s") % folder_info["to_file"],
                self.current_action_count,
                self.total_action_count,
            )
            return False
        if self.to_format in ("cbz", "zip"):
            self._make_zip_from_multi_folder(folder_info["folders"], folder_info["to_file"])
        elif self.to_format == "cbr":
            self._make_cbr_from_multi_folder(folder_info["folders"], folder_info["to_file"])
        elif self.to_format == "epub":
            self._make_epub_from_multi_folder(folder_info["folders"], folder_info["to_file"])
        elif self.to_format == "pdf":
            self._make_pdf_from_multi_folder(folder_info["folders"], folder_info["to_file"])
        elif self.to_format == "docx":
            self._make_docx_from_multi_folder(folder_info["folders"], folder_info["to_file"])

    def _get_archive_files(self, folder):
        if folder in self.archive_file_lists:
            return self.archive_file_lists[folder]
        source = Path(self.from_folder, folder)
        files = []
        for name in sorted(os.listdir(source)):
            if self.stop_flag:
                break
            image = source / name
            if util.get_ext(name) in IMAGE_EXTS:
                size = util.get_readable_image_size(image)
                if size is None:
                    self.trigger.emit(
                        TRSM("Skipped invalid image: %s") % image.as_posix(),
                        self.current_action_count,
                        self.total_action_count,
                    )
                    continue
                self.archive_image_sizes[image.as_posix()] = size
            files.append(name)
        self.archive_file_lists[folder] = files
        return files

    def _make_cbr_from_multi_folder(self, folders, cbr_file):
        if not self.rar_executable or not Path(self.rar_executable).is_file():
            raise ValueError(TRSM("Select Rar.exe in Settings > General and save the settings before creating CBR archives."))
        executable = Path(self.rar_executable).resolve()
        if executable.name.lower() not in ("rar.exe", "rar"):
            raise ValueError(TRSM("Please select the Rar.exe command-line tool supplied with WinRAR."))
        base = Path(self.from_folder).resolve()
        target = (base / cbr_file).resolve()
        if target.parent != base:
            raise ValueError(TRSM("The archive file name must not contain a folder path."))

        with TemporaryDirectory(prefix=".comictoolbox-cbr-", dir=base) as temporary:
            working = Path(temporary).resolve()
            working.relative_to(base)
            pages = working / "pages"
            pages.mkdir()
            names = []
            for folder in folders:
                if self.stop_flag:
                    return
                source_folder = base / folder
                images = [
                    source_folder / name
                    for name in self._get_archive_files(folder)
                    if (source_folder / name).is_file() and util.get_ext(name) in IMAGE_EXTS
                ]
                images.sort(key=lambda image: (not image.name.lower().startswith("cover."), image.name))
                for image in images:
                    if self.stop_flag:
                        return
                    # Match the flat folder-filename layout used by CBZ archives.
                    name = f"{folder}-{image.name}"
                    staged = pages / name
                    try:
                        os.link(image, staged)
                    except OSError:
                        shutil.copy2(image, staged)
                    names.append(name)
                    self.trigger.emit(TRSM("Adding %s") % image.as_posix(), self.current_action_count, self.total_action_count)
            if not names:
                raise ValueError(TRSM("No supported images were found for %s") % cbr_file)
            if self.stop_flag:
                return

            listing = working / "images.lst"
            listing.write_text("".join(f'"{name}"\n' for name in names), encoding="utf-8")
            archive = working / "comic.rar"
            command = [
                str(executable),
                "a",
                "-cfg-",
                "-idq",
                "-m0",
                "-s-",
                "-ep",
                "-y",
                "-scflr" if os.name == "nt" else "-scfl",
                str(archive),
                "@" + str(listing),
            ]
            self.trigger.emit(TRSM("Creating %s") % target.as_posix(), self.current_action_count, self.total_action_count)
            with (working / "rar.log").open("w+b") as log:
                process = subprocess.Popen(
                    command,
                    cwd=pages,
                    stdin=subprocess.DEVNULL,
                    stdout=log,
                    stderr=subprocess.STDOUT,
                    creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
                )
                try:
                    while process.poll() is None:
                        if self.stop_flag:
                            process.terminate()
                            try:
                                process.wait(timeout=5)
                            except subprocess.TimeoutExpired:
                                process.kill()
                                process.wait()
                            return
                        self.msleep(100)
                    if self.stop_flag:
                        return
                    if process.returncode != 0:
                        log.seek(0, os.SEEK_END)
                        log.seek(max(0, log.tell() - 4096))
                        details = log.read().decode("utf-8", "replace").strip()
                        raise RuntimeError(TRSM("RAR failed with exit code %d: %s") % (process.returncode, details))
                finally:
                    if process.poll() is None:
                        process.kill()
                        process.wait()
            with archive.open("rb") as stream:
                if not stream.read(8).startswith((b"Rar!\x1a\x07\x00", b"Rar!\x1a\x07\x01\x00")):
                    raise ValueError(TRSM("RAR did not produce a valid RAR archive."))
            if self.stop_flag:
                return
            # Only completed RAR output replaces the destination. An existing
            # CBR remains intact when the operation fails or is cancelled.
            os.replace(archive, target)

    def _make_zip_from_multi_folder(self, folders, zip_file):
        full_zip_file = os.path.join(self.from_folder, zip_file)
        with ZipFile(full_zip_file, "w") as myzip:
            for folder in folders:
                if self.stop_flag:
                    break
                full_folder = os.path.join(self.from_folder, folder)
                files = self._get_archive_files(folder)
                name_prefix = "cover."

                with_cover = [x for x in files if x.startswith(name_prefix)]
                without_cover = [x for x in files if x not in with_cover]

                for file_list in (with_cover, without_cover):
                    if self.stop_flag:
                        break
                    for filename in file_list:
                        if self.stop_flag:
                            break
                        if self.to_format == "cbz":
                            if util.get_ext(filename) not in IMAGE_EXTS:
                                continue

                        full_file = os.path.join(full_folder, filename)
                        full_file = Path(full_file).as_posix()

                        if self.to_format == "cbz":
                            file_name_in_zip = folder + "-" + filename
                        else:
                            file_name_in_zip = folder + "/" + filename

                        message = TRSM("Adding %s") % full_file
                        self.trigger.emit(message, self.current_action_count, self.total_action_count)
                        myzip.write(str(full_file), arcname=file_name_in_zip)

    def _make_pdf_from_multi_folder(self, folders, pdf_file):
        full_pdf_file = os.path.join(self.from_folder, pdf_file)
        full_pdf_file = Path(full_pdf_file).as_posix()

        images_datas = []
        for folder in folders:
            if self.stop_flag:
                break
            full_folder = os.path.join(self.from_folder, folder)
            files = self._get_archive_files(folder)
            name_prefix = "cover."

            with_cover = [x for x in files if x.startswith(name_prefix)]
            without_cover = [x for x in files if x not in with_cover]

            for file_list in (with_cover, without_cover):
                if self.stop_flag:
                    break
                for filename in file_list:
                    if self.stop_flag:
                        break
                    if util.get_ext(filename) not in IMAGE_EXTS:
                        continue
                    full_file = os.path.join(full_folder, filename)
                    full_file = Path(full_file).as_posix()

                    with Image.open(full_file) as tmp_image:
                        images_datas.append(tmp_image.convert("RGB"))

                    message = TRSM("Adding %s") % full_file
                    self.trigger.emit(message, self.current_action_count, self.total_action_count)

        if not self.stop_flag:
            if len(images_datas) > 1:
                message = TRSM("Creating %s") % full_pdf_file
                self.trigger.emit(message, self.current_action_count, self.total_action_count)
                images_datas[0].save(full_pdf_file, save_all=True, append_images=images_datas[1:])
                message = TRSM("Finish create %s") % full_pdf_file
                self.trigger.emit(message, self.current_action_count, self.total_action_count)
            elif len(images_datas) == 1:
                images_datas[0].save(full_pdf_file)
                message = TRSM("Finish create %s") % full_pdf_file
                self.trigger.emit(message, self.current_action_count, self.total_action_count)
            else:
                message = TRSM("Not images found to create %s") % full_pdf_file
                self.trigger.emit(message, self.current_action_count, self.total_action_count)

    def _make_epub_from_multi_folder(self, folders, epub_file):
        full_epub_file = os.path.join(self.from_folder, epub_file)
        full_epub_file = Path(full_epub_file).as_posix()

        book = epub.EpubBook()
        book.set_title(epub_file.replace(".epub", ""))

        chapters = []
        tocs = []
        is_added_cover = False
        for folder in folders:
            if self.stop_flag:
                break
            full_folder = os.path.join(self.from_folder, folder)
            files = self._get_archive_files(folder)
            name_prefix = "cover."
            counter_in_folder = 1
            # add make section
            tocs.append((epub.Section(folder), []))

            with_cover = [x for x in files if x.startswith(name_prefix)]
            without_cover = [x for x in files if x not in with_cover]

            for file_list in (with_cover, without_cover):
                if self.stop_flag:
                    break
                for filename in file_list:
                    if self.stop_flag:
                        break
                    ext = util.get_ext(filename)
                    if ext not in IMAGE_EXTS:
                        continue

                    full_file = os.path.join(full_folder, filename)
                    full_file = Path(full_file).as_posix()

                    message = TRSM("Adding %s") % full_file
                    self.trigger.emit(message, self.current_action_count, self.total_action_count)

                    file_name_in_epub = folder + "-" + filename

                    if not is_added_cover:
                        is_added_cover = True
                        book.set_cover(file_name_in_epub, open(full_file, "rb").read())
                    else:
                        ei = epub.EpubImage()
                        ei.file_name = file_name_in_epub
                        ei.media_type = self.MIMES[ext]
                        ei.content = open(full_file, "rb").read()
                        book.add_item(ei)

                    epub_chapter = epub.EpubHtml(
                        title="Image " + str(counter_in_folder), file_name=file_name_in_epub + ".xhtml"
                    )
                    epub_chapter.content = (
                        '<html><body><img src="' + file_name_in_epub + '" width="100%"></body></html>'
                    )
                    book.add_item(epub_chapter)

                    tocs[len(tocs) - 1][1].append(epub_chapter)

                    chapters.append(epub_chapter)
                    counter_in_folder += 1

        book.toc = tocs

        book.spine = ["nav"] + chapters

        book.add_item(epub.EpubNcx())
        book.add_item(epub.EpubNav())

        # "play_order":{'enabled': False, 'start_from': 1}
        epub.write_epub(full_epub_file, book, {})

    def _make_docx_from_multi_folder(self, folders, docx_file):
        full_docx_file = os.path.join(self.from_folder, docx_file)
        full_docx_file = Path(full_docx_file).as_posix()

        images_files = []
        document = Document()

        for folder in folders:
            if self.stop_flag:
                break
            full_folder = os.path.join(self.from_folder, folder)
            files = self._get_archive_files(folder)
            name_prefix = "cover."

            with_cover = [x for x in files if x.startswith(name_prefix)]
            without_cover = [x for x in files if x not in with_cover]

            for file_list in (with_cover, without_cover):
                if self.stop_flag:
                    break
                for filename in file_list:
                    if self.stop_flag:
                        break
                    if util.get_ext(filename) not in IMAGE_EXTS:
                        continue
                    full_file = os.path.join(full_folder, filename)
                    full_file = Path(full_file).as_posix()

                    # Word's image parser has its own format restrictions. Read
                    # the input before adding a section so a rejected page does
                    # not leave an empty page or stop the rest of the archive.
                    try:
                        docx_image = DocxImage.from_file(full_file)
                    except (OSError, InvalidImageStreamError, UnexpectedEndOfFileError, UnrecognizedImageError):
                        self.trigger.emit(
                            TRSM("Skipped invalid image: %s") % full_file,
                            self.current_action_count,
                            self.total_action_count,
                        )
                        continue

                    if len(images_files) > 0:
                        document.add_section(2)  # add new section with new page

                    section = document.sections[-1]
                    section.left_margin = 0
                    section.right_margin = 0
                    section.top_margin = 0
                    section.bottom_margin = 0
                    pixel2inch = 8000
                    img_width, img_height = self.archive_image_sizes[full_file]

                    section.page_width = img_width * pixel2inch
                    section.page_height = img_height * pixel2inch

                    document.add_picture(
                        io.BytesIO(docx_image.blob), width=section.page_width, height=section.page_height
                    )
                    images_files.append(full_file)

                    message = TRSM("Adding %s") % full_file
                    self.trigger.emit(message, self.current_action_count, self.total_action_count)

        if not self.stop_flag:
            if len(images_files) >= 1:
                message = TRSM("Creating %s") % full_docx_file
                self.trigger.emit(message, self.current_action_count, self.total_action_count)
                document.save(full_docx_file)
                message = TRSM("Finish create %s") % full_docx_file
                self.trigger.emit(message, self.current_action_count, self.total_action_count)
            else:
                message = TRSM("Not images found to create %s") % full_docx_file
                self.trigger.emit(message, self.current_action_count, self.total_action_count)
