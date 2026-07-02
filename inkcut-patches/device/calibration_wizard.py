"""Qt wizard for Inkcut's profile-aware three-cut calibration workflow."""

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


def _graphics_note() -> QtWidgets.QLabel:
    label = QtWidgets.QLabel(
        "<b>Measurements use normal graphics coordinates:</b><br>"
        "Width is X (horizontal). Height is Y (vertical)."
    )
    label.setWordWrap(True)
    return label


class ProfilePage(QtWidgets.QWizardPage):
    def __init__(self, controller: CalibrationController, parent=None):
        super().__init__(parent)
        self.controller = controller
        self.setTitle("Calibration Profile")
        self.setSubTitle(
            "Choose an existing machine/tool/material profile or create one."
        )
        layout = QtWidgets.QVBoxLayout(self)
        intro = QtWidgets.QLabel(
            "This wizard calibrates X/Y scale, blade offset, and overcut "
            "using three test cuts. Pen profiles calibrate scale only."
        )
        intro.setWordWrap(True)
        layout.addWidget(intro)
        form = QtWidgets.QFormLayout()
        self.profile_combo = QtWidgets.QComboBox()
        form.addRow("Profile", self.profile_combo)
        self.name = QtWidgets.QLineEdit()
        form.addRow("Profile name", self.name)
        self.tool_type = QtWidgets.QComboBox()
        self.tool_type.addItem("Blade", "blade")
        self.tool_type.addItem("Pen", "pen")
        self.tool_type.addItem("Other", "other")
        form.addRow("Tool type", self.tool_type)
        self.material = QtWidgets.QLineEdit()
        form.addRow("Material", self.material)
        self.tool_notes = QtWidgets.QLineEdit()
        form.addRow("Blade/tool notes", self.tool_notes)
        layout.addLayout(form)
        self.reset_button = QtWidgets.QPushButton("Reset Active Profile")
        self.reset_button.setToolTip(
            "Reset blade offset, overcut, X scale, and Y scale to defaults."
        )
        layout.addWidget(self.reset_button)
        self.status = QtWidgets.QLabel()
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        layout.addStretch(1)

        self.profile_combo.currentIndexChanged.connect(self._profile_changed)
        self.name.textChanged.connect(self.completeChanged.emit)
        self.reset_button.clicked.connect(self._reset)
        self._load_profiles()

    def _load_profiles(self, select_id: str | None = None):
        active_id = select_id or self.controller.source_profile_id
        self.profile_combo.blockSignals(True)
        self.profile_combo.clear()
        for profile in self.controller.profiles:
            label = profile.name
            if profile.material:
                label += f" — {profile.material}"
            self.profile_combo.addItem(label, profile.profile_id)
        self.profile_combo.addItem("Create New Profile…", "")
        index = self.profile_combo.findData(active_id)
        self.profile_combo.setCurrentIndex(index if index >= 0 else 0)
        self.profile_combo.blockSignals(False)
        self._profile_changed(self.profile_combo.currentIndex())

    def _profile_changed(self, index: int):
        profile_id = self.profile_combo.itemData(index)
        profile = next(
            (
                item
                for item in self.controller.profiles
                if item.profile_id == profile_id
            ),
            None,
        )
        if profile is None:
            self.name.clear()
            self.tool_type.setCurrentIndex(0)
            self.material.clear()
            self.tool_notes.clear()
            self.reset_button.setEnabled(False)
        else:
            self.name.setText(profile.name)
            tool_index = self.tool_type.findData(profile.tool_type)
            self.tool_type.setCurrentIndex(max(0, tool_index))
            self.material.setText(profile.material)
            self.tool_notes.setText(profile.blade_type_or_notes)
            self.reset_button.setEnabled(True)
        self.status.clear()
        self.completeChanged.emit()

    def isComplete(self):
        return bool(self.name.text().strip())

    def validatePage(self):
        try:
            self.controller.configure_profile(
                self.profile_combo.currentData() or None,
                name=self.name.text(),
                tool_type=self.tool_type.currentData(),
                material=self.material.text(),
                blade_type_or_notes=self.tool_notes.text(),
            )
        except Exception as error:
            QtWidgets.QMessageBox.critical(
                self,
                "Could not use calibration profile",
                str(error),
            )
            return False
        return True

    def _reset(self):
        profile_id = self.profile_combo.currentData()
        if not profile_id:
            return
        result = QtWidgets.QMessageBox.question(
            self,
            "Reset calibration profile",
            "Reset blade offset, overcut, X scale, and Y scale for this "
            "profile?",
        )
        if result != QtWidgets.QMessageBox.Yes:
            return
        try:
            profile = self.controller.reset_active_profile(profile_id)
            self._load_profiles(profile.profile_id)
            self.status.setText("The active profile was reset to defaults.")
        except Exception as error:
            QtWidgets.QMessageBox.critical(
                self,
                "Could not reset calibration profile",
                str(error),
            )


