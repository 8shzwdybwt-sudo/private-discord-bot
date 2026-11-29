import os
import re
import logging
import asyncio
from datetime import datetime, timezone, date
from pathlib import Path

import discord
from discord import app_commands
from discord.ext import commands
from dotenv import load_dotenv
from twilio.rest import Client
from twilio.base.exceptions import TwilioRestException

from bot.database import Database

load_dotenv()
logging.basicConfig(
    level=os.getenv("LOG_LEVEL", "INFO"),
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)
log = logging.getLogger("private-sms-bot")

DISCORD_TOKEN = os.getenv("DISCORD_TOKEN", "").strip()
GUILD_ID = os.getenv("GUILD_ID", "").strip()
ALLOWED_USER_IDS = {int(x) for x in os.getenv("ALLOWED_USER_IDS", "").split(",") if x.strip().isdigit()}
ADMIN_USER_IDS = {int(x) for x in os.getenv("ADMIN_USER_IDS", "").split(",") if x.strip().isdigit()}
ADMIN_ROLE_IDS = {int(x) for x in os.getenv("ADMIN_ROLE_IDS", "").split(",") if x.strip().isdigit()}
TWILIO_ACCOUNT_SID = os.getenv("TWILIO_ACCOUNT_SID", "").strip()
TWILIO_AUTH_TOKEN = os.getenv("TWILIO_AUTH_TOKEN", "").strip()
TWILIO_VERIFY_SERVICE_SID = os.getenv("TWILIO_VERIFY_SERVICE_SID", "").strip()
TWILIO_FROM_NUMBER = os.getenv("TWILIO_FROM_NUMBER", "").strip()
STARTING_CREDITS = int(os.getenv("STARTING_CREDITS", "3"))
DAILY_CREDITS = int(os.getenv("DAILY_CREDITS", "1"))
SMS_CREDIT_COST = int(os.getenv("SMS_CREDIT_COST", "1"))
MAX_SMS_PER_DAY = int(os.getenv("MAX_SMS_PER_DAY", "3"))
DB_PATH = os.getenv("DB_PATH", "data/bot.sqlite3")
TEST_MESSAGE = os.getenv(
    "TEST_MESSAGE",
    "This is a test SMS requested by you through a Discord bot. No reply is needed.",
)

if not DISCORD_TOKEN:
    raise RuntimeError("DISCORD_TOKEN is missing. Copy .env.example to .env and configure it.")

db = Database(DB_PATH)
twilio = None
if TWILIO_ACCOUNT_SID and TWILIO_AUTH_TOKEN:
    twilio = Client(TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN)

intents = discord.Intents.default()
bot = commands.Bot(command_prefix="!", intents=intents)


def is_allowed(user_id: int) -> bool:
    return user_id in ALLOWED_USER_IDS or user_id in ADMIN_USER_IDS


def is_admin(interaction: discord.Interaction) -> bool:
    if interaction.user.id in ADMIN_USER_IDS:
        return True
    roles = getattr(interaction.user, "roles", [])
    return any(role.id in ADMIN_ROLE_IDS for role in roles)


async def private_access(interaction: discord.Interaction) -> bool:
    if not is_allowed(interaction.user.id) and not is_admin(interaction):
        await interaction.response.send_message(
            "This bot is private. Ask a server administrator for access.",
            ephemeral=True,
        )
        return False
    return True


def normalize_phone(value: str) -> str | None:
    # E.164 format, e.g. +14155552671. Do not accept short codes or extensions.
    value = value.strip().replace(" ", "").replace("-", "").replace("(", "").replace(")", "")
    if re.fullmatch(r"\+[1-9]\d{7,14}", value):
        return value
    return None


async def send_verify_code(phone: str):
    if not twilio or not TWILIO_VERIFY_SERVICE_SID:
        raise RuntimeError("Twilio Verify is not configured.")
    return await asyncio.to_thread(
        twilio.verify.v2.services(TWILIO_VERIFY_SERVICE_SID).verifications.create,
        to=phone,
        channel="sms",
    )


async def check_verify_code(phone: str, code: str):
    if not twilio or not TWILIO_VERIFY_SERVICE_SID:
        raise RuntimeError("Twilio Verify is not configured.")
    return await asyncio.to_thread(
        twilio.verify.v2.services(TWILIO_VERIFY_SERVICE_SID).verification_checks.create,
        to=phone,
        code=code.strip(),
    )


async def send_test_sms(phone: str):
    if not twilio or not TWILIO_FROM_NUMBER:
        raise RuntimeError("Twilio messaging is not configured.")
    return await asyncio.to_thread(
        twilio.messages.create,
        body=TEST_MESSAGE,
        from_=TWILIO_FROM_NUMBER,
        to=phone,
    )


