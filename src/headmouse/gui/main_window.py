"""The HeadMouse camera preview window."""

from PySide6.QtCore import QCameraPermission, QCoreApplication, QPermission, Qt
from PySide6.QtGui import QCloseEvent
from PySide6.QtMultimedia import (
    QCamera,
    QMediaCaptureSession,
    QMediaDevices,
)
from PySide6.QtMultimediaWidgets import QVideoWidget
from PySide6.QtWidgets import (
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)


class MainWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("HeadMouse")
        self.resize(960, 640)
        self.setMinimumSize(640, 480)
        self._camera: QCamera | None = None
        self._capture_session = QMediaCaptureSession(self)
        self._media_devices = QMediaDevices(self)

        root = QWidget()
        root.setObjectName("root")
        layout = QVBoxLayout(root)
        layout.setContentsMargins(32, 28, 32, 28)
        layout.setSpacing(22)

        header = QHBoxLayout()
        title_box = QVBoxLayout()
        title = QLabel("HeadMouse")
        title.setObjectName("title")
        subtitle = QLabel("Hands-free cursor control")
        subtitle.setObjectName("muted")
        title_box.addWidget(title)
        title_box.addWidget(subtitle)
        header.addLayout(title_box)
        header.addStretch()
        badge = QLabel("CURSOR CONTROL OFF")
        badge.setObjectName("badge")
        header.addWidget(badge)
        layout.addLayout(header)

        preview = QFrame()
        preview.setObjectName("preview")
        preview.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        preview_layout = QVBoxLayout(preview)
        preview_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._video_widget = QVideoWidget()
        self._video_widget.setObjectName("cameraPreview")
        self._video_widget.setMinimumSize(480, 270)
        self._video_widget.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self._capture_session.setVideoOutput(self._video_widget)
        self._camera_status = QLabel("Select a camera to start the preview.")
        self._camera_status.setObjectName("cameraStatus")
        self._camera_status.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._camera_status.setWordWrap(True)
        preview_layout.addWidget(self._video_widget)
        preview_layout.addWidget(self._camera_status)
        layout.addWidget(preview)

        camera_controls = QHBoxLayout()
        self._camera_selector = QComboBox()
        self._camera_selector.setObjectName("cameraSelector")
        self._refresh_button = QPushButton("Refresh cameras")
        self._refresh_button.setObjectName("refreshCameras")
        self._preview_button = QPushButton("Start preview")
        self._preview_button.setObjectName("togglePreview")
        self._preview_button.setEnabled(False)
        camera_controls.addWidget(self._camera_selector, 1)
        camera_controls.addWidget(self._refresh_button)
        camera_controls.addWidget(self._preview_button)
        layout.addLayout(camera_controls)

        footer = QLabel("CAMERA PREVIEW  ·  Tracking unavailable  ·  Mouse output unavailable")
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
            QVideoWidget#cameraPreview { background: #101720; }
            QComboBox, QPushButton {
                background: #263545; color: #edf3fa; border: 1px solid #455a70;
                border-radius: 8px; padding: 8px 12px;
            }
            QPushButton:disabled { color: #718096; }
            """
        )
        self._refresh_button.clicked.connect(self._refresh_cameras)
        self._preview_button.clicked.connect(self._toggle_preview)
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
        camera = self._camera
        if camera is None:
            return
        self._camera = None
        camera.stop()
        camera.deleteLater()
        self._camera_selector.setEnabled(self._camera_selector.count() > 0)
        self._preview_button.setText("Start preview")
        self._camera_status.setText("Camera preview stopped.")

    def _on_camera_active_changed(self, active: bool) -> None:
        if active:
            self._preview_button.setText("Stop preview")
            self._camera_selector.setEnabled(False)
            self._camera_status.setText("Camera preview is on.")
        elif self._camera is not None:
            self._camera_status.setText("Camera preview stopped.")
            self._preview_button.setText("Start preview")
            self._camera_selector.setEnabled(True)

    def _on_camera_error(self, error: QCamera.Error, error_string: str) -> None:
        del error
        self._stop_preview()
        self._camera_status.setText(f"Camera error: {error_string}")

    def closeEvent(self, event: QCloseEvent) -> None:
        self._stop_preview()
        super().closeEvent(event)
