"""Qt wizard for Inkcut's complete two-cut calibration workflow."""

from __future__ import annotations

from enaml.qt import QtCore, QtGui, QtWidgets

from .calibration_controller import CalibrationController
from .calibration_math import EXPECTED_SIZE_MM, scale_percent


def _heading(text: str) -> QtWidgets.QLabel:
    label = QtWidgets.QLabel(text)
    font = label.font()
    font.setBold(True)
    font.setPointSize(font.pointSize() + 2)
    label.setFont(font)
    return label


def _axis_note() -> QtWidgets.QLabel:
    label = QtWidgets.QLabel(
        "<b>Inkcut axes:</b><br>"
        "X = material feed, vertical in preview.<br>"
        "Y = carriage travel, horizontal in preview."
    )
    label.setWordWrap(True)
    return label


class IntroPage(QtWidgets.QWizardPage):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setTitle("Inkcut Calibration")
        self.setSubTitle(
            "This wizard calibrates blade offset, overcut, and X/Y scale "
            "using two test cuts."
        )
        layout = QtWidgets.QVBoxLayout(self)
        layout.addWidget(
            QtWidgets.QLabel(
                "The wizard will guide you through:<br><br>"
                "• A coarse calibration cut<br>"
                "• X/Y measurement<br>"
                "• Best-V selection<br>"
                "• A refined calibration cut<br>"
                "• Final measurement and settings"
            )
        )
        layout.addSpacing(18)
        layout.addWidget(_axis_note())
        layout.addStretch(1)


class CutPage(QtWidgets.QWizardPage):
    def __init__(
        self,
        controller: CalibrationController,
        pass_number: int,
        parent=None,
    ):
        super().__init__(parent)
        self.controller = controller
        self.pass_number = pass_number
        name = "Coarse Calibration" if pass_number == 1 else "Refined Calibration"
        self.setTitle(f"Cut {pass_number}: {name}")
        self.setSubTitle(
            "Rows are Blade Offset. Columns are Overcut. "
            "The cut opens automatically in Inkcut preview."
        )

        layout = QtWidgets.QVBoxLayout(self)
        layout.addWidget(_axis_note())
        self.matrix = QtWidgets.QGridLayout()
        layout.addLayout(self.matrix)
        geometry_note = QtWidgets.QLabel(
            "The cut contains a 100 mm outer box, 5×5 grid of 18 mm "
            "cells, axis markers, and one centered V per cell."
        )
        geometry_note.setWordWrap(True)
        layout.addWidget(geometry_note)
        self.send_button = QtWidgets.QPushButton(
            f"Send Cut {pass_number} to Device"
        )
        layout.addWidget(self.send_button)
        self.status = QtWidgets.QLabel()
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        send_note = QtWidgets.QLabel(
            "This uses Inkcut's normal send and approval flow. "
            "The cutter will not start without that confirmation."
        )
        send_note.setWordWrap(True)
        layout.addWidget(send_note)
        layout.addStretch(1)
        self.send_button.clicked.connect(self._send)

    def _populate_matrix(self):
        while self.matrix.count():
            item = self.matrix.takeAt(0)
            if item.widget() is not None:
                item.widget().deleteLater()
        cut = self.controller.cut(self.pass_number)
        corner = QtWidgets.QLabel("Blade Offset ↓\nOvercut →")
        corner.setAlignment(QtCore.Qt.AlignCenter)
        self.matrix.addWidget(corner, 0, 0)
        for column, value in enumerate(cut.overcut_values, start=1):
            label = QtWidgets.QLabel(f"{value:.2f} mm")
            label.setAlignment(QtCore.Qt.AlignCenter)
            self.matrix.addWidget(label, 0, column)
        for row, offset in enumerate(cut.offset_values, start=1):
            label = QtWidgets.QLabel(f"{offset:.2f} mm")
            label.setAlignment(QtCore.Qt.AlignRight | QtCore.Qt.AlignVCenter)
            self.matrix.addWidget(label, row, 0)
            for column in range(1, len(cut.overcut_values) + 1):
                cell = QtWidgets.QLabel("V")
                cell.setAlignment(QtCore.Qt.AlignCenter)
                cell.setFrameShape(QtWidgets.QFrame.Box)
                cell.setMinimumSize(46, 38)
                self.matrix.addWidget(cell, row, column)

    def initializePage(self):
        self.status.setText("Generating and opening the calibration cut…")
        QtWidgets.QApplication.processEvents()
        try:
            self.controller.prepare_cut(self.pass_number)
            self._populate_matrix()
            self.status.setText("Generated and opened in Inkcut preview.")
            self.send_button.setEnabled(True)
            self.completeChanged.emit()
        except Exception as error:
            self.send_button.setEnabled(False)
            self.status.setText(f"Could not prepare the cut: {error}")
            QtWidgets.QMessageBox.critical(
                self,
                "Calibration generation failed",
                str(error),
            )

    def isComplete(self):
        try:
            return self.controller.cut(self.pass_number).generated
        except ValueError:
            return False

    def _send(self):
        try:
            self.controller.send_cut(self.pass_number)
            self.status.setText("Inkcut's send flow was opened.")
        except Exception as error:
            QtWidgets.QMessageBox.critical(
                self,
                "Could not send calibration cut",
                str(error),
            )


