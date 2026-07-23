# KisanMitra AI Farming Assistant — Chatbot Backend

[![Python 3.12](https://img.shields.io/badge/python-3.12-blue)](https://python.org)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.115-009688)](https://fastapi.tiangolo.com)
[![Gemini](https://img.shields.io/badge/Gemini-1.5--flash-orange)](https://aistudio.google.com)
[![License: MIT](https://img.shields.io/badge/license-MIT-green)](../LICENSE)

Production-ready AI farming assistant backend. Ask any agricultural question and receive expert AI-generated advice powered by Google Gemini — with authentication, rate limiting, CORS, and structured responses.

```bash
# Authenticated request
curl -X POST https://your-backend.onrender.com/api/v1/chat \
  -H "x-api-key: KM_your_app_api_key_here" \
  -H "Content-Type: application/json" \
  -d '{"question": "How do I treat tomato leaf blight?"}'
```

```json
{
  "answer": "Tomato Early Blight is caused by Alternaria solani...",
  "category": "Disease",
  "confidence": "High",
  "conversation_id": "3f7a1b2c-4d5e-6f7a-8b9c-0d1e2f3a4b5c"
}
```

---

## Table of Contents

- [Project Overview](#project-overview)
- [Architecture](#architecture)
- [Environment Variables](#environment-variables)
- [Running Locally](#running-locally)
- [Production Deployment](#production-deployment)
  - [Render Deployment](#render-deployment)
  - [Railway Deployment](#railway-deployment)
- [API Reference](#api-reference)
- [Flutter Integration](#flutter-integration)
- [Security Notes](#security-notes)

---

## Project Overview

KisanMitra AI is an agricultural assistant that helps Indian farmers with:

- Crop disease identification and treatment
- Fertilizer and nutrient management
- Pest control (chemical and organic)
- Irrigation scheduling
- Seasonal crop planning
- Government agricultural schemes (PM-KISAN, PMFBY, etc.)

The backend enforces a multi-layer middleware stack, agriculture-domain scope guard, per-conversation memory, and clean architecture.

---

## Architecture

```
HTTP Request
      │
      ▼  (outermost)
CORSMiddleware              ← handles browser preflight (OPTIONS)
      │
      ▼
RequestLoggingMiddleware    ← logs method, path, status, duration
      │
      ▼
SecurityHeadersMiddleware   ← adds X-Content-Type-Options, X-Frame-Options, etc.
      │
      ▼
AuthMiddleware              ← validates x-api-key (401 / 403)
      │
      ▼
RateLimiterMiddleware       ← 60 req/min per key (429)
      │  (innermost)
      ▼
FastAPI Router
      │
      ▼
ChatService.answer_question()
      ├── AgricultureScopeGuard  ← rejects non-farming questions
      ├── ConversationStore      ← retrieves conversation history (in-memory)
      ├── build_prompt()         ← assembles system + history + question
      ├── Gemini API             ← Google generative AI inference
      ├── _classify_category()   ← Disease / Pest / Fertilizer / ...
      └── _determine_confidence() ← High / Medium / Low
```

### Folder Structure

```
chatbot_backend/
│
├── app/
│   ├── main.py                    ← FastAPI app factory, lifespan, info endpoints
│   │
│   ├── api/routes/
│   │   └── chat.py                ← POST /api/v1/chat
│   │
│   ├── core/
│   │   ├── config.py              ← Pydantic-settings (all env vars)
│   │   ├── exceptions.py          ← Custom exception hierarchy
│   │   ├── logging_config.py      ← Root logger setup
│   │   ├── prompts.py             ← SYSTEM_PROMPT + build_prompt()
│   │   └── security.py            ← verify_api_key(), is_public_path()
│   │
│   ├── middleware/
│   │   ├── auth.py                ← API key authentication
│   │   ├── rate_limiter.py        ← In-memory rate limiter
│   │   ├── security_headers.py    ← Defensive HTTP headers
│   │   └── request_logging.py     ← Access log middleware
│   │
│   ├── models/
│   │   └── chat.py                ← ChatRequest / ChatResponse / ErrorResponse
│   │
│   └── services/
│       ├── chat_service.py        ← Gemini orchestration
│       ├── conversation_store.py  ← In-memory conversation history
│       └── scope_guard.py         ← Agriculture domain guard
│
├── requirements.txt
├── runtime.txt                    ← python-3.12.0
├── Procfile                       ← uvicorn start command
├── render.yaml                    ← Render deployment config
├── .env.example                   ← Environment variable template
└── README.md
```

---

## Environment Variables

Copy `.env.example` to `.env` and fill in your values.

```bash
cp .env.example .env    # Linux / macOS
Copy-Item .env.example .env    # Windows PowerShell
```

| Variable | Required | Default | Description |
|---|---|---|---|
| `GEMINI_API_KEY` | ✅ | — | Google Gemini API key. Get one at [aistudio.google.com](https://aistudio.google.com/app/apikey) |
| `APP_API_KEY` | ✅ | — | Application API key sent by clients in `x-api-key`. Must start with `KM_`, ≥ 20 chars |
| `GEMINI_MODEL` | ❌ | `gemini-1.5-flash` | Gemini model identifier |
| `GEMINI_MAX_OUTPUT_TOKENS` | ❌ | `1024` | Max tokens per model response |
| `APP_HOST` | ❌ | `0.0.0.0` | Uvicorn bind host |
| `APP_PORT` | ❌ | `8000` | Uvicorn bind port |
| `APP_ENV` | ❌ | `development` | `development`, `staging`, or `production` |
| `APP_DEBUG` | ❌ | `false` | Include raw error messages in 500 responses |
| `LOG_LEVEL` | ❌ | `INFO` | `DEBUG`, `INFO`, `WARNING`, `ERROR`, or `CRITICAL` |
| `APP_NAME` | ❌ | `KisanMitra AI Farming Assistant` | Human-readable name in API responses |
| `APP_VERSION` | ❌ | `4.0.0` | Semantic version string |
| `ALLOWED_ORIGINS` | ❌ | `*` | Comma-separated CORS origins. Use `*` in development. Set explicit domains in production |

### Generating a secure APP_API_KEY

```bash
python -c "import secrets; print('KM_' + secrets.token_hex(24))"
# Example output: KM_a3f7d12e9b4c8f1a2e3d4c5b6a7f8e9d0c1b2a3d4e5f
```

> **Security:** Both `GEMINI_API_KEY` and `APP_API_KEY` are stored as `SecretStr` and never appear in logs or `repr()` output.

---

## Running Locally

### Prerequisites

- Python 3.12
- A Google Gemini API key → [Get one free](https://aistudio.google.com/app/apikey)

### Steps

```bash
# 1. Enter the backend directory
cd KisanMitra/chatbot_backend

# 2. Create virtual environment
python -m venv .venv
.venv\Scripts\activate        # Windows
# source .venv/bin/activate   # Linux / macOS

# 3. Install dependencies
pip install -r requirements.txt

# 4. Configure environment
Copy-Item .env.example .env   # Windows
# cp .env.example .env        # Linux / macOS

# Edit .env — set GEMINI_API_KEY and APP_API_KEY

# 5. Start the development server
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

The API is now running at **http://localhost:8000**.

- Swagger UI → http://localhost:8000/docs
- Health check → http://localhost:8000/health
- API root → http://localhost:8000/

---

## Production Deployment

### Pre-deployment checklist

- [ ] `APP_ENV=production` is set
- [ ] `APP_DEBUG=false` is set
- [ ] `GEMINI_API_KEY` is a real key (not a placeholder)
- [ ] `APP_API_KEY` starts with `KM_` and is ≥ 20 characters
- [ ] `ALLOWED_ORIGINS` is set to your Flutter web domain (or `*` if Flutter mobile only)
- [ ] `LOG_LEVEL=INFO` or `WARNING`

---

### Render Deployment

Render is the recommended deployment platform for this project.

#### Option A — Automatic (recommended)

1. **Push** this repository to GitHub.
2. Go to [render.com](https://render.com) → **New Web Service**.
3. Connect your GitHub repository.
4. Render detects `render.yaml` and configures everything automatically.
5. In the Render dashboard, set secret environment variables:
   - `GEMINI_API_KEY` → your real Gemini key
   - `APP_API_KEY` → your generated `KM_...` key
   - `ALLOWED_ORIGINS` → your Flutter web domain (optional)
6. Click **Deploy**.

Your API will be live at `https://kisanmitra-chatbot-api.onrender.com`.

#### Option B — Manual

1. Create a new **Web Service** on Render.
2. Set **Build Command**: `pip install --no-cache-dir -r requirements.txt`
3. Set **Start Command**: `uvicorn app.main:app --host 0.0.0.0 --port $PORT --workers 1`
4. Set **Health Check Path**: `/health`
5. Add all environment variables from the table above.

#### Free Tier Note

Render's free tier spins down after 15 minutes of inactivity. The first request after sleep takes 20–30 seconds. Upgrade to the **Starter plan** ($7/month) for always-on service.

---

### Railway Deployment

1. Install the Railway CLI:
   ```bash
   npm install -g @railway/cli
   railway login
   ```

2. Create a new Railway project:
   ```bash
   railway new kisanmitra-chatbot
   railway link
   ```

3. Set environment variables:
   ```bash
   railway variables set GEMINI_API_KEY=AIzaSy...your_key
   railway variables set APP_API_KEY=KM_...your_key
   railway variables set APP_ENV=production
   railway variables set APP_DEBUG=false
   railway variables set LOG_LEVEL=INFO
   railway variables set ALLOWED_ORIGINS=https://your-flutter-web-domain.com
   ```

4. Deploy:
   ```bash
   railway up
   ```

Railway automatically uses the `Procfile` for the start command. Your API will be live at `https://kisanmitra-chatbot.up.railway.app`.

---

## API Reference

All `/api/*` endpoints require the `x-api-key` header.

### Public endpoints (no API key required)

| Method | Path | Description |
|---|---|---|
| `GET` | `/` | API discovery — returns name, version, key endpoints |
| `GET` | `/health` | Health check — uptime, Gemini status, timestamp |
| `GET` | `/version` | Version metadata — app version, API version |
| `GET` | `/docs` | Swagger UI (development only) |
| `GET` | `/redoc` | ReDoc UI (development only) |

### Protected endpoints (x-api-key required)

| Method | Path | Description |
|---|---|---|
| `POST` | `/api/v1/chat` | Submit a farming question |

---

### `GET /health`

```json
{
  "status": "healthy",
  "service": "KisanMitra Chatbot",
  "version": "4.0.0",
  "environment": "production",
  "gemini": "configured",
  "uptime": "2h 14m 07s",
  "timestamp": "2026-07-22T12:00:00+00:00"
}
```

### `GET /version`

```json
{
  "application": "KisanMitra AI Farming Assistant",
  "version": "4.0.0",
  "api": "v1",
  "environment": "production"
}
```

### `POST /api/v1/chat`

**Request**

| Field | Type | Required | Notes |
|---|---|---|---|
| `question` | string | ✅ | 1–2 000 chars, non-blank |
| `conversation_id` | string | ❌ | UUID from a previous response |

```json
{
  "question": "How do I treat tomato leaf blight?",
  "conversation_id": null
}
```

**Response 200**

| Field | Type | Description |
|---|---|---|
| `answer` | string | AI-generated response |
| `category` | string | `Disease` / `Pest` / `Fertilizer` / `Irrigation` / `Soil` / `Weather` / `Government Scheme` / `Crop Management` / `General Agriculture` |
| `confidence` | string | `High` / `Medium` / `Low` |
| `conversation_id` | string | UUID — pass in next request for multi-turn dialogue |

```json
{
  "answer": "Tomato Early Blight (Alternaria solani) can be treated by...",
  "category": "Disease",
  "confidence": "High",
  "conversation_id": "3f7a1b2c-4d5e-6f7a-8b9c-0d1e2f3a4b5c"
}
```

**Error responses**

| Status | Error | When |
|---|---|---|
| `401` | `Unauthorized` | `x-api-key` header missing |
| `403` | `Forbidden` | `x-api-key` header present but incorrect |
| `422` | `validation_error` | Invalid request body |
| `429` | `Too Many Requests` | Rate limit exceeded (60 req/min) |
| `503` | `gemini_service_error` | Gemini API unavailable |
| `500` | `internal_server_error` | Unexpected server error |

All errors follow this shape:

```json
{
  "error": "Unauthorized",
  "message": "Missing API key. Include your key in the 'x-api-key' header.",
  "detail": null
}
```

Response headers on successful requests include:

| Header | Value | Description |
|---|---|---|
| `X-RateLimit-Limit` | `60` | Max requests per minute |
| `X-RateLimit-Remaining` | `0–60` | Remaining requests in current window |
| `X-Content-Type-Options` | `nosniff` | MIME sniffing protection |
| `X-Frame-Options` | `DENY` | Clickjacking protection |
| `Cache-Control` | `no-store` | No caching of API responses |

---

## Flutter Integration

### Setup

Add to your Flutter `pubspec.yaml`:

```yaml
dependencies:
  dio: ^5.4.0          # HTTP client with interceptors
```

### Configuration

```dart
// lib/core/constants/api_constants.dart

abstract class ApiConstants {
  // Replace with your deployed URL in production
  static const String baseUrl = 'https://your-backend.onrender.com';

  // Store this securely — use flutter_secure_storage or --dart-define
  static const String apiKey = 'KM_your_app_api_key_here';

  static const Duration connectionTimeout = Duration(seconds: 15);
  static const Duration receiveTimeout = Duration(seconds: 60);
}
```

### Dio Client

```dart
// lib/core/network/api_client.dart

import 'package:dio/dio.dart';
import 'api_constants.dart';

class ApiClient {
  late final Dio _dio;

  ApiClient() {
    _dio = Dio(
      BaseOptions(
        baseUrl: ApiConstants.baseUrl,
        connectTimeout: ApiConstants.connectionTimeout,
        receiveTimeout: ApiConstants.receiveTimeout,
        headers: {
          'Content-Type': 'application/json',
          'Accept': 'application/json',
          'x-api-key': ApiConstants.apiKey,
        },
      ),
    );

    // Add logging in debug mode
    _dio.interceptors.add(LogInterceptor(responseBody: true));
  }

  Dio get dio => _dio;
}
```

### Chat Service

```dart
// lib/features/chatbot/data/chatbot_remote_datasource.dart

import 'package:dio/dio.dart';

class ChatbotRemoteDatasource {
  final Dio _dio;

  ChatbotRemoteDatasource(this._dio);

  /// Ask a farming question. Returns the full response map.
  ///
  /// Pass [conversationId] from a previous response to continue
  /// a multi-turn conversation.
  Future<Map<String, dynamic>> askQuestion({
    required String question,
    String? conversationId,
  }) async {
    try {
      final response = await _dio.post(
        '/api/v1/chat',
        data: {
          'question': question,
          if (conversationId != null) 'conversation_id': conversationId,
        },
      );
      return response.data as Map<String, dynamic>;
    } on DioException catch (e) {
      throw _mapDioError(e);
    }
  }

  /// Check if the backend is reachable before making chat requests.
  Future<bool> isHealthy() async {
    try {
      final response = await _dio.get('/health');
      return response.data['status'] == 'healthy';
    } catch (_) {
      return false;
    }
  }

  Exception _mapDioError(DioException e) {
    switch (e.type) {
      case DioExceptionType.connectionTimeout:
      case DioExceptionType.sendTimeout:
      case DioExceptionType.receiveTimeout:
        return Exception('Connection timed out. Please check your internet.');
      case DioExceptionType.badResponse:
        final statusCode = e.response?.statusCode;
        final data = e.response?.data as Map<String, dynamic>?;
        final message = data?['message'] ?? 'Unknown error';
        if (statusCode == 401 || statusCode == 403) {
          return Exception('Authentication error: $message');
        }
        if (statusCode == 429) {
          return Exception('Too many requests. Please wait a moment.');
        }
        if (statusCode == 503) {
          return Exception('AI service temporarily unavailable: $message');
        }
        return Exception('Server error ($statusCode): $message');
      case DioExceptionType.connectionError:
        return Exception('No internet connection. Please check your network.');
      default:
        return Exception('An unexpected error occurred: ${e.message}');
    }
  }
}
```

### Example Usage in a Widget

```dart
// In your chat screen or bloc

final datasource = ChatbotRemoteDatasource(ApiClient().dio);

// First message (new conversation)
final result = await datasource.askQuestion(
  question: 'How do I treat tomato leaf blight?',
);

final answer = result['answer'] as String;
final category = result['category'] as String;         // 'Disease'
final confidence = result['confidence'] as String;     // 'High'
final conversationId = result['conversation_id'] as String;

// Follow-up message (same conversation)
final followUp = await datasource.askQuestion(
  question: 'What is the recommended dosage?',
  conversationId: conversationId,
);
```

### Example Success Response

```dart
// result from askQuestion()
{
  "answer": "Tomato Early Blight is caused by Alternaria solani...",
  "category": "Disease",
  "confidence": "High",
  "conversation_id": "3f7a1b2c-4d5e-6f7a-8b9c-0d1e2f3a4b5c"
}
```

### Example Error Handling

```dart
// 401 — API key missing
{"error": "Unauthorized", "message": "Missing API key. Include your key in the 'x-api-key' header."}

// 403 — Wrong API key
{"error": "Forbidden", "message": "Invalid API key."}

// 429 — Rate limit
{"error": "Too Many Requests", "message": "Rate limit exceeded. Maximum 60 requests per 60 seconds per API key."}

// 503 — Gemini down
{"error": "gemini_service_error", "message": "The Gemini API request failed.", "detail": "..."}
```

### Connectivity Check

Call `/health` (no API key required) when the app launches:

```dart
// In your app's startup splash screen
final isAvailable = await datasource.isHealthy();
if (!isAvailable) {
  showDialog(/* Backend unreachable */);
}
```

---

## Security Notes

| Topic | Implementation |
|---|---|
| **Gemini API key** | Never sent to clients. Lives only in backend env vars. Stored as `SecretStr`. |
| **App API key** | Stored as `SecretStr`. Compared with `hmac.compare_digest()` (constant-time, prevents timing attacks). Never logged. |
| **Rate limiting** | 60 requests/minute per API key. In-memory, per-process. |
| **CORS** | Configurable. Set explicit origins in production. Flutter mobile (Android/iOS) does not use CORS. |
| **Security headers** | `X-Content-Type-Options`, `X-Frame-Options`, `Cache-Control: no-store`, `Referrer-Policy`, `Permissions-Policy` on every response. |
| **Error details** | `detail` field in 500 responses is `null` in production (`APP_DEBUG=false`). |
| **Swagger UI** | Disabled in production (`APP_ENV=production`). |
| **Logging** | Question content is never logged. Only method, path, status, and duration. |

---

## License

MIT © KisanMitra 2026
