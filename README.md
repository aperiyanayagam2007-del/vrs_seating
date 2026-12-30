# VRS Smart Seating (core phase)
Windows PowerShell:

    python -m venv .venv; .venv\Scripts\Activate.ps1
    pip install -r requirements.txt
    $env:SECRET_KEY = python -c "import secrets;print(secrets.token_hex(32))"
    flask --app app db upgrade
    flask --app app create-admin admin
    flask --app app run
    python -m pytest

Keep the same SECRET_KEY between runs to stay signed in.

## Deploy (tested locally with gunicorn + PostgreSQL; not yet on Render or Supabase)
1. Supabase: new project, then Connect > Session pooler. Copy that string (the direct one is IPv6 and fails on Render).
   If the password has characters such as @ or #, URL-encode it.
2. Push this folder to a private GitHub repository.
3. Render: New > Blueprint, pick the repository, paste the string as DATABASE_URL.
4. Create the admin from your PC (PowerShell):

       $env:DATABASE_URL = "<session pooler string>"
       $env:SECRET_KEY = "any-temporary-value"
       flask --app app create-admin admin

5. Open the Render URL, sign in, and try a small import.