class MeasurementPage(QtWidgets.QWizardPage):
    def __init__(
        self,
        controller: CalibrationController,
        pass_number: int,
        parent=None,
    ):
        super().__init__(parent)
        self.controller = controller
        self.pass_number = pass_number
        self.setTitle(f"Measure Cut {pass_number}")
        self.setSubTitle("Measure the outer box along Inkcut's X and Y axes.")

        layout = QtWidgets.QVBoxLayout(self)
        layout.addWidget(_axis_note())
        form = QtWidgets.QFormLayout()

        form.addRow("Expected X", QtWidgets.QLabel(f"{EXPECTED_SIZE_MM:.2f} mm"))
        self.measured_x = QtWidgets.QLineEdit()
        self.measured_x.setPlaceholderText("Measured material-feed distance")
        form.addRow("Measured X", self.measured_x)
        self.x_result = QtWidgets.QLabel("100 / measured X = —")
        form.addRow("X Scale", self.x_result)
        self.x_combined = QtWidgets.QLabel()
        if pass_number == 2:
            form.addRow("Final X Scale", self.x_combined)

        form.addRow("Expected Y", QtWidgets.QLabel(f"{EXPECTED_SIZE_MM:.2f} mm"))
        self.measured_y = QtWidgets.QLineEdit()
        self.measured_y.setPlaceholderText("Measured carriage-travel distance")
        form.addRow("Measured Y", self.measured_y)
        self.y_result = QtWidgets.QLabel("100 / measured Y = —")
        form.addRow("Y Scale", self.y_result)
        self.y_combined = QtWidgets.QLabel()
        if pass_number == 2:
            form.addRow("Final Y Scale", self.y_combined)
        layout.addLayout(form)
        layout.addStretch(1)

        for field in (self.measured_x, self.measured_y):
            validator = QtGui.QDoubleValidator(0.001, 99999.0, 3, self)
            validator.setNotation(QtGui.QDoubleValidator.StandardNotation)
            field.setValidator(validator)
        self.measured_x.textChanged.connect(
            lambda text: self._update("x", text)
        )
        self.measured_y.textChanged.connect(
            lambda text: self._update("y", text)
        )

    def initializePage(self):
        cut = self.controller.cut(self.pass_number)
        self.measured_x.setText(
            "" if cut.measured_x is None else f"{cut.measured_x:.2f}"
        )
        self.measured_y.setText(
            "" if cut.measured_y is None else f"{cut.measured_y:.2f}"
        )

    def isComplete(self):
        return self.controller.cut(self.pass_number).measurements_complete

    @staticmethod
    def _parse(text: str) -> float | None:
        try:
            value = float(text)
        except ValueError:
            return None
        return value if value > 0 else None

    def _update(self, axis: str, text: str):
        value = self._parse(text)
        self.controller.set_measurement(self.pass_number, axis, value)
        cut = self.controller.cut(self.pass_number)
        result_label = self.x_result if axis == "x" else self.y_result
        combined_label = self.x_combined if axis == "x" else self.y_combined
        if value is None:
            result_label.setText(f"100 / measured {axis.upper()} = —")
            combined_label.clear()
        else:
            residual = (
                cut.x_residual_scale if axis == "x" else cut.y_residual_scale
            )
            effective = (
                cut.effective_x_scale if axis == "x" else cut.effective_y_scale
            )
            result_label.setText(
                f"100 / {value:.2f} = {scale_percent(residual):.2f}%"
            )
            if self.pass_number == 2:
                applied = (
                    cut.applied_x_scale
                    if axis == "x"
                    else cut.applied_y_scale
                )
                combined_label.setText(
                    f"{scale_percent(applied):.2f}% × "
                    f"{scale_percent(residual):.2f}% = "
                    f"{scale_percent(effective):.2f}%"
                )
        self.completeChanged.emit()


