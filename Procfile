# KisanMitra Chatbot Backend — Procfile
#
# Used by Render, Railway, Heroku, and any Procfile-compatible platform.
#
# The $PORT environment variable is set automatically by the platform.
# Do NOT hardcode a port here.
#
# Workers:
#   --workers 1  — single worker for free-tier deployments (avoids shared memory
#                  issues with the in-memory ConversationStore and RateLimiter).
#   --timeout 30 — kill workers that take longer than 30 s (prevents hanging on
#                  slow Gemini responses from blocking the whole process).
#
web: uvicorn app.main:app --host 0.0.0.0 --port $PORT --workers 1 --timeout-keep-alive 30
