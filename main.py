from __future__ import annotations

import os
import uuid
import csv
import io
import json
from datetime import datetime, timedelta
from typing import List, Optional, Tuple

from dotenv import load_dotenv
from fastapi import FastAPI, UploadFile, File, Form, HTTPException, Depends, Header, Response
from fastapi.middleware.cors import CORSMiddleware
from jose import jwt, JWTError
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import Column, DateTime, Integer, String, Text, create_engine, func
from sqlalchemy.orm import declarative_base, sessionmaker


# -------------------------
# App setup (ONE app only)
# -------------------------
app = FastAPI(title="Retrofit SaaS + Service MVP API")

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "https://thermasure-homes.web.app",
        "https://thermasure-homes.firebaseapp.com",
        "http://localhost:3000",
        "http://127.0.0.1:3000",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Load environment variables from .env (MVP admin auth)
load_dotenv()


# -------------------------
# Database setup (SQLite)
# -------------------------
DB_URL = "sqlite:///./app.db"
UPLOAD_DIR = os.path.join(os.path.dirname(__file__), "uploads")
os.makedirs(UPLOAD_DIR, exist_ok=True)

engine = create_engine(DB_URL, connect_args={"check_same_thread": False})
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)
Base = declarative_base()


# -------------------------
# Database models
# -------------------------
class Lead(Base):
    __tablename__ = "leads"
    id = Column(Integer, primary_key=True, index=True)
    created_at = Column(DateTime, default=datetime.utcnow)

    name = Column(String, nullable=False)
    email = Column(String, nullable=False)
    phone = Column(String, nullable=True)
    role = Column(String, nullable=False)  # landlord / tenant / other
    postcode = Column(String, nullable=False)

    epc_rating = Column(String, nullable=True)       # A-G
    property_type = Column(String, nullable=True)    # flat/house/other
    bedrooms = Column(String, nullable=True)

    message = Column(Text, nullable=True)


class FinanceCheck(Base):
    __tablename__ = "finance_checks"
    id = Column(Integer, primary_key=True, index=True)
    created_at = Column(DateTime, default=datetime.utcnow)

    name = Column(String, nullable=False)
    email = Column(String, nullable=False)
    landlord_type = Column(String, nullable=False)   # individual/company
    property_count = Column(String, nullable=False)  # 1 / 2-5 / 6-20 / 20+
    estimated_value_band = Column(String, nullable=False)  # <150k / 150-300k / 300-600k / 600k+
    rental_income_band = Column(String, nullable=False)    # <1k / 1-2k / 2-5k / 5k+
    epc_rating = Column(String, nullable=True)
    credit_self_declared = Column(String, nullable=False)  # good/ok/not_sure
    decision = Column(String, nullable=False)              # likely_eligible / needs_review / not_eligible
    notes = Column(Text, nullable=True)


class GrantCheck(Base):
    __tablename__ = "grant_checks"
    id = Column(Integer, primary_key=True, index=True)
    created_at = Column(DateTime, default=datetime.utcnow)

    name = Column(String, nullable=False)
    email = Column(String, nullable=False)
    postcode = Column(String, nullable=False)

    tenure = Column(String, nullable=False)  # owner / private_rent / social / other
    property_type = Column(String, nullable=True)  # house/flat/other
    epc_rating = Column(String, nullable=True)     # A-G
    household_income_band = Column(String, nullable=False)  # <30k / 30-60k / 60k+
    receives_benefits = Column(String, nullable=False)      # yes/no/not_sure
    heating_type = Column(String, nullable=True)            # gas/electric/oil/other
    desired_measures = Column(String, nullable=True)        # semicolon-separated

    outcome = Column(Text, nullable=False)                  # JSON text


class WarrantyClaim(Base):
    __tablename__ = "warranty_claims"
    id = Column(Integer, primary_key=True, index=True)
    created_at = Column(DateTime, default=datetime.utcnow)

    name = Column(String, nullable=False)
    email = Column(String, nullable=False)
    phone = Column(String, nullable=True)
    postcode = Column(String, nullable=False)
    job_reference = Column(String, nullable=True)
    issue_category = Column(String, nullable=False)  # insulation/damp/heating/controls/other
    urgency = Column(String, nullable=False)         # low/medium/high
    description = Column(Text, nullable=False)
    attachment_paths = Column(Text, nullable=True)   # semicolon-separated file paths
    status = Column(String, nullable=False, default="submitted")  # submitted/in_review/resolved/closed


