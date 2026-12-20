# Field Recorder Implementation Report

This is the working plan for the FDE assessment demo. Implementation happens one phase at a time. After each phase, work pauses for confirmation before the next phase starts.

## 1. What we are building

A public web tool with two surfaces:

1. **Recorder** for contributors on phones and laptops
2. **Dashboard** for an operator to review uploaded clips

A contributor chooses capture settings, records a short color clip, uploads it in chunks, and the operator can play it back with requested vs actual specs.

This is an assessment demo, not a full production identity system.

## 2. Capture settings

1080p is a default choice, not a fixed requirement.

Before recording, the contributor chooses:

| Setting | Options |
|---|---|
| Resolution | 720p, 1080p, 4K if the device supports it |
| Frame rate | 24, 30, or 60 fps |
| Camera | Front or rear on phones; default camera on laptops |

Defaults that stay fixed in the first demo:

| Setting | Default |
|---|---|
| Color | Color video |
| Audio channels | Mono |
| Sample rate | 48 kHz |
| Max duration | 60 seconds |

Upload size limits scale with the chosen resolution:

| Resolution | Max upload |
|---|---|
| 720p | 80 MB |
| 1080p | 120 MB |
| 4K | 250 MB |

Browsers cannot always force every spec, especially on iOS. The app requests the chosen settings, stores both requested and actual values, and flags mismatches on the dashboard.

## 3. Where data is stored

Video files and database rows are stored in different places.

| Data | Store | Why |
|---|---|---|
| Video bytes (`.webm` / `.mp4`) | Cloudflare R2 | Object storage built for large files. Free tier includes 10 GB and no egress fees. |
| Metadata | Neon Postgres | Rows only: contributor, status, specs, duration, size, R2 object key. |
| Cache and upload session state | Upstash Redis | Dashboard list cache, multipart progress, rate limits. Never stores video. |

Neon is the wrong place for video. Postgres is for structured rows. Storing clips there would fill the free 1 GB quickly and make playback slow.

Local development uses Docker Postgres, Docker Redis, and disk storage instead of the cloud services. The API contract stays the same.

## 4. Chunked upload, not RAG

**RAG** means Retrieval-Augmented Generation. It is an AI search technique: turn content into embeddings, retrieve relevant pieces, then answer questions. RAG does not upload video and does not make uploads more reliable.

**Chunked multipart upload** is the right tool for better uploading:

- Split the recording into parts of about 5-8 MB
- Upload parts independently
- Retry only the failed part
- Resume after a dropped phone connection
- Assemble the parts in R2 with S3-compatible multipart upload

Decision for the first demo: implement chunked/resumable upload. Keep RAG as a later optional phase.

## 5. Stack

| Layer | Choice | Host | Cost target |
|---|---|---|---|
| UI | React + Vite + TypeScript | Vercel | $0 Hobby |
| API | FastAPI + Uvicorn | Render | $0 Free, sleeps when idle |
| Database | Neon Postgres | Neon | $0, metadata only |
| Files | Cloudflare R2 | Cloudflare | $0 for demo volume |
| Cache | Upstash Redis | Upstash | $0 free tier |
| Local | Docker Postgres + Redis + disk | This machine | $0 |

Video bytes do not go through Vercel. Vercel function bodies cap at 4.5 MB, and a recorded clip is larger. In production, FastAPI starts a multipart upload and returns presigned part URLs. The browser uploads chunks directly to R2. FastAPI then completes the multipart upload and saves metadata in Neon.

```text
Phone / laptop browser
        |
        v
   Vercel React UI
        |
        | JSON: contributor, init, part URLs, complete
        v
   Render FastAPI
      |         \
      |          \ presigned part URLs
      v           v
 Neon Postgres   Cloudflare R2
      ^              ^
      |              |
 Upstash Redis    Browser PUT chunks / GET playback
```

## 6. User journey

1. Contributor opens the site on a phone or laptop and enters a name.
2. Contributor chooses resolution, fps, and camera.
3. Browser asks for camera and microphone permission.
4. App requests the chosen settings and shows the actual settings the device delivered.
5. Contributor records up to 60 seconds and reviews the clip.
6. FastAPI creates a `pending` recording and starts a chunked upload session.
7. Browser uploads the file in parts. Failed parts can be retried.
8. FastAPI assembles the object, saves actual specs, and marks the row `ready`.
9. Operator opens the dashboard and plays the clip.

