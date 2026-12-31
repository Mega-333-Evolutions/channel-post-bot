# Channel Post Bot

A Telegram bot (Telethon, bot-token login) for creating and managing channel posts with link buttons,
modelled on Channel Help, plus extras for people who run many channels: episode-range auto-suggest and `/autopost`,
`/swap` and `/handleswap`, `/replace` (replace post media), `/repost` and `/shift` (copy a channel in order; links between posts - and links to them in
your other channels - follow the copies), `/broadcast` (with an optional self-delete time), automatic removal of
Telegram's service notices, a sync that records what other admins do in the channels (and reads in the posts that were
there before the bot), and `/export` / `/import` for backups. Data lives in PostgreSQL (SQLite for local use). Errors are
reported to a Telegram chat.

## What it does

| Area | Features |
|---|---|
| Posts | create text / photo / video / GIF / audio / file posts, Telegram's own formatting kept - or typed as **HTML / Markdown** when its editor is not at hand (see **Formatting**), preview, publish, drafts |
| Rich messages | Telegram's newer message type - **headings, lists and task lists, tables, quotes (nested, with a source), expandable sections, code with a copy button, math, maps, pictures / audio / collages, buttons inside the text, footnotes, dates ...** - is published and edited exactly as it is: a rich message you send (or forward) to the bot is kept block for block, and the same can be **typed as HTML or Markdown** when Premium's editor is not at hand (see **Rich messages**, `/rich`) |
| Edit later | text or caption, replace media (where Telegram refuses the bot, the userbot makes the edit), add / delete buttons, change button text, change button link, reorder buttons (⬅️⬆️⬇️➡️), link-preview toggle, **Mass replace links** (new links for the buttons of a channel, one after the other) |
| Choosing a channel | every command that needs one of your channels lists them as a numbered text list (A to Z, 20 to a message); the buttons only carry the numbers (5 to a row), ◀ ▶ move to the next / previous 20 |
| My posts | `/posts` lists drafts and published posts per channel, edit or delete them: **🗑 Delete from channel** deletes the post in the channel *and* removes it, with its data, from My posts (the userbot, if there is one, takes over by itself where the bot is refused - nothing is asked); **🧹 Only forget it in the bot** leaves the channel alone. **⬅️ Prev** is always shown; on the first page it jumps to the last page. Owners also get **🔧 Check buttons** (see below) |
| Channels | `/addchannel` registers a channel, `/channels` lists them. Tapping a channel's number takes it out of the bot - and the bot asks whether its saved posts in My posts are deleted too (**Yes** / **No**, see **Taking a channel out**) |
| Auto-suggest | `/new` offers the next batch: after "Download Episodes 01 to 20" it proposes "Download Episodes 21 to 40", then 41 to 60 ... Tap **Use suggestion** and only the button link is asked |
| `/autopost` | `/autopost 114 20` posts "Episodes 01 to 20", "21 to 40" ... up to 114, each with a download button, then asks for the real link of every button |
| Automatic publishing | the autorename bot copies a renamed episode into the **Database Channel** and says so in the **communication chat**; this bot answers *received*, gets the file link of that post (its **🔁 Share URL** button, else it asks the **File Share Bot**), and posts `Episode 05` / *Click the button below to download 👇* with a **Download Episode 05** button that opens the file link, in the channel the autorename bot's message names - then reports *post published successfully* or *publication failed* with the reason. The autorename bot's **🗑 Delete post** button makes this bot delete that post again (channel and My posts). It also posts a whole series in **batches** (*Episodes 01 to 20*, *21 to 40* ...) that the autorename bot sorted into the Database Channel. It can also tell the autorename bot whether an episode is **already posted** in the channel of the series (and which post and button hold it) and **replace the link** of that post's button with the link of a new file (items 8 and 9 of **Automatic publishing**). When the autorename bot's owner wants the subscribers told about a replaced episode, it **finds that episode's post** and replies to it with a notice - one per channel, deleted again when something new is posted or another episode is replaced (item 10). The text and the button name are yours to change with `/autopublish` (see **Automatic publishing**) |
| `/swap` | swaps `@old` → `@new` inside t.me links (button links, hyperlinks, typed links) in **every post of every channel**, also posts not made by this bot. Preview first, full undo. Works only where Telegram lets the bot edit the post |
| `/replace` | reply to new media with `/replace <channel post link>` to replace that published post's media and caption (nothing else); the caption keeps its formatting, Telegram's own or typed HTML / Markdown. Where Telegram refuses the bot - a post whose buttons another bot added - the userbot makes the edit (quickly, even for a big file, and the thumbnail stays - see below); My posts is updated |
| `/handleswap` | swaps a `@username` that is *written* in posts (text, captions, button names) - links are left alone. Preview first, full undo |
| `/repost` | copies **every post of a channel, in order**, to the end of the channel (links swapped on the way, replies, pins and links between posts kept), registers the copies in My posts, verifies every button, **points links to the old posts - in this and in all your other connected channels - at the copies**, then deletes the old posts after your confirmation |
| `/shift` | copies posts from **one channel into another** (all, or a range of message ids); the source is only read. `-c` points links to the source's posts in all your connected channels at the copies, `-all` also gives the destination the source's name, description and photo. Posts Telegram holds back after a copyright strike are copied from My posts, whatever Telegram hands out of them now; `--no-media` leaves the files out |
| `/broadcast` | sends one message to every channel; with a time (`50m`, `1h`, `5d`) it is deleted again from the channels and from My posts. `/boardcast` works too |
| Service notices | "name changed", "photo changed", "pinned a message", live stream notices ... are deleted from every connected channel |
| Sync | posts deleted, edited or added by other admins are recorded in My posts (`/sync` runs it now); the posts that were in a channel before the bot was added are read in; what Telegram itself does to a channel (a copyright strike) is never taken for an edit |
| Backup | `/export` downloads a JSON backup of your channels and posts, `/import` puts it back (it only adds) |
| Userbot (optional) | a helper user account that deletes the old posts the bot itself is not allowed to delete (older than 48 hours) and edits the posts the bot is not allowed to edit (text, caption, media) - used by itself wherever the bot is refused; it is never asked about |
| Error log | every error goes to a Telegram chat as a Python code block with the full traceback |

## Setup (local)

1. Create a bot with @BotFather and copy the token.
2. Get `API_ID` and `API_HASH` at https://my.telegram.org (API development tools).
3. Database: create a free Postgres (for example at neon.tech) and copy its connection string into `DATABASE_URL`.
   Leave it empty to use a local SQLite file.
4. `cp .env.example .env`, fill it in (`OWNER_IDS` = your numeric Telegram id, ask @userinfobot). Manage admins with `/addadmin`, `/removeadmin` and `/admins` in the bot.
5. `pip install -r requirements.txt` then `python bot.py`.
6. Add the bot to each channel as **admin** with: *Post messages*, *Edit messages of others*, *Delete messages*
   (*Edit messages of others* is also what lets it pin; *Delete messages* is what removes the service notices).
   For the userbot below (clean-up and edits) it also needs *Invite users via link* and *Add new admins*.
7. In the bot: `/addchannel`, then forward a post from the channel (or send its @username).
   Private channel? Post something in the channel while the bot is running, then forward that post.
8. Add the bot to the error-log chat (see **Error log** below).

New tables (`channel_sync`, `channel_history`, `ignored_posts`, `job_marks`, `admins`) are created by the bot itself when it starts;
no existing table or column changes, so nothing has to be migrated by hand.

## Settings

All settings are environment variables (a `.env` file works locally; on a host use its secrets / variables page).

