# Ethical Solution: posts a video (or photo) as a Telegram story from the account in TG_SESSION.
# Which file: STORY_MEDIA (default ad-story.mp4). Optional caption: story.txt
import os, random, asyncio
from telethon import TelegramClient, utils
from telethon.sessions import StringSession
from telethon.tl.functions.stories import SendStoryRequest
from telethon.tl.types import (InputMediaUploadedDocument, InputMediaUploadedPhoto,
                               InputPrivacyValueAllowAll)

MEDIA = os.environ.get("STORY_MEDIA", "ad-story.mp4")

async def main():
    async with TelegramClient(StringSession("".join(os.environ["TG_SESSION"].split())),
                              int(os.environ["TG_API_ID"]),
                              os.environ["TG_API_HASH"]) as client:
        uploaded = await client.upload_file(MEDIA)
        if MEDIA.lower().endswith((".mp4", ".mov", ".m4v")):
            # reads duration and size from the video (needs hachoir)
            attributes, mime = utils.get_attributes(MEDIA, supports_streaming=True)
            media = InputMediaUploadedDocument(file=uploaded, mime_type=mime or "video/mp4",
                                               attributes=attributes)
        else:
            media = InputMediaUploadedPhoto(file=uploaded)
        caption = ""
        if os.path.exists("story.txt"):
            caption = open("story.txt", encoding="utf-8").read().strip()
        await client(SendStoryRequest(
            peer="me",
            media=media,
            privacy_rules=[InputPrivacyValueAllowAll()],  # everyone can see it
            caption=caption,
            period=86400,          # visible for 24 hours
            pinned=True,           # also stays on the profile afterwards
            random_id=random.getrandbits(63),
        ))
        print("Story posted:", MEDIA)

asyncio.run(main())