class SelectionPage(QtWidgets.QWizardPage):
    def __init__(
        self,
        controller: CalibrationController,
        pass_number: int,
        parent=None,
    ):
        super().__init__(parent)
        self.controller = controller
        self.pass_number = pass_number
        self.setTitle(f"Select Best V From Cut {pass_number}")
        self.setSubTitle("Click the grid square whose cut V looked best.")
        layout = QtWidgets.QVBoxLayout(self)
        layout.addWidget(
            QtWidgets.QLabel(
                "Rows are Blade Offset. Columns are Overcut. "
                "No cell code needs to be typed."
            )
        )
        self.grid = QtWidgets.QGridLayout()
        layout.addLayout(self.grid)
        layout.addWidget(_heading("Selected"))
        self.selection_label = QtWidgets.QLabel(
            "Blade Offset: —\nOvercut: —"
        )
        layout.addWidget(self.selection_label)
        layout.addStretch(1)
        self.button_group = None

    def initializePage(self):
        while self.grid.count():
            item = self.grid.takeAt(0)
            if item.widget() is not None:
                item.widget().deleteLater()
        if self.button_group is not None:
            self.button_group.deleteLater()
        self.button_group = QtWidgets.QButtonGroup(self)
        self.button_group.setExclusive(True)

        cut = self.controller.cut(self.pass_number)
        corner = QtWidgets.QLabel("Offset ↓\nOvercut →")
        corner.setAlignment(QtCore.Qt.AlignCenter)
        self.grid.addWidget(corner, 0, 0)
        for column, value in enumerate(cut.overcut_values, start=1):
            label = QtWidgets.QLabel(f"{value:.2f}")
            label.setAlignment(QtCore.Qt.AlignCenter)
            self.grid.addWidget(label, 0, column)
        for row, offset in enumerate(cut.offset_values, start=1):
            label = QtWidgets.QLabel(f"{offset:.2f}")
            label.setAlignment(QtCore.Qt.AlignRight | QtCore.Qt.AlignVCenter)
            self.grid.addWidget(label, row, 0)
            for column in range(1, len(cut.overcut_values) + 1):
                button = QtWidgets.QPushButton("V")
                button.setCheckable(True)
                button.setMinimumSize(68, 58)
                font = button.font()
                font.setBold(True)
                font.setPointSize(font.pointSize() + 5)
                button.setFont(font)
                button.setToolTip(
                    f"Blade Offset {offset:.2f} mm, "
                    f"Overcut {cut.overcut_values[column - 1]:.2f} mm"
                )
                button.clicked.connect(
                    lambda checked, r=row - 1, c=column - 1: self._select(r, c)
                )
                self.button_group.addButton(button)
                self.grid.addWidget(button, row, column)

        selection = cut.selection
        if selection is None:
            self.selection_label.setText("Blade Offset: —\nOvercut: —")
        else:
            self._show_selection(selection)

    def isComplete(self):
        return self.controller.cut(self.pass_number).selection_complete

    def _show_selection(self, selection):
        self.selection_label.setText(
            f"Blade Offset: {selection.blade_offset:.2f} mm\n"
            f"Overcut: {selection.overcut:.2f} mm"
        )

    def _select(self, row: int, column: int):
        selection = self.controller.select_cell(
            self.pass_number,
            row,
            column,
        )
        self._show_selection(selection)
        self.completeChanged.emit()


