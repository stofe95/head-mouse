"""The Phase 1 application shell."""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QMainWindow,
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
        preview_title = QLabel("Camera preview")
        preview_title.setObjectName("previewTitle")
        preview_title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        preview_detail = QLabel("Camera and face tracking are coming in a later phase.")
        preview_detail.setObjectName("muted")
        preview_detail.setAlignment(Qt.AlignmentFlag.AlignCenter)
        preview_detail.setWordWrap(True)
        preview_layout.addWidget(preview_title)
        preview_layout.addWidget(preview_detail)
        layout.addWidget(preview)

        footer = QLabel("FOUNDATION PREVIEW  ·  Tracking unavailable  ·  Mouse output unavailable")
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
            QLabel#previewTitle { font-size: 20px; font-weight: 600; }
            """
        )
