from PyQt6 import QtWidgets
from PyQt6.QtCore import QEvent, QPoint, Qt
from PyQt6.QtWidgets import QGridLayout, QScrollArea

from models.controllers.reader.helper import PageFlow


class ReaderScrollBarHelper:
    def __init__(self):
        super(ReaderScrollBarHelper, self).__init__()

    @staticmethod
    def found_row_of_scroll_area(current_visible_frame, layout_main: QGridLayout):
        visible_rows = []
        for i in range(layout_main.count()):
            tmp_widget = layout_main.itemAt(i).widget()
            if type(tmp_widget) is QtWidgets.QLabel and not tmp_widget.isHidden():
                row, col, _, _ = layout_main.getItemPosition(i)
                if current_visible_frame.intersects(tmp_widget.geometry()):
                    visible_rows.append(row)
        return min(visible_rows) if visible_rows else 0

    @staticmethod
    def move_scroll_area_by_row(target_row, layout_main: QGridLayout, scroll_area: QScrollArea):
        row_tops = []
        for i in range(layout_main.count()):
            tmp_widget = layout_main.itemAt(i).widget()
            if type(tmp_widget) is QtWidgets.QLabel and not tmp_widget.isHidden():
                row, col, _, _ = layout_main.getItemPosition(i)
                if row == target_row:
                    row_tops.append(tmp_widget.geometry().top())
        if row_tops:
            scroll_area.verticalScrollBar().setValue(min(row_tops))

    @staticmethod
    def handle_scroll_area_event(
        last_time_move: QPoint, event: QEvent, page_flow: PageFlow, scroll_area: QScrollArea, go_prev_page, go_next_page
    ):
        if event.type() == QEvent.Type.MouseMove:
            if last_time_move == QPoint(0, 0):
                last_time_move = event.position().toPoint()
            distance_x = last_time_move.x() - event.position().toPoint().x()
            distance_y = last_time_move.y() - event.position().toPoint().y()
            scroll_area.horizontalScrollBar().setValue(scroll_area.horizontalScrollBar().value() + distance_x)
            scroll_area.verticalScrollBar().setValue(scroll_area.verticalScrollBar().value() + distance_y)
            last_time_move = event.position().toPoint()
        elif event.type() == QEvent.Type.MouseButtonRelease:
            last_time_move = QPoint(0, 0)
        elif event.type() == QEvent.Type.Wheel:
            delta_y = event.angleDelta().y()
            if delta_y > 0:
                go_prev_page()
            elif delta_y < 0:
                go_next_page()
        elif event.type() == QEvent.Type.KeyRelease:
            if event.key() == Qt.Key.Key_Down:
                if scroll_area.verticalScrollBar().value() == scroll_area.verticalScrollBar().maximum():
                    go_next_page()
            if event.key() == Qt.Key.Key_Up:
                if scroll_area.verticalScrollBar().value() == 0:
                    go_prev_page()
            if event.key() == Qt.Key.Key_Left:
                if scroll_area.horizontalScrollBar().value() == 0:
                    if page_flow == PageFlow.LEFT_TO_RIGHT:
                        go_prev_page()
                    elif page_flow == PageFlow.RIGHT_TO_LEFT:
                        go_next_page()
            if event.key() == Qt.Key.Key_Right:
                if scroll_area.horizontalScrollBar().value() == scroll_area.horizontalScrollBar().maximum():
                    if page_flow == PageFlow.LEFT_TO_RIGHT:
                        go_next_page()
                    elif page_flow == PageFlow.RIGHT_TO_LEFT:
                        go_prev_page()
        return last_time_move
