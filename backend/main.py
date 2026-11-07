
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

app = FastAPI(
    title="AI Website Accessibility Auditor",
    description="An API for scanning websites for accessibility issues.",
    version="1.0.0"
)

# Allow our React frontend to communicate with this backend.
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/")
def home():
    return {
        "message": "Welcome to the AI Website Accessibility Auditor API"
    }


@app.get("/health")
def health_check():
    return {
        "status": "healthy",
        "service": "accessibility-auditor-backend"
    }
