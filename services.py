import hashlib
import hmac
import io
import logging
import os
import re
import math
import secrets
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import boto3
from botocore.exceptions import BotoCoreError, ClientError
from dotenv import load_dotenv
from PIL import Image, UnidentifiedImageError
from pymongo import ASCENDING, MongoClient
from pymongo.errors import DuplicateKeyError, PyMongoError

from exceptions import (
    AuthenticationError,
    AWSServiceError,
    DatabaseServiceError,
    DuplicateAttendanceError,
    FaceAlreadyRegisteredError,
    FaceMismatchError,
    IDCardMismatchError,
    IDCardNotFoundError,
    InavlidImageError,
    MultipleFaceDetectedError,
    NameMismatchError,
    NoFaceDetectedError,
    StudentNotRegisteredError,
    TeacherValidationError,
    InvalidSessionCodeError,
    LocationRequiredError,
    LowLocationAccuracyError,
    OutsideClassroomError,
)

load_dotenv(override=True)
try:
    IST = ZoneInfo("Asia/Kolkata")
except ZoneInfoNotFoundError:
    IST = timezone(timedelta(hours=5, minutes=30))

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s %(message)s",
)
logger = logging.getLogger("attendance_services")

def normalize_text(value: str) -> str:
    return " ".join(value.strip().lower().split())


def hash_password(password: str) -> str:
    salt = secrets.token_hex(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), 100_000)
    return f"{salt}${dk.hex()}"


def verify_password(password: str, stored_hash: str) -> bool:
    try:
        salt, expected_hex = stored_hash.split("$", 1)
    except ValueError:
        return False
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), 100_000)
    return hmac.compare_digest(dk.hex(), expected_hex)

def sanitize_external_id(id_no: str) -> str:
    """AWS Rekognition ExternalImageId allows only [a-zA-Z0-9_.\\-:]+"""
    return re.sub(r"[^a-zA-Z0-9_.\-:]", "_", id_no.strip())

def prepare_jpeg_bytes(raw_bytes: bytes, max_size: int = 1280) -> bytes:
    """Validate, resize and convert camera/upload images to JPEG under Rekognition's 5MB limit."""
    try:
        img = Image.open(io.BytesIO(raw_bytes))
        img = img.convert("RGB")
        img.thumbnail((max_size, max_size))
        out = io.BytesIO()
        img.save(out, format="JPEG", quality=90)
        return out.getvalue()
    except (UnidentifiedImageError, OSError) as exc:
        logger.warning("Invalid image upload: %s", exc)
        raise InavlidImageError("Could not read image. Please upload or capture a valid photo.") from exc

