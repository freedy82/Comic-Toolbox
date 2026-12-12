import logging
import threading

from PyQt6 import QtCore, QtGui, QtWidgets
from PyQt6.QtCore import QSize, Qt
from PyQt6.QtWidgets import QGridLayout, QLabel, QScrollArea, QWidget

from models.controllers.reader.helper import PageFit, PageFlow, PageMode, ScrollFlow
from models.reader import Reader


logger = logging.getLogger(__name__)


class ReaderImageProcess:
    def __init__(self):
        super(ReaderImageProcess, self).__init__()
        self.current_reader = Reader()

    def set_reader(self, reader):
        self.current_reader = reader

    @staticmethod
    def get_image_size(file, results, idx, reader: Reader):
        results[idx] = (0, 0)
        try:
            width, height = reader.get_image_size(file)
            if width > 0 and height > 0:
                results[idx] = (width, height)
        except Exception as error:
            # A broken or missing page must not abort the remaining pages.
            logger.warning("Skipping unreadable reader image %s: %s", file, error)

    @staticmethod
    def process_make_multi_pages_list(files, pages_ratio_require, reader: Reader):
        results1 = []
        results2 = []
        results3 = []
        results4 = []
        current_pages_list1 = []
        current_pages_list2 = []
        current_pages_list3 = []
        current_pages_list4 = []
        # 1-2 page was not need handle
        current_pages_in_list3 = 0
        current_pages_in_list4 = 0

        threads = []
        sizes_info = [(0, 0)] * len(files)
        for idx, file in enumerate(files):
            tmp_threading = threading.Thread(
                target=ReaderImageProcess.get_image_size, args=(file, sizes_info, idx, reader)
            )
            threads.append(tmp_threading)
            tmp_threading.start()
        for tmp_threading in threads:
            tmp_threading.join()

        for idx, file in enumerate(files):
            img_width, img_height = sizes_info[idx]
            if img_width <= 0 or img_height <= 0:
                continue
            is_2page_already = False
            if img_width / img_height >= pages_ratio_require:
                is_2page_already = True
            if is_2page_already:
                if len(current_pages_list1) > 0:
                    results1.append(current_pages_list1)
                    current_pages_list1 = []
                if len(current_pages_list2) > 0:
                    results2.append(current_pages_list2)
                    current_pages_list2 = []
                if len(current_pages_list3) > 0 and current_pages_in_list3 > 1:
                    results3.append(current_pages_list3)
                    current_pages_list3 = []
                    current_pages_in_list3 = 0
                if len(current_pages_list4) > 0 and current_pages_in_list4 > 2:
                    results4.append(current_pages_list4)
                    current_pages_list4 = []
                    current_pages_in_list4 = 0
                results1.append([file])
                results2.append([file])
                current_pages_list3.append(file)
                current_pages_list4.append(file)
                current_pages_in_list3 += 2
                current_pages_in_list4 += 2
            else:
                current_pages_list1.append(file)
                current_pages_list2.append(file)
                current_pages_list3.append(file)
                current_pages_list4.append(file)
                current_pages_in_list3 += 1
                current_pages_in_list4 += 1

            if len(current_pages_list1) >= 1:
                results1.append(current_pages_list1)
                current_pages_list1 = []
            if len(current_pages_list2) >= 2:
                results2.append(current_pages_list2)
                current_pages_list2 = []
            if len(current_pages_list3) >= 3 or current_pages_in_list3 >= 3:
                results3.append(current_pages_list3)
                current_pages_list3 = []
                current_pages_in_list3 = 0
            if len(current_pages_list4) >= 4 or current_pages_in_list4 >= 4:
                results4.append(current_pages_list4)
                current_pages_list4 = []
                current_pages_in_list4 = 0

        if len(current_pages_list1) > 0:
            results1.append(current_pages_list1)
        if len(current_pages_list2) > 0:
            results2.append(current_pages_list2)
        if len(current_pages_list3) > 0:
            results3.append(current_pages_list3)
        if len(current_pages_list4) > 0:
            results4.append(current_pages_list4)

        return results1, results2, results3, results4

    @staticmethod
    def get_fit_image_size(
        area_size,
        image_size,
        v_scrollbar_size,
        h_scrollbar_size,
        page_fit: PageFit,
        scroll_flow: ScrollFlow,
        free_width,
    ):
        if area_size.isEmpty() or image_size.isEmpty():
            return QSize(1, 1)
        available_width = area_size.width()
        available_height = area_size.height()
        if page_fit == PageFit.HEIGHT:
            if available_height * image_size.width() / image_size.height() > available_width:
                available_height = max(1, available_height - h_scrollbar_size)
            scale = available_height / image_size.height()
        elif page_fit == PageFit.BOTH:
            if scroll_flow == ScrollFlow.UP_DOWN:
                available_width = max(1, available_width - v_scrollbar_size)
            scale = min(available_width / image_size.width(), available_height / image_size.height())
        else:
            fraction = free_width / 100 if page_fit == PageFit.WIDTH_FREE else 1
            proposed_height = available_width * fraction * image_size.height() / image_size.width()
            if proposed_height > available_height or scroll_flow == ScrollFlow.UP_DOWN:
                available_width = max(1, available_width - v_scrollbar_size)
            # Apply the percentage after reserving scrollbar space, once.
            scale = available_width * fraction / image_size.width()
        return QSize(max(1, round(image_size.width() * scale)), max(1, round(image_size.height() * scale)))

    @staticmethod
    def update_image_at_scroll_area(
        target_image_list,
        current_reader: Reader,
        page_mode: PageMode,
        page_flow: PageFlow,
        scroll_area_widget_contents: QWidget,
        layout_main: QGridLayout,
        pages_ratio_require: float,
        parent_controller,
    ):
        tmp_current_image_file = ""
        for rowIdx, row in enumerate(target_image_list):
            col_count = len(row)
            col_add_count = 0
            for colIdx, file in enumerate(row):
                try:
                    q_pixmap = current_reader.get_q_pixmap_from_file(file)
                except Exception as error:
                    logger.warning("Skipping unreadable reader image %s: %s", file, error)
                    continue
                if q_pixmap is None or q_pixmap.isNull():
                    continue
                if tmp_current_image_file == "":
                    tmp_current_image_file = file
                lbl_tmp = QLabel(scroll_area_widget_contents)
                lbl_tmp.setLineWidth(0)
                lbl_tmp.setText("")
                lbl_tmp.setScaledContents(True)
                lbl_tmp.setPixmap(q_pixmap)
                lbl_tmp.setCursor(QtGui.QCursor(QtCore.Qt.CursorShape.OpenHandCursor))
                lbl_tmp.setWindowFilePath(file)
                lbl_tmp.installEventFilter(parent_controller)
                image_size = q_pixmap.size()
                is_2_pages_already = False
                if image_size.width() / image_size.height() > pages_ratio_require and page_mode.value > 1:
                    is_2_pages_already = True
                    if col_count == 1 and page_mode == PageMode.QUADRUPLE:
                        layout_main.addWidget(lbl_tmp, rowIdx, 1, 1, 2)
                    elif col_count == 1:
                        layout_main.addWidget(lbl_tmp, rowIdx, 0, 1, page_mode.value)
                    elif page_flow == PageFlow.RIGHT_TO_LEFT:
                        layout_main.addWidget(lbl_tmp, rowIdx, page_mode.value - col_add_count - 2, 1, 2)
                    else:
                        layout_main.addWidget(lbl_tmp, rowIdx, col_add_count, 1, 2)
                    col_add_count += 2

                else:
                    if page_flow == PageFlow.RIGHT_TO_LEFT:
                        layout_main.addWidget(lbl_tmp, rowIdx, page_mode.value - col_add_count - 1, 1, 1)
                    else:
                        layout_main.addWidget(lbl_tmp, rowIdx, col_add_count, 1, 1)
                    col_add_count += 1
                if page_mode == PageMode.DOUBLE and col_count > 1:
                    if is_2_pages_already:
                        layout_main.setAlignment(lbl_tmp, Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignCenter)
                    elif page_flow == PageFlow.LEFT_TO_RIGHT:
                        if col_add_count == 1:
                            layout_main.setAlignment(
                                lbl_tmp, Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignRight
                            )
                        else:
                            layout_main.setAlignment(
                                lbl_tmp, Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignLeft
                            )
                    elif page_flow == PageFlow.RIGHT_TO_LEFT:
                        if col_add_count == 1:
                            layout_main.setAlignment(
                                lbl_tmp, Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignLeft
                            )
                        else:
                            layout_main.setAlignment(
                                lbl_tmp, Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignRight
                            )
                else:
                    layout_main.setAlignment(lbl_tmp, Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignCenter)
        return tmp_current_image_file

    @staticmethod
    def update_image_size_inner(
        area_size,
        page_mode: PageMode,
        page_fit: PageFit,
        scroll_flow: ScrollFlow,
        layout_main: QGridLayout,
        scroll_area: QScrollArea,
        page_gap,
        free_width,
    ):
        if area_size.isEmpty():
            return 0, 0
        rows = {}
        # Iterate layout items once: a page spanning two columns must not be
        # sized or counted twice through itemAtPosition().
        for index in range(layout_main.count()):
            item = layout_main.itemAt(index)
            widget = item.widget()
            if not isinstance(widget, QLabel):
                continue
            pixmap = widget.pixmap()
            if pixmap is None or pixmap.isNull():
                continue
            row, column, _, span = layout_main.getItemPosition(index)
            rows.setdefault(row, []).append((column, span, widget, pixmap.size()))
        for entries in rows.values():
            entries.sort(key=lambda entry: entry[0])

        if scroll_flow == ScrollFlow.UP_DOWN:
            return ReaderImageProcess._size_vertical_pages(
                rows, area_size, page_mode, page_fit, layout_main, scroll_area, page_gap, free_width
            )

        v_scrollbar_size = scroll_area.verticalScrollBar().sizeHint().width()
        h_scrollbar_size = scroll_area.horizontalScrollBar().sizeHint().height()
        total_width = total_height = 0
        for row, entries in sorted(rows.items()):
            row_width = row_height = 0
            columns_in_row = ReaderImageProcess.get_cols_in_row(layout_main, row, page_mode.value)
            available_width = max(1, area_size.width() - page_gap * (columns_in_row - 1))
            for column, span, widget, image_size in entries:
                fraction = span / page_mode.value
                fitted = ReaderImageProcess.get_fit_image_size(
                    QSize(max(1, int(available_width * fraction)), area_size.height()),
                    image_size,
                    int(v_scrollbar_size * fraction),
                    h_scrollbar_size,
                    page_fit,
                    scroll_flow,
                    free_width,
                )
                widget.setFixedSize(fitted)
                row_width += fitted.width()
                row_height = max(row_height, fitted.height())
            total_width = max(total_width, row_width + max(0, len(entries) - 1) * page_gap)
            total_height += row_height
        total_height += max(0, len(rows) - 1) * max(0, layout_main.verticalSpacing())
        return total_width, total_height

    @staticmethod
    def _size_vertical_pages(rows, area_size, page_mode, page_fit, layout_main, scroll_area, page_gap, free_width):
        margins = layout_main.contentsMargins()
        vertical_gap = max(0, layout_main.verticalSpacing())
        horizontal_gap = max(0, page_gap)
        extent = scroll_area.style().pixelMetric(QtWidgets.QStyle.PixelMetric.PM_ScrollBarExtent, None, scroll_area)
        reserve_vertical = reserve_horizontal = False
        planned_rows = []
        canvas_width = canvas_height = 1
        # Scrollbars can affect each other. Grow the reservation monotonically
        # rather than letting near-viewport-sized pages oscillate on resize.
        for _ in range(3):
            available_width = max(1, area_size.width() - (extent if reserve_vertical else 0))
            available_height = max(1, area_size.height() - (extent if reserve_horizontal else 0))
            fraction = free_width / 100 if page_fit == PageFit.WIDTH_FREE else 1
            row_budget = max(1, int(available_width * fraction) - margins.left() - margins.right())
            effective_fit = PageFit.WIDTH if page_fit == PageFit.WIDTH_FREE else page_fit
            planned_rows = []
            canvas_width = 0
            canvas_height = margins.top() + margins.bottom()
            for row, entries in sorted(rows.items()):
                usable_width = max(1, row_budget - horizontal_gap * max(0, len(entries) - 1))
                sized = []
                row_width = row_height = 0
                for column, span, widget, image_size in entries:
                    fitted = ReaderImageProcess.get_fit_image_size(
                        QSize(max(1, int(usable_width * span / page_mode.value)), available_height),
                        image_size,
                        0,
                        0,
                        effective_fit,
                        ScrollFlow.UP_DOWN,
                        100,
                    )
                    sized.append((widget, fitted))
                    row_width += fitted.width()
                    row_height = max(row_height, fitted.height())
                row_width += horizontal_gap * max(0, len(sized) - 1)
                planned_rows.append((sized, row_width, row_height))
                canvas_width = max(canvas_width, row_width)
                canvas_height += row_height
            canvas_width += margins.left() + margins.right()
            canvas_height += vertical_gap * max(0, len(planned_rows) - 1)
            needs_vertical = reserve_vertical or canvas_height > available_height
            needs_horizontal = reserve_horizontal or canvas_width > available_width
            if (needs_vertical, needs_horizontal) == (reserve_vertical, reserve_horizontal):
                break
            reserve_vertical, reserve_horizontal = needs_vertical, needs_horizontal

        y = margins.top()
        inner_width = canvas_width - margins.left() - margins.right()
        for sized, row_width, row_height in planned_rows:
            x = margins.left() + (inner_width - row_width) // 2
            for widget, fitted in sized:
                widget.setFixedSize(fitted)
                widget.move(x, y + (row_height - fitted.height()) // 2)
                widget.show()
                x += fitted.width() + horizontal_gap
            y += row_height + vertical_gap
        # No layout manages this canvas in vertical mode. Its actual height
        # contains every complete page, even for very long webtoon folders.
        canvas_width, canvas_height = max(1, canvas_width), max(1, canvas_height)
        scroll_area.widget().setFixedSize(canvas_width, canvas_height)
        return canvas_width, canvas_height

    @staticmethod
    def get_cols_in_row(layout_main: QGridLayout, row: int, total_check_col: int):
        total_col = 0
        current_col = 0
        while current_col < total_check_col:
            tmp_item = layout_main.itemAtPosition(row, current_col)
            if tmp_item is not None:
                item_idx = layout_main.indexOf(tmp_item)
                from_row, from_col, from_rowspan, from_colspan = layout_main.getItemPosition(item_idx)
                total_col += 1
                current_col += from_colspan
            else:
                total_col += 1
                current_col += 1
        return total_col

    @staticmethod
    def update_single_image(file, page_mode: PageMode, layout_main: QGridLayout, current_reader: Reader):
        rows = layout_main.rowCount()
        cols = page_mode.value
        for row in range(rows):
            for col in range(cols):
                if layout_main.itemAtPosition(row, col) is not None:
                    tmp_widget = layout_main.itemAtPosition(row, col).widget()
                    if (tmp_widget is not None) and (type(tmp_widget) is QtWidgets.QLabel):
                        if tmp_widget.windowFilePath() == file:
                            try:
                                q_pixmap = current_reader.get_q_pixmap_from_file(file)
                            except Exception as error:
                                logger.warning("Skipping unreadable reader image %s: %s", file, error)
                                return
                            if q_pixmap is None or q_pixmap.isNull():
                                return
                            tmp_widget.setPixmap(q_pixmap)
                            return