Base.metadata.create_all(bind=engine)


# -------------------------
# Pydantic schemas
# -------------------------
class LeadIn(BaseModel):
    name: str = Field(min_length=2, max_length=100)
    email: EmailStr
    phone: Optional[str] = Field(default=None, max_length=40)
    role: str = Field(pattern="^(landlord|tenant|other)$")
    postcode: str = Field(min_length=3, max_length=12)
    epc_rating: Optional[str] = Field(default=None, pattern="^[A-Ga-g]$")
    property_type: Optional[str] = Field(default=None, max_length=40)
    bedrooms: Optional[str] = Field(default=None, max_length=10)
    message: Optional[str] = Field(default=None, max_length=2000)


class LeadOut(BaseModel):
    id: int
    created_at: datetime
    name: str
    email: EmailStr
    phone: Optional[str]
    role: str
    postcode: str
    epc_rating: Optional[str]
    property_type: Optional[str]
    bedrooms: Optional[str]
    message: Optional[str]

    class Config:
        from_attributes = True


class FinanceCheckIn(BaseModel):
    name: str = Field(min_length=2, max_length=100)
    email: EmailStr
    landlord_type: str = Field(pattern="^(individual|company)$")
    property_count: str = Field(pattern=r"^(1|2-5|6-20|20\+)$")
    estimated_value_band: str = Field(pattern=r"^(<150k|150-300k|300-600k|600k\+)$")
    rental_income_band: str = Field(pattern=r"^(<1k|1-2k|2-5k|5k\+)$")
    epc_rating: Optional[str] = Field(default=None, pattern="^[A-Ga-g]$")
    credit_self_declared: str = Field(pattern="^(good|ok|not_sure)$")


class FinanceCheckOut(BaseModel):
    id: int
    created_at: datetime
    name: str
    email: EmailStr
    landlord_type: str
    property_count: str
    estimated_value_band: str
    rental_income_band: str
    epc_rating: Optional[str]
    credit_self_declared: str
    decision: str
    notes: Optional[str]

    class Config:
        from_attributes = True


class GrantCheckIn(BaseModel):
    name: str = Field(min_length=2, max_length=100)
    email: EmailStr
    postcode: str = Field(min_length=3, max_length=12)

    tenure: str = Field(pattern=r"^(owner|private_rent|social|other)$")
    property_type: Optional[str] = Field(default=None, max_length=40)
    epc_rating: Optional[str] = Field(default=None, pattern="^[A-Ga-g]$")
    household_income_band: str = Field(pattern=r"^(<30k|30-60k|60k\+)$")
    receives_benefits: str = Field(pattern=r"^(yes|no|not_sure)$")
    heating_type: Optional[str] = Field(default=None, max_length=30)
    desired_measures: Optional[List[str]] = Field(default=None, max_length=20)


class GrantScheme(BaseModel):
    code: str
    name: str
    confidence: str  # likely / possible
    reason: str


class GrantCheckOut(BaseModel):
    id: int
    created_at: datetime
    name: str
    email: EmailStr
    postcode: str
    tenure: str
    property_type: Optional[str]
    epc_rating: Optional[str]
    household_income_band: str
    receives_benefits: str
    heating_type: Optional[str]
    desired_measures: Optional[List[str]]

    schemes: List[GrantScheme]
    notes: str

    class Config:
        from_attributes = True


class PredictIn(BaseModel):
    epc_rating: str = Field(pattern="^[A-Ga-g]$")
    property_type: Optional[str] = Field(default=None, max_length=40)
    bedrooms: Optional[int] = Field(default=None, ge=0, le=20)


class PredictOut(BaseModel):
    risk_score: int
    predicted_epc_uplift: str
    estimated_cost_gbp: Tuple[int, int]
    top_measures: List[str]