| Name | Meaning |
|---|---|
| `API_ID`, `API_HASH`, `BOT_TOKEN` | Telegram credentials (required) |
| `OWNER_IDS` | your numeric Telegram id(s), comma separated (required). Owners can do everything |
| `DATABASE_URL` | PostgreSQL URL (Neon works), empty = local SQLite |
| `DB_POOL` | `null` (default, short connections, lets serverless Postgres sleep) or `queue` |
| `ERROR_LOG_CHAT_ID` | chat that receives the error reports. Empty = `-1002525172451`, `0` or `off` = switched off |
| `USERBOT_SESSION` | session text of the helper account (see **Userbot**). Empty = no userbot |
| `USERBOT_KEEP_ADMIN` | `true` = the userbot stays an admin after a clean-up or an edit (default: the right is taken away again) |
| `DB_CHANNEL`, `COMMUNICATION_CHAT` | ids of the Database Channel and of the chat the autorename bot and this bot talk in (like `-1001234567890`). Both have to be set to switch **Automatic publishing** on; the names are not case sensitive (`DB_Channel` and `Communication_chat` work as well) |
| `AUTORENAME_BOT_ID` | the autorename bot's Telegram id - the only account whose messages in that chat are acted on (default `8926792949`) |
| `FILE_SHARE_BOT_ID` | the File Share Bot's Telegram id (the number before the `:` in its bot token). It is asked for the link of a Database Channel post; set this so only its answers are believed (empty = any answer to our question in the chat) |
| `SHARE_URL_WAIT_SECONDS` | how long to wait for the 🔁 Share URL button of the new Database Channel post when the File Share Bot does not answer (default 45, never less than 10) |
| `REPLACED_NOTICE` | the text of the notice that tells the subscribers an episode was replaced (see **Automatic publishing**): Telegram HTML, `{episode}` becomes the episode number, `\n` is a line break, up to 1000 characters. Empty = *Episode {episode} has been replaced with the English dub.* |
| `DELETE_SERVICE_MESSAGES` | `true` (default) = the bot deletes the notices Telegram adds to the channels. `false` = leave them |
| `IMPORT_OLD_POSTS` | `true` (default) = the posts that were in a channel before the bot was added are read into My posts too (see **Sync**). `false` = follow only what happens from now on |
| `SYNC_INTERVAL_MINUTES` | minutes between two full checks of every channel against My posts (default 60). `0` = no automatic checks and no live tracking of edits / deletes / new posts; `/sync` still works. Every check wakes a serverless database such as Neon for a few minutes, so a longer value (e.g. `180`) lets it sleep more |
| `SESSION_PATH` | where the bot keeps its login. Empty = a temporary folder outside the app folder (on purpose) |
| `SESSION_STRING` | optional, from `python make_session.py` |
| `EDIT_DELAY` | seconds between edits / copies (default 1.2, minimum 0.3) |
| `REPLACE_TYPED_LINKS` | also swap links typed as plain text (default true) |
| `MARKUP_INPUT` | `true` (default) = HTML and Markdown typed in a post's text become formatting (see **Formatting**). `false` = text is used exactly as typed; Telegram's own formatting still works |
| `PORT` | the bot answers `ok` on this port (not needed with the Docker setup below) |
| `LOG_LEVEL` | `INFO` (default) |

## Hugging Face Space + GitHub (Docker)

The `Dockerfile` is the one you supplied: it installs the requirements, starts `python -m http.server 7860` in the
background (so the Space has something listening on its port) and runs `python bot.py`.
`.github/workflows/hf-sync.yml` (also yours) copies the repository into the Space `kailashhh/Channel-Post-Bot`
on every push to `main`, leaving the Space's own `README.md` alone.

- Put **all** settings into the Space's *Settings → Variables and secrets* as secrets. The GitHub repository
  needs one secret, `HF_TOKEN` (a Hugging Face token with write access).
- `python -m http.server` publishes every file in `/app` to anyone who knows the Space address. So nothing secret
  may be inside the image: the repository must not contain `.env`, `*.session` or database files (`.gitignore` and
  `.dockerignore` keep them out), and the bot keeps its login in the temporary folder, not in `/app`.
  Do not set `PORT=7860` as well; the bot would have nothing to add and just logs that the port is taken.
- The temporary folder is wiped on every restart. That costs nothing: a bot logs in again with its token.
- **`Logged in as @<bot>` in the log is the line that says the bot is up.** Before it the log says `logging in to Telegram (attempt N)`. A login that
  Telegram does not answer within a minute is cut off and tried again (*Telegram did not answer within 60 seconds*), a connection that fails is retried
  after a growing pause, and a login Telegram throttles because the bot logged in too often is waited out once (*Telegram asks the bot to wait N seconds*)
  instead of ending the bot, which would only start it, and log in, again. A wrong `BOT_TOKEN` or `API_ID` ends the bot with that error. If the log
  stops after `logging in to Telegram` and neither a warning nor `Logged in as` follows, Telegram is not reachable from the Space.
- Free Spaces can sleep when nobody visits them. A sleeping Space does not run the bot: nothing is checked, no timed
  broadcast is deleted and no notice is removed while it sleeps. What is overdue is done after it wakes up.

## `/autopost` and Mass replace links

`/autopost 114 20` (total episodes, interval) asks which channels to post in, then posts one message per range:
`Episodes 01 to 20`, `21 to 40` ... each with a **Download Episodes 01 to 20** button that first points at a
placeholder link. A short last range gets its own post when it is longer than half an interval (114 / 20 → `101 to 114`)
and is added to the post before it when it is half an interval or less (102 / 20 → `81 to 102`). At most 200 posts per run.
Afterwards the bot asks for the real link of the first post's button, then of the next, and so on; every answer changes
the button in the channel at once. The posts are in My posts like any other.

**Mass replace links** is the same question-after-question flow for a channel you already have: open a published button
post in `/posts` and tap it; the bot asks for that post's new link, then for the next button post of the channel (posts
without a link button are skipped). Stop with ✖️ Cancel at any time; what was answered stays changed.

## 🤖 Automatic publishing from the Database Channel

Switched on by `DB_CHANNEL` **and** `COMMUNICATION_CHAT` (see **Settings**); the autorename bot has the same two settings.

**What happens**

1. In the autorename bot a manual format can have a **Channel** (the id of the channel of that series). After `/rename` it asks
   *upload to the Database Channel?*; on **Yes** it copies the renamed episode there (no download or upload) and writes this in the
   communication chat:

   ```
   File uploaded to the Database Channel
   Episode: 05
   Channel: -1001234567890
   File: Black Clover - S2 E05.mkv
   Post: 1234
   Ref: 3f9a1c
   ```

   `Episode` is the episode number of the renamed file (zeros kept), `Channel` the id from the format, `Post` the copy in the
   Database Channel and `Ref` a token every answer repeats.
2. This bot answers **📥 Message received** in the chat, then looks at that post of the Database Channel for its **file link**. A
   🔁 Share URL button on the post is used when there is one. Otherwise this bot asks the **File Share Bot** in the chat
   (`Get the file link` with `Channel:`, `Post:` and `Ref:` lines; the File Share Bot answers `🔗 File link ready` with the `URL:`).
   Only when that bot does not answer within 30 seconds (an old one, or not set up) the button is waited for as before: every 3
   seconds, for at least 10 seconds (`SHARE_URL_WAIT_SECONDS`, default 45), through the bot and, once the first 10 seconds are over,
   the **userbot** as well (it joins the Database Channel like it does for edits; `USERBOT_SESSION`).
3. A button's link may be wrapped in Telegram's share sheet (`https://t.me/share/url?url=<file link>`): the bot takes it off.
4. The post is made in **the channel the message names** - nothing is guessed from the file name. That channel has to be connected
   to this bot (`/addchannel`, with the right to post). The post is a text with one button, made from two templates, and saved in My posts:

   | | default | example for episode `05` |
   |---|---|---|
   | message text | `Episode {episode}` + empty line + `Click the button below to download 👇` | `Episode 05` ... |
   | button name | `Download Episode {episode}` | `Download Episode 05` |

   `{episode}` (also written `{episode number}` or `{episode_number}`) is the episode number from the autorename bot's message,
   `{channel}` the name of the channel the post goes to. No earlier post of the channel is needed.
5. **✅ Post published successfully** (with the channel, the post link and the button) - or **❌ Publication failed: &lt;reason&gt;** -
   goes back to the chat as a reply, and the autorename bot shows it in its *Processing* message. Reasons that are reported: no
   `Channel:` or `Episode:` line, the channel is not connected / is the Database Channel itself, the post is not a file, the File
   Share Bot could not make the link, no File Share Bot answer and no 🔁 Share URL button after the wait (and who looked), a link
   that cannot be used, Telegram refusing the post.
6. **Deleting it again.** The autorename bot puts a **🗑 Delete post** button on *Post published successfully* (it asks *Are you sure?*
   first). On **Yes** it writes this in the chat:

   ```
   Delete the published post
   Channel: -1001234567890
   Message: 57
   File: Black Clover - S2 E05.mkv
   Ref: 8c21d0
   ```

   `Channel` and `Message` (the post as a message of its channel) are the ones this bot reported when it published. It answers
   **📥 Message received**, deletes the post in the channel - the bot first, the userbot where Telegram refuses the bot, exactly like
   **Delete from channel** in My posts - removes it from **My posts** (with a timed deletion or a "forgotten on purpose" mark that
   hung on it), and replies **🗑 Post deleted successfully** or **❌ Deletion failed: &lt;reason&gt;**. Only then does the autorename
   bot delete its copy in the Database Channel; on a failure it leaves everything as it is and offers *Try again*.
   Only a post **this bot published by itself** is deleted: one that is not in My posts but still in the channel, one somebody made with
   the bot, an adopted one - and anything in the Database Channel - is left alone, and the reply says why. A post that is already gone
   from the channel and from My posts counts as deleted, so pressing the button twice (or deleting it in My posts first) is no error.

