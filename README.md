# Private Discord SMS Test Bot

A private Discord bot for **consent-verified SMS testing**. It is not an SMS bomber.
The bot only sends a fixed test message to the phone number that the same Discord user
has verified through Twilio Verify. It does not accept arbitrary recipient numbers for
message sending, bulk sends, repeated sends, or duration-based bombing.

## Features

- Private allowlist and admin controls
- Discord slash commands
- SQLite credit ledger
- Daily credits
- Twilio Verify phone ownership check
- Explicit opt-in before the test message flow
- One fixed test message to the user's own verified number
- Daily send limit and credit deduction
- Admin credit management and phone-verification revocation

## 1. Create the Discord application

1. Open https://discord.com/developers/applications
2. Create an application and add a Bot under **Bot**.
3. Copy the bot token. Treat it like a password.
4. Under **OAuth2 > URL Generator**, select `bot` and `applications.commands`.
5. Give it permission to use commands and view the server. Avoid Administrator permission.
6. Open the generated invite URL and add the bot to your server.
7. Enable the bot only in the server where you intend to use it.

You need the Discord server ID, your Discord user ID, and the IDs of any approved users.
Enable Developer Mode in Discord, then right-click a server/user and choose Copy ID.

## 2. Configure Twilio

1. Create a Twilio account and complete any required account verification.
2. Create a **Verify Service** in the Twilio Console.
3. Obtain your Account SID, Auth Token, Verify Service SID, and an SMS-capable Twilio number.
4. Check Twilio's current country, destination, trial-account, and regulatory restrictions.
5. Never publish credentials or commit them to Git.

Twilio Verify sends a one-time code to the number being verified. The bot then permits
a single fixed test message only to that same verified number. Twilio account approval
and destination-country rules still apply.

## 3. Configure environment variables

Copy `.env.example` to `.env` and fill in:

- `DISCORD_TOKEN`
- `GUILD_ID`
- `ALLOWED_USER_IDS`
- `ADMIN_USER_IDS`
- `TWILIO_ACCOUNT_SID`
- `TWILIO_AUTH_TOKEN`
- `TWILIO_VERIFY_SERVICE_SID`
- `TWILIO_FROM_NUMBER`

Keep `.env` private. Do not send it to anyone or upload it to a public repository.

For private access, only IDs listed in `ALLOWED_USER_IDS` or `ADMIN_USER_IDS` can use
the bot. Admin IDs can manage credits. Optional admin roles are configured with
`ADMIN_ROLE_IDS`. Keep the allowlist short.

## 4. Run locally for the first test

Python 3.11 or 3.12 is recommended.

```bash
python -m venv .venv
```

Windows PowerShell:
```powershell
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
copy .env.example .env
```

macOS/Linux:
```bash
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```

Edit `.env`, then run:

```bash
python -m bot.main
```

The bot syncs commands to the configured `GUILD_ID`, so commands should appear quickly
in that server.

## 5. Deploy to cloud

Use a host that supports a continuously running Docker worker, such as a Railway
service or a Render Background Worker. Do **not** deploy this as a short-lived web
request/serverless function.

1. Create a private Git repository and upload the project files.
2. Create a new Docker-based service/worker from that repository.
3. Add every required `.env` value as a secret/environment variable in the host dashboard.
4. Set the persistent volume/path for `data/` if your host supports persistent storage.
   Mount it at `/app/data` so the SQLite database survives redeploys.
5. Deploy and inspect logs for `Synced ... commands` and `Logged in as ...`.
6. Restrict dashboard access and never expose environment variables.

SQLite is suitable for a small private server. For larger deployments, use a managed
PostgreSQL database and adapt the database layer.

## Commands

- `/start` register
- `/help` show commands
- `/balance` show credits
- `/daily` claim daily credits
- `/verify_phone phone:+...` request verification for your own phone
- `/confirm_phone code:123456` confirm the code
- `/send_test` send one fixed test SMS to your verified phone
- `/history` show recent credit activity
- `/addcredits member amount` admin only
- `/removecredits member amount` admin only
- `/revoke_phone member` admin only

## Safety and operating notes

- Only add people who have a legitimate reason to use the private test bot.
- Users must verify a number they own or are authorized to use.
- The `/send_test` command has a per-user daily cap configured by `MAX_SMS_PER_DAY`.
- Keep the fixed test message short and clearly identify it as a test.
- Honor opt-out requests and remove/revoke a number when asked.
- Do not add arbitrary-number, bulk, repeat, or timed-send features.
- Do not store or log verification codes or Twilio auth credentials.
- Review applicable messaging laws and Twilio's current acceptable-use policies.

## Troubleshooting

**Commands do not appear:** Confirm `GUILD_ID` is correct, the bot was invited with
`applications.commands`, and the bot is online.

**Access denied:** Add your Discord user ID to `ALLOWED_USER_IDS` or `ADMIN_USER_IDS`.
Use comma-separated IDs with no names.

**Verification fails:** Check the Verify Service SID, Twilio account status, destination
country permissions, and whether the number uses E.164 format (for example `+14155552671`).

**SMS send fails:** Check the Twilio sender number, destination permissions, trial-account
verification requirements, and the Twilio console error details.