class WarrantyClaimOut(BaseModel):
    id: int
    created_at: datetime
    name: str
    email: EmailStr
    phone: Optional[str]
    postcode: str
    job_reference: Optional[str]
    issue_category: str
    urgency: str
    description: str
    attachment_paths: Optional[str]
    status: str

    class Config:
        from_attributes = True


class EstimatorLeadIn(BaseModel):
    epc_rating: str = Field(pattern="^[A-Ga-g]$")
    property_type: Optional[str] = Field(default=None, max_length=40)
    bedrooms: Optional[int] = Field(default=None, ge=0, le=20)

    risk_score: Optional[int] = None
    predicted_epc_uplift: Optional[str] = None
    cost_min: Optional[int] = None
    cost_max: Optional[int] = None


# -------------------------
# Admin auth (MVP)
# -------------------------
ADMIN_EMAIL = os.getenv("ADMIN_EMAIL", "admin@example.com").lower()
ADMIN_PASSWORD = os.getenv("ADMIN_PASSWORD", "Admin123!")
JWT_SECRET = os.getenv("ADMIN_JWT_SECRET", "CHANGE_ME_SUPER_SECRET")
JWT_ALG = "HS256"


class AdminLoginIn(BaseModel):
    email: EmailStr
    password: str


def create_token(email: str) -> str:
    payload = {
        "role": "admin",
        "email": email.lower(),
        "iat": int(datetime.utcnow().timestamp()),
    }
    return jwt.encode(payload, JWT_SECRET, algorithm=JWT_ALG)


def require_admin(authorization: str = Header(None)):
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Missing token")
    token = authorization.split(" ", 1)[1].strip()
    try:
        payload = jwt.decode(token, JWT_SECRET, algorithms=[JWT_ALG])
    except JWTError:
        raise HTTPException(status_code=401, detail="Invalid token")
    if payload.get("role") != "admin":
        raise HTTPException(status_code=401, detail="Invalid token")
    return payload


# -------------------------
# Health
# -------------------------
@app.get("/health")
def health():
    return {"ok": True}


@app.post("/api/admin/login")
def admin_login(body: AdminLoginIn):
    if body.email.lower() != ADMIN_EMAIL or body.password != ADMIN_PASSWORD:
        raise HTTPException(status_code=401, detail="Invalid credentials")
    return {"access_token": create_token(body.email), "token_type": "bearer"}


# -------------------------
# Business logic
# -------------------------
def finance_decision(p: FinanceCheckIn) -> tuple[str, str]:
    score = 0
    score += {"good": 3, "ok": 2, "not_sure": 1}[p.credit_self_declared]
    score += {"<1k": 1, "1-2k": 2, "2-5k": 3, "5k+": 4}[p.rental_income_band]
    score += {"1": 1, "2-5": 2, "6-20": 3, "20+": 4}[p.property_count]
    score += {"<150k": 1, "150-300k": 2, "300-600k": 3, "600k+": 4}[p.estimated_value_band]
    if p.epc_rating and p.epc_rating.upper() in ["F", "G"]:
        score -= 1

    if score >= 12:
        return ("likely_eligible", "Pre-check suggests you are likely eligible. Next step: book a call and share property details.")
    if score >= 9:
        return ("needs_review", "Pre-check suggests we need a quick review. Next step: book a call and share supporting details.")
    return ("needs_review", "Pre-check suggests we need a quick review. Next step: book a call and share supporting details.")


