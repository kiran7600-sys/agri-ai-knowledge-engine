# Supabase Setup — Agri AI Knowledge Engine

Project ref: `rmrrhwnobvprmwcpcprv`

## Option A: Apply Migrations via Supabase Dashboard (Easiest)

1. Open your Supabase Dashboard → **SQL Editor**.
2. Run [`migrations/0001_initial_schema.sql`](migrations/0001_initial_schema.sql) to enable `pgvector`, create all tables, indexes, triggers, and enable RLS.
3. Run [`migrations/0002_storage_bucket.sql`](migrations/0002_storage_bucket.sql) to create the private `agri-source-documents` Storage bucket.

## Option B: Apply Migrations via Supabase CLI

If you install the [Supabase CLI](https://supabase.com/docs/guides/cli):

```powershell
supabase login
supabase init
supabase link --project-ref rmrrhwnobvprmwcpcprv
supabase db push
```

## Configure `backend/.env`

Fill in the server-side credentials in `backend/.env` (never commit this file and never copy secrets to `frontend/.env.local`):

- `SUPABASE_URL=https://rmrrhwnobvprmwcpcprv.supabase.co`
- `SUPABASE_SERVICE_ROLE_KEY=<your secret/service_role key from Supabase Settings -> API Keys>`
- `DATABASE_URL=<your PostgreSQL connection URI>`
  - **IPv4 Note:** `db.rmrrhwnobvprmwcpcprv.supabase.co` currently resolves to IPv6 (`AAAA`) only. If your local network is IPv4-only, copy the **Session Pooler** connection string from **Supabase Dashboard → Connect** instead of the direct connection string.
