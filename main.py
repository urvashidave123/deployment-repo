import os
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from typing import Optional

import jwt
from bson import ObjectId
from dotenv import load_dotenv
from fastapi import Depends, FastAPI, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, Field
from pymongo import MongoClient
from pymongo.errors import DuplicateKeyError, PyMongoError
from pwdlib import PasswordHash

# .env is for local development only. Jenkins supplies environment variables in Docker.
load_dotenv()
MONGODB_URL = os.getenv("MONGODB_URL")
JWT_SECRET_KEY = os.getenv("JWT_SECRET_KEY")
JWT_ALGORITHM = os.getenv("JWT_ALGORITHM", "HS256")
JWT_EXPIRY_MINUTES = int(os.getenv("JWT_EXPIRY_MINUTES", "30"))
DATABASE_NAME = os.getenv("DATABASE_NAME", "college_db")

if not MONGODB_URL:
    raise RuntimeError("MONGODB_URL is missing. Configure it as an environment variable.")
if not JWT_SECRET_KEY or len(JWT_SECRET_KEY) < 32:
    raise RuntimeError("JWT_SECRET_KEY is missing or too short. Use at least 32 characters.")
if JWT_ALGORITHM != "HS256":
    raise RuntimeError("This teaching application currently supports only HS256.")

client = MongoClient(MONGODB_URL, serverSelectionTimeoutMS=10000, connectTimeoutMS=10000)
db = client[DATABASE_NAME]
students_collection = db["students"]
users_collection = db["users"]
password_hasher = PasswordHash.recommended()
bearer_scheme = HTTPBearer()

@asynccontextmanager
async def lifespan(app: FastAPI):
    """Check MongoDB connectivity and create a unique username index."""
    try:
        client.admin.command("ping")
        users_collection.create_index("username", unique=True)
    except PyMongoError as exc:
        client.close()
        raise RuntimeError("Cannot connect to MongoDB. Check URL and Atlas network access.") from exc
    yield
    client.close()

app = FastAPI(title="Student Management API", version="1.0.0", lifespan=lifespan)

class UserInput(BaseModel):
    username: str = Field(min_length=3, max_length=50)
    password: str = Field(min_length=8, max_length=128)

class StudentInput(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    age: int = Field(gt=0, le=120)
    course: Optional[str] = Field(default=None, max_length=100)

def student_response(document: dict) -> dict:
    document["id"] = str(document.pop("_id"))
    return document

@app.get("/")
def home():
    return {"message": "Student Management API is running", "docs": "/docs"}

@app.get("/health")
def health():
    return {"status": "healthy"}

@app.get("/ready")
def readiness():
    try:
        client.admin.command("ping")
        return {"status": "ready", "database": "connected"}
    except PyMongoError:
        raise HTTPException(status_code=503, detail="Database is not available")

@app.post("/register", status_code=status.HTTP_201_CREATED)
def register(user: UserInput):
    hashed_password = password_hasher.hash(user.password)
    try:
        users_collection.insert_one({"username": user.username, "password": hashed_password})
    except DuplicateKeyError:
        raise HTTPException(status_code=409, detail="Username already exists")
    except PyMongoError:
        raise HTTPException(status_code=503, detail="Database operation failed")
    return {"message": "Registration successful"}

@app.post("/login")
def login(user: UserInput):
    try:
        existing_user = users_collection.find_one({"username": user.username})
    except PyMongoError:
        raise HTTPException(status_code=503, detail="Database operation failed")
    if existing_user is None or not password_hasher.verify(user.password, existing_user["password"]):
        raise HTTPException(status_code=401, detail="Username or password is incorrect")
    expires_at = datetime.now(timezone.utc) + timedelta(minutes=JWT_EXPIRY_MINUTES)
    token = jwt.encode({"sub": existing_user["username"], "exp": expires_at}, JWT_SECRET_KEY, algorithm=JWT_ALGORITHM)
    return {"message": "Login successful", "access_token": token, "token_type": "bearer"}

def get_current_user(credentials: HTTPAuthorizationCredentials = Depends(bearer_scheme)):
    try:
        payload = jwt.decode(credentials.credentials, JWT_SECRET_KEY, algorithms=[JWT_ALGORITHM])
        username = payload.get("sub")
        if not username:
            raise HTTPException(status_code=401, detail="Invalid token: username is missing")
    except jwt.ExpiredSignatureError:
        raise HTTPException(status_code=401, detail="Token expired. Please log in again.")
    except jwt.InvalidTokenError:
        raise HTTPException(status_code=401, detail="Invalid authentication token")
    try:
        user = users_collection.find_one({"username": username})
    except PyMongoError:
        raise HTTPException(status_code=503, detail="Database operation failed")
    if user is None:
        raise HTTPException(status_code=401, detail="User no longer exists")
    return user

@app.post("/students", status_code=status.HTTP_201_CREATED)
def create_student(student: StudentInput, current_user: dict = Depends(get_current_user)):
    try:
        result = students_collection.insert_one(student.model_dump())
    except PyMongoError:
        raise HTTPException(status_code=503, detail="Could not save student")
    return {"message": "Student registered successfully", "id": str(result.inserted_id)}

@app.get("/students")
def get_students(current_user: dict = Depends(get_current_user)):
    try:
        return [student_response(record) for record in students_collection.find()]
    except PyMongoError:
        raise HTTPException(status_code=503, detail="Could not retrieve students")

@app.get("/students/{student_id}")
def get_student_by_id(student_id: str, current_user: dict = Depends(get_current_user)):
    if not ObjectId.is_valid(student_id):
        raise HTTPException(status_code=400, detail="Invalid student ID")
    try:
        record = students_collection.find_one({"_id": ObjectId(student_id)})
    except PyMongoError:
        raise HTTPException(status_code=503, detail="Database operation failed")
    if record is None:
        raise HTTPException(status_code=404, detail="Student not found")
    return student_response(record)

@app.put("/students/{student_id}")
def update_student(student_id: str, student: StudentInput, current_user: dict = Depends(get_current_user)):
    if not ObjectId.is_valid(student_id):
        raise HTTPException(status_code=400, detail="Invalid student ID")
    try:
        result = students_collection.update_one({"_id": ObjectId(student_id)}, {"$set": student.model_dump()})
    except PyMongoError:
        raise HTTPException(status_code=503, detail="Database operation failed")
    if result.matched_count == 0:
        raise HTTPException(status_code=404, detail="Student not found")
    return {"message": "Student updated successfully"}

@app.delete("/students/{student_id}")
def delete_student(student_id: str, current_user: dict = Depends(get_current_user)):
    if not ObjectId.is_valid(student_id):
        raise HTTPException(status_code=400, detail="Invalid student ID")
    try:
        result = students_collection.delete_one({"_id": ObjectId(student_id)})
    except PyMongoError:
        raise HTTPException(status_code=503, detail="Database operation failed")
    if result.deleted_count == 0:
        raise HTTPException(status_code=404, detail="Student not found")
    return {"message": "Student deleted successfully"}