7. **Only the link.** The autorename bot can also write `Get the share URL` (with `Post: <id of the copy in the Database Channel>` and `Ref`) when
   it could not see the 🔁 Share URL button itself. This bot answers **📥 Message received**, gets the link exactly as in item 2
   and replies **🔗 Share URL ready** with `URL: <file link>`, or **❌ Share URL failed: &lt;reason&gt;**. Nothing is posted in any channel.

8. **Already posted?** After a *manual* rename the autorename bot can ask whether that episode is already in the channel of the series.
   It writes

   ```
   Check if the episode is already uploaded
   Channel: -1001234567890
   Title: Black Clover
   Season: 2
   Episode: 08
   File: Black Clover - S2 E08.mkv
   Ref: 5d0e77
   ```

   This bot answers **📥 Message received** and then reads the channel **live** - from its newest post downwards, it needs no list
   of posts - and replies **🔎 Episode check finished** with `Found: yes` or `Found: no`. A hit shows the `Banner`, the `Message` and
   `Post` link of the episode post and its `Button: <name> → <link>` (an episode that is only in a post of a range of episodes also has a
   `Range: 361 to 380` line, see below); a miss may carry a one-line `Note:` (why it could not tell).
   Anything that stops the check (the channel is not connected, Telegram refuses to let the bot read it, ...) is **❌ Check failed:
   &lt;reason&gt;**. The check only reads: it changes nothing and does not wait for a publication in progress.

   **Where the season comes from.** A post does not say its season; the **banner** above it does - a post (usually a picture with a
   caption) with a line like `🎬Title : Black Clover Season 2`. Every post below a banner, up to the next banner, is of that season,
   so season 2 episode 22 is never taken from the posts under a season 3 banner. The rules:

   - The title is matched loosely: `Naruto` finds the banner `Naruto Shippuden Season 2`. The same title wins over a longer one, a
     title that only starts with the words over one that merely contains them. When two *different* series fit equally well
     (`Naruto Classic Season 2` and `Naruto Shippuden Season 2`) it does not guess: `Found: no` with a note that says so.
   - A banner without a season in its title is season 1. A banner that talks about a season without a number (`Final Season`,
     `Seasons 1-5`) or gives two different ones never matches. `Season 2`, `Season: 02`, `2nd Season`, `S2` and `(S2)` all read as 2.
   - Which season is asked for: the `Season:` line of the message, else the season written in its `Title:`, else **1**.
   - An episode post is a post with a link button that names the episode (`Episode 08`, `Ep. 8`) in its text or in the name of one
     of its buttons. Every post is taken as one single episode. If several posts of the season name it, the newest one that can be
     changed is used (and the note says so). A post whose only link button names another episode, or whose several buttons do not
     say which is the episode, is *found but not replaceable*: the note says why.
   - **Posts of a range of episodes.** `/autopost` and many channels post one message for every 20 episodes: `Episodes 361 to 380` with
     the button `Download Episodes 361 to 380`. A range is `Episodes 01 to 20` (also `till`, `until`, `-`, `–`, `—`, `~`; `Eps`, `Ep.`), in the text
     or in the name of a link button; a dash after a singular word (`Episode 5 - 10`) is no range, and a range runs upwards. The check
     uses such a post **only when no post of the episode itself can be used**: then `Found: yes` has a `Range: 361 to 380` line (the
     narrowest range of the post that holds the episode) and the `Button:` of that range (no `Button:` line when none is clearly it). The
     link of such a post is the link of the whole range, so **`Replace the link` never changes it** (the autorename bot does not offer
     it); the notice of a replaced episode is still posted as a reply to it. When several posts of the season hold the episode, the
     newest one is used (and the note says so).
   - The scan reads 100 posts per request and stops at the banner of that series and season, after 6000 posts or after 80 seconds,
     whichever comes first; when it found nothing and was cut short, the note says how many posts it looked at.

9. **Replacing the link.** When the autorename bot has copied the new file into the Database Channel it writes

   ```
   Replace the link of the published post
   Channel: -1001234567890
   Message: 57
   Episode: 08
   File: Black Clover - S2 E08.mkv
   Post: 1235
   Ref: 77c0de
   ```

   `Message` is the episode post the check found, `Post` the new copy in the Database Channel. This bot answers **📥 Message received**,
   waits for the new file's 🔁 Share URL button exactly as in item 2 (userbot included), reads the episode post **again** and - only
   when it still shows that episode - puts the new file link on **that one button** (every other button and the text stay as they
   are; no new post is made). It checks that Telegram really shows the new link, saves it in My posts and replies **🔄 Post updated
   successfully** (`Button: <name> → <new link>`), or **❌ Replacement failed: &lt;reason&gt;** - the post is gone,
   no longer shows that episode, the button is not clearly the episode's, Telegram refused, ... Nothing is changed in those cases.
   Replacements wait for their turn like publications (one at a time).

10. **Telling the subscribers.** After a replacement - the link above, or a file the userbot swapped in the Database Channel, which this bot
    never sees - the autorename bot asks its owner *Notify the channel's subscribers?* and, on **Yes**, writes

    ```
    Announce the replaced episode
    Channel: -1001234567890
    Title: Black Clover
    Season: 2
    Episode: 08
    Notify: yes
    File: Black Clover - S2 E08.mkv
    Ref: 4be91a
    ```

    This bot answers **📥 Message received**, **finds the post of that episode itself** - the same live look at the channel as in item 8,
    with the same rules for title and season (`Season:` line, else the season in `Title:`, else 1) - and posts the notice as a **reply to that
    post**, so the subscribers are notified. It replies **📣 Notice sent successfully** (`Channel`, `Post` and `Message` of the episode post, `Notice`,
    `Episode`, `ℹ️` notes), or **❌ Notice failed: &lt;reason&gt;**: no post has that episode, the channel is not connected, Telegram refused the
    notice, no usable `Notify:` / `Episode:` / `Season:` line. A message that cannot be used changes nothing.

    The words are `REPLACED_NOTICE` (see **Settings**); the default is *🔄 **Episode 08 has been replaced** with the English dub.* The notice is **no post of yours**: it is kept out of My posts and out of the sync.

    **A channel has one notice at a time.** The earlier one is deleted (the userbot deletes it when it is older than 48 hours and Telegram refuses the bot) when
    - this bot posts something new in the channel: an episode it publishes automatically (item 4), a post you publish by hand, an `/autopost` series;
    - the link of another episode is replaced (item 9; when the post already had that link, nothing was replaced and the notice stays);
    - another `Announce the replaced episode` arrives - also when the new notice then fails, and also with `Notify: no`.

    `Notify: no` is what the autorename bot writes when its owner declines after a file swap: nothing is posted, the channel's earlier notice goes, and the
    answer is **🧹 Notice cleared** - or **❌ Notice failed** when the old notice could not be deleted. A broadcast and this bot's own `/replace` leave the notice alone.

**Batches.** After the autorename bot sorted a series into the Database Channel, it asks how many episodes go into one batch, gets
one link per batch from the File Share Bot and writes this in the chat (long series in several parts):

```
Publish the batches
Channel: -1001234567890
Ref: 4821-a1b2c3.1
Part: 1/1
Batch: 01-20 https://t.me/yourfilebot?start=...
Batch: 21-40 https://t.me/yourfilebot?start=...
```

This bot answers **📥 Message received**, posts one post per line in that channel - *Episodes 01 to 20* / *Click the button below to
download 👇* with a **Download Episodes 01 to 20** button (a single episode uses the `/autopublish` templates, several seasons put
*Season 2* in front) - and replies **✅ Batch posts published** (`Posted:` and `First:` lines) or **❌ Publication failed: &lt;reason&gt;**.
The posts are saved in My posts. What was posted for a `Ref` is remembered, so a request sent again after a failure or a restart
posts only what is missing.

**`/autopublish`** (owner) shows the two templates and changes them: **✏️ Message text** (send the new text: Telegram formatting is kept,
or type HTML / Markdown - `/formatting`), **✏️ Button name**, **👁 Preview** (a post for episode 05), **↩️ Default text** / **↩️ Default button**.
Words in braces that are not variables are refused, so a typo does not end up in a channel.