def predict_estimate(p: PredictIn) -> PredictOut:
    epc = p.epc_rating.upper()
    base = {"A": 10, "B": 15, "C": 25, "D": 45, "E": 60, "F": 75, "G": 90}.get(epc, 55)
    t = (p.property_type or "").lower()
    if "flat" in t:
        base += 5
    elif "house" in t or "detached" in t or "semi" in t:
        base += 10
    else:
        base += 8
    if p.bedrooms is not None:
        base += 5 if p.bedrooms <= 2 else 10 if p.bedrooms == 3 else 15

    risk = max(0, min(100, base))
    uplift_map = {"G": "G → E/C", "F": "F → D/C", "E": "E → D/C", "D": "D → C", "C": "C → B", "B": "B → A", "A": "A → A"}
    uplift = uplift_map.get(epc, f"{epc} → (est.)")

    if epc in ["F", "G"]:
        cost = (9000, 18000)
        measures = ["Loft insulation", "Wall insulation (cavity/solid)", "Draught proofing + ventilation check"]
    elif epc in ["D", "E"]:
        cost = (6000, 12000)
        measures = ["Loft insulation top-up", "Cavity wall insulation", "Smart heating controls"]
    else:
        cost = (2500, 6000)
        measures = ["Draught proofing", "Heating controls optimisation", "Targeted insulation improvements"]

    return PredictOut(
        risk_score=int(risk),
        predicted_epc_uplift=uplift,
        estimated_cost_gbp=cost,
        top_measures=measures,
    )


def save_uploads(files: List[UploadFile]) -> List[str]:
    saved = []
    for f in files:
        filename = f.filename or "upload"
        ext = os.path.splitext(filename)[1].lower()
        if ext not in [".png", ".jpg", ".jpeg", ".webp", ".pdf"]:
            ext = ".bin"
        out_name = f"{uuid.uuid4().hex}{ext}"
        out_path = os.path.join(UPLOAD_DIR, out_name)
        with open(out_path, "wb") as w:
            w.write(f.file.read())
        saved.append(out_path)
    return saved


# -------------------------
# Public endpoints
# -------------------------
@app.post("/api/leads", response_model=LeadOut)
def create_public_lead(payload: LeadIn):
    db = SessionLocal()
    try:
        lead = Lead(**payload.model_dump())
        if lead.epc_rating:
            lead.epc_rating = lead.epc_rating.upper()
        db.add(lead)
        db.commit()
        db.refresh(lead)
        return lead
    finally:
        db.close()


@app.post("/api/estimator-lead")
def save_estimator_lead(payload: EstimatorLeadIn):
    db = SessionLocal()
    try:
        lead = Lead(
            name="Estimator user",
            email="estimator@demo.local",
            phone=None,
            role="landlord",
            postcode="DEMO",
            epc_rating=payload.epc_rating.upper() if payload.epc_rating else None,
            property_type=payload.property_type,
            bedrooms=str(payload.bedrooms) if payload.bedrooms is not None else None,
            message=(
                f"Estimator result: risk={payload.risk_score}, "
                f"uplift={payload.predicted_epc_uplift}, "
                f"cost=£{payload.cost_min}-{payload.cost_max}"
            ),
        )
        db.add(lead)
        db.commit()
        return {"ok": True}
    finally:
        db.close()


@app.post("/api/finance-check", response_model=FinanceCheckOut)
def create_finance_check(payload: FinanceCheckIn):
    decision, notes = finance_decision(payload)
    db = SessionLocal()
    try:
        item = FinanceCheck(
            name=payload.name,
            email=str(payload.email),
            landlord_type=payload.landlord_type,
            property_count=payload.property_count,
            estimated_value_band=payload.estimated_value_band,
            rental_income_band=payload.rental_income_band,
            epc_rating=(payload.epc_rating.upper() if payload.epc_rating else None),
            credit_self_declared=payload.credit_self_declared,
            decision=decision,
            notes=notes,
        )
        db.add(item)
        db.commit()
        db.refresh(item)
        return item
    finally:
        db.close()