If anyone in the country records:

- The site is public HTTPS and mobile-first.
- Each clip is an object in R2 plus a Postgres row.
- FastAPI stays small because it handles metadata and signed URLs.
- Chunked upload helps weak mobile networks.
- Redis caches the dashboard list and tracks upload sessions.

## 7. Data model

### `contributors`

- `id` UUID
- `display_name`
- `created_at`

### `recordings`

- `id` UUID
- `contributor_id`
- `status`: `pending` | `ready` | `failed`
- `storage_key`, for example `recordings/{id}.webm`
- `mime_type`, `byte_size`, `duration_ms`
- requested: resolution, width, height, fps, camera, channels, sample rate
- actual: width, height, fps, channels, sample rate
- `device_type`, `user_agent`
- `created_at`, `completed_at`

### `upload_parts`

- `recording_id`
- `part_number`
- `etag`
- `size`
- `uploaded_at`

## 8. API

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/health` | Health check and Render warmup |
| `GET` | `/specs` | Allowed resolution, fps, and camera choices |
| `POST` | `/contributors` | Create or reuse a display name |
| `POST` | `/recordings/init` | Create a pending row and start a chunked upload |
| `GET` | `/recordings/{id}/upload` | Resume helper: which chunks already arrived |
| `POST` | `/recordings/{id}/parts/{part_number}` | Return a local or R2 part upload URL |
| `POST` | `/recordings/{id}/parts/{part_number}/ack` | Confirm a chunk arrived, including after a direct R2 PUT |
| `PUT` | `/local-upload/{key}/parts/{part_number}` | Local-only part receive |
| `POST` | `/recordings/{id}/complete` | Assemble parts, verify object, save actual specs |
| `POST` | `/recordings/{id}/fail` | Mark a failed upload |
| `GET` | `/local-media/{key}` | Local-only playback |
| `GET` | `/recordings` | Paginated dashboard list |
| `GET` | `/recordings/{id}` | Detail and playback URL |

The dashboard is open. There is no password in this demo.

## 9. Caching

Redis is used for three jobs only:

- Dashboard list cache, about 20 seconds
- Multipart upload session state and received part numbers
- Rate limit on upload starts

If Redis is down, the API still reads Postgres. Cache is not the source of truth.

## 10. Phases

Work proceeds one phase at a time. The next phase starts only after confirmation.

### Phase 0: Implementation report

Write this file. No app code. No third-party accounts.

Status: complete.

### Phase 1: Local backend

Build FastAPI, Docker Postgres/Redis, selectable specs, and local chunked upload to disk.

Third-party work: none. Docker runs locally.

Status: complete. Local API verified with a two-chunk upload, assemble, and playback.

Local run:

```bash
docker compose up -d
python3 -m venv .venv
source .venv/bin/activate
pip install -r backend/requirements.txt
cd backend && uvicorn app.main:app --reload --port 8000
```

Health check: `GET http://localhost:8000/health`

### Phase 2: Local frontend

Build the recorder with resolution/fps/camera choices, chunked upload UI, dashboard, and playback.

Third-party work: none.

Status: complete. Recorder settings, open dashboard list, and detail pages verified in the browser.

Local run:

```bash
cd frontend
npm install
npm run dev
```

Open `http://127.0.0.1:5173`. The dashboard is open, with no password.

### Phase 3: Local end-to-end demo

Run the full local flow and verify phone/laptop layouts, chunk retry, and dashboard playback.

Third-party work: none.

Status: complete. Local laptop recording, chunked upload, dashboard playback, phone-width layouts, chunk retry, and Redis-down dashboard fallback were verified.

Verified locally:

- Laptop camera recorded a 720p / 24 fps / rear-camera clip, uploaded it, and stored requested vs actual specs.
- Dashboard listed the clip and played it back at 1280×720.
- Phone-width layout stacked recorder fields and switched the dashboard to the mobile list.
- A failed later chunk can retry the same recording and skip parts already uploaded.
- Dashboard list still loads if Redis is stopped after the API has started.

Local run: keep Docker Postgres/Redis, FastAPI on port 8000, and Vite on port 5173. Open `http://127.0.0.1:5173`.

