# OTELSYS SaaS / Multi-Tenant Migration Plan

Status: planning only. No production schema or application behavior has been changed.

## Decisions
- Customer segment: all hotel sizes; packages are limited by room count.
- Billing: annual subscription.
- Trial: 15 days.
- Tenant URL: `{hotel-slug}.otelsys.com`.
- Initial payment workflow: bank transfer / manual verification and manual license activation.
- Existing 53-room demo hotel: preserve as the first tenant; do not recreate or discard its operational records.

## Current repository and database findings

Repository:
- Repository: `azmiulas/OTELSYS-Hotel-Management-System`
- Working branch at audit time: `azmiulas-django-web-migration`
- Audited HEAD: `912ca45675815c76a25ad4b5c5fd10ed2c841168`
- Django app: `hotel`; migrations in repository: `0001_initial.py` through `0038_room_guest_drafts.py` (38 app migrations).
- Existing models include Room, RoomDateLock, Reservation, ReservationAdditionalRoom, ReservationRoomPlan, RoomTypeRate, ReservationGuestDraft, ReservationRoomTypePlan, ReservationNightlyRate, Customer, CustomerPhoto, Guest, RoomPayment, ManualPosting, BusinessDay, NightAudit and NightAuditPosting.
- Existing model relationships span rooms, reservations, room plans, guests, customers, payments, postings and night audit. Tenant ownership must be consistent across these linked records.
- Existing global uniqueness includes Room.number and Reservation.reservation_id. These must become tenant-scoped uniqueness constraints after duplicate checks and data backfill.
- Current Django settings use DATABASE_URL for PostgreSQL and SQLite locally.

Connected Supabase project inspected read-only:
- Project ref: `qaxgjrjwenthvnndkptj`, status reported ACTIVE_HEALTHY.
- Public schema has 27 tables.
- Current observed operational data includes 53 rooms, 40 reservations, 7 guests, 7 customer profiles, 5 room payments, 1 business-day record, 8 night-audit records, 23 night-audit postings, 40 reservation room plans, 17 reservation room-type plans and 1 customer photo.
- One Django auth user exists.
- All 27 listed public tables currently report RLS disabled.
- The database has existing operational/customer data. Treat it as production-like data: do not reset, truncate, rename, drop, or run speculative migrations against it.
- Supabase's migration listing did not show Supabase CLI migrations; Django's `django_migrations` table is present. Reconcile Django's applied migration records against repository migrations before any schema change.

## Backup and recovery gates

### Code backup
- Created GitHub backup branch `backup/pre-multitenant-2026-12-11` at audited HEAD `912ca45675815c76a25ad4b5c5fd10ed2c841168`.
- This is a source-code rollback point only. It is not a database backup.

### Database backup — NOT YET COMPLETED
Before any schema/data migration:
1. Identify the exact production DATABASE_URL / Supabase project used by the live Render service; do not assume a project from its name alone.
2. Take a provider-supported full database backup or a PostgreSQL logical dump (schema + data) and store it outside the live database/project.
3. Confirm backup completion, timestamp, size and retention; ensure credentials/secrets are not committed to GitHub.
4. Restore the backup into an isolated staging database and verify table counts, key relationships, Django auth login, reservation/folio workflows and uploaded customer photo data.
5. Record a tested rollback procedure and a named recovery point.
6. Do not proceed to a destructive or locking migration until restore verification succeeds.

The connected tools did not expose a direct database dump/backup operation in this audit. No database backup has been taken or claimed.

## Target architecture

- One Django application and PostgreSQL database initially, with shared tables and a mandatory tenant foreign key on tenant-owned records.
- A `Tenant/Hotel` record is the business boundary.
- `TenantMembership` links Django users to one or more hotels and carries a role (owner, manager, front desk, finance, housekeeping, read-only/support as applicable).
- Tenant resolution uses a validated subdomain slug, but hostname alone is never authorization. The authenticated user must have active membership in the resolved tenant.
- The platform administration area is separate from hotel-level administration.
- Subscription state is checked centrally; tenant data remains retained during grace/suspension according to contract and retention policy.
- Manual payments are recorded with amount, currency, period, evidence/reference, received date, verifier, status and audit trail. License activation requires authorized confirmation.
- Trial is created once per tenant, starts at tenant activation, lasts 15 calendar days, and cannot be reset by creating another user.
- Wildcard DNS and TLS for `*.otelsys.com` are required before production subdomain routing.

## Tenant-scoped model inventory

Tenant ownership must cover at least:
- Room
- Reservation
- RoomDateLock
- ReservationAdditionalRoom
- ReservationRoomPlan
- RoomTypeRate
- ReservationGuestDraft
- ReservationRoomTypePlan
- ReservationNightlyRate
- Customer
- CustomerPhoto (ownership follows Customer and must be validated)
- Guest
- RoomPayment
- ManualPosting
- BusinessDay
- NightAudit
- NightAuditPosting

Django auth/session/content-type tables require a separate security design. Do not blindly add tenant_id to Django's framework tables. User access to hotel data is controlled through membership and tenant-scoped application queries; platform administrators are explicitly separated.

