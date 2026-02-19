# Backend (FastAPI)

## Setup (Windows PowerShell)

```powershell
cd backend
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
copy .env.example .env
python -m uvicorn main:app --reload --port 8000
```

API health:
- http://127.0.0.1:8000/health

## Admin auth

Login endpoint:
- `POST /api/admin/login` (JSON: `{ "email": "...", "password": "..." }`)

Protected endpoints require:
- `Authorization: Bearer <token>`

If you see `ModuleNotFoundError: No module named 'jose'`, your environment is missing `python-jose`.
This repo pins it in `requirements.txt` — reinstall requirements in the backend venv.

## Notes

- SQLite database is `backend/app.db`
- Uploads are stored in `backend/uploads/`


## New: Grant Check (sample)
- Endpoint: `POST /api/grant-check` (public)
- Admin list: `GET /api/grant-check` (requires admin token)

Note: This repo uses SQLite (`app.db`) with `create_all`. If you already have an old `app.db`, delete it to recreate tables:
- Windows: `del backend\app.db`
