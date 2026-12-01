from PyQt6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QLabel, 
                             QPushButton, QFrame, QLineEdit, QMessageBox)
from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtGui import QFont
from datetime import datetime
from firebase_config import get_firestore_client

class LoginView(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setup_ui()
        
        # Initialize Firebase
        try:
            self.db = get_firestore_client()
        except Exception as e:
            print(f"Firebase initialization error: {str(e)}")
            self.db = None
            
        # Initialize session
        self.session = {}
        
    def setup_ui(self):
        """Setup the login view UI."""
        # Create main layout
        main_layout = QHBoxLayout(self)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(0)
        
        # Create banner side
        banner_side = QFrame()
        banner_side.setObjectName("bannerSide")
        banner_layout = QVBoxLayout(banner_side)
        
        # Add quiz header and info
        college_header = QFrame()
        college_header.setObjectName("collegeHeader")
        header_layout = QHBoxLayout(college_header)
        
        college_info = QVBoxLayout()
        college_name = QLabel("Freshers Day IT Quiz")
        college_name.setObjectName("collegeName")
        society_name = QLabel("Participant Registration & Quiz Portal")
        society_name.setObjectName("societyName")
        college_info.addWidget(college_name)
        college_info.addWidget(society_name)
        header_layout.addLayout(college_info)
        
        banner_layout.addWidget(college_header)
        
        # Add exam info
        exam_info = QFrame()
        exam_info.setObjectName("examInfo")
        info_layout = QVBoxLayout(exam_info)
        
        duration_label = QLabel("Duration: 2 hours")
        duration_label.setObjectName("durationLabel")
        pattern_label = QLabel("Question Pattern: Multiple Choice")
        pattern_label.setObjectName("patternLabel")
        
        info_layout.addWidget(duration_label)
        info_layout.addWidget(pattern_label)
        banner_layout.addWidget(exam_info)
        
        # Add credentials
        credentials = QFrame()
        credentials.setObjectName("credentials")
        cred_layout = QVBoxLayout(credentials)
        
        cred_label = QLabel("Credentials")
        cred_label.setObjectName("credLabel")
        cred_layout.addWidget(cred_label)
        
        banner_layout.addWidget(credentials)
        
        # Create login side
        login_side = QFrame()
        login_side.setObjectName("loginSide")
        login_layout = QVBoxLayout(login_side)
        
        # Add form
        form = QFrame()
        form.setObjectName("loginForm")
        form_layout = QVBoxLayout(form)
        
        # Add form fields
        self.name_input = QLineEdit()
        self.name_input.setPlaceholderText("Name")
        self.class_input = QLineEdit()
        self.class_input.setPlaceholderText("Class")
        self.augs_id_input = QLineEdit()
        self.augs_id_input.setPlaceholderText("AUGS ID")
        self.section_input = QLineEdit()
        self.section_input.setPlaceholderText("Section")
        
        form_layout.addWidget(self.name_input)
        form_layout.addWidget(self.class_input)
        form_layout.addWidget(self.augs_id_input)
        form_layout.addWidget(self.section_input)
        
        # Add submit button
        submit_btn = QPushButton("Start IT Quiz")
        submit_btn.setObjectName("submitBtn")
        submit_btn.clicked.connect(self.handle_submit)
        form_layout.addWidget(submit_btn)
        
        login_layout.addWidget(form)
        
        # Add important notices
        notices = QFrame()
        notices.setObjectName("notices")
        notices_layout = QVBoxLayout(notices)
        
        notice_label = QLabel("Important Notices")
        notice_label.setObjectName("noticeLabel")
        notices_layout.addWidget(notice_label)
        
        login_layout.addWidget(notices)
        
        # Add views to main layout
        main_layout.addWidget(banner_side)
        main_layout.addWidget(login_side)
        
        # Set layout proportions
        main_layout.setStretch(0, 1)  # Banner side
        main_layout.setStretch(1, 1)  # Login side
        
    def handle_submit(self):
        """Handle form submission."""
        try:
            # Get form data
            name = self.name_input.text().strip()
            student_class = self.class_input.text().strip()
            augs_id = self.augs_id_input.text().strip()
            section = self.section_input.text().strip()
            
            # Validate required fields
            if not all([name, student_class, augs_id, section]):
                QMessageBox.warning(self, "Validation Error", "Please fill in all fields")
                return
            
            # Create student data
            student_data = {
                'name': name,
                'studentClass': student_class,
                'augsId': augs_id,
                'section': section,
                'exam_date': datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            }
            
            # Store data in Firebase
            try:
                student_ref = self.db.collection('students').document()
                student_id = student_ref.id
                student_ref.set(student_data)
                
                # Store student_id in session
                self.session['student_id'] = student_id
                
                # Switch to exam view
                if hasattr(self.parent(), 'show_exam'):
                    self.parent().show_exam()
                else:
                    QMessageBox.critical(self, "Error", "Failed to navigate to exam view")
                    
            except Exception as e:
                QMessageBox.critical(self, "Database Error", f"Failed to save student data: {str(e)}")
                
        except Exception as e:
            QMessageBox.critical(self, "Error", f"An error occurred: {str(e)}")
            
    def adjust_responsive_layout(self):
        """Adjust layout based on screen size."""
        # Get screen size
        screen = self.screen()
        if screen:
            size = screen.size()
            width = size.width()
            height = size.height()
            
            # Adjust for mobile screens
            if width < 768:
                # Stack banner and login vertically
                layout = self.layout()
                if layout:
                    layout.setDirection(QVBoxLayout.Direction.TopToBottom)
                    
                # Adjust form field sizes
                for widget in self.findChildren(QLineEdit):
                    widget.setFixedWidth(int(width * 0.8))
                    
                # Adjust font sizes
                self.adjust_fonts()
            else:
                # Side by side layout
                layout = self.layout()
                if layout:
                    layout.setDirection(QHBoxLayout.Direction.LeftToRight)
                    
    def adjust_fonts(self):
        """Adjust font sizes based on screen size."""
        screen = self.screen()
        if screen:
            width = screen.size().width()
            
            # Base font size
            base_size = 12 if width < 768 else 14
            
            # Adjust labels
            for label in self.findChildren(QLabel):
                font = label.font()
                font.setPointSize(base_size)
                label.setFont(font)
                
            # Adjust input fields
            for input_field in self.findChildren(QLineEdit):
                font = input_field.font()
                font.setPointSize(base_size)
                input_field.setFont(font)
                
            # Adjust button
            for button in self.findChildren(QPushButton):
                font = button.font()
                font.setPointSize(base_size)
                button.setFont(font) 