class CompletePage(QtWidgets.QWizardPage):
    def __init__(self, controller: CalibrationController, parent=None):
        super().__init__(parent)
        self.controller = controller
        self.setTitle("Calibration Complete")
        self.setSubTitle("Review and save the final calibration values.")
        layout = QtWidgets.QVBoxLayout(self)
        layout.addWidget(_heading("Final calibration"))
        self.summary = QtWidgets.QLabel()
        self.summary.setWordWrap(True)
        layout.addWidget(self.summary)
        layout.addSpacing(18)
        save_note = QtWidgets.QLabel(
            "Save Calibration stores these values and enables/updates "
            "Inkcut's Blade Offset and Overcut device filters."
        )
        save_note.setWordWrap(True)
        layout.addWidget(save_note)
        layout.addStretch(1)

    def initializePage(self):
        selection = self.controller.session.final_selection
        self.summary.setText(
            f"<b>Blade Offset</b><br>{selection.blade_offset:.2f} mm<br><br>"
            f"<b>Overcut</b><br>{selection.overcut:.2f} mm<br><br>"
            f"<b>X Scale — material feed</b><br>"
            f"{scale_percent(self.controller.session.final_x_scale):.2f}%"
            f"<br><br><b>Y Scale — carriage travel</b><br>"
            f"{scale_percent(self.controller.session.final_y_scale):.2f}%"
        )


class CalibrationWizard(QtWidgets.QWizard):
    def __init__(self, workbench, repo_root, parent=None):
        super().__init__(parent)
        self.controller = CalibrationController(workbench, repo_root)
        self.setWindowTitle("Inkcut Calibration Wizard")
        self.setWizardStyle(QtWidgets.QWizard.ModernStyle)
        self.setMinimumSize(740, 650)
        self.setOption(QtWidgets.QWizard.NoBackButtonOnStartPage, True)
        self.setButtonText(QtWidgets.QWizard.CancelButton, "Cancel")
        self.setButtonText(QtWidgets.QWizard.NextButton, "Next")
        self.setButtonText(QtWidgets.QWizard.FinishButton, "Save Calibration")

        self.addPage(IntroPage(self))
        self.addPage(CutPage(self.controller, 1, self))
        self.addPage(MeasurementPage(self.controller, 1, self))
        self.addPage(SelectionPage(self.controller, 1, self))
        self.addPage(CutPage(self.controller, 2, self))
        self.addPage(MeasurementPage(self.controller, 2, self))
        self.addPage(SelectionPage(self.controller, 2, self))
        self.addPage(CompletePage(self.controller, self))

    def accept(self):
        try:
            self.controller.save_calibration()
        except Exception as error:
            QtWidgets.QMessageBox.critical(
                self,
                "Could not save calibration",
                str(error),
            )
            return
        QtWidgets.QMessageBox.information(
            self,
            "Calibration",
            "Calibration saved.",
        )
        super().accept()


def qt_parent_from_workbench_window(window):
    """Resolve an Enaml workbench window declaration to a Qt QWidget."""
    if isinstance(window, QtWidgets.QWidget):
        return window
    if window is not None:
        proxy = getattr(window, "proxy", None)
        widget = getattr(proxy, "widget", None)
        if isinstance(widget, QtWidgets.QWidget):
            return widget
        central_widget = getattr(window, "central_widget", None)
        if callable(central_widget):
            try:
                central_widget = central_widget()
            except Exception:
                central_widget = None
        if isinstance(central_widget, QtWidgets.QWidget):
            return central_widget
        central_proxy = getattr(central_widget, "proxy", None)
        central_qt_widget = getattr(central_proxy, "widget", None)
        if isinstance(central_qt_widget, QtWidgets.QWidget):
            return central_qt_widget
    active_window = QtWidgets.QApplication.activeWindow()
    if isinstance(active_window, QtWidgets.QWidget):
        return active_window
    return None


def show_calibration_wizard(workbench, repo_root) -> int:
    ui = workbench.get_plugin("enaml.workbench.ui")
    parent = qt_parent_from_workbench_window(getattr(ui, "window", None))
    wizard = CalibrationWizard(workbench, repo_root, parent=parent)
    return wizard.exec_()
