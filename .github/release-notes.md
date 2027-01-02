**Better picks, your own look, and captions in Hindi, Hinglish or English.**

## New

- **Switch caption scripts.** One click moves a Hindi clip's captions between Devanagari, Hinglish and English. Words you correct carry over to the other two.
- **Looks.** Pick from 15 styles, add your logo, colour and font, and reuse them on every video.
- **Shows.** Save a brief for each show: what you want in its clips, and what to never pick.
- **Clip from the transcript.** Search what was said, drag over a passage, and make a clip from it.
- **Try a sample.** An empty library offers a public-domain NASA interview, so you can see finished clips before using your own video.
- **A simpler app.** Five sections in the sidebar: Home, Review, Videos, Looks and Publish.

## Fixed

- Sound could be up to 4 seconds out of sync in clips from some WebM files.
- New installs failed on Python 3.13, and the newest PyTorch broke the narrator voices. The Mac app now uses Python 3.12 with a version of PyTorch that works.
- Hindi narrator voices needed a separate program (espeak). It now comes with AutoShorts.
- Links to Wikimedia videos download.
- AI pictures no longer come out with garbled writing when the clip is in Hindi.

## Install

**Mac (Apple silicon):** download `AutoShorts.dmg` below and drag AutoShorts to Applications. The app isn't signed with a paid Apple certificate, so macOS blocks the first launch: open **System Settings → Privacy & Security** and click **Open Anyway**. The first launch installs the engine and needs [Homebrew](https://brew.sh).

**Windows and Linux:** with Docker, run `docker compose up -d` in the repository folder. Upgrading: `git pull && docker compose pull && docker compose up -d`.

Your videos, clips and settings are kept when you upgrade.
