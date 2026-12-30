**Easy to start, easy to steer.**

## New

- **Say which clips you want.** Give a topic, a length, how many, and which part of the video. "Find more clips" searches a video again and keeps what you already have.
- **Edit by deleting words.** Select words in the transcript, press Delete, and that footage is gone. The preview updates at once.
- **Drop in a file.** Drag a video onto the dashboard instead of pasting a link.
- **Download the MP4 and subtitles** (SRT and VTT) in one click, timed to your final cut.
- **Setup checklist** on the Today page, and `autoshorts doctor`: what's missing and the exact command that fixes it.

## Fixed

- Docker: saving any setting could disconnect the language model. Affected installs are repaired on first start.
- Missing language models and failed videos are now shown, with the reason and a retry, instead of being hidden.
- Hindi narration keeps its vowel signs, which were being dropped before they reached the voice.
- A caption edit made while a clip was being exported is no longer left out of the file.

## Install

**Mac (Apple silicon):** download `AutoShorts.dmg` below and drag AutoShorts to Applications. The app isn't signed with a paid Apple certificate, so macOS blocks the first launch: open **System Settings → Privacy & Security** and click **Open Anyway**. The first launch installs the engine and needs [Homebrew](https://brew.sh).

**Windows and Linux:** with Docker, run `docker compose up -d` in the repository folder. Upgrading: `git pull && docker compose pull && docker compose up -d`.

Your videos, clips and settings are kept when you upgrade.
