class AttendanceAppError(Exception):
    """Base exception for all expected application/validation errors."""

    def __init__(self, message: str, error_code: str = "APP_ERROR"):
        self.message = message
        self.error_code = error_code
        super().__init__(self.message)

class InavlidImageError(AttendanceAppError):
    def __init__(self, message: str = "Invalid or corrupted image file."):
        super().__init__(message, "INVALID_IMAGE")

class NoFaceDetectedError(AttendanceAppError):
    def __init__(self, message: str = "No face detected. Please face the camera clearly."):
        super().__init__(message, "NO_FACE_DETECTED")

class MultipleFaceDetectedError(AttendanceAppError):
    def __init__(self, message: str = "Multiple faces detected. Only one person should be in frame."):
        super().__init__(message, "MULTIPLE_FACES_DETECTED")

class FaceAlreadyRegisteredError(AttendanceAppError):
    def __init__(self, message: str = "Face already registered."):
        super().__init__(message, "FACE_ALREADY_REGISTERED")

class IDCardNotFoundError(AttendanceAppError):
    def __init__(self, message: str = "ID No. not found in the college ID-Card database."):
        super().__init__(message, "ID_CARD_NOT_FOUND")

class IDCardMismatchError(AttendanceAppError):
    def __init__(self, message: str = "Entered details do not match the college ID-Card record."):
        super().__init__(message, "ID_CARD_MISMATCH")

class StudentNotRegisteredError(AttendanceAppError):
    def __init__(self, message: str = "Student is not registered. Please complete first-time registered."):
        super().__init__(message, "STUDENT_NOT_REGISTERED")

class NameMismatchError(AttendanceAppError):
    def __init__(self, message: str = "Entered name does not match the registered ID record."):
        super().__init__(message, "NAME_MISMATCH")

class FaceMismatchError(AttendanceAppError):
    def __init__(self, message: str = "Face does not match the stored reference photo."):
        super().__init__(message, "FACE_MISMATCH")

class DuplicateAttendanceError(AttendanceAppError):
    def __init__(self, message: str = "Attendance has already been marked for today."):
        super().__init__(message, "DUPLICATE_ATTENDANCE")

class InvalidSessionCodeError(AttendanceAppError):
    def __init__(self, message: str = "Invalid or expired classroom session code."):
        super().__init__(message, "INVALID_SESSION_CODE")

class LocationRequiredError(AttendanceAppError):
        def __init__(self, message: str = "GPS location is required. Please enable browser location access."):
            super().__init__(message, "LOCATION_REQUIRED")
  
class LowLocationAccuracyError(AttendanceAppError):
    def __init__(self, message: str = "GPS signal is too weak. Turn on High Accuracy location and retry."):
        super().__init__(message, "LOW_GPS_ACCURACY")
  
class OutsideClassroomError(AttendanceAppError):
    def __init__(self, message: str = "You are outside the allowed classroom area."):
        super().__init__(message, "OUTSIDE_CLASSROOM")

class DatabaseServiceError(AttendanceAppError):
    def __init__(self, message: str = "Database error occurred. Please try again later."):
        super().__init__(message, "DATABASE_ERROR")

class AWSServiceError(AttendanceAppError):
    def __init__(self, message: str = "AWS service error occurred. please try again later."):
        super().__init__(message, "AWS_ERROR")


class AuthenticationError(AttendanceAppError):
    def __init__(self, message: str = "Invalid email or password."):
        super().__init__(message, "AUTH_FAILED")


class TeacherValidationError(AttendanceAppError):
    def __init__(self, message: str = "Invalid teacher account details."):
        super().__init__(message, "INVALID_TEACHER")