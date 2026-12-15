# Posts the media file (ad.mp4) with ad.txt as caption from the Telegram account in TG_SESSION.
# Groups that block videos get the still flyer (ad.jpg) instead.
#
# - Loads your chat list first, so numeric chat IDs can be found.
# - Prints each chat's number in your CHAT_ID list and its Telegram title (GitHub hides the IDs as ***).
# - Chats that banned this account, no longer exist, or don't allow videos are saved to
#   skip_chats.json and skipped on later runs. Only a one-way hash of each chat ID is saved,
#   so your chat list stays private. Delete an entry from that file to try a chat again.
# - Stops politely if Telegram asks us to slow down for a long time (flood wait).
import os, json, asyncio, hashlib, datetime
from telethon import TelegramClient, errors
from telethon.sessions import StringSession

MEDIA = os.environ.get("MEDIA", "ad.mp4")
PHOTO = os.environ.get("PHOTO", "ad.jpg")  # sent instead when a group blocks videos
SKIP_FILE = "skip_chats.json"
DELAY = int(os.environ.get("DELAY_SECONDS", "30"))
MAX_FLOOD_WAIT = 300  # seconds; longer waits stop the run instead of hammering Telegram


def make_photo():
    """If there is no ad.jpg, build one from two frames of the video (services + contact)."""
    if os.path.exists(PHOTO) or not MEDIA.endswith(".mp4"):
        return
    import subprocess
    cmd = ["ffmpeg", "-v", "error", "-y", "-ss", "10", "-i", MEDIA, "-ss", "18", "-i", MEDIA,
           "-filter_complex", "[0:v]trim=end_frame=1,crop=720:820:0:180[a];"
                              "[1:v]trim=end_frame=1,crop=720:820:0:180[b];[a][b]hstack=2",
           "-frames:v", "1", "-q:v", "2", PHOTO]
    try:
        subprocess.run(cmd, check=True, timeout=60)
        print(f"Made {PHOTO} from {MEDIA} for groups that don't allow videos")
    except Exception as e:
        print(f"Could not make {PHOTO} ({e}); groups that block videos will be skipped")


def chat_key(chat):
    return hashlib.sha256(chat.strip().lower().encode()).hexdigest()[:16]


def load_skips():
    try:
        with open(SKIP_FILE, encoding="utf-8") as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def save_skips(skips):
    with open(SKIP_FILE, "w", encoding="utf-8") as f:
        json.dump(skips, f, indent=2, ensure_ascii=False, sort_keys=True)
        f.write("\n")


def reason_for(e):
    """Return a permanent-failure reason, or None if it may work next time."""
    text = str(e).lower()
    if isinstance(e, (errors.UserBannedInChannelError, errors.ChatWriteForbiddenError)) or "banned" in text:
        return "banned from posting"
    if isinstance(e, (errors.ChannelPrivateError, errors.ChannelInvalidError)) or "could not find the input entity" in text:
        return "chat not found (left, removed or deleted)"
    if isinstance(e, errors.ChatSendMediaForbiddenError) or "send videos" in text or "cannot send video" in text or "send media" in text or "send photos" in text:
        return "videos/media not allowed"
    return None


async def main():
    client = TelegramClient(StringSession(os.environ["TG_SESSION"]),
                            int(os.environ["TG_API_ID"]), os.environ["TG_API_HASH"])
    make_photo()
    await client.start()
    # Fill the entity cache so numeric chat IDs (-100...) can be resolved.
    await client.get_dialogs()

    caption = open("ad.txt", encoding="utf-8").read().strip()
    chats = os.environ["CHAT_ID"].split()
    skips = load_skips()
    rows, counts = [], {"posted": 0, "skipped": 0, "failed": 0}

    for n, chat in enumerate(chats, 1):
        key = chat_key(chat)
        if key in skips:
            s = skips[key]
            print(f"Skipped #{n} '{s.get('title', '?')}': {s.get('reason')} (since {s.get('since')})")
            rows.append((n, s.get("title", "?"), "skipped: " + s.get("reason", "")))
            counts["skipped"] += 1
            continue

        target = int(chat) if chat.lstrip("-").isdigit() else chat
        title = "?"
        try:
            entity = await client.get_entity(target)
            title = getattr(entity, "title", None) or getattr(entity, "username", None) or "?"
            await client.send_file(entity, MEDIA, caption=caption, supports_streaming=True)
            print(f"Posted #{n} '{title}'")
            rows.append((n, title, "posted"))
            counts["posted"] += 1
        except errors.FloodWaitError as e:
            print(f"Telegram asked to wait {e.seconds}s at #{n} '{title}'.")
            if e.seconds > MAX_FLOOD_WAIT:
                print("Stopping this run to protect the account. The rest will be tried next time.")
                rows.append((n, title, f"stopped: flood wait {e.seconds}s"))
                break
            await asyncio.sleep(e.seconds + 5)
            rows.append((n, title, "not sent: flood wait, will retry next run"))
            counts["failed"] += 1
        except Exception as e:
            why = reason_for(e)
            if why == "videos/media not allowed" and PHOTO != MEDIA and os.path.exists(PHOTO):
                # The group blocks videos: post the still flyer instead.
                try:
                    await client.send_file(entity, PHOTO, caption=caption)
                    print(f"Posted #{n} '{title}' as a photo (this group doesn't allow videos)")
                    rows.append((n, title, "posted as photo"))
                    counts["posted"] += 1
                    await asyncio.sleep(DELAY)
                    continue
                except Exception as e2:
                    e = e2
                    why = reason_for(e2)
                    if why == "videos/media not allowed":
                        why = "no photos or videos allowed"
            if why:
                skips[key] = {"title": title, "reason": why, "list_position": n,
                              "since": datetime.date.today().isoformat()}
                print(f"Failed #{n} '{title}': {why}. Will be skipped from now on.")
                rows.append((n, title, "failed, now skipped: " + why))
            else:
                print(f"Failed #{n} '{title}': {e}")
                rows.append((n, title, f"failed: {e}"))
            counts["failed"] += 1
        await asyncio.sleep(DELAY)

    await client.disconnect()
    save_skips(skips)

    summary = f"Posted {counts['posted']}, skipped {counts['skipped']}, failed {counts['failed']}"
    print(summary)
    step_summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if step_summary:
        with open(step_summary, "a", encoding="utf-8") as f:
            f.write(f"### {summary}\n\n| # | Chat | Result |\n|---|---|---|\n")
            for n, title, result in rows:
                f.write(f"| {n} | {str(title).replace('|', '/')} | {str(result).replace('|', '/')} |\n")


asyncio.run(main())