def grant_recommendations(p: GrantCheckIn) -> tuple[list[dict], str]:
    epc = (p.epc_rating or "").upper()
    tenure = p.tenure
    income = p.household_income_band
    benefits = p.receives_benefits
    heating = (p.heating_type or "").lower()

    schemes: list[dict] = []

    def add(code: str, name: str, confidence: str, reason: str):
        schemes.append({"code": code, "name": name, "confidence": confidence, "reason": reason})

    if benefits in {"yes", "not_sure"} or income == "<30k":
        add("ECO4", "Energy Company Obligation (ECO4)", "likely",
            "You may qualify based on income/benefits signals; final checks depend on household profile and property details.")
        add("GBIS", "Great British Insulation Scheme (GBIS)", "possible",
            "Often supports insulation measures; eligibility depends on council area and property characteristics.")
    else:
        add("GBIS", "Great British Insulation Scheme (GBIS)", "possible",
            "Some households qualify even without benefits depending on property and local delivery rules.")

    add("COUNCIL", "Local council retrofit / top-up grants", "possible",
        "Availability depends on your local authority and current funding rounds (LAD/HUG-style programmes).")

    if heating in {"oil", "lpg", "solid", "other"} or "off" in heating:
        add("HUG", "Home Upgrade Grant (HUG) style support", "possible",
            "Off-gas properties are sometimes prioritised depending on the council programme.")
    if income in {"<30k", "30-60k"} and (epc in {"D", "E", "F", "G"} or epc == ""):
        add("LAD", "Local Authority Delivery (LAD) style support", "possible",
            "Lower EPC and household profile can be prioritised under local delivery schemes.")

    if tenure in {"owner", "private_rent"}:
        add("BUS", "Boiler Upgrade Scheme (heat pump grant)", "possible",
            "Works best when paired with insulation and a basic suitability check.")

    if tenure == "social":
        add("SHDF", "Social Housing Decarbonisation Fund (via landlord)", "possible",
            "Typically accessed through the social landlord rather than individual application.")

    if tenure == "private_rent":
        add("BLENDED", "Blended approach: grant + green finance", "possible",
            "Private rentals often combine partial grant support with lender retrofit products or council top-ups.")

    notes = (
        "This is a sample grant pre-check used to capture core data. Final eligibility is confirmed by the funding body "
        "(council/administrator) and can change by postcode and funding availability. This product is still in build: "
        "next phase is live scheme rules + council/bank integrations."
    )
    return schemes, notes


@app.post("/api/grant-check", response_model=GrantCheckOut)
def create_grant_check(payload: GrantCheckIn):
    schemes, notes = grant_recommendations(payload)

    db = SessionLocal()
    try:
        item = GrantCheck(
            name=payload.name,
            email=str(payload.email),
            postcode=payload.postcode,
            tenure=payload.tenure,
            property_type=payload.property_type,
            epc_rating=(payload.epc_rating.upper() if payload.epc_rating else None),
            household_income_band=payload.household_income_band,
            receives_benefits=payload.receives_benefits,
            heating_type=payload.heating_type,
            desired_measures=(";".join(payload.desired_measures) if payload.desired_measures else None),
            outcome=json.dumps({"schemes": schemes, "notes": notes}),
        )
        db.add(item)
        db.commit()
        db.refresh(item)

        return GrantCheckOut(
            id=item.id,
            created_at=item.created_at,
            name=item.name,
            email=item.email,
            postcode=item.postcode,
            tenure=item.tenure,
            property_type=item.property_type,
            epc_rating=item.epc_rating,
            household_income_band=item.household_income_band,
            receives_benefits=item.receives_benefits,
            heating_type=item.heating_type,
            desired_measures=(item.desired_measures.split(";") if item.desired_measures else None),
            schemes=[GrantScheme(**s) for s in schemes],
            notes=notes,
        )
    finally:
        db.close()


@app.get("/api/grant-check", response_model=List[GrantCheckOut])
def list_grant_checks(limit: int = 50, admin=Depends(require_admin)):
    db = SessionLocal()
    try:
        rows = db.query(GrantCheck).order_by(GrantCheck.created_at.desc()).limit(limit).all()
        out: list[GrantCheckOut] = []
        for r in rows:
            try:
                payload = json.loads(r.outcome or "{}")
            except Exception:
                payload = {}
            schemes = payload.get("schemes", [])
            notes = payload.get("notes", "")

            out.append(
                GrantCheckOut(
                    id=r.id,
                    created_at=r.created_at,
                    name=r.name,
                    email=r.email,
                    postcode=r.postcode,
                    tenure=r.tenure,
                    property_type=r.property_type,
                    epc_rating=r.epc_rating,
                    household_income_band=r.household_income_band,
                    receives_benefits=r.receives_benefits,
                    heating_type=r.heating_type,
                    desired_measures=(r.desired_measures.split(";") if r.desired_measures else None),
                    schemes=[GrantScheme(**s) for s in schemes],
                    notes=notes,
                )
            )
        return out
    finally:
        db.close()