@bot.event
async def on_ready():
    try:
        if GUILD_ID.isdigit():
            guild = discord.Object(id=int(GUILD_ID))
            bot.tree.copy_global_to(guild=guild)
            synced = await bot.tree.sync(guild=guild)
            log.info("Synced %s commands to guild %s", len(synced), GUILD_ID)
        else:
            synced = await bot.tree.sync()
            log.info("Synced %s global commands", len(synced))
    except Exception:
        log.exception("Command sync failed")
    log.info("Logged in as %s (%s)", bot.user, bot.user.id)


@bot.tree.command(name="start", description="Register for this private bot")
async def start(interaction: discord.Interaction):
    if not await private_access(interaction):
        return
    created = db.ensure_user(interaction.user.id, STARTING_CREDITS)
    balance = db.balance(interaction.user.id)
    msg = "Your account is ready." if created else "Your account already exists."
    await interaction.response.send_message(
        f"{msg} Your balance is **{balance}** credits. Use `/help` to see commands.",
        ephemeral=True,
    )


@bot.tree.command(name="help", description="Show available bot commands")
async def help_command(interaction: discord.Interaction):
    if not await private_access(interaction):
        return
    text = (
        "**Private SMS test bot**\n"
        "`/start` Register your account\n"
        "`/balance` Check your credits\n"
        "`/daily` Claim daily credits\n"
        "`/verify_phone` Verify your own phone and explicitly opt in\n"
        "`/confirm_phone` Finish verification with the SMS code\n"
        "`/send_test` Send one test SMS to your verified number\n"
        "`/history` View your recent credit activity\n"
    )
    if is_admin(interaction):
        text += (
            "\n**Admin commands**\n"
            "`/addcredits` Add credits to a member\n"
            "`/removecredits` Remove credits from a member\n"
            "`/revoke_phone` Revoke a member's verified number\n"
        )
    await interaction.response.send_message(text, ephemeral=True)


@bot.tree.command(name="balance", description="Check your credit balance")
async def balance(interaction: discord.Interaction):
    if not await private_access(interaction):
        return
    db.ensure_user(interaction.user.id, STARTING_CREDITS)
    await interaction.response.send_message(
        f"You have **{db.balance(interaction.user.id)}** credits.",
        ephemeral=True,
    )


@bot.tree.command(name="daily", description="Claim your daily credits")
async def daily(interaction: discord.Interaction):
    if not await private_access(interaction):
        return
    db.ensure_user(interaction.user.id, STARTING_CREDITS)
    ok, new_balance = db.claim_daily(interaction.user.id, DAILY_CREDITS)
    if ok:
        await interaction.response.send_message(
            f"You received **{DAILY_CREDITS}** daily credits. New balance: **{new_balance}**.",
            ephemeral=True,
        )
    else:
        await interaction.response.send_message(
            f"You already claimed today's reward. Balance: **{new_balance}**.",
            ephemeral=True,
        )


@bot.tree.command(name="verify_phone", description="Request verification for your own phone number")
@app_commands.describe(phone="Your phone number in international E.164 format, e.g. +14155552671")
async def verify_phone(interaction: discord.Interaction, phone: str):
    if not await private_access(interaction):
        return
    normalized = normalize_phone(phone)
    if not normalized:
        await interaction.response.send_message(
            "Use international E.164 format, for example `+14155552671`.",
            ephemeral=True,
        )
        return
    if not interaction.response.is_done():
        await interaction.response.defer(ephemeral=True, thinking=True)
    try:
        await asyncio.to_thread(db.set_pending_phone, interaction.user.id, normalized)
        await send_verify_code(normalized)
        await interaction.followup.send(
            "A verification code was requested. Only enter a code sent to a number you own "
            "or are authorized to use. Use `/confirm_phone` to finish. "
            "By proceeding, you confirm that you consent to receive this one-time verification "
            "message and the test message you request.",
            ephemeral=True,
        )
    except Exception as exc:
        log.warning("Verification request failed for user %s: %s", interaction.user.id, exc)
        await interaction.followup.send(
            "Verification could not be started. Check the bot's Twilio configuration or try later.",
            ephemeral=True,
        )


@bot.tree.command(name="confirm_phone", description="Confirm your phone verification code")
@app_commands.describe(code="The code sent to your phone")
async def confirm_phone(interaction: discord.Interaction, code: str):
    if not await private_access(interaction):
        return
    pending = db.pending_phone(interaction.user.id)
    if not pending:
        await interaction.response.send_message(
            "No pending phone verification. Start with `/verify_phone`.",
            ephemeral=True,
        )
        return
    await interaction.response.defer(ephemeral=True, thinking=True)
    try:
        result = await check_verify_code(pending, code)
        if result.status == "approved":
            db.confirm_phone(interaction.user.id, pending)
            await interaction.followup.send(
                "Phone verified. You are opted in for the test SMS you request. "
                "Use `/send_test` when ready.",
                ephemeral=True,
            )
        else:
            await interaction.followup.send("That code was not approved. Try again.", ephemeral=True)
    except Exception as exc:
        log.warning("Verification check failed for user %s: %s", interaction.user.id, exc)
        await interaction.followup.send(
            "The verification check failed. Check the code and try again.",
            ephemeral=True,
        )