class CutPage(QtWidgets.QWizardPage):
    TITLES = {
        1: "Cut 1: Coarse Blade Offset + Scale",
        2: "Cut 2: Overcut Sweep + Scale Verification",
        3: "Cut 3: Fine Tune / Verification",
    }

    def __init__(
        self,
        controller: CalibrationController,
        pass_number: int,
        parent=None,
    ):
        super().__init__(parent)
        self.controller = controller
        self.pass_number = pass_number
        self.setTitle(self.TITLES[pass_number])

        layout = QtWidgets.QVBoxLayout(self)
        layout.addWidget(_graphics_note())
        self.explanation = QtWidgets.QLabel()
        self.explanation.setWordWrap(True)
        layout.addWidget(self.explanation)
        self.matrix = QtWidgets.QGridLayout()
        layout.addLayout(self.matrix)
        geometry_note = QtWidgets.QLabel(
            "The cut has a 100 mm × 100 mm measurement box and a 5×5 "
            "grid of simple, text-free vector test cells."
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
            "This opens Inkcut's normal send and approval flow. "
            "The cut is never sent silently."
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
        pen = not self.controller.uses_blade_calibration
        if pen:
            corner_text = "Scale\ncheck"
            column_labels = [str(index) for index in range(1, 6)]
            row_labels = [str(index) for index in range(1, 6)]
            cell_text = "◇"
        elif self.pass_number == 1:
            corner_text = "Offset ↓\nRepeat →"
            column_labels = [str(index) for index in range(1, 6)]
            row_labels = [f"{value:.2f}" for value in cut.offset_values]
            cell_text = "V"
        elif self.pass_number == 2:
            corner_text = "Repeat ↓\nOvercut →"
            column_labels = [f"{value:.2f}" for value in cut.overcut_values]
            row_labels = [str(index) for index in range(1, 6)]
            cell_text = "◇"
        else:
            corner_text = "Offset ↓\nOvercut →"
            column_labels = [f"{value:.2f}" for value in cut.overcut_values]
            row_labels = [f"{value:.2f}" for value in cut.offset_values]
            cell_text = "V◇"

        corner = QtWidgets.QLabel(corner_text)
        corner.setAlignment(QtCore.Qt.AlignCenter)
        self.matrix.addWidget(corner, 0, 0)
        for column, text in enumerate(column_labels, start=1):
            label = QtWidgets.QLabel(text)
            label.setAlignment(QtCore.Qt.AlignCenter)
            self.matrix.addWidget(label, 0, column)
        for row, text in enumerate(row_labels, start=1):
            label = QtWidgets.QLabel(text)
            label.setAlignment(QtCore.Qt.AlignRight | QtCore.Qt.AlignVCenter)
            self.matrix.addWidget(label, row, 0)
            for column in range(1, 6):
                cell = QtWidgets.QLabel(cell_text)
                cell.setAlignment(QtCore.Qt.AlignCenter)
                cell.setFrameShape(QtWidgets.QFrame.Box)
                cell.setMinimumSize(46, 34)
                self.matrix.addWidget(cell, row, column)

    def initializePage(self):
        pen = not self.controller.uses_blade_calibration
        if pen:
            self.setTitle(f"Cut {self.pass_number}: Scale Verification")
            self.setSubTitle(
                "Pen profiles skip blade offset and overcut calibration."
            )
            self.explanation.setText(
                "This pass verifies and refines width/X and height/Y scale."
            )
        else:
            self.setTitle(self.TITLES[self.pass_number])
            messages = {
                1: (
                    "Rows sweep blade offset. The five columns repeat each "
                    "offset with overcut held at 0.05 mm."
                ),
                2: (
                    "Columns sweep overcut. Blade offset stays fixed at the "
                    "Cut 1 selection. Judge smooth release while weeding."
                ),
                3: (
                    "Rows and columns make small variations around the Cut 1 "
                    "blade offset and Cut 2 overcut selections."
                ),
            }
            self.setSubTitle(messages[self.pass_number])
            self.explanation.setText(messages[self.pass_number])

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
            self.status.setText("Inkcut's normal send flow was opened.")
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
        self.setSubTitle("Measure the outer box's width and height.")

        layout = QtWidgets.QVBoxLayout(self)
        layout.addWidget(_graphics_note())
        form = QtWidgets.QFormLayout()
        form.addRow(
            "Expected Width",
            QtWidgets.QLabel(f"{EXPECTED_SIZE_MM:.2f} mm"),
        )
        self.measured_width = QtWidgets.QLineEdit()
        self.measured_width.setPlaceholderText("Measured horizontal width")
        form.addRow("Measured Width", self.measured_width)
        self.x_result = QtWidgets.QLabel("100 / measured width = —")
        form.addRow("X Scale (width)", self.x_result)
        self.x_combined = QtWidgets.QLabel()
        if pass_number > 1:
            form.addRow("Combined X Scale", self.x_combined)

        form.addRow(
            "Expected Height",
            QtWidgets.QLabel(f"{EXPECTED_SIZE_MM:.2f} mm"),
        )
        self.measured_height = QtWidgets.QLineEdit()
        self.measured_height.setPlaceholderText("Measured vertical height")
        form.addRow("Measured Height", self.measured_height)
        self.y_result = QtWidgets.QLabel("100 / measured height = —")
        form.addRow("Y Scale (height)", self.y_result)
        self.y_combined = QtWidgets.QLabel()
        if pass_number > 1:
            form.addRow("Combined Y Scale", self.y_combined)
        layout.addLayout(form)
        layout.addStretch(1)

        for field in (self.measured_width, self.measured_height):
            validator = QtGui.QDoubleValidator(0.001, 99999.0, 3, self)
            validator.setNotation(QtGui.QDoubleValidator.StandardNotation)
            field.setValidator(validator)
        self.measured_width.textChanged.connect(
            lambda text: self._update("width", text)
        )
        self.measured_height.textChanged.connect(
            lambda text: self._update("height", text)
        )

    def initializePage(self):
        cut = self.controller.cut(self.pass_number)
        self.measured_width.setText(
            "" if cut.measured_width is None else f"{cut.measured_width:.2f}"
        )
        self.measured_height.setText(
            "" if cut.measured_height is None else f"{cut.measured_height:.2f}"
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

    def _update(self, dimension: str, text: str):
        value = self._parse(text)
        self.controller.set_measurement(
            self.pass_number,
            dimension,
            value,
        )
        cut = self.controller.cut(self.pass_number)
        is_width = dimension == "width"
        result_label = self.x_result if is_width else self.y_result
        combined_label = self.x_combined if is_width else self.y_combined
        if value is None:
            result_label.setText(f"100 / measured {dimension} = —")
            combined_label.clear()
        else:
            residual = (
                cut.x_residual_scale if is_width else cut.y_residual_scale
            )
            effective = (
                cut.effective_x_scale if is_width else cut.effective_y_scale
            )
            result_label.setText(
                f"100 / {value:.2f} = {scale_percent(residual):.2f}%"
            )
            if self.pass_number > 1:
                applied = (
                    cut.applied_x_scale
                    if is_width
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
        layout = QtWidgets.QVBoxLayout(self)
        self.instructions = QtWidgets.QLabel()
        self.instructions.setWordWrap(True)
        layout.addWidget(self.instructions)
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
        descriptions = {
            1: (
                "Select Best V From Cut 1",
                "Choose the V with the most even legs and cleanest inside "
                "point. Columns are repeated samples.",
            ),
            2: (
                "Select Best-Weeding Cell From Cut 2",
                "Choose the cell where the surrounding vinyl releases most "
                "smoothly while the small detail remains attached.",
            ),
            3: (
                "Select Best Result From Cut 3",
                "Choose the best balance of V symmetry, corner closure, and "
                "easy weeding.",
            ),
        }
        title, instructions = descriptions[self.pass_number]
        self.setTitle(title)
        self.setSubTitle(instructions)
        self.instructions.setText(instructions)
        while self.grid.count():
            item = self.grid.takeAt(0)
            if item.widget() is not None:
                item.widget().deleteLater()
        if self.button_group is not None:
            self.button_group.deleteLater()
        self.button_group = QtWidgets.QButtonGroup(self)
        self.button_group.setExclusive(True)

        cut = self.controller.cut(self.pass_number)
        if self.pass_number == 1:
            corner_text = "Offset ↓\nRepeat →"
            column_labels = [str(index) for index in range(1, 6)]
            row_labels = [f"{value:.2f}" for value in cut.offset_values]
            button_text = "V"
        elif self.pass_number == 2:
            corner_text = "Repeat ↓\nOvercut →"
            column_labels = [f"{value:.2f}" for value in cut.overcut_values]
            row_labels = [str(index) for index in range(1, 6)]
            button_text = "◇"
        else:
            corner_text = "Offset ↓\nOvercut →"
            column_labels = [f"{value:.2f}" for value in cut.overcut_values]
            row_labels = [f"{value:.2f}" for value in cut.offset_values]
            button_text = "V◇"

        corner = QtWidgets.QLabel(corner_text)
        corner.setAlignment(QtCore.Qt.AlignCenter)
        self.grid.addWidget(corner, 0, 0)
        for column, text in enumerate(column_labels, start=1):
            label = QtWidgets.QLabel(text)
            label.setAlignment(QtCore.Qt.AlignCenter)
            self.grid.addWidget(label, 0, column)
        for row, text in enumerate(row_labels, start=1):
            label = QtWidgets.QLabel(text)
            label.setAlignment(QtCore.Qt.AlignRight | QtCore.Qt.AlignVCenter)
            self.grid.addWidget(label, row, 0)
            for column in range(1, 6):
                button = QtWidgets.QPushButton(button_text)
                button.setCheckable(True)
                button.setMinimumSize(68, 50)
                font = button.font()
                font.setBold(True)
                font.setPointSize(font.pointSize() + 4)
                button.setFont(font)
                button.setToolTip(
                    f"Blade Offset {cut.offset_values[row - 1]:.2f} mm, "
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
        if self.pass_number == 1:
            text = f"Blade Offset: {selection.blade_offset:.2f} mm"
        elif self.pass_number == 2:
            text = (
                f"Blade Offset: {selection.blade_offset:.2f} mm (fixed)\n"
                f"Overcut: {selection.overcut:.2f} mm"
            )
        else:
            text = (
                f"Blade Offset: {selection.blade_offset:.2f} mm\n"
                f"Overcut: {selection.overcut:.2f} mm"
            )
        self.selection_label.setText(text)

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
        self.setSubTitle("Review the values and choose how to apply them.")
        layout = QtWidgets.QVBoxLayout(self)
        layout.addWidget(_heading("Final calibration"))
        self.summary = QtWidgets.QLabel()
        self.summary.setWordWrap(True)
        layout.addWidget(self.summary)
        layout.addSpacing(16)
        self.save_active = QtWidgets.QRadioButton("Save to Active Profile")
        self.save_new = QtWidgets.QRadioButton("Save as New Profile")
        self.session_only = QtWidgets.QRadioButton(
            "Apply for This Session Only"
        )
        self.save_active.setChecked(True)
        layout.addWidget(self.save_active)
        layout.addWidget(self.save_new)
        layout.addWidget(self.session_only)
        note = QtWidgets.QLabel(
            "Saved blade profiles enable Inkcut's Blade Offset and Overcut "
            "filters. Scale remains in the profile for generated calibration "
            "geometry and future job-scale integration."
        )
        note.setWordWrap(True)
        layout.addWidget(note)
        layout.addStretch(1)

    @property
    def save_mode(self) -> str:
        if self.session_only.isChecked():
            return "session"
        if self.save_new.isChecked():
            return "new"
        return "active"

    def initializePage(self):
        session = self.controller.session
        profile = self.controller.profile
        if session.final_selection is None:
            tool_values = (
                "<b>Blade Offset / Overcut</b><br>"
                "Not used for pen profiles<br><br>"
            )
        else:
            selection = session.final_selection
            tool_values = (
                f"<b>Blade Offset</b><br>{selection.blade_offset:.2f} mm"
                f"<br><br><b>Overcut</b><br>{selection.overcut:.2f} mm<br><br>"
            )
        self.summary.setText(
            f"<b>Profile</b><br>{profile.name}<br><br>"
            f"{tool_values}"
            f"<b>X Scale — width</b><br>"
            f"{scale_percent(session.final_x_scale):.2f}%"
            f"<br><br><b>Y Scale — height</b><br>"
            f"{scale_percent(session.final_y_scale):.2f}%"
        )


class CalibrationWizard(QtWidgets.QWizard):
    PROFILE = 0
    CUT1 = 1
    MEASURE1 = 2
    SELECT1 = 3
    CUT2 = 4
    MEASURE2 = 5
    SELECT2 = 6
    CUT3 = 7
    MEASURE3 = 8
    SELECT3 = 9
    COMPLETE = 10

    def __init__(self, workbench, repo_root, parent=None):
        super().__init__(parent)
        self.controller = CalibrationController(workbench, repo_root)
        self.setWindowTitle("Inkcut Calibration Wizard")
        self.setWizardStyle(QtWidgets.QWizard.ModernStyle)
        self.setMinimumSize(760, 680)
        self.setOption(QtWidgets.QWizard.NoBackButtonOnStartPage, True)
        self.setButtonText(QtWidgets.QWizard.CancelButton, "Cancel")
        self.setButtonText(QtWidgets.QWizard.NextButton, "Next")
        self.setButtonText(QtWidgets.QWizard.FinishButton, "Save Calibration")

        self.addPage(ProfilePage(self.controller, self))
        self.addPage(CutPage(self.controller, 1, self))
        self.addPage(MeasurementPage(self.controller, 1, self))
        self.addPage(SelectionPage(self.controller, 1, self))
        self.addPage(CutPage(self.controller, 2, self))
        self.addPage(MeasurementPage(self.controller, 2, self))
        self.addPage(SelectionPage(self.controller, 2, self))
        self.addPage(CutPage(self.controller, 3, self))
        self.addPage(MeasurementPage(self.controller, 3, self))
        self.addPage(SelectionPage(self.controller, 3, self))
        self.complete_page = CompletePage(self.controller, self)
        self.addPage(self.complete_page)

    def nextId(self):
        current = self.currentId()
        if not self.controller.uses_blade_calibration:
            if current == self.MEASURE1:
                return self.CUT2
            if current == self.MEASURE2:
                return self.CUT3
            if current == self.MEASURE3:
                return self.COMPLETE
        if current == self.COMPLETE:
            return -1
        return current + 1

    def accept(self):
        try:
            self.controller.save_calibration(self.complete_page.save_mode)
        except Exception as error:
            QtWidgets.QMessageBox.critical(
                self,
                "Could not save calibration",
                str(error),
            )
            return
        message = (
            "Calibration applied for this session."
            if self.complete_page.save_mode == "session"
            else "Calibration saved."
        )
        QtWidgets.QMessageBox.information(self, "Calibration", message)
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