@app.post("/api/predict", response_model=PredictOut)
def predict(payload: PredictIn):
    return predict_estimate(payload)


@app.post("/api/warranty-claims", response_model=WarrantyClaimOut)
def create_warranty_claim(
    name: str = Form(...),
    email: EmailStr = Form(...),
    phone: Optional[str] = Form(None),
    postcode: str = Form(...),
    job_reference: Optional[str] = Form(None),
    issue_category: str = Form(...),
    urgency: str = Form(...),
    description: str = Form(...),
    attachments: Optional[List[UploadFile]] = File(None),
):
    if issue_category not in {"insulation", "damp", "heating", "controls", "other"}:
        raise HTTPException(status_code=400, detail="Invalid issue_category")
    if urgency not in {"low", "medium", "high"}:
        raise HTTPException(status_code=400, detail="Invalid urgency")

    saved_paths = save_uploads(attachments) if attachments else []
    db = SessionLocal()
    try:
        claim = WarrantyClaim(
            name=name,
            email=str(email),
            phone=phone,
            postcode=postcode,
            job_reference=job_reference,
            issue_category=issue_category,
            urgency=urgency,
            description=description,
            attachment_paths=";".join(saved_paths) if saved_paths else None,
            status="submitted",
        )
        db.add(claim)
        db.commit()
        db.refresh(claim)
        return claim
    finally:
        db.close()


# -------------------------
# Admin endpoints (protected)
# -------------------------
@app.get("/api/admin/leads", response_model=List[LeadOut])
def admin_list_leads(limit: int = 50, admin=Depends(require_admin)):
    db = SessionLocal()
    try:
        return db.query(Lead).order_by(Lead.created_at.desc()).limit(limit).all()
    finally:
        db.close()


@app.get("/api/admin/finance-checks", response_model=List[FinanceCheckOut])
def admin_list_finance_checks(limit: int = 50, admin=Depends(require_admin)):
    db = SessionLocal()
    try:
        return db.query(FinanceCheck).order_by(FinanceCheck.created_at.desc()).limit(limit).all()
    finally:
        db.close()


@app.get("/api/admin/warranty-claims", response_model=List[WarrantyClaimOut])
def admin_list_warranty_claims(limit: int = 50, admin=Depends(require_admin)):
    db = SessionLocal()
    try:
        return db.query(WarrantyClaim).order_by(WarrantyClaim.created_at.desc()).limit(limit).all()
    finally:
        db.close()


# OPTIONAL (recommended): stop public listing completely
@app.get("/api/leads")
def _blocked_leads_list():
    raise HTTPException(status_code=403, detail="Admin access required. Use /api/admin/leads")


@app.get("/api/finance-check")
def _blocked_finance_list():
    raise HTTPException(status_code=403, detail="Admin access required. Use /api/admin/finance-checks")


@app.get("/api/warranty-claims")
def _blocked_claims_list():
    raise HTTPException(status_code=403, detail="Admin access required. Use /api/admin/warranty-claims")


# -------------------------
# Admin analytics (decision-grade, MVP)
# -------------------------
class AnalyticsSummary(BaseModel):
    total_leads: int
    total_finance_checks: int
    total_warranty_claims: int
    finance_likely_eligible_rate: float
    warranty_open_rate: float
    epc_distribution: dict
    top_postcodes: list
    avg_leads_per_day_30d: float


