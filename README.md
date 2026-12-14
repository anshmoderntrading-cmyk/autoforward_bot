# autoforward_bot

## Links kahan save hote hain

Render free hosting har restart par disk mita deta hai, isliye bot channel links Supabase me rakhta hai
(table `af_store`, sirf `af_load` / `af_save` functions se, bot ki chaabi `AF_SECRET` ke saath).

Render env variables:
- `BOT_TOKEN` – Telegram bot token
- `SUPABASE_URL` – Supabase project URL
- `SUPABASE_KEY` – Supabase publishable (anon) key
- `AF_SECRET` – bot ki chaabi (Supabase `af_config` me iska sha256 hash hai)
- `MODE` – `copy` (default) ya `forward`