### Phase 4: Production adapters

Add R2 multipart upload, Upstash cache, Dockerfile, Render blueprint, and env examples. Code can be written before accounts exist.

Third-party work: none required to write the adapters. Live keys are needed only to test against real cloud services.

Status: complete. Local storage still works. R2 and Upstash adapters, Docker image, Render blueprint, and env examples are in place. Live cloud keys were not used.

Verified without cloud accounts:

- Local two-chunk upload still assembles and plays back.
- Browser recording still uploads after the new chunk-ack step and plays on the dashboard.
- R2 multipart helpers return presigned part URLs and complete with listed ETags, using a mocked S3 client.
- Upstash REST cache get/set/list/rate-limit commands work against a fake REST client.
- `STORAGE_BACKEND=r2` refuses to start without R2 credentials.
- Docker image `field-recorder-api:phase4` builds.
- Frontend production build succeeds.

### Phase 5: Hosting

Create cloud resources, deploy FastAPI to Render, deploy the UI to Vercel, and test the live URL on a phone and laptop.

Third-party work: required. See section 11.

Status: in progress. Neon, R2, and Upstash are connected. Render and Vercel are still needed before deploy. CORS still needs to be set on the bucket after the Vercel URL exists.

### Phase 6: Assessment package

Finish this report and the README with live URLs, storage answers, demo script, and known limits.

Third-party work: none, unless a live URL still needs to be checked.

### Phase 7: Optional RAG later

Not part of the first demo. Later, clips could be transcribed and searched by spoken content. That is separate from upload reliability.

## 11. Third-party tasks

These need accounts, logins, or secrets. Local Phases 1-3 do not need them.

| Service | Manual work | Needed by |
|---|---|---|
| Neon | Create a project and copy `DATABASE_URL` | Phase 5 |
| Cloudflare R2 | Create a bucket, API token, and CORS for the Vercel origin | Phase 5 |
| Upstash | Create Redis and copy REST URL and token | Phase 5 |
| Render | Create a web service and set env vars | Phase 5 |
| Vercel | Create/login and deploy the frontend | Phase 5 |

Recommended split: you create the accounts and paste keys; the agent wires env vars and deploys. If you want the agent to do a login or dashboard step, say so at the start of that phase.

Phase 0 has no third-party work.

## 12. Local vs production

| Concern | Local | Production |
|---|---|---|
| UI | Vite on `localhost:5173` | Vercel |
| API | FastAPI on `localhost:8000` | Render |
| Database | Docker Postgres | Neon |
| Files | `backend/data/uploads` | Cloudflare R2 |
| Cache | Docker Redis | Upstash |
| Upload | Chunks PUT to FastAPI, then assembled on disk | Chunks PUT to R2 via presigned URLs |

## 13. Test plan

- Laptop Chrome: choose 720p or 1080p, record, chunked upload, dashboard playback
- Phone layout: permission prompt, front/rear camera, record, upload
- Spec chips show requested vs actual settings
- A failed chunk can retry without re-uploading the whole file
- Dashboard opens without a password and lists uploaded clips
- Dashboard still loads if Redis is unavailable
- Production path: file in R2, row in Neon, UI on Vercel

## 14. Interview talking points

- Where are recordings stored? Cloudflare R2.
- Where is the database stored? Neon Postgres, metadata only.
- How is it stored? One object per clip, one Postgres row pointing at the object key.
- Why not store video in Neon? Postgres is for rows. Video files are large and belong in object storage.
- Why chunked upload? Weak phone networks can retry one part instead of the whole file.
- Why not RAG for upload? RAG is AI search. Chunked multipart upload is what improves uploading.
- Why Vercel plus FastAPI? Vercel hosts the public UI. FastAPI issues signed URLs. Video bytes go to R2.

## 15. Out of scope for the first demo

- User accounts or OTP
- Server-side transcoding
- RAG / AI search
- Paid always-on hosting

## 16. Current status

- Phase 0: complete
- Phase 1: complete
- Phase 2: complete
- Phase 3: complete
- Phase 4: complete
- Phase 5: in progress. Neon, R2, and Upstash are ready. Waiting for Render and Vercel.
- Phases 6-7: not started
- Third-party accounts: Neon, R2, and Upstash received. Render and Vercel still needed.