@app.get("/api/admin/analytics/summary", response_model=AnalyticsSummary, dependencies=[Depends(require_admin)])
def admin_analytics_summary():
    db = SessionLocal()
    try:
        total_leads = db.query(Lead).count()
        total_fin = db.query(FinanceCheck).count()
        total_warranty = db.query(WarrantyClaim).count()

        likely = db.query(FinanceCheck).filter(FinanceCheck.decision == "likely_eligible").count()
        finance_rate = (likely / total_fin) if total_fin else 0.0

        open_count = db.query(WarrantyClaim).filter(WarrantyClaim.status.in_(["submitted", "in_review"])).count()
        warranty_open_rate = (open_count / total_warranty) if total_warranty else 0.0

        dist = {k: 0 for k in ["A", "B", "C", "D", "E", "F", "G", "Unknown"]}
        for r in db.query(Lead.epc_rating).all():
            v = (r[0] or "").upper()
            if v in list("ABCDEFG"):
                dist[v] += 1
            else:
                dist["Unknown"] += 1

        for r in db.query(FinanceCheck.epc_rating).all():
            v = (r[0] or "").upper()
            if v in list("ABCDEFG"):
                dist[v] += 1
            else:
                dist["Unknown"] += 1

        pc_counts = {}
        for (pc,) in db.query(Lead.postcode).all():
            key = (pc or "").strip().upper().replace(" ", "")
            key = key[:4] if key else "UNKNOWN"
            pc_counts[key] = pc_counts.get(key, 0) + 1
        top_postcodes = sorted(
            [{"area": k, "count": v} for k, v in pc_counts.items()],
            key=lambda x: x["count"],
            reverse=True,
        )[:8]

        since = datetime.utcnow() - timedelta(days=30)
        leads_30 = db.query(Lead).filter(Lead.created_at >= since).count()
        avg_leads = leads_30 / 30.0

        return AnalyticsSummary(
            total_leads=total_leads,
            total_finance_checks=total_fin,
            total_warranty_claims=total_warranty,
            finance_likely_eligible_rate=round(finance_rate, 4),
            warranty_open_rate=round(warranty_open_rate, 4),
            epc_distribution=dist,
            top_postcodes=top_postcodes,
            avg_leads_per_day_30d=round(avg_leads, 3),
        )
    finally:
        db.close()


@app.post("/api/admin/demo-seed", dependencies=[Depends(require_admin)])
def admin_demo_seed():
    db = SessionLocal()
    try:
        demo_leads = [
            Lead(
                name="Demo Landlord",
                email="landlord1@demo.uk",
                phone="07xxx xxxxxx",
                role="landlord",
                postcode="MK9",
                epc_rating="E",
                property_type="House",
                bedrooms="3",
                message="Needs EPC C before tenancy renewal. Wants minimal disruption.",
            ),
            Lead(
                name="Portfolio Owner",
                email="portfolio@demo.uk",
                phone="07xxx xxxxxx",
                role="landlord",
                postcode="LU1",
                epc_rating="D",
                property_type="Semi-detached",
                bedrooms="4",
                message="Checking finance options for 5 properties. Wants phased upgrades.",
            ),
            Lead(
                name="Tenant Report",
                email="tenant@demo.uk",
                phone=None,
                role="tenant",
                postcode="NN2",
                epc_rating="F",
                property_type="Flat",
                bedrooms="2",
                message="Cold rooms + high bills. Requests landlord upgrade and proof.",
            ),
        ]

        demo_finance = [
            FinanceCheck(
                name="Demo Finance Applicant",
                email="finance@demo.uk",
                landlord_type="individual",
                property_count="2-5",
                estimated_value_band="300-600k",
                rental_income_band="2-5k",
                epc_rating="E",
                credit_self_declared="good",
                decision="likely_eligible",
                notes="Demo record for presentation.",
            )
        ]

        demo_warranty = [
            WarrantyClaim(
                name="Demo Claim",
                email="claim@demo.uk",
                phone=None,
                postcode="MK10",
                job_reference="TSH-2026-001",
                issue_category="heating",
                urgency="medium",
                description="Heating control not responding after install. Demo record.",
                attachment_paths=None,
                status="in_review",
            )
        ]

        for x in demo_leads:
            db.add(x)
        for x in demo_finance:
            db.add(x)
        for x in demo_warranty:
            db.add(x)

        db.commit()
        return {"ok": True, "inserted": {"leads": len(demo_leads), "finance": len(demo_finance), "warranty": len(demo_warranty)}}
    finally:
        db.close()