def haversine_meters(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6371000.0
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi, dlambda = math.radians(lat2 - lat1), math.radians(lon2 - lon1)
    a = math.sin(dphi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2) ** 2
    return 2 * r * math.atan2(math.sqrt(a), math.sqrt(1 - a))

class AttendanceService:
    def __init__(self):
        mongo_uri = os.getenv("MONGO_URI")
        db_name = os.getenv("MONGO_DB_NAME", "face_attendance_db")
        self.s3_bucket = os.getenv("AWS_S3_BUCKET")
        self.collection_id = os.getenv("REKOGNITION_COLLECTION_ID", "registered-students-faces")
        self.similarity_threshold = float(os.getenv("FACE_SIMILARITY_THRESHOLD", "90.0"))
        aws_region = os.getenv("AWS_REGION", "ap-south-1")

        if not mongo_uri or not self.s3_bucket:
            raise RuntimeError("MONGO_URI and AWS_S3_BUCKET must be configured in .env")

        try:
            self.mongo_client = MongoClient(mongo_uri, serverSelectionTimeoutMS=5000, tz_aware=True)
            self.mongo_client.admin.command("ping")
            self.db = self.mongo_client[db_name]
            self.id_cards = self.db["id_cards"]
            self.registered_students = self.db["registered_students"]
            self.attendance_logs = self.db["attendance_logs"]
            self.class_sessions = self.db["class_sessions"]
            self.teachers = self.db["teachers"]
            self.teacher_sessions = self.db["teacher_sessions"]
            self._ensure_indexes()
        except PyMongoError as exc:
            logger.exception("MongoDB connection failed")
            raise DatabaseServiceError("Failed to connect to MongoDB Atlas.") from exc

        try:
            self.s3 = boto3.client("s3", region_name=aws_region)
            self.rekognition = boto3.client("rekognition", region_name=aws_region)
            self._ensure_rekognition_collection()
        except (ClientError, BotoCoreError) as exc:
            logger.exception("AWS initialisation failed")
            raise AWSServiceError(f"Failed to initialize AWS S3 / Rekognition: {exc}") from exc

    def _ensure_indexes(self) -> None:
        self.id_cards.create_index([("id_no", ASCENDING)], unique=True)
        self.registered_students.create_index([("id_no", ASCENDING)], unique=True)
        self.teachers.create_index([("email", ASCENDING)], unique=True)
        self.teacher_sessions.create_index([("token_hash", ASCENDING)], unique=True)
        self.teacher_sessions.create_index([("expires_at", ASCENDING)], expireAfterSeconds=0)
        self.attendance_logs.create_index(
            [("id_no", ASCENDING), ("date", ASCENDING), ("period", ASCENDING), ("subject", ASCENDING)],
            unique=True,
        )

    def _ensure_rekognition_collection(self) -> None:
        try:
            self.rekognition.create_collection(CollectionId=self.collection_id)
            logger.info("Created Rekognition collection: %s", self.collection_id)
        except ClientError as exc:
            if exc.response["Error"]["Code"] != "ResourceAlreadyExistsException":
                raise

    def _validate_single_face(self, image_bytes: bytes) -> None:
        try:
            resp = self.rekognition.detect_faces(
                Image={"Bytes": image_bytes},
                Attributes=["DEFAULT"],
            )
        except (ClientError, BotoCoreError) as exc:
            logger.exception("Rekognition detect_faces falied")
            raise AWSServiceError("Face detection failed on AWS Rekognition.") from exc
        faces = resp.get("FaceDetails", [])
        if len(faces) == 0:
            raise NoFaceDetectedError()
        if len(faces) > 1:
            raise MultipleFaceDetectedError()

    def _upload_to_s3(self, key: str, image_bytes: bytes) -> str:
        try:
            self.s3.put_object(
                Bucket=self.s3_bucket,
                Key=key,
                Body=image_bytes,
                ContentType="image/jpeg",
            )
            return key
        except (ClientError, BotoCoreError) as exc:
            logger.exception("S3 upload failed for key %s", key)
            raise AWSServiceError("Failed to upload photo to AWS S3.") from exc

    def _compare_s3_with_bytes(self, s3_key: str, target_bytes: bytes) -> float:
        try:
            resp = self.rekognition.compare_faces(
                SourceImage={"S3Object": {"Bucket": self.s3_bucket, "Name": s3_key}},
                TargetImage={"Bytes": target_bytes},
                SimilarityThreshold=self.similarity_threshold,
            )
        except ClientError as exc:
            code = exc.response["Error"]["Code"]
            if code == "InvalidParameterException":
                raise NoFaceDetectedError("Could not detect a clear face in one of the photos.") from exc
            logger.exception("Rekognition compare_faces failed")
            raise AWSServiceError("Face comparison failed on AWS Rekognition.") from exc
        except BotoCoreError as exc:
            logger.exception("Rekognition compare_faces failed")
            raise AWSServiceError("AWS network error during face comparison.") from exc

        matches = resp.get("FaceMatches", [])
        if not matches:
            return 0.0
        return float(matches[0]["Similarity"])

    #1. COLLEGE ADMIN: ADD OFFICIAL ID-CARD RECORD

    def add_college_id_card(
        self,
        id_no: str,
        name: str,
        department: str,
        batch: str,
        email: str,
        raw_photo_bytes: bytes,
    ) -> None:
        id_no_clean = id_no.strip().upper()
        if not all([id_no_clean, name.strip(), department.strip(), batch.strip(), email.strip()]):
            raise IDCardMismatchError("All ID-Card fields are required.")

        photo_bytes = prepare_jpeg_bytes(raw_photo_bytes)
        self._validate_single_face(photo_bytes)

        s3_key = f"id_cards/{sanitize_external_id(id_no_clean)}.jpg"
        self._upload_to_s3(s3_key, photo_bytes)

        doc = {
            "id_no": id_no_clean,
            "name": name.strip(),
            "department": department.strip(),
            "batch": batch.strip(),
            "email": email.strip().lower(),
            "id_card_s3_key": s3_key,
            "updated_at": datetime.now(timezone.utc),
        }


        try:
            self.id_cards.update_one(
                {"id_no": id_no_clean},
                {"$set": doc},
                upsert=True,
            )
        except PyMongoError as exc:
            logger.exception("Failed to save ID-card record")
            raise DatabaseServiceError("Could not save ID-Card record to MongoDB Atlas.") from exc

    def list_id_cards(self, search: str = "", limit: int = 200) -> list[dict]:
        """List saved college ID-card records filtered by ID number or student name."""
        term = search.strip()
        query: dict = {}
        if term:
            rx = {"$regex": re.escape(term), "$options": "i"}
            query = {"$or": [{"id_no": rx}, {"name": rx}]}
        try:
            return list(
                self.id_cards.find(query, {"_id": 0}).sort("id_no", ASCENDING).limit(limit)
            )
        except PyMongoError as exc:
            logger.exception("Failed to list ID-card records")
            raise DatabaseServiceError("Could not load ID-Card records from MongoDB Atlas.") from exc

    def delete_id_card(self, id_no: str) -> bool:
        """Delete a college ID-card record and its stored S3 photo."""
        id_no_clean = id_no.strip().upper()
        if not id_no_clean:
            return False
        try:
            doc = self.id_cards.find_one({"id_no": id_no_clean}, {"_id": 0, "id_card_s3_key": 1})
            if not doc:
                return False
            s3_key = doc.get("id_card_s3_key", "")
            if s3_key:
                try:
                    self.s3.delete_object(Bucket=self.s3_bucket, Key=s3_key)
                except (ClientError, BotoCoreError) as exc:
                    logger.warning("Failed to delete S3 ID photo %s: %s", s3_key, exc)
            res = self.id_cards.delete_one({"id_no": id_no_clean})
            self.registered_students.delete_one({"id_no": id_no_clean})
            return res.deleted_count > 0
        except PyMongoError as exc:
            logger.exception("Failed to delete ID-card record")
            raise DatabaseServiceError("Could not delete ID-Card record from MongoDB Atlas.") from exc

    #2. STUDENT: FIRST-TIME FACE REGISTRATION

    def register_first_time_student(
        self,
        id_no: str,
        name: str,
        raw_camera_bytes: bytes,
    ) -> dict:
        id_no_clean = id_no.strip().upper()
        if not id_no_clean or not name.strip():
            raise IDCardMismatchError("Please enter both your ID No. and Name.")

        live_bytes = prepare_jpeg_bytes(raw_camera_bytes)
        self._validate_single_face(live_bytes)

        # Check-1: Is this ID already registered ?
        try:
            if self.registered_students.find_one({"id_no": id_no_clean}):
                raise FaceAlreadyRegisteredError("Face already registered for this ID No.")
        except PyMongoError as exc:
            raise DatabaseServiceError("Database lookup failed.") from exc

        # Check-2: Is this face already registered in the Rekognition collection ?
        try:
            search_resp = self.rekognition.search_faces_by_image(
                CollectionId=self.collection_id,
                Image={"Bytes": live_bytes},
                FaceMatchThreshold=self.similarity_threshold,
                MaxFaces=1,
            )
            if search_resp.get("FaceMatches"):
                raise FaceAlreadyRegisteredError("Face already registered.")
        except FaceAlreadyRegisteredError:
            raise
        except (ClientError, BotoCoreError) as exc:
            logger.exception("Rekognition search_faces_by_image failed")
            raise AWSServiceError("Failed to check duplicate faces on AWS Rekognition.") from exc

        # Check 3: Verify against the college-entered ID-Card database (ID No. + Name)
        try:
            id_card = self.id_cards.find_one({"id_no": id_no_clean})
        except PyMongoError as exc:
            raise DatabaseServiceError("Failed to query ID-Card database.") from exc

        if not id_card:
            raise IDCardNotFoundError(f"ID No. '{id_no_clean}' not found in college ID-Card database.")

        if normalize_text(name) != normalize_text(id_card["name"]):
            raise IDCardMismatchError("Entered Name does not match the college ID-Card record.")

        similarity = self._compare_s3_with_bytes(id_card["id_card_s3_key"], live_bytes)
        if similarity < self.similarity_threshold:
            raise FaceMismatchError("Live camera face does not match the official college ID-Card photo.")

        # All checks passed -> Save real-time photo to S3 & index in Rekognition
        ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        ext_id = sanitize_external_id(id_no_clean)
        realtime_s3_key = f"realtime_faces/{ext_id}/{ts}.jpg"
        self._upload_to_s3(realtime_s3_key, live_bytes)

        try:
            index_resp = self.rekognition.index_faces(
                CollectionId=self.collection_id,
                Image={"S3Object": {"Bucket": self.s3_bucket, "Name": realtime_s3_key}},
                ExternalImageId=ext_id,
                MaxFaces=1,
                DetectionAttributes=["DEFAULT"],
            )
            face_records = index_resp.get("FaceRecords", [])
            if not face_records:
                raise NoFaceDetectedError("Could not index face. Please retake photo.")
            face_id = face_records[0]["Face"]["FaceId"]
        except NoFaceDetectedError:
            raise
        except (ClientError, BotoCoreError) as exc:
            logger.exception("Rekognition index_faces failed")
            raise AWSServiceError("Faile dto register face in AWS Rekognition.") from exc

        student_doc = {
            "id_no": id_no_clean,
            "name": id_card["name"],
            "department": id_card["department"],
            "batch": id_card["batch"],
            "email": id_card["email"],
            "rekognition_face_id": face_id,
            "last_realtime_s3_key": realtime_s3_key,
            "registered_at": datetime.now(timezone.utc),
            "updated_at": datetime.now(timezone.utc),
        }

        try:
            self.registered_students.insert_one(student_doc)
        except DuplicateKeyError as exc:
            raise FaceAlreadyRegisteredError("Face already registered for this ID No.") from exc
        except PyMongoError as exc:
            logger.exception("Failed to insert registered student")
            raise DatabaseServiceError("Could not save registration to MongoDB Atlas.") from exc

        return {"id_no": id_no_clean, "name": id_card["name"], "similarity": round(similarity, 2)}

    #3. STUDENT: RETURNING ATTENDANCE (LAST REAL-TIME PHOTO + NAME)

    # 3. TEACHER ACCOUNTS & SESSION MANAGEMENT

    def create_teacher(self, name: str, email: str, department: str, password: str) -> dict:
        name_clean = name.strip()
        email_clean = email.strip().lower()
        dept_clean = department.strip()
        if not all([name_clean, email_clean, dept_clean]) or "@" not in email_clean:
            raise TeacherValidationError("Valid Name, Email, and Department are required.")
        if len(password) < 6:
            raise TeacherValidationError("Teacher password must be at least 6 characters.")

        doc = {
            "name": name_clean,
            "email": email_clean,
            "department": dept_clean,
            "password_hash": hash_password(password),
            "updated_at": datetime.now(timezone.utc),
        }
        try:
            self.teachers.update_one({"email": email_clean}, {"$set": doc}, upsert=True)
        except PyMongoError as exc:
            logger.exception("Failed to save teacher account")
            raise DatabaseServiceError("Could not save teacher account to MongoDB Atlas.") from exc

        return {"name": name_clean, "email": email_clean, "department": dept_clean}

    def list_teachers(self, search: str = "", limit: int = 200) -> list[dict]:
        """List saved teacher accounts without exposing password hashes."""
        term = search.strip()
        query: dict = {}
        if term:
            rx = {"$regex": re.escape(term), "$options": "i"}
            query = {"$or": [{"name": rx}, {"email": rx}, {"department": rx}]}
        try:
            return list(
                self.teachers.find(query, {"_id": 0, "password_hash": 0})
                .sort("name", ASCENDING)
                .limit(limit)
            )
        except PyMongoError as exc:
            logger.exception("Failed to list teacher accounts")
            raise DatabaseServiceError("Could not load teacher accounts from MongoDB Atlas.") from exc

    def delete_teacher(self, email: str) -> bool:
        """Delete a teacher account and revoke any active login sessions."""
        email_clean = email.strip().lower()
        if not email_clean:
            return False
        try:
            self.teacher_sessions.delete_many({"email": email_clean})
            res = self.teachers.delete_one({"email": email_clean})
            return res.deleted_count > 0
        except PyMongoError as exc:
            logger.exception("Failed to delete teacher account")
            raise DatabaseServiceError("Could not delete teacher account from MongoDB Atlas.") from exc

    def authenticate_teacher(self, email: str, password: str) -> dict:
        email_clean = email.strip().lower()
        if not email_clean or not password:
            raise AuthenticationError("Please enter both Teacher Email and Password.")
        try:
            teacher = self.teachers.find_one({"email": email_clean})
        except PyMongoError as exc:
            raise DatabaseServiceError("Failed to verify teacher login.") from exc

        if not teacher or not verify_password(password, teacher.get("password_hash", "")):
            raise AuthenticationError("Invalid teacher email or password.")

        return {
            "name": teacher["name"],
            "email": teacher["email"],
            "department": teacher["department"],
        }

    def create_teacher_session(self, email: str, days: int = 30) -> str:
        raw_token = secrets.token_urlsafe(32)
        token_hash = hashlib.sha256(raw_token.encode("utf-8")).hexdigest()
        now = datetime.now(timezone.utc)
        try:
            self.teacher_sessions.insert_one({
                "token_hash": token_hash,
                "email": email.strip().lower(),
                "created_at": now,
                "expires_at": now + timedelta(days=days),
            })
        except PyMongoError as exc:
            logger.exception("Failed to create teacher session token")
            raise DatabaseServiceError("Could not persist teacher login.") from exc
        return raw_token

    def get_teacher_by_session_token(self, raw_token: str) -> dict | None:
        if not raw_token or not isinstance(raw_token, str):
            return None
        token_hash = hashlib.sha256(raw_token.encode("utf-8")).hexdigest()
        try:
            sess = self.teacher_sessions.find_one({
                "token_hash": token_hash,
                "expires_at": {"$gt": datetime.now(timezone.utc)},
            })
            if not sess:
                return None
            teacher = self.teachers.find_one({"email": sess["email"]})
            if not teacher:
                return None
            return {
                "name": teacher["name"],
                "email": teacher["email"],
                "department": teacher["department"],
            }
        except PyMongoError:
            return None

    def revoke_teacher_session(self, raw_token: str) -> None:
        if not raw_token:
            return
        token_hash = hashlib.sha256(raw_token.encode("utf-8")).hexdigest()
        try:
            self.teacher_sessions.delete_one({"token_hash": token_hash})
        except PyMongoError:
            pass

    def create_class_session(
            self, subject: str, period: str, class_lat: float, class_lon: float,
            radius_meters: float = 60.0, ttl_seconds: int = 60, teacher_email: str = "",
            room: str = "Campus", subject_title: str = "",
        ) -> dict:
            subject_clean = subject.strip().upper() or "GENERAL"
            period_clean = period.strip()
            title_clean = subject_title.strip() or subject_clean
            room_clean = room.strip() or "Campus"
            code = f"{secrets.randbelow(1_000_000):06d}"
            now = datetime.now(timezone.utc)
            session_doc = {
                "code": code, "subject": subject_clean, "subject_title": title_clean,
                "room": room_clean, "period": period_clean,
                "teacher_email": teacher_email.strip().lower(),
                "class_lat": float(class_lat), "class_lon": float(class_lon),
                "radius_meters": float(radius_meters),
                "created_at": now, "expires_at": now + timedelta(seconds=ttl_seconds),
            }
            try:
                self.class_sessions.delete_many({"subject": subject_clean, "period": period_clean})          
                self.class_sessions.insert_one(session_doc)
            except PyMongoError as exc:
                raise DatabaseServiceError("Could not start class session.") from exc
            return session_doc

    def get_active_session(self) -> dict | None:
        try:
            now = datetime.now(timezone.utc)
            return self.class_sessions.find_one(
                {"expires_at": {"$gt": now}},
                {"_id": 0},
                sort=[("created_at", -1)],
            )
        except PyMongoError:
            return None

    def get_student_summary(self, id_no: str) -> dict | None:
        id_clean = id_no.strip().upper()
        if not id_clean:
            return None
        try:
            card = self.id_cards.find_one({"id_no": id_clean}, {"_id": 0, "id_no": 1, "name": 1})
            if card:
                return {"id_no": card["id_no"], "name": card["name"], "registered": True}
        except PyMongoError:
            return None
        return None

    def _presign_photo(self, s3_key: str, expires_in: int = 3600) -> str | None:
        if not s3_key:
            return None
        try:
            return self.s3.generate_presigned_url(
                "get_object",
                Params={"Bucket": self.s3_bucket, "Name": s3_key},
                ExpiresIn=expires_in,
            )
        except (ClientError, BotoCoreError):
            return None
  
    def _verify_session_and_location(
        self, session_code: str, student_lat: float | None,
            student_lon: float | None, gps_accuracy: float | None,
    ) -> dict:
        code_clean = session_code.strip()
        if not code_clean:
            raise InvalidSessionCodeError("Please enter the live classroom session code.")
        try:
            session = self.class_sessions.find_one({"code": code_clean})
        except PyMongoError as exc:
            raise DatabaseServiceError("Failed to verify session code.") from exc
  
        if not session or session["expires_at"] < datetime.now(timezone.utc):
            raise InvalidSessionCodeError("Classroom code is invalid or expired. Check the board.")      
        if student_lat is None or student_lon is None:
            raise LocationRequiredError()
  
        max_acc = float(os.getenv("MAX_GPS_ACCURACY_METERS", "150")) 
        if gps_accuracy is not None and gps_accuracy > max_acc:
            raise LowLocationAccuracyError(f"GPS accuracy is {gps_accuracy:.0f}m (needs <= {max_acc:.0f}m).")
  
        dist = haversine_meters(float(student_lat), float(student_lon), session["class_lat"],     
        session["class_lon"])
        if dist > session["radius_meters"]: 
            raise OutsideClassroomError(f"Outside classroom: {dist:.0f}m away (allowed: {session['radius_meters']:.0f}m).")
        return {"subject": session["subject"], "period": session["period"], "distance_m": round(dist, 1)}
  
    def mark_attendance(
        self, id_no: str, name: str, raw_camera_bytes: bytes, session_code: str,
        student_lat: float | None, student_lon: float | None, gps_accuracy: float | None,
    ) -> dict:
        id_no_clean = id_no.strip().upper()
        if not id_no_clean or not name.strip():
            raise IDCardMismatchError("Please enter both your ID No. and Name.")

        info = self._verify_session_and_location(session_code, student_lat, student_lon, gps_accuracy)
        subject, period = info["subject"], info["period"]

        live_bytes = prepare_jpeg_bytes(raw_camera_bytes)
        self._validate_single_face(live_bytes)

        try:
            id_card = self.id_cards.find_one({"id_no": id_no_clean})
        except PyMongoError as exc:
            raise DatabaseServiceError("Failed to query ID-Card database.") from exc
        if not id_card:
            raise IDCardNotFoundError(f"ID No. '{id_no_clean}' not found in college ID-Card database.")
        if normalize_text(name) != normalize_text(id_card["name"]):
            raise IDCardMismatchError("Entered Name does not match the college ID-Card record.")

        now_utc = datetime.now(timezone.utc)
        today_str = datetime.now(IST).strftime("%Y-%m-%d")

        try:
            if self.attendance_logs.find_one({"id_no": id_no_clean, "date": today_str, "period": period, "subject": subject}):
                raise DuplicateAttendanceError(f"Attendance already marked for {subject} ({period}) on {today_str}.")
        except PyMongoError as exc:
            raise DatabaseServiceError("Failed to check existing attendance.") from exc

        similarity = self._compare_s3_with_bytes(id_card["id_card_s3_key"], live_bytes)
        if similarity < self.similarity_threshold:
            raise FaceMismatchError("Live face does not match the official college ID-Card photo.")

        new_key = f"realtime_faces/{sanitize_external_id(id_no_clean)}/{now_utc.strftime('%Y%m%dT%H%M%SZ')}.jpg"
        self._upload_to_s3(new_key, live_bytes)

        try:
            self.attendance_logs.insert_one({
                "id_no": id_no_clean, "name": id_card["name"], "date": today_str,
                "period": period, "subject": subject, "distance_m": info["distance_m"],
                "marked_at": now_utc, "similarity": round(similarity, 2),
                "photo_s3_key": new_key, "status": "Present",
            })
        except DuplicateKeyError as exc:
            raise DuplicateAttendanceError(f"Attendance already marked for {subject} ({period}) on {today_str}.") from exc
        except PyMongoError as exc:
            raise DatabaseServiceError("Could not record attendance in MongoDB Atlas.") from exc

        time_ist = now_utc.astimezone(IST).strftime("%H:%M")
        return {
            "id_no": id_no_clean, "name": id_card["name"], "date": today_str,
            "time_ist": time_ist, "subject": subject, "period": period,
            "similarity": round(similarity, 2), "distance_m": info["distance_m"],
        }

    def get_recent_checkins(self, limit: int = 6) -> tuple[list[dict], int]:
        try:
            total = self.attendance_logs.count_documents({})
            docs = list(self.attendance_logs.find({}, {"_id": 0}).sort("marked_at", -1).limit(limit))
        except PyMongoError:
            return [], 0

        today_ist = datetime.now(IST).date()
        items = []
        for d in docs:
            marked = d.get("marked_at")
            when_label = d.get("date", "")
            if isinstance(marked, datetime):
                ist_dt = marked.astimezone(IST)
                if ist_dt.date() == today_ist:
                    when_label = f"Today, {ist_dt.strftime('%H:%M')}"
                elif (today_ist - ist_dt.date()).days == 1:
                    when_label = f"Yesterday, {ist_dt.strftime('%I:%M %p')}"
                else:
                    when_label = ist_dt.strftime("%d %b, %I:%M %p")
            items.append({
                "id_no": d.get("id_no", ""),
                "name": d.get("name", ""),
                "subject": d.get("subject", ""),
                "period": d.get("period", ""),
                "when": when_label,
                "status": d.get("status", "Present"),
                "photo_url": self._presign_photo(d.get("photo_s3_key", "")),
            })
        return items, total

    def get_attendance_logs(self, subject: str | None = None, limit: int = 100) -> list[dict]:
        query = {"subject": subject.strip().upper()} if subject and subject.strip() else {}              
        try:
            return list(self.attendance_logs.find(query, {"_id": 0}).sort("marked_at", -1).limit(limit)) 
        except PyMongoError as exc:
            raise DatabaseServiceError("Could not fetch attendance logs.") from exc