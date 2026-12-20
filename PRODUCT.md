# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Stack

Delegated by the approved implementation plan: Vite + React + TypeScript frontend, FastAPI backend. Local demo first; Vercel hosts the UI later.

## Users

Contributors recording short videos on a phone or laptop, and an operator reviewing those submissions on a dashboard. This is an assessment demo of a country-scale capture tool.

## Product Purpose

Let a contributor choose capture settings, record a color clip, upload it in chunks, and let an operator inspect playback plus requested vs actual specs.

## Positioning

The browser records with user-selected resolution, frame rate, and camera. FastAPI issues chunk upload URLs. Video bytes go to object storage. Metadata lives in Postgres. The dashboard lists and plays recordings.

## Constraints

- FastAPI backend, Vite frontend
- Works on phones and laptops
- User chooses 720p / 1080p / 4K, 24 / 30 / 60 fps, and front or rear camera
- Defaults: color, mono audio, 48 kHz, 60 second max
- Assessment demo, not full production auth

## Assumptions

Inferred from the approved implementation plan and the user's confirmation to build Phase 2. No separate visual interview was run because the user asked to proceed with the frontend phase.