@bot.tree.command(name="send_test", description="Send one test SMS to your verified phone")
async def send_test(interaction: discord.Interaction):
    if not await private_access(interaction):
        return
    db.ensure_user(interaction.user.id, STARTING_CREDITS)
    phone = db.verified_phone(interaction.user.id)
    if not phone:
        await interaction.response.send_message(
            "Verify your own phone first with `/verify_phone` and `/confirm_phone`.",
            ephemeral=True,
        )
        return
    if db.balance(interaction.user.id) < SMS_CREDIT_COST:
        await interaction.response.send_message("You do not have enough credits.", ephemeral=True)
        return
    if db.sms_count_today(interaction.user.id) >= MAX_SMS_PER_DAY:
        await interaction.response.send_message(
            f"Daily test limit reached ({MAX_SMS_PER_DAY} messages).",
            ephemeral=True,
        )
        return
    await interaction.response.defer(ephemeral=True, thinking=True)
    try:
        # Charge only after Twilio confirms message creation.
        result = await send_test_sms(phone)
        db.add_credits(
            interaction.user.id,
            -SMS_CREDIT_COST,
            f"Test SMS sent (provider message {result.sid})",
        )
        db.record_sms(interaction.user.id)
        await interaction.followup.send(
            f"Test SMS accepted by the provider. Message ID: `{result.sid}`. "
            f"Remaining credits: **{db.balance(interaction.user.id)}**.",
            ephemeral=True,
        )
    except TwilioRestException as exc:
        log.warning("Twilio rejected test SMS for user %s: %s", interaction.user.id, exc)
        await interaction.followup.send(
            "The SMS provider rejected the message. No credits were deducted.",
            ephemeral=True,
        )
    except Exception:
        log.exception("Test SMS failed")
        await interaction.followup.send(
            "The test SMS failed. No credits were deducted.",
            ephemeral=True,
        )


@bot.tree.command(name="history", description="View your recent credit activity")
async def history(interaction: discord.Interaction):
    if not await private_access(interaction):
        return
    rows = db.history(interaction.user.id, 8)
    if not rows:
        await interaction.response.send_message("No activity yet.", ephemeral=True)
        return
    lines = [f"`{r[0]}`  {r[1]:+d} credits · {r[2]}" for r in rows]
    await interaction.response.send_message("\n".join(lines), ephemeral=True)


@bot.tree.command(name="addcredits", description="Admin: add credits to a member")
@app_commands.describe(member="Member to credit", amount="Positive number of credits")
async def addcredits(interaction: discord.Interaction, member: discord.Member, amount: app_commands.Range[int, 1, 10000]):
    if not await private_access(interaction):
        return
    if not is_admin(interaction):
        await interaction.response.send_message("Admin permission required.", ephemeral=True)
        return
    db.ensure_user(member.id, 0)
    new_balance = db.add_credits(member.id, amount, f"Admin grant by {interaction.user.id}")
    await interaction.response.send_message(
        f"Added {amount} credits to {member.mention}. New balance: **{new_balance}**.",
        ephemeral=True,
    )


@bot.tree.command(name="removecredits", description="Admin: remove credits from a member")
@app_commands.describe(member="Member to debit", amount="Positive number of credits")
async def removecredits(interaction: discord.Interaction, member: discord.Member, amount: app_commands.Range[int, 1, 10000]):
    if not await private_access(interaction):
        return
    if not is_admin(interaction):
        await interaction.response.send_message("Admin permission required.", ephemeral=True)
        return
    db.ensure_user(member.id, 0)
    new_balance = db.add_credits(member.id, -amount, f"Admin debit by {interaction.user.id}")
    await interaction.response.send_message(
        f"Removed up to {amount} credits from {member.mention}. New balance: **{new_balance}**.",
        ephemeral=True,
    )


@bot.tree.command(name="revoke_phone", description="Admin: revoke a member's verified phone")
@app_commands.describe(member="Member whose phone verification should be revoked")
async def revoke_phone(interaction: discord.Interaction, member: discord.Member):
    if not await private_access(interaction):
        return
    if not is_admin(interaction):
        await interaction.response.send_message("Admin permission required.", ephemeral=True)
        return
    db.revoke_phone(member.id)
    await interaction.response.send_message(
        f"Phone verification revoked for {member.mention}.",
        ephemeral=True,
    )


bot.run(DISCORD_TOKEN)