**Set-up that has to be right (Telegram's rules, not mine)**

- All three bots (this one, the autorename bot and the File Share Bot) must be **in the communication chat**, and **Bot-to-Bot Communication Mode** has to be on for them in @BotFather. A bot only receives
  another bot's messages in a group when that mode is on and the message is meant for it (a reply to its own message, a command aimed at it)
  or the bot is an admin there with Group Privacy off - so make this bot an admin of the chat and turn **Group Privacy off** in @BotFather
  (if it still sees nothing, remove it from the chat and add it again). The answers of this bot are replies to the autorename bot's message,
  which is the case that always reaches it.
- This bot, the autorename bot and the File Share Bot must be admins of the Database Channel (this one only reads it). The userbot is optional there.
- Requests are taken from `AUTORENAME_BOT_ID` in `COMMUNICATION_CHAT` only (the File Share Bot's messages there only answer this bot's own questions), each once; one post is made, deleted, relinked or announced at a time (a check only reads, so it does not wait).
- **Not tested against real Telegram** - the tests use a simulated channel and chat (see **Tests**). Whether Telegram shows this bot the
  keyboards another bot adds to a channel post, and delivers the autorename bot's messages as described above, is exactly what the
  userbot fallback and the set-up above are for; the first run on a test channel will tell.

## ✍️ Formatting: Telegram's own, HTML and Markdown

Everywhere the bot takes a post's text or caption - `/new`, **✏️ Text / caption** in My posts, `/broadcast`, `/replace` -
**Telegram's own formatting** (bold, italic, underline, strikethrough, spoiler, code, code blocks, quotes, expandable
quotes, links behind words, custom emoji) is kept exactly as you made it and published like that: the channel, the
preview, My posts and later copies (`/repost`, `/shift`) all show the same.

When Telegram's editor is not at hand (no Premium, a client without the editor ...), **type** the formatting. If the
message carries no Telegram formatting, the bot reads it as **HTML** (when the text holds a supported tag together with its
closing tag) or else as **Markdown**, and what it recognises becomes real formatting. `/formatting` shows this cheat sheet in
the chat.

| Formatting | Markdown | HTML |
|---|---|---|
| bold | `**text**` | `<b>text</b>` (also `<strong>`) |
| italic | `*text*` or `_text_` | `<i>text</i>` (also `<em>`) |
| underline | `__text__` | `<u>text</u>` (also `<ins>`) |
| strikethrough | `~~text~~` | `<s>text</s>` (also `<strike>`, `<del>`) |
| spoiler | `\|\|text\|\|` | `<tg-spoiler>text</tg-spoiler>` (also `<span class="tg-spoiler">`) |
| code | `` `text` `` | `<code>text</code>` |
| code block | three backticks, optionally a language and a line break, the code, three backticks | `<pre>text</pre>` or `<pre><code class="language-python">text</code></pre>` |
| link | `[text](https://t.me/name)` | `<a href="https://t.me/name">text</a>` |
| quote | a line that starts with `>` | `<blockquote>text</blockquote>` |
| expandable quote | `**>` starts the first line, `\|\|` ends the last | `<blockquote expandable>text</blockquote>` |
| custom emoji | `![🙂](tg://emoji?id=5368324170671202286)` | `<tg-emoji emoji-id="5368324170671202286">🙂</tg-emoji>` |
| line break | a line break | `<br>` (a line break works too) |

How it decides, so ordinary text is never changed by accident:

- **Telegram's own formatting always wins.** A message that already carries some is used exactly as it is: nothing in it is
  read as HTML or Markdown, so `**x**` typed in a message that has a bold word stays literal.
- **HTML** is read only when a supported tag comes with its closing tag (`<b>…</b>`); a lone `<b>` or `1 < 2` is just text.
  `&lt;` `&gt;` `&amp;` stand for `<` `>` `&`. Tags the bot does not know stay as typed, and nothing is read inside
  `<code>` or `<pre>`. If the text has such a tag pair it is read as HTML only - Markdown marks in it stay as typed.
- **Markdown** follows the usual rules: a mark has to touch the text it formats (`**bold**`, not `** bold **`), so `5 * 3`,
  `snake_case_name`, `Sub | Dub`, `[Group] Title`, `<3` and a link such as `https://example.com/a_b_c` stay as typed. A
  single `*text*` is *italic* (not bold) and `__text__` is underline. A backslash keeps a mark as it is: `\*not italic\*`.
  Nothing is read inside `` `code` `` or a code block. `>>` at the start of a line is decoration, not a quote.
- Whatever the bot does not recognise stays exactly as typed, and the reader can't fail a post: if it ever chokes on a
  text, the text is used as typed.