## Migration strategy (expand → backfill → enforce)

### Phase 0 — Inventory and baseline (no production writes)
- Capture the exact Render deployment commit and database target.
- Compare all 38 repository hotel migrations with `django_migrations`.
- Inventory every model manager query, admin action, background task, form, export, report, API endpoint and raw SQL path that reads or writes tenant data.
- Record baseline row counts and representative reservation, guest, payment, folio, night-audit and room-plan relationships.
- Confirm the current demo tenant identity and slug with the product owner.

### Phase 1 — Additive schema
- Add Tenant, TenantMembership, SubscriptionPlan, Subscription, Trial, ManualPayment and TenantDomain models.
- Add nullable `tenant_id` foreign keys to tenant-owned tables in an additive migration.
- Do not remove or alter existing global unique constraints yet.
- Add tenant indexes.
- Keep current application behavior unchanged while this additive schema is reviewed in staging.

### Phase 2 — Backfill existing demo data
- Create one tenant record for the existing 53-room demo hotel.
- Backfill every existing tenant-owned row to that same tenant, preserving all primary keys, reservation numbers, room numbers, timestamps, amounts and foreign keys.
- Backfill related rows by following their parent reservation/room/customer/room-plan relationships; do not infer ownership from user-supplied values.
- Verify zero null tenant IDs, no cross-tenant foreign-key relationships, and unchanged row counts before enforcing constraints.
- Map the existing staff account to the demo tenant via TenantMembership; preserve its credentials and permissions pending role review.

### Phase 3 — Enforce tenant isolation
- Make tenant_id non-null on tenant-owned tables.
- Replace global uniqueness with tenant-scoped constraints, for example unique (tenant_id, room_number) and unique (tenant_id, reservation_id).
- Add composite integrity checks where needed so linked room/reservation/guest/payment records cannot cross tenant boundaries.
- Implement tenant-aware queryset/service boundaries and deny access by default if tenant context is missing.
- Add PostgreSQL RLS policies only after the identity/tenant context mechanism is designed, implemented and tested. Never enable RLS globally without policies: that can block Django's access, while incomplete policies can expose data.
- Review SECURITY DEFINER functions, views, storage and direct Data API exposure separately.

### Phase 4 — Application integration
- Tenant-aware login and subdomain middleware.
- Tenant-scoped dashboards, room inventory, reservations, guest records, folios, payments, postings, night audit, reports, exports and admin.
- Tenant-aware reservation numbering and room numbering.
- Tenant-specific business day, currency/configuration, room types, rates and operational settings.
- Platform admin and hotel admin separated.
- Ensure no request parameter, hidden form field or client-side tenant ID can override server-resolved tenant context.

### Phase 5 — Trial and annual manual billing
- Configure room-count packages for small, medium and large hotels; define exact limits/prices before sales.
- 15-day trial lifecycle and reminder schedule.
- Annual subscription period, invoice/receipt record, manual bank transfer confirmation and license activation.
- Expiry/grace/suspension states; never delete customer operational data automatically.
- Audit every manual activation, extension, suspension and payment confirmation.

### Phase 6 — Staging verification and pilot
- Cross-tenant isolation tests for every read/write route and object lookup.
- Duplicate room and reservation numbers across two tenants must work; duplicates within one tenant must fail.
- Validate reservation creation/edit/cancel, check-in/out, room transfer, guest/customer, payments, folio, posting, night audit, reports and exports.
- Restore-test the backup.
- Load-test realistic small/medium/large hotel sizes.
- Pilot with a separate test hotel before onboarding paying customers.

## Critical security finding

The inspected Supabase project currently reports RLS disabled on all 27 public tables, including hotel operational tables and Django auth/session tables. Supabase's advisor classifies this as critical because tables exposed through its Data API may be accessible to anon/authenticated roles if grants permit.

Do not blindly execute the advisor's blanket ENABLE ROW LEVEL SECURITY SQL: without correct policies, it can block legitimate access; incomplete policies can still permit cross-tenant access. Before commercial launch:
1. Confirm whether the Supabase Data API is enabled/exposed and what grants exist.
2. Confirm that browser clients never receive a database owner/service credential.
3. Define least-privilege grants and policies for every exposed table.
4. Prefer Django server-side database access; keep privileged credentials server-only.
5. Test unauthorized access using anon, authenticated, hotel A and hotel B identities.

## Non-goals for the first migration
- No payment gateway integration; initial collection is manual bank transfer.
- No rewrite of the desktop Tkinter application.
- No redesign of existing hotel workflows/UI.
- No deletion or reset of demo data.
- No production schema changes until database backup and staging restore are verified.

## Current status
- Code backup branch: created.
- Planning branch: separate from the Render-connected working branch.
- Database inspection: read-only.
- Database backup: pending.
- Production schema changes: none.
- First implementation gate: finish the database backup/restore and tenant data inventory, then implement only the additive Phase 1 models/migration on a non-production branch.
