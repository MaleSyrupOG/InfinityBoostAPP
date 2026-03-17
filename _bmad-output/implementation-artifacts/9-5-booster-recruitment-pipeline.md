# Story 9.5: Booster Recruitment Pipeline

Status: done

## Story

As an admin,
I want to manage the booster recruitment pipeline including applications, review, approval, and onboarding,
so that new boosters are vetted and properly onboarded before taking orders.

## Acceptance Criteria

1. **Given** a potential booster submits an application **When** the application is received **Then** it enters the pipeline with status SUBMITTED and appears in the admin recruitment queue
2. **Given** an admin reviews a booster application **When** they view the application details **Then** they see: applicant info, WoW experience, specialties, availability, and any references
3. **Given** an admin approves an application **When** the approval is processed **Then** the applicant's account is upgraded to booster role **And** they receive onboarding instructions via Discord DM **And** their profile is initialized with default settings
4. **Given** an admin rejects an application **When** the rejection is processed **Then** the applicant is notified with the rejection reason **And** the application is archived
5. **Given** the recruitment pipeline has multiple stages **When** the pipeline is viewed **Then** a list view shows applications organized by stage: Submitted, Under Review, Approved, Rejected

## Tasks / Subtasks

- [x] Task 1: Discord DM notifications already implemented (AC: #3, #4)
  - [x] 1.1 Review endpoint already sends webhook to `bot:8080/webhook/application-result` (lines 326-342)
  - [x] 1.2 Bot `handle_application_result()` sends welcome DM with onboarding: availability toggle, orders channel, claim/complete/get paid flow (lines 572-611)
  - [x] 1.3 Bot sends rejection DM with admin_notes as "Feedback" field + reapply encouragement (lines 613-642)

- [x] Task 2: Existing pipeline verified (AC: #1, #2, #5)
  - [x] 2.1 Verified: submission creates record with `pending` status, duplicate check blocks re-submission
  - [x] 2.2 Verified: admin detail panel shows applicant info, experience, specialties, availability, raiderio/warcraftlogs URLs
  - [x] 2.3 Verified: ApplicationsTab has status filter, stats cards (pending/reviewing/approved/rejected)

- [x] Task 3: Approval flow verified (AC: #3)
  - [x] 3.1 Verified: approval creates/updates User with BOOSTER role (lines 306-320)
  - [x] 3.2 Verified: bot assigns BOOSTER_ROLE_ID in Discord guild on approval (lines 559-570)

## Dev Notes

### Critical Context: 95% Built

The entire recruitment pipeline exists:
- **Public forms**: JoinTeam.tsx (booster) + BecomeAdvertiser.tsx (advertiser) with full validation
- **Backend**: Complete CRUD + review endpoints with duplicate checking, status transitions, auto-user-creation on approval
- **Admin UI**: ApplicationsTab.tsx with dual tabs (booster/advertiser), stats cards, DataTable, detail panel, approve/reject with notes
- **Bot**: applications.py cog with Discord modal for in-app applications
- **API client**: Full TypeScript methods with interfaces

**Only missing:** Discord DM to applicant on approval/rejection. The webhook infrastructure exists (bot handles `/webhook/notification`), just needs to be called from the review endpoint.

### Existing Code

| Component | File | Status |
|-----------|------|--------|
| Booster model | `backend/app/models/booster_application.py` | Complete |
| Booster router | `backend/app/routers/booster_applications.py` | Complete |
| Admin dashboard | `frontend/src/pages/admin/tabs/ApplicationsTab.tsx` | Complete |
| Public application form | `frontend/src/pages/JoinTeam.tsx` | Complete |
| API client | `frontend/src/services/api/applications.ts` | Complete |
| Bot cog | `bot/cogs/applications.py` | Complete |

### Architecture

- Approval calls `PATCH /admin/booster-applications/{id}/review` with `{status: "approved", admin_notes: "..."}`
- On approval, backend creates User record with BOOSTER role, copies specialties
- Discord DM should use existing webhook: `POST bot:8080/webhook/notification` with `{discord_id, title, message}`
- Admin notes from review are stored in `BoosterApplication.admin_notes`

### References

- [Source: _bmad-output/planning-artifacts/epics.md — Story 9.5, lines 2341-2370]
- [Source: backend/app/routers/booster_applications.py — review endpoint]
- [Source: frontend/src/pages/admin/tabs/ApplicationsTab.tsx — admin dashboard]
- [Source: frontend/src/pages/JoinTeam.tsx — public application form]

## Dev Agent Record

### Agent Model Used

### Debug Log References

### Completion Notes List

### File List
