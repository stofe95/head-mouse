"""The HeadMouse camera preview and tracking window."""

import sys
import time

from PySide6.QtCore import QCameraPermission, QCoreApplication, QPermission, QSizeF, Qt, QThread
from PySide6.QtGui import QCloseEvent, QGuiApplication, QKeySequence, QResizeEvent, QShortcut
from PySide6.QtMultimedia import (
    QCamera,
    QMediaCaptureSession,
    QMediaDevices,
    QVideoFrame,
    QVideoSink,
)
from PySide6.QtMultimediaWidgets import QGraphicsVideoItem
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFrame,
    QGraphicsScene,
    QGraphicsView,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from headmouse.gui.diagnostics import HeadPositionDiagnostics
from headmouse.gui.pong_window import PongWindow
from headmouse.input import MouseControlWorker
from headmouse.tracking import FaceSample, FaceTrackingWorker, TrackingError, default_model_path


class CameraPreview(QGraphicsView):
    """Display the video with an optional horizontal preview-only flip."""

    def __init__(self) -> None:
        super().__init__()
        scene = QGraphicsScene(self)
        self.setScene(scene)
        self._video = QGraphicsVideoItem()
        scene.addItem(self._video)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setFrameShape(QFrame.Shape.NoFrame)

    def video_sink(self) -> QVideoSink:
        return self._video.videoSink()

    def set_flipped(self, flipped: bool) -> None:
        self.resetTransform()
        if flipped:
            self.scale(-1, 1)

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        size = QSizeF(self.viewport().size())
        self._video.setSize(size)
        self.setSceneRect(0, 0, size.width(), size.height())


class MainWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("HeadMouse")
        self.resize(960, 760)
        self.setMinimumSize(640, 700)
        self._camera: QCamera | None = None
        self._capture_session = QMediaCaptureSession(self)
        self._media_devices = QMediaDevices(self)
        self._tracking_thread: QThread | None = None
        self._tracking_worker: FaceTrackingWorker | None = None
        self._cursor_thread: QThread | None = None
        self._cursor_worker: MouseControlWorker | None = None
        self._game_open = False
        self._pong = PongWindow(self)
        self._pong.closed.connect(self._on_game_closed)

        root = QWidget()
        root.setObjectName("root")
        layout = QVBoxLayout(root)
        layout.setContentsMargins(32, 28, 32, 28)
        layout.setSpacing(16)

        header = QHBoxLayout()
        title_box = QVBoxLayout()
        title = QLabel("HeadMouse")
        title.setObjectName("title")
        subtitle = QLabel("Camera-based head tracking")
        subtitle.setObjectName("muted")
        title_box.addWidget(title)
        title_box.addWidget(subtitle)
        header.addLayout(title_box)
        header.addStretch()
        badge = QLabel("CURSOR CONTROL OFF")
        badge.setObjectName("badge")
        self._cursor_badge = badge
        header.addWidget(badge)
        layout.addLayout(header)

        preview = QFrame()
        preview.setObjectName("preview")
        preview.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        preview_layout = QVBoxLayout(preview)
        preview_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._video_widget = CameraPreview()
        self._video_widget.setObjectName("cameraPreview")
        self._video_widget.setMinimumSize(480, 230)
        self._video_widget.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self._capture_session.setVideoSink(self._video_widget.video_sink())
        self._video_widget.video_sink().videoFrameChanged.connect(self._on_video_frame)
        self._camera_status = QLabel("Select a camera to start the preview.")
        self._camera_status.setObjectName("cameraStatus")
        self._camera_status.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._camera_status.setWordWrap(True)
        preview_layout.addWidget(self._video_widget)
        preview_layout.addWidget(self._camera_status)
        layout.addWidget(preview)

        self._diagnostics = HeadPositionDiagnostics()
        layout.addWidget(self._diagnostics)

        camera_controls = QHBoxLayout()
        self._camera_selector = QComboBox()
        self._camera_selector.setObjectName("cameraSelector")
        self._refresh_button = QPushButton("Refresh cameras")
        self._refresh_button.setObjectName("refreshCameras")
        self._preview_button = QPushButton("Start preview")
        self._preview_button.setObjectName("togglePreview")
        self._preview_button.setEnabled(False)
        self._tracking_button = QPushButton("Start tracking")
        self._tracking_button.setObjectName("toggleTracking")
        self._tracking_button.setEnabled(False)
        self._calibrate_button = QPushButton("Calibrate")
        self._calibrate_button.setObjectName("calibrateCursor")
        self._calibrate_button.setEnabled(False)
        self._cursor_button = QPushButton("Enable cursor control")
        self._cursor_button.setObjectName("toggleCursorControl")
        self._cursor_button.setEnabled(False)
        camera_controls.addWidget(self._camera_selector, 1)
        camera_controls.addWidget(self._refresh_button)
        camera_controls.addWidget(self._preview_button)
        camera_controls.addWidget(self._tracking_button)
        camera_controls.addWidget(self._calibrate_button)
        camera_controls.addWidget(self._cursor_button)
        layout.addLayout(camera_controls)

        gain_controls = QHBoxLayout()
        method_label = QLabel("Movement method")
        self._movement_method = QComboBox()
        self._movement_method.setObjectName("movementMethod")
        self._movement_method.addItem("Face position", "position")
        self._movement_method.addItem("Head rotation (yaw / pitch)", "rotation")
        method_label.setBuddy(self._movement_method)
        gain_controls.addWidget(method_label)
        gain_controls.addWidget(self._movement_method)
        mode_label = QLabel("Control mode")
        self._control_mode = QComboBox()
        self._control_mode.setObjectName("controlMode")
        self._control_mode.addItem("Velocity", "velocity")
        self._control_mode.addItem("Position", "position")
        self._control_mode.setToolTip(
            "Velocity: head offset sets cursor speed. "
            "Position: head offset sets the cursor's place on screen. Esc turns control off."
        )
        mode_label.setBuddy(self._control_mode)
        gain_controls.addWidget(mode_label)
        gain_controls.addWidget(self._control_mode)
        gain_label = QLabel("Cursor gain")
        self._gain_control = QDoubleSpinBox()
        self._gain_control.setObjectName("cursorGain")
        self._gain_control.setRange(0.1, 100.0)
        self._gain_control.setDecimals(1)
        self._gain_control.setSingleStep(0.5)
        self._gain_control.setSuffix("×")
        self._gain_control.setValue(1.0)
        self._gain_control.setToolTip("Increase gain to move the cursor faster or farther.")
        gain_label.setBuddy(self._gain_control)
        gain_controls.addWidget(gain_label)
        gain_controls.addWidget(self._gain_control)
        gain_controls.addStretch()
        layout.addLayout(gain_controls)

        filter_controls = QHBoxLayout()
        filter_label = QLabel("Position filter")
        self._position_filter = QComboBox()
        self._position_filter.setObjectName("positionFilter")
        self._position_filter.addItem("None", "none")
        self._position_filter.addItem("One Euro", "one_euro")
        self._position_filter.setToolTip("Smooth tracking samples in position control mode.")
        filter_label.setBuddy(self._position_filter)
        filter_controls.addWidget(filter_label)
        filter_controls.addWidget(self._position_filter)
        self._flip_preview = QCheckBox("Flip preview horizontally")
        self._flip_preview.setObjectName("flipPreview")
        self._flip_preview.setToolTip(
            "Flip the preview only; tracking and cursor direction stay unchanged."
        )
        filter_controls.addWidget(self._flip_preview)
        filter_controls.addStretch()
        self._pong_button = QPushButton("Play Pong")
        self._pong_button.setObjectName("playPong")
        self._pong_button.setToolTip("Play Pong with your head. Cursor control is turned off.")
        filter_controls.addWidget(self._pong_button)
        layout.addLayout(filter_controls)

        self._tracking_status = QLabel("Head tracking is off.")
        self._tracking_status.setObjectName("trackingStatus")
        self._tracking_status.setWordWrap(True)
        layout.addWidget(self._tracking_status)

        footer = QLabel("CAMERA PREVIEW  ·  Head tracking available  ·  Mouse output opt-in")
        footer.setObjectName("muted")
        footer.setWordWrap(True)
        layout.addWidget(footer)

        self.setCentralWidget(root)
        self.setStyleSheet(
            """
            QWidget#root { background: #101720; color: #edf3fa; }
            QLabel#title { font-size: 26px; font-weight: 700; }
            QLabel#muted { color: #a7b6c8; font-size: 13px; }
            QLabel#badge {
                background: #263545; color: #d7e5f4; border-radius: 12px;
                padding: 8px 12px; font-size: 11px; font-weight: 700;
            }
            QFrame#preview {
                background: #172330; border: 1px solid #344556; border-radius: 14px;
            }
            QLabel#cameraStatus { color: #a7b6c8; font-size: 13px; }
            QGraphicsView#cameraPreview { background: #101720; }
            QComboBox, QDoubleSpinBox, QPushButton {
                background: #263545; color: #edf3fa; border: 1px solid #455a70;
                border-radius: 8px; padding: 8px 12px;
            }
            QPushButton:disabled { color: #718096; }
            """
        )
        self._refresh_button.clicked.connect(self._refresh_cameras)
        self._preview_button.clicked.connect(self._toggle_preview)
        self._tracking_button.clicked.connect(self._toggle_tracking)
        self._calibrate_button.clicked.connect(self._calibrate_cursor)
        self._cursor_button.clicked.connect(self._toggle_cursor_control)
        self._gain_control.valueChanged.connect(self._set_cursor_gain)
        self._movement_method.currentIndexChanged.connect(self._on_movement_method_changed)
        self._control_mode.currentIndexChanged.connect(self._on_control_mode_changed)
        self._position_filter.currentIndexChanged.connect(self._on_position_filter_changed)
        self._flip_preview.toggled.connect(self._video_widget.set_flipped)
        self._pong_button.clicked.connect(self._open_pong)
        self._stop_shortcut = QShortcut(QKeySequence(Qt.Key.Key_Escape), self)
        self._stop_shortcut.activated.connect(self._disable_cursor_control)
        self._media_devices.videoInputsChanged.connect(self._refresh_cameras)
        self._refresh_cameras()

    def _refresh_cameras(self) -> None:
        selected_id = self._camera_selector.currentData()
        cameras = QMediaDevices.videoInputs()
        self._camera_selector.clear()
        for camera in cameras:
            self._camera_selector.addItem(camera.description(), camera.id())

        if selected_id is not None:
            selected_index = self._camera_selector.findData(selected_id)
        else:
            default_id = QMediaDevices.defaultVideoInput().id()
            selected_index = self._camera_selector.findData(default_id)
        if selected_index >= 0:
            self._camera_selector.setCurrentIndex(selected_index)

        has_cameras = self._camera_selector.count() > 0
        self._camera_selector.setEnabled(has_cameras and self._camera is None)
        self._preview_button.setEnabled(has_cameras or self._camera is not None)
        self._tracking_button.setEnabled(
            self._camera is not None and self._camera.isActive() and self._tracking_thread is None
        )
        if self._camera is None:
            if has_cameras:
                self._camera_status.setText("Camera ready. Start the preview when you're ready.")
            else:
                self._camera_status.setText(
                    "No cameras found. Connect a camera and refresh the device list."
                )

    def _toggle_preview(self) -> None:
        if self._camera is not None:
            self._stop_preview()
            return

        application = QCoreApplication.instance()
        if application is None:
            self._camera_status.setText("Unable to request camera permission.")
            return
        permission = QCameraPermission()
        if application.checkPermission(permission) == Qt.PermissionStatus.Granted:
            self._start_preview()
        else:
            self._camera_status.setText("Waiting for camera permission…")
            application.requestPermission(permission, self, self._on_camera_permission)

    def _on_camera_permission(self, permission: QPermission) -> None:
        if permission.status() == Qt.PermissionStatus.Granted:
            self._start_preview()
        else:
            self._camera_status.setText(
                "Camera permission was denied. Allow access in system settings and try again."
            )

    def _start_preview(self) -> None:
        camera_id = self._camera_selector.currentData()
        camera_device = next(
            (device for device in QMediaDevices.videoInputs() if device.id() == camera_id),
            None,
        )
        if camera_device is None:
            self._camera_status.setText(
                "The selected camera is no longer available. Refresh the device list."
            )
            self._refresh_cameras()
            return

        camera = QCamera(camera_device, self)
        camera.errorOccurred.connect(self._on_camera_error)
        camera.activeChanged.connect(self._on_camera_active_changed)
        self._camera = camera
        self._capture_session.setCamera(camera)
        self._camera_status.setText("Starting camera preview…")
        camera.start()

    def _stop_preview(self) -> None:
        self._stop_tracking()
        camera = self._camera
        if camera is None:
            return
        self._camera = None
        camera.stop()
        camera.deleteLater()
        self._camera_selector.setEnabled(self._camera_selector.count() > 0)
        self._preview_button.setText("Start preview")
        self._camera_status.setText("Camera preview stopped.")

    def _toggle_tracking(self) -> None:
        if self._tracking_worker is not None:
            self._stop_tracking()
            return
        if self._camera is None or not self._camera.isActive():
            return

        try:
            model_path = default_model_path()
        except TrackingError as exc:
            self._tracking_status.setText(f"Tracking error: {exc}")
            return

        thread = QThread(self)
        worker = FaceTrackingWorker(model_path)
        worker.moveToThread(thread)
        thread.started.connect(worker.start)
        worker.statusChanged.connect(self._tracking_status.setText)
        worker.sampleChanged.connect(self._on_tracking_sample)
        worker.finished.connect(thread.quit, Qt.ConnectionType.DirectConnection)
        thread.finished.connect(worker.deleteLater)
        thread.finished.connect(self._on_tracking_finished)
        thread.finished.connect(thread.deleteLater)
        self._tracking_thread = thread
        self._tracking_worker = worker

        cursor_thread = QThread(self)
        cursor_worker = MouseControlWorker(gain=self._gain_control.value())
        cursor_worker.set_position_mode(self._control_mode.currentData() == "position")
        cursor_worker.set_position_filter(self._position_filter.currentData())
        cursor_worker.moveToThread(cursor_thread)
        cursor_thread.started.connect(cursor_worker.start)
        cursor_worker.statusChanged.connect(self._tracking_status.setText)
        cursor_worker.stateChanged.connect(self._on_cursor_state_changed)
        cursor_worker.calibrationChanged.connect(self._diagnostics.set_neutral)
        cursor_worker.cursorDiagnosticsChanged.connect(self._diagnostics.set_cursor_output)
        cursor_worker.cursorTargetChanged.connect(self._diagnostics.set_cursor_target)
        cursor_worker.finished.connect(cursor_thread.quit, Qt.ConnectionType.DirectConnection)
        cursor_thread.finished.connect(cursor_worker.deleteLater)
        cursor_thread.finished.connect(self._on_cursor_finished)
        cursor_thread.finished.connect(cursor_thread.deleteLater)
        self._cursor_thread = cursor_thread
        self._cursor_worker = cursor_worker

        self._tracking_button.setText("Stop tracking")
        self._tracking_button.setEnabled(True)
        self._calibrate_button.setEnabled(False)
        self._cursor_button.setEnabled(False)
        self._tracking_status.setText("Starting head tracking…")
        cursor_thread.start()
        thread.start()

    def _stop_tracking(self) -> None:
        cursor_worker = self._cursor_worker
        if cursor_worker is not None:
            cursor_worker.request_stop()
        worker = self._tracking_worker
        if worker is None:
            return
        self._tracking_button.setEnabled(False)
        self._tracking_status.setText("Stopping head tracking…")
        worker.request_stop()

    def _on_tracking_sample(self, sample: FaceSample | None) -> None:
        cursor_worker = self._cursor_worker
        rotation_mode = self._movement_method.currentData() == "rotation"
        coordinates = (
            None if sample is None else (sample.rotation if rotation_mode else sample.position)
        )
        if cursor_worker is not None:
            cursor_worker.submit_pose(
                coordinates is not None,
                coordinates[0] if coordinates is not None else 0.0,
                coordinates[1] if coordinates is not None else 0.0,
            )
        if self._game_open:
            self._pong.submit_sample(coordinates)
        if coordinates is not None:
            x, y = coordinates
            self._diagnostics.set_position(x, y)
            description = (
                "normalized yaw/pitch" if rotation_mode else "normalized camera coordinates"
            )
            self._tracking_status.setText(f"Face detected at x={x:.2f}, y={y:.2f} ({description}).")
            if cursor_worker is not None:
                self._calibrate_button.setEnabled(True)
                if cursor_worker.calibrated:
                    self._cursor_button.setEnabled(not self._game_open)
        else:
            self._diagnostics.clear_position()
            message = (
                "Head tracking is active; head rotation unavailable."
                if sample is not None and rotation_mode
                else "Head tracking is active; no face detected."
            )
            self._tracking_status.setText(message)
            self._calibrate_button.setEnabled(False)
            if cursor_worker is not None:
                cursor_worker.disable("Cursor control stopped: tracking data unavailable.")

    def _on_movement_method_changed(self) -> None:
        self._diagnostics.set_rotation_mode(self._movement_method.currentData() == "rotation")
        self._calibrate_button.setEnabled(False)
        self._cursor_button.setEnabled(False)
        if self._cursor_worker is not None:
            self._cursor_worker.reset_calibration()
        self._pong.reset_input()

    def _open_pong(self) -> None:
        if self._cursor_button.text() == "Disable cursor control":
            self._disable_cursor_control()
        self._game_open = True
        self._cursor_button.setEnabled(False)
        self._pong.show()
        self._pong.raise_()
        self._pong.activateWindow()

    def _on_game_closed(self) -> None:
        self._game_open = False
        self._cursor_button.setEnabled(
            self._cursor_worker is not None and self._cursor_worker.calibrated
        )

    def _on_tracking_finished(self) -> None:
        self._pong.submit_sample(None)
        self._tracking_worker = None
        self._tracking_thread = None
        self._tracking_button.setText("Start tracking")
        self._tracking_button.setEnabled(self._camera is not None and self._camera.isActive())
        self._calibrate_button.setEnabled(False)
        self._cursor_button.setEnabled(False)
        self._cursor_badge.setText("CURSOR CONTROL OFF")
        if self._tracking_status.text() == "Stopping head tracking…":
            self._tracking_status.setText("Head tracking stopped.")

    def _calibrate_cursor(self) -> None:
        worker = self._cursor_worker
        if worker is not None:
            worker.calibrate()

    def _set_cursor_gain(self, gain: float) -> None:
        worker = self._cursor_worker
        if worker is not None:
            worker.set_gain(gain)

    def _toggle_cursor_control(self) -> None:
        worker = self._cursor_worker
        if worker is None or self._game_open:
            return
        if self._cursor_button.text() == "Disable cursor control":
            worker.disable()
        else:
            self._update_screen_area(worker)
            worker.enable()

    def _disable_cursor_control(self) -> None:
        if self._cursor_worker is not None:
            self._cursor_worker.disable()

    def _on_control_mode_changed(self) -> None:
        if self._cursor_worker is not None:
            self._cursor_worker.set_position_mode(self._control_mode.currentData() == "position")

    def _on_position_filter_changed(self) -> None:
        if self._cursor_worker is not None:
            self._cursor_worker.set_position_filter(self._position_filter.currentData())

    @staticmethod
    def _update_screen_area(worker: MouseControlWorker) -> None:
        screen = QGuiApplication.primaryScreen()
        if screen is None:
            return
        area = screen.geometry()
        # macOS mouse coordinates are logical points; elsewhere they are physical pixels.
        ratio = 1.0 if sys.platform == "darwin" else screen.devicePixelRatio()
        worker.set_screen_area(
            area.x(), area.y(), round(area.width() * ratio), round(area.height() * ratio)
        )

    def _on_cursor_state_changed(self, state: str) -> None:
        if state == "enabled":
            self._cursor_badge.setText("CURSOR CONTROL ON")
            self._cursor_button.setText("Disable cursor control")
            self._cursor_button.setEnabled(True)
            self._calibrate_button.setEnabled(False)
        elif state == "calibrated":
            self._cursor_badge.setText("CURSOR CONTROL OFF")
            self._cursor_button.setText("Enable cursor control")
            self._cursor_button.setEnabled(not self._game_open)
            self._calibrate_button.setEnabled(True)
        elif state == "unavailable":
            self._cursor_badge.setText("CURSOR CONTROL UNAVAILABLE")
            self._cursor_button.setText("Enable cursor control")
            self._cursor_button.setEnabled(False)
            self._calibrate_button.setEnabled(False)
        else:
            self._cursor_badge.setText("CURSOR CONTROL OFF")
            self._cursor_button.setText("Enable cursor control")
            self._cursor_button.setEnabled(False)
            self._calibrate_button.setEnabled(False)
            self._diagnostics.set_cursor_output(0.0, 0.0, 0, 0)

    def _on_cursor_finished(self) -> None:
        self._cursor_worker = None
        self._cursor_thread = None
        self._diagnostics.clear_neutral()
        self._diagnostics.set_cursor_output(0.0, 0.0, 0, 0)
        self._calibrate_button.setEnabled(False)
        self._cursor_button.setEnabled(False)
        self._cursor_badge.setText("CURSOR CONTROL OFF")

    def _on_video_frame(self, frame: QVideoFrame) -> None:
        worker = self._tracking_worker
        if worker is None:
            return
        image = frame.toImage()
        if not image.isNull():
            worker.submit_frame(image.copy(), time.monotonic_ns() // 1_000_000)

    def _on_camera_active_changed(self, active: bool) -> None:
        if active:
            self._preview_button.setText("Stop preview")
            self._camera_selector.setEnabled(False)
            self._tracking_button.setEnabled(self._tracking_thread is None)
            self._camera_status.setText("Camera preview is on.")
        elif self._camera is not None:
            self._camera_status.setText("Camera preview stopped.")
            self._preview_button.setText("Start preview")
            self._camera_selector.setEnabled(True)
            self._tracking_button.setEnabled(False)

    def _on_camera_error(self, error: QCamera.Error, error_string: str) -> None:
        del error
        self._stop_preview()
        self._camera_status.setText(f"Camera error: {error_string}")

    def closeEvent(self, event: QCloseEvent) -> None:
        self._pong.close()
        self._stop_preview()
        if self._tracking_thread is not None:
            self._tracking_thread.wait()
        if self._cursor_thread is not None:
            self._cursor_thread.wait()
        super().closeEvent(event)