@app.get("/api/admin/analytics/daily", dependencies=[Depends(require_admin)])
def admin_analytics_daily(days: int = 30):
    days = max(7, min(365, int(days)))
    start = datetime.utcnow() - timedelta(days=days)
    db = SessionLocal()
    try:
        buckets = {
            (start + timedelta(days=i)).strftime("%Y-%m-%d"): {
                "date": (start + timedelta(days=i)).strftime("%Y-%m-%d"),
                "leads": 0,
                "finance": 0,
                "warranty": 0,
            }
            for i in range(days + 1)
        }

        for (dt,) in db.query(Lead.created_at).filter(Lead.created_at >= start).all():
            key = dt.strftime("%Y-%m-%d")
            if key in buckets:
                buckets[key]["leads"] += 1

        for (dt,) in db.query(FinanceCheck.created_at).filter(FinanceCheck.created_at >= start).all():
            key = dt.strftime("%Y-%m-%d")
            if key in buckets:
                buckets[key]["finance"] += 1

        for (dt,) in db.query(WarrantyClaim.created_at).filter(WarrantyClaim.created_at >= start).all():
            key = dt.strftime("%Y-%m-%d")
            if key in buckets:
                buckets[key]["warranty"] += 1

        return {"days": days, "series": list(buckets.values())}
    finally:
        db.close()


@app.get("/api/admin/export", dependencies=[Depends(require_admin)])
def admin_export(type: str):
    t = (type or "").lower()
    db = SessionLocal()
    try:
        if t == "leads":
            rows = db.query(Lead).order_by(Lead.created_at.desc()).all()
            header = ["id", "created_at", "name", "email", "phone", "role", "postcode", "epc_rating", "property_type", "bedrooms", "message"]
            data = [[r.id, r.created_at, r.name, r.email, r.phone, r.role, r.postcode, r.epc_rating, r.property_type, r.bedrooms, r.message] for r in rows]
            filename = "leads.csv"
        elif t == "finance":
            rows = db.query(FinanceCheck).order_by(FinanceCheck.created_at.desc()).all()
            header = ["id", "created_at", "name", "email", "landlord_type", "property_count", "estimated_value_band", "rental_income_band", "epc_rating", "credit_self_declared", "decision", "notes"]
            data = [[r.id, r.created_at, r.name, r.email, r.landlord_type, r.property_count, r.estimated_value_band, r.rental_income_band, r.epc_rating, r.credit_self_declared, r.decision, r.notes] for r in rows]
            filename = "finance_checks.csv"
        elif t == "warranty":
            rows = db.query(WarrantyClaim).order_by(WarrantyClaim.created_at.desc()).all()
            header = ["id", "created_at", "name", "email", "phone", "postcode", "job_reference", "issue_category", "urgency", "description", "attachment_paths", "status"]
            data = [[r.id, r.created_at, r.name, r.email, r.phone, r.postcode, r.job_reference, r.issue_category, r.urgency, r.description, r.attachment_paths, r.status] for r in rows]
            filename = "warranty_claims.csv"
        else:
            raise HTTPException(status_code=400, detail="type must be leads|finance|warranty")

        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(header)
        for row in data:
            w.writerow(row)

        return Response(
            content=buf.getvalue(),
            media_type="text/csv",
            headers={"Content-Disposition": f"attachment; filename={filename}"},
        )
    finally:
        db.close()


@app.get("/api/analytics")
def get_analytics():
    db = SessionLocal()
    try:
        total_leads = db.query(func.count(Lead.id)).scalar() or 0
        total_finance = db.query(func.count(FinanceCheck.id)).scalar() or 0
        total_warranty = db.query(func.count(WarrantyClaim.id)).scalar() or 0

        likely_eligible = (
            db.query(func.count(FinanceCheck.id))
            .filter(FinanceCheck.decision == "likely_eligible")
            .scalar()
            or 0
        )

        epc_distribution = (
            db.query(Lead.epc_rating, func.count(Lead.id))
            .group_by(Lead.epc_rating)
            .all()
        )

        epc_data = [{"epc": epc or "Unknown", "count": count} for epc, count in epc_distribution]

        return {
            "total_leads": total_leads,
            "finance_checks": total_finance,
            "warranty_claims": total_warranty,
            "likely_eligible": likely_eligible,
            "epc_distribution": epc_data,
        }
    finally:
        db.close()