- When it read your text the bot says **🎨 Formatting read from Markdown** (or **HTML**); 👁 **Preview** shows the result
  before anything is published. If it read something you did not mean, put a backslash before the mark - or switch typed
  formatting off with `MARKUP_INPUT=false` (Telegram's own formatting keeps working).
- The length limits (4096 characters for text, 1024 for a caption) count the text that is left after the marks are taken out.

## 🧩 Rich messages: headings, lists, tables, expandable sections, math, maps ...

A rich message is not text with formatting - it is a tree of **blocks** that Telegram builds itself. Everything Telegram
knows is supported, because the bot never rebuilds the blocks: it hands them (or the HTML / Markdown you typed) to Telegram
unchanged. `/rich` shows the syntax in the chat (two messages: Markdown, and the HTML tags with every attribute).

**When a post becomes a rich message** (the bot says **🧩 Rich message kept as it is** or **🧩 Rich message read from
HTML / Markdown** and 👁 **Preview** shows what Telegram made of it before anything is published):

- you send the bot a rich message made in Telegram - or **forward one to it**: it is kept block for block, with its
  pictures and files; or
- you type **Markdown or HTML that has something only rich messages have**: a heading (`# Title`), a task list
  (`- [x] done`), a table, `$$math$$`, a footnote (`[^1]: note`), `==marked==` text, a picture alone on a line (`![](https://…)`),
  a formatted date (`![22:45](tg://time?unix=…&format=wDT)`) - or in HTML `<h1>…<h6>`, `<p>`, `<ul>` `<ol>` `<li>`, `<table>`,
  `<details>`, `<figure>`, `<aside>`, `<hr>`, `<footer>`, `<img>` `<video>` `<audio>` `<tg-document>`, `<tg-map>`,
  `<tg-collage>`, `<tg-slideshow>`, `<tg-math>` `<tg-math-block>`, `<tg-button-row>`, `<tg-time>`, `<tg-reference>`, `<mark>`,
  `<sub>` `<sup>`, `<a name>` / `<a href="#…">` anchors (the rest of the tags are on `/rich`); or
- the first line of the text is just `<rich>`: then whatever follows is a rich message, read as HTML when it has tags and as
  Markdown otherwise. `<rich rtl>` is for right-to-left text, `<rich noautolink>` stops Telegram from making links, @names
  and #tags clickable (the options can be combined).

Text that only *looks* a little like markup stays an ordinary post: `#anime #naruto`, `Price: $5 and $6`, `a == b`, `<3`,
a bare `- item` list, `---`, `**bold**` or `<b>bold</b>` alone (those are formatting - see **Formatting**), and anything inside
`` `code` `` or a code block. A message with Telegram formatting of its own is used as it is. `MARKUP_INPUT=false` switches
the typed detection off (a rich message sent natively is still kept).

**What works with a rich post.** Publish, preview, drafts, **✏️ Text** (a new rich message - typed or sent - or plain text
again), the link buttons under the post (➕ Button, Set buttons, Mass replace links), `/broadcast`, the userbot (where Telegram
refuses the bot, the userbot makes the edit), My posts, `/export` / `/import`, the sync (a rich post an admin edits in the
channel is taken over as its new blocks; the bot's own typed post is only noted the first time it is seen), `/repost` and
`/shift` (copied by Telegram where possible, otherwise sent again from its blocks with its buttons - their links swapped as
usual; a post Telegram holds back is rebuilt from its saved copy).

**What does not apply to one.** A caption is never a rich message (a photo's caption stays text); a rich message has no media
slot (pictures go into the text: an `https://` link in the typed text - Telegram only takes web links there - or a rich
message that already contains them, sent to the bot) and no link-preview switch; `/replace` refuses it; `/swap`, `/handleswap`
and the post-link changes of `/repost` change its **buttons** only - the links and @names inside its text are left as they
are (undo restores the buttons the same way); Auto-suggest does not propose a next post from one.

**A rich message that was made in Telegram** can't be handed on as it is: the bot sends its blocks again, and Telegram hands
out and takes in the blocks in slightly different forms (a map comes with a stored point and goes out with plain latitude /
longitude; a mention of someone the bot can't look up goes out as the plain name; a "thinking" block - the thinking part of a
streamed answer, which the Bot API allows in drafts only - goes out as an expandable section called **Thinking** with the same
text). The bot converts that, so the post looks the same. If Telegram still refuses it (`RICH_MESSAGE_BLOCK_INVALID`), **👁 Preview** (and **🚀 Publish**) say **which blocks**
it won't take - the bot tries them one by one in your chat, silently, and deletes each test message at once - and a draft can go
on without them with **✂️ Leave those out**. Send me the names of the blocks it lists if one keeps being refused.

**Limits** (Telegram's): 32768 characters, 500 blocks, 16 levels of nesting, 50 pictures / files, 20 table columns. The
bot checks the length; for the rest Telegram's answer is shown (for typed text `see /rich for the syntax`; for a rich message
made in Telegram the refused blocks, as above) and nothing is published.

**Not tested against real Telegram.** The tests prove what the bot builds and sends (every request is serialised with the real
Telethon) against a simulation that stands in for Telegram's reading of HTML / Markdown, so the following are assumptions
until you try them on a test channel:
`InputRichMessageHTML` / `InputRichMessageMarkdown` read the text the way the Bot API's rich-message pages describe;
Telegram lets an edit turn a plain post into a rich one and back; a rich message that arrives in parts (`part`) is completed with
`messages.getRichMessage`; a userbot account without Premium may edit with `rich_message`; Telegram's own servers fetch the
`https://` pictures typed into a text; a button inside the text of a rich message that needs its bot (`callback_data`) only
works for the bot that made it, so in a forwarded message it belongs to another bot; the blocks Telegram returns for a post
are the same from one read to the next (the sync tells an admin's edit by them - if they ever differ, the saved copy is
simply taken over again); that the conversions above (map, mention, thinking block) are all a forwarded rich message needs - a
block of another kind may be refused in the form Telegram hands it out, and then the preview names it (that is what the list of
refused blocks is for);
older Telegram apps may not show rich messages at all. If Telegram refuses something, the bot's message says so and nothing is changed.

## `/swap`, `/replace` and `/handleswap`

`/swap @old @new` shows what would change, nothing is edited until you press **Apply**. Try it small first:
`/swap @old @new --last 50`, look at a changed post, `/undo` if it is wrong, then run it for everything.

To replace a published post's media, reply to the new photo / video / file with `/replace <channel post link>`. The post
must be in My posts and its channel registered with the bot. **Only the media and the caption change**: the replied media
and caption replace the old ones in the channel, the caption keeps its formatting (Telegram's own, or HTML / Markdown typed
as text - see **Formatting**), and the post's buttons are sent along as they are saved. My posts is updated after Telegram
accepts the edit.

If Telegram refuses the bot (`MessageIdInvalidError` - usually because another bot added the post's buttons, and only that
bot may change such a post) and a userbot is set up, **the userbot makes the edit instead**, by itself:

1. **The new file goes through the userbot's own chat with the bot - nothing is downloaded or uploaded.** The bot sends the
   file to the userbot account (Telegram just points to the file it already has; the message is silent and the bot deletes
   it again afterwards), the userbot finds it in that chat and edits the post with *that* copy, by reference - the same as
   `edit_message(chat, id, text, file=message)` in a userbot script. So a 2 GB file is as quick as a 7 KB one, and it is
   the very same file, so its **thumbnail, name and video details stay**. This needs the userbot account to have started
   the bot once (open the bot with that account and send `/start`).
   If that does not work (the account never started the bot, or Telegram refuses the userbot's copy), the bot tells you
   why, downloads the file with its thumbnail and the userbot uploads both again - the old, slow way for a big file.
2. The userbot needs the **Edit messages of others** right in that channel. If it has not got it, the bot gives it that one
   right (the bot needs *Add new admins*), joins it the way **Userbot** describes, and takes the right away afterwards
   (unless `USERBOT_KEEP_ADMIN=true`).
3. A user account can't set inline buttons, and Telegram may drop the post's buttons with that edit. So the bot reads the
   post back and puts the saved link buttons on again where Telegram lets it. The result says which happened: the buttons
   **stayed**, were **put back**, or were **lost** - then they are still saved in My posts and 🔧 **Check buttons** tries
   again later. The post's media and caption are changed either way.
4. Without a userbot, or when it fails as well (no *Add new admins*, a channel that needs an approval ...), nothing is
   changed and the message says why (`/repost` still rebuilds such posts as the bot's own). A refusal about the text itself
   (a caption that is too long, a formatting entity Telegram does not accept) is not sent to the userbot: it would fail
   the same way.

The edits in My posts work the same way: **✏️ Text / caption**, **🖼 Media** and the link-preview switch try the bot first
and hand over to the userbot when Telegram refuses. Changing a *button* can't be handed over - only a bot can set buttons.
`/swap`, `/handleswap` and **Mass replace links** are unchanged: they still edit as the bot only.

Options: `--channel @name` · `--last N` (newest N post ids) · `--posts` (also change `t.me/old/123` post links; skipped
by default) · `--no-typed` (leave links typed in the text alone). Only the username changes:
`https://t.me/old?start=XYZ` → `https://t.me/new?start=XYZ`. Other bots' buttons (reactions) are kept as they are.
Every edited post is saved in the database ("adopted"), so it shows up in `/posts`.

When posts **fail**, the result says which: under *failed* every channel is named with its posts as links that open
them (`Movie Channel: #27, #28 (MessageIdInvalidError)`) and Telegram's reason, so you can open each one and fix it by
hand. A channel that stopped with an error is named too. The first 30 posts are listed, the rest are counted
(`… and 12 more`).

`/handleswap @bro @sis` is the other half: it changes the username when it is **written** in a post - in the text or caption
and in button names - and leaves every link, hyperlink and button link as it is. Same preview, same options
(`--channel`, `--last`), same `/undo`. Only usernames are accepted, not links.

## `/repost`: rebuild a channel in order

Use it when Telegram won't let the bot edit another bot's buttons. The copies are posted by this bot, so from then on
every post and button is editable here.

1. `/repost @old @new` (leave the usernames out to copy without changing links - a bare `/repost` only shows how it
   works, so add an option such as `--last 3` or `--no-typed`). **Pick the channel from the numbered list** that
   appears: press the number of its name. There is no `--channel` option any more.
2. The bot reads the channel and shows a plan: how many posts, which links change, what is not kept.
   Trial first: `/repost @old @new --last 3` copies only the newest 3 post ids; look at them at the end of the channel,
   then tap **Undo** (removes just the copies).
3. **Start copying.** One post per ~1-2 s, **Stop** and **Continue** work without copying anything twice. Don't post
   in the channel meanwhile.
4. Look at the end of the channel (formatting, buttons, media, albums, replies, pins).
5. **Delete the old posts** (one more confirmation: it can't be undone) or **Undo**. Old posts are only offered for
   deletion after a complete copy, and only the ones that have a copy are deleted. The confirmation is about the
   deletion only: the userbot is not asked about - if Telegram refuses the bot, it takes over by itself.

How it copies:

- Posts that need no change (no buttons, no link to swap, not an answer to another post) are copied by Telegram itself:
  no "forwarded from" header, formatting, quotes, spoilers, media and albums stay exactly the same.
- Posts with buttons, with links to swap, or that answer another post are posted again in **one request** with their final
  text, entities, media and buttons. The buttons are never added in a second step.
- **Replies are kept:** a post that answered post 12 now answers the *copy* of post 12.
- **Links between posts are kept:** a link such as `https://t.me/channel/115` - as a hyperlink behind text, typed in the
  text, or on a button - is pointed at the copy of post 115. Only the digits change; `?single`, `?comment=3` and the
  visible text stay. A link to a post that is copied later is fixed at the end.
- **Pins are kept:** the copy of a pinned post is pinned (silently) and Telegram's "pinned a message" notice is deleted
  again. Pinning needs the *Edit messages of others* right; if the bot lacks it, the result says which copies are not pinned.
- **Links to the old posts are pointed at the copies in every connected channel.** When all posts are copied the bot reads
  your connected channels (message ids 1 up to the channel's counter, so a big channel takes a while), finds every link to
  an old post - a hyperlink behind text, a link typed in the text, a link button; the `t.me/name/52` and the
  `t.me/c/123/52` form - and points it at the copy. Only the digits change: the text around the link, the formatting,
  `?single` and all other buttons stay. A link to a post that has no copy stays as it is, and running it again changes
  nothing twice. A post made by somebody else is edited only if the bot has the *Edit messages of others* right (otherwise
  it is counted in the report); posts Telegram holds back and channels Telegram restricts are not edited; nothing is deleted.
  **🔗 Update links again** repeats it (for links added since), and **Undo** points the links back at the original posts
  before it removes the copies.
- **A post Telegram holds back is not copied** (see **Copyright strikes** below): copying the notice would be wrong. It is
  listed in the result, the old posts of such a repost are not offered for deletion, and nothing is lost.
- **Every new post is read back from the channel.** If its buttons are not shown, the bot repairs it (a second edit,
  then a two-step edit). If they still do not show, that copy is removed again and the post is reported as
  `ButtonsNotShown`; the original stays untouched and **Try the rest again** retries it.
- If the channel has *Restrict saving content* switched on, forwarding is blocked and the bot rebuilds every post
  from its parts.
- Link buttons are copied with the new username; other bots' buttons (reactions) are not copied because they would be dead.
- Not kept, because Telegram can't: original dates, view counts, reactions, comments, poll votes. Copies are sent silently.

### Deleting the old posts

Telegram's Bot API documentation says bots can delete only messages younger than 48 hours. This bot talks to
Telegram directly and I could not verify whether that limit applies in channels. So: the bot always tries first and
**checks by reading the messages back**. Whatever is still there goes to the userbot (if you set one up) **at once and
without asking you** - the one question you are asked is "Delete N old messages?", never "may the userbot do it?". The
result says how many of them the userbot deleted.
Without a userbot, the bot tells you what is left and which messages they are; delete those by hand and tap
**Close this repost**.

## `/shift`: copy posts from one channel into another

`/shift @source @destination` copies every post of the source into the destination, in order, with text, formatting,
media, albums, buttons and replies, and lists the copies in My posts. `/shift @source @destination 15 20` copies only the
posts with message ids 15 to 20, `/shift @source @destination 15` only post 15.

Three optional extras can be added - alone or together, in any order, before or after the range (`- all` typed with a space
is understood too):

| Option | What it does |
|---|---|
| `-c` | afterwards the bot looks through **all your connected channels** for links to a post of the source - `https://t.me/old/52`, `https://t.me/c/123/52`, a hyperlink behind text, a link typed in the text, a link button - and points each at the equivalent post of the destination (`https://t.me/new/<id of its copy>`). The source itself is only read |
| `-all` | afterwards the destination gets the **name, description and profile photo** of the source. Its own are replaced (undo does not bring them back); a part the source does not have is left as it is. The bot needs the *Change channel info* admin right in the destination (the plan warns if it lacks it) |
| `--no-media` | **no file is copied**: every post goes out as its text with its formatting and buttons. A post that is only a file has nothing to copy and is left out (counted, not an error); an album becomes one text post per picture that has a caption. `-nomedia` and a long dash typed by a phone keyboard in place of `--` are understood too. Use it when Telegram hides the new copies because of their files (see the next section) |

`/shift @old @new`, `/shift @old @new -c`, `/shift @old @new -all`, `/shift @old @new --no-media`, `/shift @old @new -c -all`
and `/shift @old @new -all -c` all work; so does a range: `/shift @old @new 15 20 -c`.

- The source is **only read**: nothing in it is changed or deleted, and the bot need not be an admin there. It does have to
  be able to read it: a member of it, or a public channel found by its `@username`. Give it as `@username`, a t.me link,
  the id (`-100…`, only for channels the bot is part of) or an invite link (that only tells the bot which channel you
  mean - it cannot join by itself). The bot must be an admin of the destination (*Post messages*).
- You see a plan first and press **Start copying**. **Stop** and **Continue** work like in `/repost`; **Undo** removes the
  copies again from the destination. The extras are remembered with the shift, so **Continue** and **Try the rest again**
  keep them (`--no-media` included). `/shift` on its own shows the shift that is not finished, or else the latest finished
  one that still has copies, with its **Undo** - so the button is found again without scrolling up to the old message.
  Undo a shift you are not happy with *before* you run it again: the old copies stay in the destination otherwise and the
  plan warns that those posts would be copied a second time.
- Links from a copied post to another post of the source follow the content: if that post was copied too, the link points
  at its copy in the destination; links to posts that were not copied stay as they were.
- **`-c`** follows the same rules as the repost's link update (see above): only links to posts that were copied change, a
  second run changes nothing twice, posts of others are edited only with the *Edit messages of others* right, nothing Telegram
  holds back is edited. The **source is left out of the search** - it is only read - the destination's own older posts are
  included. **🔗 Update links again** repeats it; **Undo** points the links back at the source's posts first (links in the
  private `t.me/c/…` form come back in the public `t.me/name/…` form of the same post).
- **`-all`** copies the three parts one by one: if one fails (for instance the missing right) the others still happen, and
  the result names what failed and offers **🖼 Copy name, description, photo again**. Telegram's "channel name / photo
  changed" notices that this makes are deleted again.
- Forwarding is used where the source allows it (no "forwarded from" header); a source with *Restrict saving content*
  is rebuilt from its parts.
- **A source Telegram restricts** (a copyright strike) is copied from My posts - see the next section.

## Copyright strikes: what Telegram does is not an admin's edit

When a channel gets a copyright strike, Telegram marks the channel ("This channel is unavailable due to copyright
infringement.") and its apps show "This message couldn't be displayed on your device due to copyright infringement." in
place of its posts. The bot treats that as what it is - something Telegram did, not something an admin did:

- **Sync:** My posts stays exactly as it was saved. A channel Telegram restricts is not looked at (the report says so), a single
  post Telegram holds back, a notice shown in place of a post, and many posts that suddenly all show one and the same text are
  never taken for edits: nothing is edited, removed or added for them. That holds for the first look and for the older posts
  that are read in, too: a post Telegram holds back is not read in as a "new" post and is counted once in the report.
- **`/shift` - the rule:** a source that Telegram restricts is copied from what **My posts** saved of its posts - text,
  formatting, buttons and media - **every post that has a saved copy, however intact Telegram's version still looks**
  (that is why My posts should have the channel's posts *before* the strike: connect the channel early, or `/import` a
  backup). The restriction is recognised from the channel itself, from a mark on a single post, or from the notice shown as a
  post's text. Nothing is copied out of such a channel by Telegram itself (forwarding from it is refused anyway). The plan
  counts the posts; **Telegram's notice is never posted**, from whichever source - a saved copy whose text *is* the notice
  (an older version could save that) is not used either.
- A post of a restricted source that My posts has **no saved copy** of is copied as Telegram hands it out when that is the
  post itself (the plan and the result say how many), and skipped and listed when only the notice is left; the shift then
  shows "not everything was copied", and after the data is there - for instance after `/import` - **Try the rest again**
  copies the rest.
- A saved media file that Telegram refuses (a file taken down for copyright) is tried again without its old file reference
  and, if it is still refused, a post that has text goes out without the file (the result names these posts; a post that is
  only a refused file fails and is listed).
- If the source **can't be read at all** (a banned or private channel) and My posts has its posts, the plan says so and
  offers to copy everything from My posts alone; replies, pins and albums are not kept that way (an album's pictures become
  posts of their own).
- **`/repost`:** a post Telegram holds back is not copied (the notice must not become a post) and so is not deleted. A
  channel Telegram restricts as a whole is not a good place for a repost - Telegram may hide what is posted into it as
  well - the plan says so and points at `/shift`.
- **Links (`-c`, repost):** posts Telegram holds back are not edited.

### Telegram can hide the NEW copies too - the read-back

Copying the right content does not guarantee that people can see the copies: Telegram may restrict a **new** post by itself
(a file it has blocked for copyright, a link, or a destination channel it restricts). The bot cannot see what Telegram will
decide, so it **reads the new posts back right after posting** (every one when the source is restricted, otherwise the first
three and then every tenth) and looks for Telegram's restriction mark or its notice on them.

- If it finds some, the result says so in plain words - "Telegram itself hides k of the n new posts I read back" - with
  Telegram's own wording, how many of them carry a file, and whether the destination channel is restricted as well. It does
  **not** claim the bot copied a notice: the bot never posts one.
- When the **first three** copies that were read back are all hidden, the shift **stops by itself** instead of filling the
  destination with posts nobody can see. The result offers **▶️ Continue anyway** (the rest is copied without stopping again)
  and **↩️ Undo** (removes the copies).
- If files are the reason, `/shift @source @destination --no-media` copies the text and buttons without them. The bot never
  re-uploads or alters a file to get past Telegram's copyright enforcement - a blocked file stays blocked.
- The saved posts in My posts are never changed by any of this.

**What is verified and what is not:** all of this is covered by tests against a simulated Telegram. How the real Telegram
answers for a struck channel (what it hands out for its posts, whether it marks the new copies, and why) is **not**
verified - which is exactly why the copies are read back and the result reports what Telegram did.

A post counts as held back when what Telegram hands out for it is its notice - or nothing - instead of the post. In a
restricted source a post's own restriction mark makes it restricted too; where the channel is not restricted, a post that
carries the mark is copied from My posts when there is a saved copy and as Telegram hands it out when there is none.

## 📣 `/broadcast`

`/broadcast` (or `/boardcast`) sends one message to every connected channel; owners only. Then you send the message
(text, or a photo / video / GIF / file with a caption; Telegram's formatting is kept, or type HTML / Markdown - see
**Formatting**), optionally buttons, look at the preview and confirm. Every copy is saved in My posts.

A text message shows the **link preview** of its first link, like any Telegram message (the preview you get already shows it).
**🔗 Link preview: on / off** under the preview turns it off (and on again); the preview changes at once, so you see what
will be sent. A message with a photo / file or a rich message has no link preview and no such button.

`/broadcast 1h` (also `50m`, `5d`, `1d12h`; from 1 minute to 365 days) deletes the message from all the channels and from
My posts when the time is up. The schedule is kept in the database: a restart loses nothing, and whatever is overdue is
deleted when the bot runs again. If a deletion fails for good (the bot was removed from the channel ...) you are told.
A broadcast copied later with `/repost` or `/shift` becomes an ordinary post: its timer does not travel with it.

## 🔧 Check buttons (My posts)

`/posts` → pick a channel → **🔧 Check buttons** (owners only). It compares the buttons saved in the bot with what the
channel really shows for every published post that has link buttons, and lists the posts that are saved with buttons
but show none (or other links). **Fix** puts the saved buttons back. Use it once for channels you reposted with the
earlier version, where some posts showed their buttons in My posts but not in the channel.

## Service notices

When a channel's name or photo changes, something is pinned, a video chat or live stream starts or ends ... Telegram adds a
small notice to the channel. The bot deletes every one of them in every connected channel, as soon as it appears
(`DELETE_SERVICE_MESSAGES=false` switches that off). It needs the *Delete messages* right; if it lacks it you get one message per
channel per day saying so.

- Telegram's documentation says bots may delete only messages younger than 48 hours (see **Deleting the old posts** for
  what is not verified), and the notice that says a channel was created usually can't be deleted at all. Notices that were
  already there when you added the bot are found while the sync reads the channel's older posts (see **Sync**). The bot alone
  deletes them (the userbot is not used for notices): `/sync` says how many it was not allowed to delete.
- The notices that a `/repost` or `/shift` pin makes are removed right after pinning, as before.

## Sync: what other admins do in the channels

The bot compares the channels with My posts, so My posts shows what is really in the channel even when someone else
touches it:

- a post that was **deleted** in the channel is removed from My posts, with everything saved of it (a timed deletion that is
  not needed any more goes too) - at the first look at a channel as well, so posts deleted before the bot ever looked do not
  stay in My posts;
- a post that was **edited** in the channel (text, formatting, buttons, media) gets its saved copy updated;
- a **new post** that was not made with this bot is added to My posts (it says "Picked up from the channel");
- the posts that were in the channel **before the bot was added** are read into My posts too, oldest first, up to the newest
  message that existed at the first look. Where the reading stopped is saved: a timed check reads for about two and a half
  minutes per channel and goes on next time, `/sync` reads on until it is done. `IMPORT_OLD_POSTS=false` switches this off.

The older posts that were read in are followed like every other post: an admin's edit (made without the bot) updates their
saved copy, a deletion removes them, and `/shift … -c` and the repost's link update change links in them too (for a post the
bot did not make that needs the *Edit messages of others* right - without it the report counts the posts it could not edit; a
post made by another bot can't be edited by Telegram's rules, which is reported as failed).

This runs in three ways: **live** (a few seconds after Telegram tells the bot about a change), **on a timer** (every
`SYNC_INTERVAL_MINUTES`, default 60) and **on demand** with `/sync` (owners; `/sync --channel @name` for one channel,
`/sync --history` reads the channel's older posts again and adds the ones that are missing). `/sync` answers with what it
found, channel by channel. Automatic runs are silent. While a long job (`/repost`, `/shift`, `/swap`, `/broadcast` ...)
runs, the automatic runs wait; `/sync` refuses.

Rules that keep it safe:

- **What Telegram does is not an edit.** A channel Telegram restricts, a post it holds back, a notice shown in place of a
  post (the copyright notice) and many posts that suddenly show one and the same text are left exactly as saved - see
  **Copyright strikes**. The owners get one message per channel and week about posts Telegram holds back: it names them
  (up to ten, each a link to the post, then "and N more") and says why.
- A post the bot touched a moment ago, and a message that appeared a moment ago (two minutes for the timed check, ten
  seconds for live changes), are judged at the next look: the bot may still be saving it.
- If a saved post shows **no buttons** in the channel, the saved buttons are **kept** (Telegram sometimes hides a keyboard);
  the report says so and **🔧 Check buttons** can put them back.
- If **every** saved post of a channel looks deleted (and there are five or more), the bot first checks that it can still read
  the channel: it looks at the channel's newest messages. If it sees any of them, the saved posts really are gone and they are
  removed from My posts. If it can't read a single message of the channel, nothing is removed - then the bot has most likely
  lost access (check that it is still an admin) - and the report says so.
- **When Telegram itself fails** (timeouts, "internal issues" - in the log Telethon's `Request was unsuccessful 6 time(s)`), a
  read is repeated after 5 and then 20 seconds. A batch of saved posts that Telegram still won't give is read again in smaller
  pieces, down to one post: a post it can't hand over at all stays exactly as saved (the report counts it as held back, it is
  never taken for deleted) and the other posts are compared as usual. If Telegram fails for everything, the look is given up
  with one line in the log (no traceback) and the report says so, nothing is changed, and the next check tries again; after
  three such looks of a channel in a row the owners get one message (at most once a day).
- Posts you forget with "Only forget it in the bot" are not picked up again, not even by the older-posts reading. Polls,
  stickers and other kinds My posts can't hold are left alone and only counted.
- The older posts are found by reading message ids one range after the other (Telegram has no list of a channel's
  posts for a bot), so a channel with hundreds of thousands of ids takes a while the first time.
- A quick look reads the ids that can plausibly be new. If more than about 300 message ids were deleted in a row right
  before a new post, that post may wait for the daily full look or for `/sync`.

## Taking a channel out of the bot

`/channels` lists your channels; an owner taps a channel's number to take it out. Before anything happens the bot asks what
becomes of the channel's saved posts - the posts My posts holds for it, drafts included:

- **🗑 Yes, delete them too** - the channel is removed **and** its saved posts are deleted from My posts, together with what the
  sync remembers about the channel (where it stopped reading, the posts you told the bot to forget). Add the channel again with
  `/addchannel` and its posts are read in again from the start.
- **📦 No, keep them** - only the channel is removed. The saved posts stay, and they are all there again when you add the
  channel again.

Either way **nothing is deleted or changed in the channel itself**, and no other channel is touched. A channel that has no
saved posts is removed without the question. A timed `/broadcast` deletion that is still waiting stays: the message is still in the
channel. The channel is switched off in the database rather than erased. The deletion waits for a running look at the
channels to finish, so that look can't save the posts again.

## `/export` and `/import`: backup and restore

`/export` (owners) sends a JSON file with your channels, every post saved in My posts (published and drafts) and the posts
you made the bot forget. Keep it somewhere safe: it is also what lets a channel that was struck or lost be copied again
(see **Copyright strikes**).

`/import` asks for that file as your next message, reads it as data only (every value is checked), and shows what would be
added: channels, published posts, drafts. Nothing happens until you press **✅ Import**. Importing **only adds**:

- a channel the bot already has is left as it is (its name, username and access come from Telegram, which is newer than the
  file); a channel it does not have is added;
- a post at a message id the bot already has is left as it is; every other published post is added, and so is every draft that
  is not here yet;
- a post you made the bot forget is not brought back;
- nothing is ever changed or deleted. Importing twice adds nothing the second time.

Imported channels and posts are rows in the bot's own database: to post or edit in a channel the bot still has to be an admin there (on a different bot, add the channel again with `/addchannel`).

## Userbot (optional): deleting posts older than 48 hours and editing posts the bot may not edit

1. On **your own computer**: `pip install telethon`, `python make_userbot_session.py`. Log in with a **separate**
   Telegram account (not your main one). It prints `USERBOT_SESSION=...`.
2. Put that text into the Space / host secrets as `USERBOT_SESSION`. Whoever has it can act as that account; you can end
   it any time in Telegram → Settings → Devices.
3. In the bot, `/userbot` shows whether it is connected.
4. With that same account, open the bot in Telegram and send it `/start` (once). For an edit with new media the bot hands the
   file over in that chat (see `/replace`) - without this step the edit still works, but the file is downloaded and
   uploaded again, which is slow for a big file and the message says so.

The userbot is used **automatically** wherever the bot deletes something and Telegram refuses it - **🗑 Delete from channel** in
`/posts`, `/repost` (delete the old posts, undo), `/shift` undo, a timed `/broadcast` deletion. Nothing asks you for permission
first: the only questions are about the deletion itself ("Delete N old messages?"). If it still does not work, the message says
why (no userbot set up, a missing right, a channel that needs an approval ...).

It is used the same way wherever the bot **edits** a published post and Telegram refuses it: `/replace` (media and caption),
**✏️ Text / caption** and **🖼 Media** in `/posts`, and the link-preview switch (see `/replace` above for the details: a new
file goes through the userbot's chat with the bot, and the saved buttons are put back where Telegram lets the bot).
The bot always edits first; the userbot only steps in when Telegram answers the bot with an error that is not about the text
itself. It can't change buttons (a user account can't set inline buttons).

What happens when the bot cannot delete or edit something (nothing happens before that, and only for that channel):

1. The bot makes a one-time invite link (1 hour, 1 use, titled "Cleanup helper"); if it may not, it uses the channel's
   own invite link; for a public channel the userbot joins by its @username.
2. The userbot joins. A channel that makes new members wait for approval needs you to approve the request once. If
   Telegram's answer to the join does not say which channel it joined, the bot looks the channel up by its @username
   (public channel) or among the userbot's chats.
3. If the userbot may not do it there and the bot has the *Add new admins* right, the bot makes it an admin with
   only **Delete messages** (to delete) or **Edit messages of others** (to edit); rights it already had are kept.
   Otherwise the message tells you which right to give, or add the userbot yourself.
4. The userbot deletes (100 per request) and the bot checks by reading back - or the userbot edits the post and the bot
   reads it back to bring My posts in step with it.
5. Afterwards the bot takes the admin right away again (unless `USERBOT_KEEP_ADMIN=true`; a right the userbot had before is
   put back as it was) and revokes the temporary link. The account stays a member of the channel; leave with it by hand if
   you like.

The result message lists these steps, so you can see exactly what was done. One job at a time: while the userbot works in a
channel, another job that needs it waits.

## Error log

Every error the bot meets is sent to `ERROR_LOG_CHAT_ID` as a Telegram code block (`python`), like the One Piece
Bounty Bot: `Unhandled exception in background task <unnamed>:` followed by the whole traceback, including
*The above exception was the direct cause of the following exception*. Reported are: errors in handlers, log
records of level ERROR, exceptions nobody caught in background tasks, and a crash of the whole bot (sent right before it stops).

- The bot must be in that chat (member of a group, or admin of a channel with *Post messages*). At start-up the log
  says whether it can reach the chat.
- Long tracebacks are split into several messages `(part 1/3)`, never shortened.
- The bot token, API hash, session texts and the database password are replaced by `***` before anything is sent.
- The same error within a minute is sent once with a counter; at most 12 reports per minute; if the chat refuses the
  bot, reporting pauses for 10 minutes.

## Commands

`/new` `/posts` `/autopost` `/formatting` `/rich` `/cancel` · `/addchannel` `/channels` · owner only: `/broadcast` (`/boardcast`) `/replace` `/swap`
`/handleswap` `/undo` `/repost` `/shift` `/sync` `/userbot` `/autopublish` `/export` `/import`

Auto-suggest reads the newest published post of the channel that has a button with numbers in its text
(`Episodes 01 to 20`, `1-12`, `S01E01-E12`, `Episode 05`). It keeps zero-padding and batch size, advances the
same numbers in the post text, carries over the media and asks for new links. It is computed from your
posts, so cancelled drafts don't skip numbers and editing or deleting the last post updates it.

## Good to know

- **Not tested against real Telegram.** The tests use a simulated channel, build and serialise every request with the
  real Telethon, and run on SQLite and on PostgreSQL 16. What the simulation cannot show: whether Telegram delivers every
  channel update to the bot (the live sync and the notice removal depend on it - the timed check is the safety net), whether
  a bot may pin and delete as assumed, how forwarding behaves for every kind of source, and the real 48-hour delete limit.
  The same goes for the copyright rules: how exactly Telegram marks a held-back post (its own restriction mark, or the
  notice as the text), what it hands out for the posts of a struck channel, and whether it marks the *new* copies is not
  verified - the bot recognises both shapes and reads the copies back (see "Telegram can hide the NEW copies too"), but the
  real thing may show another shape. Try `/repost --last 3` and `/shift` with a small range (for example
  `/shift @source @destination 1 3`) on a test channel first.
  The userbot's edits are in the same position: the tests prove the requests (the right it is given and takes back, the
  file handed over in the userbot's chat with the bot and the edit by reference with the userbot's own copy, the upload
  with the original file type and thumbnail as the fallback, what is read back afterwards) against the simulation, not that
  Telegram lets a channel admin account edit a post that another bot added buttons to, that the file keeps the same id
  when the bot sends it to another account, or whether the buttons then stay, go or can be put back by the bot. The result
  message of `/replace` says what really happened - try it on one post of a test channel first.
- `/shift -all` copies the name, description and profile photo only - not the invite links, the username, the admins or the
  channel's settings - and undo does not give the destination its old ones back. `-c` and the repost's link update read every
  message id of every connected channel up to its counter, so a big channel takes a while; a post of somebody else is only
  edited with the *Edit messages of others* right.
- The live parts (notices, sync, timed broadcasts) only run while the bot runs. After a sleep or a restart the next timed
  check (about 90 seconds after start) catches up, and `/sync` can be used by hand at any time.
- About "buttons missing in the channel although My posts shows them": the cause is not confirmed. The most likely one
  is that a copy made by Telegram's own copy function keeps a keyboard Telegram then treats as "already set", so the
  follow-up edit with the same keyboard was answered "not modified" and ignored. That is why button posts are now
  created with their buttons in one request and read back, and why **Check buttons** exists. If it ever still happens,
  the result says `ButtonsNotShown` instead of staying silent.
- Albums can't carry buttons, so a post is one text or one media message.
- Captions: 1024 characters; text posts: 4096 (counted after typed HTML / Markdown is read). Telegram also limits how many
  formatted pieces (bold, links ...) one message may have; if it refuses a post for that (`EntitiesTooLongError`) the message
  says so and nothing is changed - use less formatting.
- A published media post can't be turned back into plain text (Telegram limitation).
- Saved drafts store Telegram's media reference. If it has expired the bot retries without it; if Telegram
  still refuses, send the media again with 🖼 Media.
- `/swap` and `/handleswap` read posts by id, from 1 up to the channel's counter. Big channels take a while; edits are
  spaced by `EDIT_DELAY` seconds to stay inside Telegram's limits.
- Telethon is pinned to 1.45.x: that version changed how inline buttons are represented.

## Tests

`pip install -r requirements-dev.txt && pytest` (SQLite). For PostgreSQL:
`TEST_DATABASE_URL=postgresql+asyncpg://user:pass@localhost/db pytest`.

`tests/test_login.py` covers the login (a login nobody answers, a flood wait, a failing connection, a refused token) and `tests/test_startup.py` the start-up order; `tests/test_richtext.py` covers the HTML / Markdown reader (including random and hostile input), `tests/test_markup_flows.py`
the flows that use it, `tests/test_rich.py` and `tests/test_rich_flows.py` the rich messages (what is recognised, what is sent,
receiving, editing, broadcast, the userbot, /swap, the sync and /repost), `tests/test_rich_refused.py` the blocks Telegram
refuses (the conversion, finding them, ✂️ Leave those out), `tests/test_userbot_edit.py` the userbot's editor and `tests/test_replace_userbot.py` the
bot-first, userbot-second edit of `/replace` and My posts. `tests/test_batches.py` covers the batches of a series and asking the File Share Bot for a link; `tests/test_dbpublish.py` covers the automatic publishing: the message of the autorename bot,
the wait for the Share URL button (a fake clock: never less than 10 seconds), the userbot looking, the channel taken from the message, the
templates (formatting, emoji offsets) and `/autopublish`; `tests/test_dblink.py` the link-only request; `tests/test_dbdelete.py` the deletion of such a post: the message, the bot and
the userbot deleting, what is left alone (posts not published automatically, the Database Channel) and every reason it reports.
`tests/test_episodes.py` covers the titles and seasons of banners, the episodes of posts and buttons, and the live scan of a channel (banner owns the posts below it, the right season only, loose titles, ambiguity, the limits, a channel that is longer than a window, Telegram failing); `tests/test_episode_ranges.py` the posts of a range of episodes (what counts as a range, the range and the button that hold an episode, a post of the episode itself winning, the `Range:` line, the link of such a post never replaced, the notice replying to it); `tests/test_dbcheck.py` the *already uploaded?* message and its answers, `tests/test_dbreplace.py` the link replacement (only one button, My posts, every reason it reports, the lock); `tests/test_dbannounce.py` the notice under a replaced episode (the message, the reply to the post found, `REPLACED_NOTICE`, one notice per channel and every action that deletes it, the sync leaving it alone, the userbot fallback, every refusal changing nothing).
`tests/test_sync_stuck.py` covers Telegram failing while the sync reads a channel: the repeated read, finding the one post that
breaks a request, nothing being taken for deleted on half a look, the quiet report and the message to the owners.
`tests/test_swap_failed.py` covers the result of `/swap` and `/handleswap` naming every post that failed (the channel, the link - public and private channels -, the reason, grouping, the limit of 30, a channel that stopped, escaping).
